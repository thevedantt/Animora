"""Rate limits and the AI spending cap, kept in Postgres (usage_events) so every process shares them.

hit(): call before an expensive action; raises RateLimited (HTTP 429 + Retry-After) past a limit.
record_spend() / over_budget(): what AI calls cost today, so paid models stop at the daily budget."""

import logging
import uuid
from datetime import timedelta

from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.models.usage_event import UsageEvent

logger = logging.getLogger(__name__)
HOUR, DAY = timedelta(hours=1), timedelta(days=1)

# action: (most allowed, per window). Sized for a person making videos, not for a script hammering the API.
LIMITS: dict[str, list[tuple[int, timedelta]]] = {
    "generate": [(10, HOUR), (30, DAY)],  # AI scripts: the expensive one
    "render": [(10, HOUR), (40, DAY)],  # CPU minutes on the worker
    "growth": [(30, HOUR)],  # social posts and topic ideas
    "voice_preview": [(40, HOUR)],
    "source": [(20, HOUR)],  # PDF and web page downloads
    "library_search": [(60, HOUR)],  # each one is a paid embedding call
}

class RateLimited(Exception):
    def __init__(self, message: str, retry_after: int):
        super().__init__(message)
        self.retry_after = retry_after


def _since(window: timedelta):
    return func.now() - window


def _wait(db: Session, user_id: uuid.UUID | None, action: str, most: int, window: timedelta) -> int:
    """Seconds until one more `action` fits in the window (0: it fits now)."""
    who = UsageEvent.user_id.is_(None) if user_id is None else UsageEvent.user_id == user_id
    recent = (who, UsageEvent.action == action, UsageEvent.created_at > _since(window))
    count = db.scalar(select(func.count()).select_from(UsageEvent).where(*recent))
    if count < most:
        return 0
    oldest = db.scalar(select(func.min(UsageEvent.created_at)).where(*recent))
    return max(1, int((oldest + window - db.scalar(select(func.now()))).total_seconds()) + 1)


def _lock(db: Session, key: str) -> None:
    # One check at a time per key, so two parallel requests can't both take the last slot.
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": key})


def hit(db: Session, user_id: uuid.UUID, action: str) -> None:
    """Counts one `action` for the user, or raises RateLimited if that would pass a limit."""
    _lock(db, f"{user_id}:{action}")
    for most, window in LIMITS[action]:
        if wait := _wait(db, user_id, action, most, window):
            per = "hour" if window == HOUR else "day"
            raise RateLimited(f"You've reached {most} per {per} for this. Try again in {_human(wait)}.", wait)
    db.add(UsageEvent(user_id=user_id, action=action))
    db.commit()


def take_slot(action: str, per_minute: int) -> int:
    """App-wide (not per user) requests-per-minute limit, e.g. a free-tier model's quota, shared by every
    process. Claims a slot and returns 0, or returns the seconds until one frees up."""
    with SessionLocal() as db:
        _lock(db, action)
        if wait := _wait(db, None, action, per_minute, timedelta(minutes=1)):
            return wait
        db.add(UsageEvent(user_id=None, action=action))
        db.commit()
        return 0


def purge_slots() -> int:
    """Deletes take_slot() rows older than an hour (they only matter for a minute)."""
    with SessionLocal() as db:
        n = db.execute(delete(UsageEvent).where(
            UsageEvent.action.startswith("rpm:"), UsageEvent.created_at < _since(HOUR))).rowcount
        db.commit()
        return n


def _human(seconds: int) -> str:
    if seconds < 90:
        return f"{seconds} seconds"
    if seconds < 5400:
        return f"{round(seconds / 60)} minutes"
    return f"{round(seconds / 3600)} hours"


def spent_today(db: Session, user_id: uuid.UUID | None = None) -> float:
    q = select(func.coalesce(func.sum(UsageEvent.cost_usd), 0.0)).where(
        UsageEvent.action == "ai", UsageEvent.created_at > _since(DAY))
    if user_id is not None:
        q = q.where(UsageEvent.user_id == user_id)
    return float(db.scalar(q))


def over_budget(user_id: uuid.UUID | None) -> bool:
    """True once today's paid AI spend reaches DAILY_AI_BUDGET_USD (everyone) or USER_DAILY_AI_BUDGET_USD
    (the current user). Then paid models are skipped and the free ones answer."""
    settings = get_settings()
    with SessionLocal() as db:
        if spent_today(db) >= settings.daily_ai_budget_usd:
            logger.warning("Daily AI budget of $%s reached", settings.daily_ai_budget_usd)
            return True
        return user_id is not None and spent_today(db, user_id) >= settings.user_daily_ai_budget_usd


def record_spend(user_id: uuid.UUID | None, cost_usd: float) -> None:
    if cost_usd <= 0:
        return
    with SessionLocal() as db:
        db.add(UsageEvent(user_id=user_id, action="ai", cost_usd=cost_usd))
        db.commit()
