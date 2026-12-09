"""Checks a script from the AI against its template and cleans it up.

- Problems the AI must fix (missing slots, unknown scene types, scene order)
  raise ScriptValidationError, so the caller can retry the request once.
- Small problems are fixed here and returned as warnings: text over its limit
  is trimmed at a word boundary, unknown slots are dropped, a highlight that is
  not part of its caption is dropped, durations are clamped.
"""

from __future__ import annotations

from typing import Any

from .models import Template


class ScriptValidationError(Exception):
    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__("; ".join(errors))


def _trim(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    cut = text[: limit + 1].rsplit(" ", 1)[0].rstrip(" ,;:-")
    return cut if 0 < len(cut) <= limit else text[:limit].rstrip()


def validate_script(template: Template, data: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Return (clean_script, warnings). Raise ScriptValidationError for errors."""
    errors: list[str] = []
    warnings: list[str] = []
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
        slots: dict[str, str] = {}
        for name, spec in specs.items():
            value = given.get(name)
            value = value.strip() if isinstance(value, str) else ""
            if spec.kind == "choice":
                options = spec.options or []
                if value not in options:
                    if value:
                        warnings.append(f"scene {i + 1} ({stype}): '{name}' {value!r} is not an option, using {options[0]!r}")
                    value = options[0]
                slots[name] = value
                continue
            if not value:
                if not spec.optional:
                    errors.append(f"scene {i + 1} ({stype}): missing '{name}'")
                continue
            if spec.maxChars and len(value) > spec.maxChars:
                warnings.append(f"scene {i + 1} ({stype}): '{name}' trimmed to {spec.maxChars} characters")
                value = _trim(value, spec.maxChars)
            slots[name] = value

        for spec in specs.values():
            if spec.highlightOf and spec.name in slots:
                parent = slots.get(spec.highlightOf, "")
                if slots[spec.name].lower() not in parent.lower():
                    warnings.append(f"scene {i + 1}: '{spec.name}' is not in '{spec.highlightOf}', dropped")
                    del slots[spec.name]

        extra = set(given) - set(specs)
        if extra:
            warnings.append(f"scene {i + 1} ({stype}): ignored unknown slots {sorted(extra)}")

        try:
            duration = float(sc.get("duration") or scene_def.duration.min)
        except (TypeError, ValueError):
            duration = scene_def.duration.min
        clamped = min(max(duration, scene_def.duration.min), scene_def.duration.max)
        if clamped != duration:
            warnings.append(f"scene {i + 1}: duration {duration:g}s clamped to {clamped:g}s")

        clean_scenes.append(
            {
                "type": stype,
                "duration": clamped,
                "narration": str(sc.get("narration") or "").strip(),
                "slots": slots,
            }
        )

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
        },
        warnings,
    )
