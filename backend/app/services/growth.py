"""After the video: posts for social media, and ideas for the next video. One prompt each."""

from __future__ import annotations

import re

from app.pipeline.chain import LANGUAGE_NAMES, _fill
from app.providers.llm.base import LLMProvider

PLATFORMS = ("youtube", "instagram", "linkedin")
MAX_HASHTAGS = 6
MAX_IDEAS = 6
SOCIAL_SCHEMA = {
    "type": "object",
    "properties": {"posts": {"type": "array", "items": {"type": "object", "properties": {
        "platform": {"type": "string", "enum": list(PLATFORMS)},
        "title": {"type": "string"},
        "text": {"type": "string"},
        "hashtags": {"type": "array", "items": {"type": "string"}},
    }, "required": ["platform", "title", "text", "hashtags"]}}},
    "required": ["posts"],
}

IDEAS_SCHEMA = {
    "type": "object",
    "properties": {"ideas": {"type": "array", "items": {"type": "object", "properties": {
        "topic": {"type": "string"},
        "why": {"type": "string"},
    }, "required": ["topic", "why"]}}},
    "required": ["ideas"],
}


def _hashtags(tags: list) -> list[str]:
    out = []
    for tag in tags or []:
        word = re.sub(r"[^\w]", "", str(tag).lstrip("#"))
        if word and f"#{word}".lower() not in (t.lower() for t in out):
            out.append(f"#{word}")
    return out[:MAX_HASHTAGS]


def social_posts(provider: LLMProvider, project, content: dict) -> list[dict]:
    """One post per platform, in the video's language, from the current script."""
    narration = "\n".join(f"{i}. {s.get('narration', '')}" for i, s in enumerate(content.get("scenes") or [], 1))
    if not narration:
        raise ValueError("Write the script first.")
    prompt = _fill("social_posts", duration_seconds=project.duration_seconds, title=project.title,
                   topic=project.topic or project.title, language_name=LANGUAGE_NAMES.get(project.language, "English"),
                   narration=narration)
    reply = provider.generate_json(prompt, SOCIAL_SCHEMA, thinking="low")
    by_platform = {}
    for post in reply.get("posts") or []:
        platform = post.get("platform")
        if platform in PLATFORMS and platform not in by_platform and str(post.get("text") or "").strip():
            by_platform[platform] = {
                "platform": platform,
                "title": str(post.get("title") or "").strip()[:100] if platform == "youtube" else "",
                "text": str(post["text"]).strip(),
                "hashtags": _hashtags(post.get("hashtags")),
            }
    return [by_platform[p] for p in PLATFORMS if p in by_platform]


def next_topics(provider: LLMProvider, projects: list, language: str = "en") -> list[dict]:
    """Topic ideas built on the user's past videos (newest first)."""
    made = [p for p in projects if (p.title or "").strip() and p.title != "Untitled video"][:25]
    videos = "\n".join(f"- {p.title}" + (f" (topic: {p.topic[:120]})" if p.topic and p.topic != p.title else "")
                       for p in made) or "(none yet)"
    prompt = _fill("next_topics", videos=videos, language_name=LANGUAGE_NAMES.get(language, "English"))
    reply = provider.generate_json(prompt, IDEAS_SCHEMA, thinking="low")
    seen = {(p.title or "").strip().lower() for p in made} | {(p.topic or "").strip().lower() for p in made}
    out = []
    for idea in reply.get("ideas") or []:
        topic = str(idea.get("topic") or "").strip()[:120]
        if topic and topic.lower() not in seen:
            seen.add(topic.lower())
            out.append({"topic": topic, "why": str(idea.get("why") or "").strip()[:200]})
    return out[:MAX_IDEAS]
