"""A small shared cache in Postgres: results that are expensive to make and the same for the same input.

Used for the research brief: the same prompt (topic, settings, source) gets the same facts, so regenerating a
video skips that AI call. Keys are SHA-256 of the exact input, so a changed prompt never reads a stale entry.
ponytail: Postgres, not Redis; fine at this traffic. Expired rows are only skipped, purge() deletes them."""

import hashlib
import json
from datetime import timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert

from app.db.session import SessionLocal
from app.models.cache_entry import CacheEntry


def key_of(*parts) -> str:
    return hashlib.sha256(json.dumps(parts, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def get(key: str) -> dict | None:
    with SessionLocal() as db:
        return db.scalar(select(CacheEntry.value).where(CacheEntry.key == key, CacheEntry.expires_at > func.now()))


def put(key: str, value: dict, ttl: timedelta) -> None:
    with SessionLocal() as db:
        row = {"key": key, "value": value, "expires_at": func.now() + ttl}
        db.execute(insert(CacheEntry).values(**row).on_conflict_do_update(
            index_elements=["key"], set_={"value": value, "expires_at": row["expires_at"]}))
        db.commit()


def purge() -> int:
    with SessionLocal() as db:
        n = db.execute(delete(CacheEntry).where(CacheEntry.expires_at <= func.now())).rowcount
        db.commit()
        return n


def live(keys: list[str]) -> set[str]:
    """Which of these keys have an unexpired entry (one query; used as shared "blocked until" flags)."""
    if not keys:
        return set()
    with SessionLocal() as db:
        return set(db.scalars(select(CacheEntry.key).where(CacheEntry.key.in_(keys), CacheEntry.expires_at > func.now())))


def drop(key: str) -> None:
    with SessionLocal() as db:
        db.execute(delete(CacheEntry).where(CacheEntry.key == key))
        db.commit()
