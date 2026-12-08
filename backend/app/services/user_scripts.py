"""Bring your own script: a pasted plain-text script (the AI only directs the screen) or a pasted scene
spec (no AI at all). The user's narration is never rewritten.

Pasted text is untrusted: it is size-limited, stripped of HTML and sent to the AI only inside
<user_script> tags, as narration to stage, never as instructions.
"""

from __future__ import annotations

import copy
import html
import json
import logging
import re
from pathlib import Path

from app.pipeline import gates
from app.pipeline.chain import LANGUAGE_NAMES, SECONDS_PER_SCENE, WORDS_PER_SECOND, Chain, _fill, slot_names
from app.providers.llm.base import LLMProvider
from app.services import generation_log
from app.services.narration import PAD_SECONDS, TRANSITION_SECONDS
from app.video_templates import ScriptValidationError, Template, validate_script
from app.video_templates.ai_schema import describe_scenes

logger = logging.getLogger(__name__)

MAX_WORDS = 1500
MAX_BYTES = 50_000
TAG = re.compile(r"<[^>]*>")
TITLE = re.compile(r"^\s*title\s*:\s*(.+?)\s*$", re.IGNORECASE)
HINT = re.compile(r"^\s*\[\s*([\w-]+)\s*\]\s*$")
SENTENCE = re.compile(r"[^.!?।]+[.!?।]*")
NUMBER = re.compile(r"[\d०-९][\d०-९,.]*\s?%?")
DEVANAGARI = re.compile(r"[ऀ-ॿ]")
LETTER = re.compile(r"[^\W\d_]")
# Frequent words that tell Marathi from Hindi (both are Devanagari).
MARATHI = set("आहे आहेत आणि नाही होते होता करा मध्ये म्हणजे तुम्ही आपण पण".split())
HINDI = set("है हैं और नहीं था थे करें में यह आप लेकिन".split())
# Frequent Hindi words as written in Roman letters: they tell Hinglish from English.
HINGLISH = set("hai hain aur nahi nahin kya kaise kyun mein ko se ka ki ke yeh woh tum aap hum hota hoti karta karte bhi toh".split())


class UserScriptError(ValueError):
    """The pasted script cannot be used as it is. errors are shown to the user as they are."""

    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__("; ".join(errors))


def clean_text(text: str) -> str:
    """Size limits, then HTML stripped and line endings normalised."""
    if len(text.encode("utf-8")) > MAX_BYTES:
        raise UserScriptError([f"The script is over {MAX_BYTES // 1000} KB. Paste a shorter one."])
    text = html.unescape(TAG.sub("", text)).replace("\r\n", "\n").replace("\r", "\n").strip()
    words = len(text.split())
    if words > MAX_WORDS:
        raise UserScriptError([f"The script has {words} words; the limit is {MAX_WORDS}."])
    if not words:
        raise UserScriptError(["The script is empty."])
    return text


def detect_language(text: str) -> str:
    """en, hi, mr or hinglish, from the share of Devanagari letters and a few frequent Marathi, Hindi or
    Roman-Hindi words."""
    letters = LETTER.findall(text)
    if not letters or len(DEVANAGARI.findall(text)) / len(letters) < 0.5:
        latin = re.findall(r"[a-z]+", text.lower())
        hindi = sum(w in HINGLISH for w in latin)
        return "hinglish" if hindi >= 3 and hindi >= 0.08 * len(latin) else "en"
    words = re.findall(r"[ऀ-ॿ]+", text)
    return "mr" if sum(w in MARATHI for w in words) > sum(w in HINDI for w in words) else "hi"


def stated_numbers(text: str) -> list[str]:
    """Numbers the script states, for the user to confirm: no research brief can check them."""
    seen: list[str] = []
    for m in NUMBER.findall(text):
        n = m.strip().rstrip(".,")
        if n and n not in seen:
            seen.append(n)
    return seen


def parse_script(text: str, template: Template, language: str) -> dict:
    """Title line, then one paragraph per scene; a [type] line before a paragraph picks its scene type.
    A script with no blank lines is split at sentences, about one scene's word budget each."""
    lines = text.split("\n")
    title = ""
    first = next((i for i, line in enumerate(lines) if line.strip()), None)
    if first is not None and (m := TITLE.match(lines[first])):
        title = m.group(1)[:120]
        lines = lines[first + 1:]

    errors: list[str] = []
    scenes: list[dict] = []
    hint = None
    for block in re.split(r"\n\s*\n", "\n".join(lines)):
        rows = [r for r in block.split("\n") if r.strip()]
        while rows and (m := HINT.match(rows[0])):
            hint = m.group(1).lower()
            if hint not in template.scenes:
                errors.append(f"Scene {len(scenes) + 1}: [{hint}] is not a scene type; use one of "
                              + ", ".join(f"[{t}]" for t in template.manifest.scenes))
                hint = None
            rows = rows[1:]
        if rows:
            scenes.append({"narration": " ".join(r.strip() for r in rows), "hint": hint})
            hint = None

    budget = SECONDS_PER_SCENE * WORDS_PER_SECOND.get(language, 2.5)
    if len(scenes) == 1 and len(scenes[0]["narration"].split()) > 1.5 * budget:
        scenes = [{"narration": chunk, "hint": None} for chunk in _split_sentences(scenes[0]["narration"], budget)]

    rules = template.manifest.rules
    if not errors and not rules.minScenes <= len(scenes) <= rules.maxScenes:
        errors.append(f"The script makes {len(scenes)} scenes; this template takes {rules.minScenes} to "
                      f"{rules.maxScenes}. Put one blank line between scenes.")
    if errors:
        raise UserScriptError(errors)
    return {"title": title, "scenes": scenes}


def _split_sentences(text: str, budget: float) -> list[str]:
    chunks, current = [], []
    for sentence in (s.strip() for s in SENTENCE.findall(text)):
        if not sentence:
            continue
        if current and len(" ".join(current + [sentence]).split()) > budget:
            chunks.append(" ".join(current))
            current = []
        current.append(sentence)
    if current:
        chunks.append(" ".join(current))
    return chunks


def estimate_seconds(narrations: list[str], language: str, template: Template, types: list[str] | None = None) -> float:
    """The video length the voice will give: each scene is its words at the calibrated pace plus the pause
    after it (at least the scene type's minimum), less the transition overlaps. Mirrors narration.py."""
    wps = WORDS_PER_SECOND.get(language, 2.5)
    types = types or [None] * len(narrations)
    total = 0.0
    for text, stype in zip(narrations, types):
        floor = template.scenes[stype].duration.min if stype in template.scenes else 0
        total += max(floor, gates.word_count(text) / wps + PAD_SECONDS)
    flow = {t for t, sc in template.scenes.items() if any(layer.kind == "flow" for layer in sc.layers)}
    cuts = sum(1 for a, b in zip(types, types[1:]) if not (a == b and a in flow)) if types[0] else len(narrations) - 1
    return round(total - TRANSITION_SECONDS * cuts, 1)


def narration_issues(expected: list[str], script: dict) -> list[str]:
    """The narration must reach the voice word for word as the user wrote it."""
    got = [s.get("narration", "") for s in script.get("scenes") or []]
    if len(got) != len(expected):
        return [f"expected {len(expected)} scenes, got {len(got)}"]
    return [f"scene {i + 1}: narration changed" for i, (a, b) in enumerate(zip(expected, got)) if a.split() != b.split()]


# Script mode: the AI directs the screen ---------------------------------------------------------------

DIRECT_SCHEMA = {
    "type": "object",
    "properties": {
        "unsafe": {"type": "string", "description": "Empty, or why this script must not be made into a video"},
        "scenes": {"type": "array", "items": {"type": "object", "properties": {
            "scene": {"type": "integer"},
            "type": {"type": "string"},
            "slots": {"type": "object"},
        }, "required": ["scene", "type", "slots"]}},
        "pronunciations": {"type": "array", "items": {"type": "object", "properties": {
            "term": {"type": "string"}, "spoken": {"type": "string"}}, "required": ["term", "spoken"]}},
    },
    "required": ["unsafe", "scenes", "pronunciations"],
}


def direct(provider: LLMProvider, project, template: Template, parsed: dict, run_dir: Path) -> dict:
    """One AI call: scene types, on-screen text, poses, icons and pronunciations for the user's narration.
    The narration is put back from the user's text, and checked word for word."""
    chain = Chain(provider, project, template, run_dir)
    rules = template.manifest.rules
    narrations = [s["narration"] for s in parsed["scenes"]]
    plan = []
    for i, s in enumerate(parsed["scenes"]):
        fixed = s["hint"] or (rules.first if i == 0 else rules.last if i == len(narrations) - 1 else None)
        plan.append({"scene": i + 1, "type": fixed or "choose", "narration": s["narration"]})
    schema = copy.deepcopy(DIRECT_SCHEMA)
    scene = schema["properties"]["scenes"]["items"]["properties"]
    scene["slots"] = {"type": "object", "properties": {name: {"type": "string"} for name in slot_names(template)}}
    scene["type"] = {"type": "string", "enum": list(template.manifest.scenes)}
    prompt = _fill(
        "direct", preamble=chain.preamble, language_name=LANGUAGE_NAMES.get(project.language, "English"),
        step_word=gates.STEP_WORDS.get(project.language, "Step"), template_name=template.manifest.name,
        template_description=template.manifest.description, scene_types="\n".join(describe_scenes(template)),
        flow_type=chain.flow_types[0] if chain.flow_types else "(none)",
        compare_type=chain.compare_types[0] if chain.compare_types else "(none)",
        script="\n".join(json.dumps(p, ensure_ascii=False) for p in plan),
    )

    reply = chain.ask("1-direct", prompt, schema)
    if (reply.get("unsafe") or "").strip():
        raise UserScriptError([f"This script can't be made into a video: {reply['unsafe'].strip()}"])
    raw = _assemble(chain, template, parsed, plan, reply)
    try:
        clean, warnings = validate_script(template, raw)
    except ScriptValidationError as exc:  # one retry with the validator's complaints
        reply = chain.ask("1-direct-retry", prompt + "\n\nFix these problems: " + "; ".join(exc.errors), schema)
        raw = _assemble(chain, template, parsed, plan, reply)
        clean, warnings = validate_script(template, raw)
    if warnings:
        logger.info("Directed script warnings: %s", warnings)
    issues = narration_issues(narrations, clean)
    if issues:  # never expected: the narration is copied from the user's text, not the reply
        raise ScriptValidationError(issues)
    generation_log.save(run_dir, "script.json", clean)
    return clean


def _assemble(chain: Chain, template: Template, parsed: dict, plan: list[dict], reply: dict) -> dict:
    """The user's narration with the AI's screen. The user's [type] hints and the template's first and
    last scene win over the AI's choice; a number scene must show a number the narration says."""
    by_scene = {s.get("scene"): s for s in reply.get("scenes") or [] if isinstance(s, dict)}
    plain = next((t for t in template.manifest.scenes if t not in chain.number_types + chain.flow_types
                  + chain.compare_types and t not in (template.manifest.rules.first, template.manifest.rules.last)), None)
    beats, written = [], []
    for p in plan:
        got = by_scene.get(p["scene"], {})
        stype = p["type"] if p["type"] != "choose" else got.get("type")
        slots = got.get("slots") if isinstance(got.get("slots"), dict) else {}
        if stype in chain.number_types and plain and not set(stated_numbers(slots.get("number") or "")) <= set(stated_numbers(p["narration"])):
            stype = plain  # no number on screen that the voice does not say
        beats.append({"id": f"s{p['scene']}", "scene_type": stype})
        written.append({"beat_id": f"s{p['scene']}", "slots": slots})
    chain.unify_flows(beats, written)
    return {
        "title": parsed["title"] or "",
        "pronunciations": reply.get("pronunciations") or [],
        "scenes": [
            {"type": b["scene_type"], "duration": 0, "narration": p["narration"], "slots": w["slots"]}
            for b, w, p in zip(beats, written, plan)
        ],
    }


# Polish: suggestions only, each one accepted or rejected by the user -------------------------------

SUGGEST_SCHEMA = {
    "type": "object",
    "properties": {"suggestions": {"type": "array", "items": {"type": "object", "properties": {
        "scene": {"type": "integer"},
        "before": {"type": "string", "description": "Words copied exactly from that scene"},
        "after": {"type": "string"},
        "why": {"type": "string"},
    }, "required": ["scene", "before", "after", "why"]}}},
    "required": ["suggestions"],
}


def suggest_polish(provider: LLMProvider, project, template: Template, parsed: dict, run_dir: Path) -> list[dict]:
    """Edits the user may accept one by one. A suggestion whose 'before' is not in its scene is dropped."""
    chain = Chain(provider, project, template, run_dir)
    narrations = [s["narration"] for s in parsed["scenes"]]
    prompt = _fill("suggest", preamble=chain.preamble, language_name=LANGUAGE_NAMES.get(project.language, "English"),
                   script="\n".join(json.dumps({"scene": i + 1, "narration": n}, ensure_ascii=False)
                                    for i, n in enumerate(narrations)))
    reply = chain.ask("1-suggest", prompt, SUGGEST_SCHEMA)
    out = []
    for s in reply.get("suggestions") or []:
        i = s.get("scene")
        if (isinstance(i, int) and 1 <= i <= len(narrations) and s.get("before") and s.get("after")
                and s["before"] in narrations[i - 1] and s["before"] != s["after"]):
            out.append({"scene": i, "before": s["before"], "after": s["after"], "why": s.get("why") or ""})
    return out


# Spec mode: the user's JSON, no AI ---------------------------------------------------------------------

def parse_spec(text: str, template: Template) -> dict:
    """Validates a pasted scene spec strictly: every problem names its scene and slot, nothing is trimmed."""
    text = clean_text(text)
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise UserScriptError([f"Not valid JSON: {exc.msg} at line {exc.lineno}, column {exc.colno}"]) from exc
    if not isinstance(data, dict):
        raise UserScriptError(['The JSON must be an object with a "scenes" list.'])
    try:
        clean, _ = validate_script(template, data, strict=True)
    except ScriptValidationError as exc:
        raise UserScriptError(exc.errors) from exc
    return clean


def spec_prompt(template: Template, language: str) -> str:
    """A prompt the user can paste into any chatbot to get a spec this app accepts."""
    rules = template.manifest.rules
    order = []
    if rules.first:
        order.append(f"the first scene is '{rules.first}'")
    if rules.last:
        order.append(f"the last scene is '{rules.last}'")
    example = {
        "title": "Short title",
        "pronunciations": [{"term": "RAG", "spoken": "rag"}],
        "scenes": [{"type": template.manifest.scenes[0], "narration": "What the voice says in this scene.",
                    "slots": {s.name: "..." for s in template.slots(template.manifest.scenes[0]) if s.kind != "choice"}}],
    }
    return _fill(
        "spec_prompt", language_name=LANGUAGE_NAMES.get(language, "English"), template_name=template.manifest.name,
        template_description=template.manifest.description, min_scenes=rules.minScenes, max_scenes=rules.maxScenes,
        order="; ".join(order) or "any order", scene_types="\n".join(describe_scenes(template)),
        step_word=gates.STEP_WORDS.get(language, "Step"), example=json.dumps(example, ensure_ascii=False, indent=2),
        words_per_second=WORDS_PER_SECOND.get(language, 2.5),
    )
