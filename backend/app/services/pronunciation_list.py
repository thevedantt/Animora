"""The pronunciation list shown to the user: terms found in the script with the spoken form the voice
will use, and where that form comes from. The user's own entries are stored on the project."""

from __future__ import annotations

import html
import re

from app.schemas.project import MAX_PRONUNCIATIONS
from app.services import narration

ACRONYM = re.compile(r"(?<![\w-])[A-Z][A-Z0-9]{1,9}(?![\w-])")
TAG = re.compile(r"<[^>]*>")


def _appears(term: str, text: str) -> int:
    m = re.search(r"(?<![\w-])" + re.escape(term) + r"(?![\w-])", text)
    return m.start() if m else -1


def detect(text: str, language: str, ai_entries: list[dict] | None, user_entries: list[dict] | None) -> list[dict]:
    """Every term worth checking, in order of first use: the user's entries, acronyms, lexicon hits and the
    AI's suggestions. Each gets the spoken form that wins (user > lexicon > AI > spelled out) and its source."""
    user = {e["term"]: e["spoken"] for e in user_entries or [] if e.get("term") and e.get("spoken")}
    lexicon = narration.lexicon(language)
    ai = {e["term"]: e["spoken"] for e in ai_entries or [] if e.get("term") and e.get("spoken")}
    found = {m.group(0): m.start() for m in reversed(list(ACRONYM.finditer(text)))}
    for term in [*lexicon, *ai]:
        if (at := _appears(term, text)) >= 0:
            found.setdefault(term, at)
    terms = [*user, *(t for t in sorted(found, key=found.get) if t not in user)]

    out = []
    for term in terms[:MAX_PRONUNCIATIONS]:
        if term in user:
            spoken, source = user[term], "you"
        elif term in lexicon:
            spoken, source = lexicon[term], "lexicon"
        elif term in ai:
            spoken, source = ai[term], "ai"
        else:  # an acronym nobody has a form for: spelled out, the safe default ("UPI" -> "U P I")
            spoken, source = " ".join(term), "spelled"
        out.append({"term": term, "spoken": spoken, "source": source})
    return out


def clean_entries(entries: list[dict]) -> list[dict]:
    """Plain text, one entry per term (the last one wins), at most MAX_PRONUNCIATIONS."""
    by_term: dict[str, str] = {}
    for e in entries:
        term = html.unescape(TAG.sub("", e["term"])).strip()
        spoken = html.unescape(TAG.sub("", e["spoken"])).strip()
        if term and spoken:
            by_term[term] = spoken
    if len(by_term) > MAX_PRONUNCIATIONS:
        raise ValueError(f"At most {MAX_PRONUNCIATIONS} pronunciations per video.")
    return [{"term": t, "spoken": s} for t, s in by_term.items()]
