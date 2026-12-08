"""Turns a template into what Gemini needs: a JSON response schema and prompt text.

Nothing here is specific to one template. Add a slot to a scene file and the
schema and prompt pick it up automatically.
"""

from __future__ import annotations

from .visuals import pipeline_slot
from .icons import icon_names
from .models import Template


def slot_properties(template: Template) -> dict:
    """JSON Schema for a scene's `slots`: every slot name of every scene type as an optional string.

    The schema is flat so it works with every Gemini model. Which slots each scene type
    needs, and the length limits, are enforced afterwards by validate_script().
    """
    slot_props: dict[str, dict] = {}
    for scene_type in template.manifest.scenes:
        for s in template.slots(scene_type):
            if pipeline_slot(s.name):
                continue
            desc = s.hint or s.name
            if s.maxChars:
                desc += f" (max {s.maxChars} characters)"
            if s.kind == "image":
                desc = f"{'Icon name from the icon list' if icon_names(template.root) else 'Image search keyword'}. {desc}"
            if s.kind == "choice":
                desc = f"One of: {', '.join(s.options or [])}. {desc}"
            prev = slot_props.get(s.name)
            if prev:  # same slot name in several scene types: keep the longest limit text
                prev["description"] = f"{prev['description']} | {scene_type}: {desc}"
            else:
                slot_props[s.name] = {"type": "string", "description": f"{scene_type}: {desc}"}
    return {"type": "object", "properties": slot_props}


def build_response_schema(template: Template) -> dict:
    """JSON Schema for the script Gemini must return in the single-prompt pipeline."""
    return {
        "type": "object",
        "properties": {
            "title": {"type": "string", "description": "Short video title"},
            "scenes": {
                "type": "array",
                "minItems": template.manifest.rules.minScenes,
                "maxItems": template.manifest.rules.maxScenes,
                "items": {
                    "type": "object",
                    "properties": {
                        "type": {"type": "string", "enum": list(template.manifest.scenes)},
                        "duration": {"type": "number", "description": "Seconds on screen"},
                        "narration": {"type": "string", "description": "Voiceover for this scene"},
                        "slots": slot_properties(template),
                    },
                    "required": ["type", "duration", "narration", "slots"],
                },
            },
        },
        "required": ["title", "scenes"],
    }


def describe_scenes(template: Template) -> list[str]:
    """One block per scene type: its duration range, purpose and slots with their limits."""
    lines: list[str] = []
    icons = icon_names(template.root)
    for name in template.manifest.scenes:
        scene = template.scenes[name]
        lines.append(
            f"\n- {name} ({scene.duration.min:g} to {scene.duration.max:g} seconds): {scene.purpose}"
        )
        for s in template.slots(name):
            if pipeline_slot(s.name):
                continue
            limit = f", max {s.maxChars} chars" if s.maxChars else ""
            opt = ", optional" if s.optional and s.kind != "choice" else ""
            kind = {"image": "icon name" if icons else "image keyword", "choice": "one of: " + ", ".join(s.options or [])}.get(s.kind, "text")
            hint = s.hint.rstrip(".")
            if s.highlightOf:
                hint += f". Must be words copied exactly from '{s.highlightOf}'"
            lines.append(f"    - {s.name} ({kind}{limit}{opt}): {hint}")
    if icons:
        lines.append("\nIcon list (an image slot takes exactly one of these names; pick the most concrete match): "
                     + ", ".join(icons))
    return lines


def build_prompt(template: Template, topic: str, extra_instructions: str = "") -> str:
    """Prompt text describing the template's scenes and slots."""
    m = template.manifest
    lines = [
        f"Write a short vertical explainer video script about: {topic}",
        "",
        f"Use the '{m.name}' template. {m.description}",
        m.prompt,
        "",
        f"Use between {m.rules.minScenes} and {m.rules.maxScenes} scenes.",
    ]
    if m.rules.first:
        lines.append(f"The first scene must be '{m.rules.first}'.")
    if m.rules.last:
        lines.append(f"The last scene must be '{m.rules.last}'.")
    lines += ["", "Scene types and the text slots each one needs:", *describe_scenes(template)]
    lines += [
        "",
        "Rules: stay under every character limit; put only the slots listed for a scene type in its 'slots'; "
        "the narration is what the voiceover says, the slots are the words on screen, keep them short.",
    ]
    if extra_instructions:
        lines += ["", extra_instructions]
    return "\n".join(lines)
