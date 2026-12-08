"""Icons bundled in a pack (components/icons/*.svg, from Lucide). Image slots get an icon instead of a
photo: the AI names one, and a free-text keyword is mapped to the closest icon by its words.

ponytail: word-overlap matching only; add embeddings or a photo search when icons stop being enough.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

ICON_DIR = "components/icons"

# Extra words for common topics, so "chatbot fake facts" finds "bot". Names already match themselves.
ALIASES = {
    "bot": "chatbot ai assistant robot llm chatgpt gemini model",
    "brain": "mind think thinking memory intelligence learn",
    "brain-circuit": "neural network ai machine learning deep",
    "database": "data storage records table vector db",
    "file-search": "retrieval retrieve lookup document find",
    "search": "query look find google",
    "file-text": "document page paper text pdf report",
    "files": "documents pages papers snippets",
    "book-open": "open-book reading textbook exam notes study",
    "book": "closed-book closed textbook",
    "graduation-cap": "student exam education university college degree",
    "lightbulb": "idea insight aha eureka invention",
    "message-square": "chat message reply answer conversation prompt",
    "triangle-alert": "warning danger risk error mistake",
    "circle-x": "wrong false fake lie fail failure no",
    "circle-check": "right true correct verified fact yes success",
    "badge-check": "verified trusted certified",
    "shield-check": "safe safety secure security protect",
    "lock": "privacy private secure password",
    "indian-rupee": "rupee money price cost india inr",
    "wallet": "money pay payment upi spend",
    "coins": "cash money savings",
    "chart-column": "statistics stats growth data chart numbers",
    "trending-up": "growth rise increase boom",
    "trending-down": "fall decline decrease drop crash",
    "earth": "planet world global climate",
    "globe": "internet web worldwide countries",
    "sun": "solar sunlight heat day",
    "flame": "fire heat burn hot",
    "droplet": "water rain liquid drop",
    "leaf": "nature plant green environment eco",
    "dna": "gene genes genetic biology",
    "microscope": "science lab research cell",
    "atom": "physics particle nuclear quantum",
    "rocket": "space launch startup",
    "train-front": "railway rail metro train station",
    "smartphone": "phone mobile app",
    "laptop": "computer pc",
    "cpu": "chip processor gpu hardware",
    "server": "cloud datacenter backend",
    "network": "connection connected nodes graph internet",
    "link": "connect link chain url",
    "workflow": "pipeline process steps flow",
    "refresh-cw": "update retrain refresh cycle loop",
    "clock": "time hour speed fast slow",
    "target": "goal aim accuracy precise",
    "scale": "balance justice law fair",
    "gavel": "court law lawyer legal judge",
    "stethoscope": "doctor medical medicine health",
    "hospital": "hospital clinic healthcare",
    "users": "people crowd team society",
    "user": "person you viewer",
    "eye": "see vision watch look",
    "sparkles": "magic new ai generate creative",
    "puzzle": "problem piece fit solve",
    "package": "box delivery product",
    "store": "shop kirana retail",
    "landmark": "government bank institution",
    "newspaper": "news media article",
    "quote": "quote said says statement",
}

_WORD = re.compile(r"[a-z0-9]+")


@lru_cache(maxsize=16)
def icon_names(root: str) -> tuple[str, ...]:
    folder = Path(root) / ICON_DIR
    return tuple(sorted(p.stem for p in folder.glob("*.svg"))) if folder.is_dir() else ()


def pick_icon(value: str, names: tuple[str, ...]) -> str | None:
    """The icon for an AI-written value: an exact name, an asset path, or the best word match."""
    value = value.strip().lower()
    if value.startswith(ICON_DIR + "/"):
        value = value[len(ICON_DIR) + 1:].removesuffix(".svg")
    slug = "-".join(_WORD.findall(value))
    if slug in names:
        return slug
    words = set(_WORD.findall(value)) | {w.rstrip("s") for w in _WORD.findall(value)}
    best, best_score = None, 0
    for name in names:
        vocab = set(name.split("-")) | set(ALIASES.get(name, "").split())
        score = len(words & vocab)
        if score > best_score:
            best, best_score = name, score
    return best


if __name__ == "__main__":
    names = ("bot", "book", "book-open", "database", "file-search", "circle-x")
    assert pick_icon("bot", names) == "bot"
    assert pick_icon("Book Open", names) == "book-open"
    assert pick_icon("components/icons/database.svg", names) == "database"
    assert pick_icon("chatbot fake facts", names) == "bot"
    assert pick_icon("vector database", names) == "database"
    assert pick_icon("sunset over mountains", names) is None
    print("icons ok")
