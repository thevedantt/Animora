"""Knowledge base: a user's own documents, searched when a video is researched.

- add(): split a document into ~1,200-character chunks on paragraph and sentence breaks, embed them with
  Gemini (gemini-embedding-001, 768 dimensions, free tier) and store them. A failed embedding stores nothing.
- search(): hybrid retrieval. Postgres full text (exact names and numbers) and embedding similarity (same
  meaning, other words) each rank the user's chunks; reciprocal rank fusion merges the two lists.
- pages(): the top chunks shaped like web results (L1, L2, ...), so research quotes and verifies them the
  same way (web_research.prompt_block / verify).
"""

from __future__ import annotations

import logging
import math
import re
import uuid

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.library import LibraryChunk, LibraryDoc

logger = logging.getLogger(__name__)

EMBED_MODEL = "gemini-embedding-001"
DIMENSIONS = 768
CHUNK_CHARS = 1200
MAX_DOCS = 50  # per user
MAX_CHUNKS_PER_DOC = 200
RRF_K = 60  # reciprocal rank fusion constant (the usual value)


class LibraryError(Exception):
    pass


def chunks(body: str) -> list[str]:
    """Paragraphs packed into chunks of at most CHUNK_CHARS; a long paragraph is split on sentences."""
    pieces: list[str] = []
    for para in re.split(r"\n\s*\n", body):
        para = " ".join(para.split())
        while len(para) > CHUNK_CHARS:
            cut = para.rfind(". ", 0, CHUNK_CHARS)  # a sentence end, else a word break, else a hard cut
            if cut < CHUNK_CHARS // 2:
                cut = para.rfind(" ", 0, CHUNK_CHARS)
            cut = cut + 1 if cut > CHUNK_CHARS // 2 else CHUNK_CHARS
            pieces.append(para[:cut].strip())
            para = para[cut:].strip()
        if para:
            pieces.append(para)
    out: list[str] = []
    for p in pieces:
        if out and len(out[-1]) + 1 + len(p) <= CHUNK_CHARS:
            out[-1] += "\n" + p
        else:
            out.append(p)
    return out


def embed(texts: list[str], task: str) -> list[list[float]]:
    """Gemini embeddings, 100 texts a call; tries each Gemini key in turn."""
    from google import genai
    from google.genai import types

    keys = get_settings().gemini_tts_keys
    if not keys:
        raise LibraryError("Search isn't set up (no Gemini key).")
    out: list[list[float]] = []
    for start in range(0, len(texts), 100):
        batch, last = texts[start:start + 100], None
        for key in keys:
            try:
                client = genai.Client(api_key=key)  # keep a reference: a dropped client closes mid-call
                reply = client.models.embed_content(
                    model=EMBED_MODEL, contents=batch,
                    config=types.EmbedContentConfig(output_dimensionality=DIMENSIONS, task_type=task))
                out += [list(e.values) for e in reply.embeddings]
                break
            except Exception as exc:  # quota on this key: try the next one
                last = exc
        else:
            logger.warning("Embedding failed: %s", last)
            raise LibraryError("Couldn't index the document right now. Try again in a minute.")
    return out


def add(db: Session, owner_id: uuid.UUID, title: str, origin: str, body: str) -> LibraryDoc:
    count = db.scalar(select(func.count()).select_from(LibraryDoc).where(LibraryDoc.owner_id == owner_id))
    if count >= MAX_DOCS:
        raise LibraryError(f"Your library is full ({MAX_DOCS} documents). Delete one to add another.")
    parts = chunks(body)[:MAX_CHUNKS_PER_DOC]
    if not parts:
        raise LibraryError("The document has no text.")
    vectors = embed(parts, "RETRIEVAL_DOCUMENT")
    doc = LibraryDoc(id=uuid.uuid4(), owner_id=owner_id, title=title[:200], origin=origin[:2000], chars=len(body))
    db.add(doc)
    db.flush()
    db.add_all(LibraryChunk(doc_id=doc.id, owner_id=owner_id, position=i, text=t, embedding=v)
               for i, (t, v) in enumerate(zip(parts, vectors)))
    db.commit()
    db.refresh(doc)
    return doc


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    return dot / ((math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))) or 1e-9)


def search(db: Session, owner_id: uuid.UUID, query: str, limit: int = 6, query_vector: list[float] | None = None) -> list[tuple[LibraryChunk, LibraryDoc]]:
    """Hybrid search over the user's chunks: full text + embeddings, merged by reciprocal rank fusion."""
    keyword_ids = list(db.scalars(
        select(LibraryChunk.id).where(LibraryChunk.owner_id == owner_id,
                                      LibraryChunk.tsv.op("@@")(func.websearch_to_tsquery(text("'simple'"), query)))
        .order_by(func.ts_rank(LibraryChunk.tsv, func.websearch_to_tsquery(text("'simple'"), query)).desc()).limit(30)))
    # The words of the topic, any of them (websearch_to_tsquery needs all): a softer keyword list.
    words = [w for w in re.findall(r"\w+", query.lower()) if len(w) > 2][:12]
    if words:
        any_ids = db.scalars(
            select(LibraryChunk.id).where(LibraryChunk.owner_id == owner_id,
                                          LibraryChunk.tsv.op("@@")(func.to_tsquery(text("'simple'"), " | ".join(words))))
            .order_by(func.ts_rank(LibraryChunk.tsv, func.to_tsquery(text("'simple'"), " | ".join(words))).desc()).limit(30))
        keyword_ids += [i for i in any_ids if i not in keyword_ids]
    rows = db.execute(select(LibraryChunk.id, LibraryChunk.embedding).where(LibraryChunk.owner_id == owner_id)).all()
    if not rows:
        return []
    vector = query_vector or embed([query], "RETRIEVAL_QUERY")[0]
    semantic_ids = [i for i, _ in sorted(rows, key=lambda r: -_cosine(vector, r[1]))[:30]]
    score: dict[int, float] = {}
    for ranked in (keyword_ids, semantic_ids):
        for rank, cid in enumerate(ranked):
            score[cid] = score.get(cid, 0) + 1 / (RRF_K + rank + 1)
    top = sorted(score, key=lambda c: -score[c])[:limit]
    found = {c.id: (c, d) for c, d in db.execute(
        select(LibraryChunk, LibraryDoc).join(LibraryDoc, LibraryDoc.id == LibraryChunk.doc_id).where(LibraryChunk.id.in_(top))).all()}
    return [found[c] for c in top if c in found]


def pages(db: Session, owner_id: uuid.UUID, topic: str) -> list[dict]:
    """The best chunks for a topic, as research sources L1, L2, ...; [] when the library is empty or search fails."""
    try:
        hits = search(db, owner_id, topic)
    except LibraryError as exc:
        logger.warning("Library search skipped: %s", exc)
        return []
    return [{"id": f"L{k + 1}", "url": f"library://{doc.title}", "title": doc.title, "domain": doc.title,
             "content": chunk.text} for k, (chunk, doc) in enumerate(hits)]
