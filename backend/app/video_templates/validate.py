"""Checks a script from the AI against its template and cleans it up.

- Problems the AI must fix (missing slots, unknown scene types, scene order)
  raise ScriptValidationError, so the caller can retry the request once.
- Small problems are fixed here and returned as warnings: text over its limit
  is trimmed at a word boundary, unknown slots are dropped, a highlight that is
  not part of its caption is dropped, durations are clamped.
"""

from __future__ import annotations

import re
from typing import Any

from .icons import ICON_DIR, icon_names, pick_icon
from . import visuals
from .models import Template

# Words a cut headline must not end on ("...without checking real" reads as broken).
_DANGLING = set("a an the of to in on for with and or but by from at as into than that which who is are was "
                "were be your our their its this these those my without about over under not no real very "
                # Hindi and Marathi joiners and postpositions
                "कि और के की का में से तक को पर ने भी या आणि व ची चा चे ला त".split())


SCENE_ID = re.compile(r"s_[0-9a-f]{4,12}")


class ScriptValidationError(Exception):
    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__("; ".join(errors))


def _trim(text: str, limit: int) -> str:
    """Cut at a natural break: the last clause end within the limit, else a word boundary without a
    dangling function word at the end."""
    if len(text) <= limit:
        return text
    head = text[: limit + 1]
    for mark in (". ", "! ", "? ", "।", ": ", "; ", ", ", " - ", "\n"):  # । is the Devanagari full stop
        i = head.rfind(mark)
        if i >= limit // 2:
            return head[:i].rstrip(" ,;:-")
    words = head.rsplit(" ", 1)[0].split(" ")
    while len(words) > 1 and words[-1].lower().strip(",;:-") in _DANGLING:
        words.pop()
    cut = " ".join(words).rstrip(" ,;:-")
    return cut if 0 < len(cut) <= limit else text[:limit].rstrip()


def _vary_choices(template: Template, scenes: list[dict], warnings: list[str]) -> None:
    """A choice slot (the character's pose) never shows the same option three scenes in a row: the third
    gets the first option of its scene that differs from the previous one."""
    for name in {layer.slot for t in template.scenes.values() for layer in t.layers if layer.choices}:  # poses, not chart kinds
        run_value, run = None, 0
        for i, sc in enumerate(scenes):
            value = sc["slots"].get(name)
            if value is None:
                run_value, run = None, 0
                continue
            run = run + 1 if value == run_value else 1
            if run >= 3:
                spec = next(s for s in template.slots(sc["type"]) if s.name == name)
                new = next((o for o in spec.options or [] if o != value), value)
                if new != value:
                    warnings.append(f"scene {i + 1}: '{name}' {value!r} used three times in a row, using {new!r}")
                    sc["slots"][name] = value = new
                    run = 1
            run_value = value


def validate_script(template: Template, data: dict[str, Any], strict: bool = False) -> tuple[dict[str, Any], list[str]]:
    """Return (clean_script, warnings). Raise ScriptValidationError for errors.

    strict is for scripts a person wrote: anything that would change their text (a trim, a dropped
    highlight, a replaced pose or icon) is an error naming the scene and slot, never a silent fix."""
    errors: list[str] = []
    warnings: list[str] = []

    def fix(strict_error: str, warning: str) -> bool:
        """Records a change the validator would make; False in strict mode (the caller keeps the value)."""
        (errors if strict else warnings).append(strict_error if strict else warning)
        return not strict
    rules = template.manifest.rules

    raw_scenes = data.get("scenes")
    if not isinstance(raw_scenes, list) or not raw_scenes:
        raise ScriptValidationError(["script has no scenes"])

    if not rules.minScenes <= len(raw_scenes) <= rules.maxScenes:
        errors.append(f"needs {rules.minScenes} to {rules.maxScenes} scenes, got {len(raw_scenes)}")

    clean_scenes = []
    for i, sc in enumerate(raw_scenes):
        stype = sc.get("type") if isinstance(sc, dict) else None
        if stype not in template.scenes:
            errors.append(f"scene {i + 1}: unknown type {stype!r}")
            continue
        scene_def = template.scenes[stype]
        given = sc.get("slots") or {}
        if not isinstance(given, dict):
            errors.append(f"scene {i + 1}: 'slots' must be an object")
            continue

        specs = {s.name: s for s in template.slots(stype)}
        icons = icon_names(template.root)
        slots: dict[str, str] = {}
        for name, spec in specs.items():
            value = given.get(name)
            value = value.strip() if isinstance(value, str) else ""
            if spec.kind == "choice":
                options = spec.options or []
                if value not in options:
                    if value and not fix(f"Scene {i + 1} {name}: {value!r} is not one of {', '.join(options)}",
                                         f"scene {i + 1} ({stype}): '{name}' {value!r} is not an option, using {options[0]!r}"):
                        continue
                    value = options[0]
                slots[name] = value
                continue
            if spec.kind == "image" and icons and value and value.startswith(f"{ICON_DIR}/")                     and value[len(ICON_DIR) + 1:].removesuffix(".svg") in icons:
                pass  # already a pack icon (a script saved before, edited in the Studio)
            elif spec.kind == "image" and icons and value and not value.startswith(("http:", "https:", "data:", "/")):
                icon = pick_icon(value, icons)
                if not icon and not fix(f"Scene {i + 1} {name}: no icon named {value!r}",
                                        f"scene {i + 1} ({stype}): no icon for {value!r}, using the fallback image"):
                    continue
                value = f"{ICON_DIR}/{icon}.svg" if icon else ""
            if not value:
                if not spec.optional:
                    errors.append(f"scene {i + 1} ({stype}): missing '{name}'")
                continue
            if spec.maxChars and len(value) > spec.maxChars:
                if not fix(f"Scene {i + 1} {name}: {len(value)} characters, limit {spec.maxChars}",
                           f"scene {i + 1} ({stype}): '{name}' trimmed to {spec.maxChars} characters"):
                    continue
                value = _trim(value, spec.maxChars)
            if "\n" in value:  # a board of fragments: no full stops at line ends
                value = "\n".join(line.rstrip().rstrip(".।") for line in value.splitlines())
            slots[name] = value

        for spec in specs.values():
            if spec.highlightOf and spec.name in slots:
                parent = slots.get(spec.highlightOf, "")
                if slots[spec.name].lower() not in parent.lower():
                    if fix(f"Scene {i + 1} {spec.name}: must be words copied exactly from {spec.highlightOf}",
                           f"scene {i + 1}: '{spec.name}' is not in '{spec.highlightOf}', dropped"):
                        del slots[spec.name]
                elif len(slots[spec.name].split()) > len(parent.split()) / 2:
                    # Boxing the whole line (or most of it) highlights nothing.
                    if fix(f"Scene {i + 1} {spec.name}: at most half the words of {spec.highlightOf}",
                           f"scene {i + 1}: '{spec.name}' covers more than half of '{spec.highlightOf}', dropped"):
                        del slots[spec.name]

        for layer in scene_def.layers:
            if layer.kind in visuals.VISUALS:
                visuals.check(layer, slots, f"Scene {i + 1}", fix, errors)

        extra = set(given) - set(specs)
        if extra:
            fix(f"Scene {i + 1} {', '.join(sorted(extra))}: not a slot of a {stype} scene "
                f"(it has {', '.join(specs)})", f"scene {i + 1} ({stype}): ignored unknown slots {sorted(extra)}")

        try:
            duration = float(sc.get("duration") or scene_def.duration.min)
        except (TypeError, ValueError):
            duration = scene_def.duration.min
        clamped = min(max(duration, scene_def.duration.min), scene_def.duration.max)
        if clamped != duration:
            warnings.append(f"scene {i + 1}: duration {duration:g}s clamped to {clamped:g}s")

        if strict and not str(sc.get("narration") or "").strip():
            errors.append(f"Scene {i + 1} narration: empty; every scene needs words for the voice")
        clean_scenes.append(
            {
                # A stable id ("s_7f3a"): the chat edits by id, so positions can shift without retargeting.
                **({"id": sc["id"]} if isinstance(sc.get("id"), str) and SCENE_ID.fullmatch(sc["id"]) else {}),
                "type": stype,
                "duration": clamped,
                "narration": str(sc.get("narration") or "").strip(),
                "slots": slots,
            }
        )

    if not strict:  # a person's pose choices stay as they are
        _vary_choices(template, clean_scenes, warnings)

    if clean_scenes:
        if rules.first and clean_scenes[0]["type"] != rules.first:
            errors.append(f"first scene must be '{rules.first}'")
        if rules.last and clean_scenes[-1]["type"] != rules.last:
            errors.append(f"last scene must be '{rules.last}'")

    if errors:
        raise ScriptValidationError(errors)

    return (
        {
            "templateId": template.id,
            "templateVersion": template.manifest.version,
            "title": str(data.get("title") or "").strip(),
            "scenes": clean_scenes,
            # Spoken forms for TTS ({"term": "RAG", "spoken": "rag"}); captions keep the written term.
            # The research brief's facts: the only source of new numbers when the chat edits the script.
            **({"facts": data["facts"]} if isinstance(data.get("facts"), list) else {}),
            "pronunciations": [
                {"term": str(p["term"]).strip(), "spoken": str(p["spoken"]).strip()}
                for p in data.get("pronunciations") or []
                if isinstance(p, dict) and str(p.get("term") or "").strip() and str(p.get("spoken") or "").strip()
            ],
        },
        warnings,
    )
