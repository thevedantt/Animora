"""Turns a template into what Gemini needs: a JSON response schema and prompt text.

Nothing here is specific to one template. Add a slot to a scene file and the
schema and prompt pick it up automatically.
"""

from __future__ import annotations

from .models import Template


def build_response_schema(template: Template) -> dict:
    """JSON Schema for the script Gemini must return.

    The schema is flat (one `slots` object with every slot name as an optional
    property) so it works with every Gemini model. Which slots each scene type
    needs, and the length limits, are enforced afterwards by validate_script().
    """
    slot_props: dict[str, dict] = {}
    for scene_type in template.manifest.scenes:
        for s in template.slots(scene_type):
            desc = s.hint or s.name
            if s.maxChars:
                desc += f" (max {s.maxChars} characters)"
            if s.kind == "image":
                desc = f"Image search keyword. {desc}"
            if s.kind == "choice":
                desc = f"One of: {', '.join(s.options or [])}. {desc}"
            prev = slot_props.get(s.name)
            if prev:  # same slot name in several scene types: keep the longest limit text
                prev["description"] = f"{prev['description']} | {scene_type}: {desc}"
            else:
                slot_props[s.name] = {"type": "string", "description": f"{scene_type}: {desc}"}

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
                        "slots": {"type": "object", "properties": slot_props},
                    },
                    "required": ["type", "duration", "narration", "slots"],
                },
            },
        },
        "required": ["title", "scenes"],
    }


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
    lines += ["", "Scene types and the text slots each one needs:"]
    for name in m.scenes:
        scene = template.scenes[name]
        lines.append(
            f"\n- {name} ({scene.duration.min:g} to {scene.duration.max:g} seconds): {scene.purpose}"
        )
        for s in template.slots(name):
            limit = f", max {s.maxChars} chars" if s.maxChars else ""
            opt = ", optional" if s.optional and s.kind != "choice" else ""
            kind = {"image": "image keyword", "choice": "one of: " + ", ".join(s.options or [])}.get(s.kind, "text")
            hint = s.hint.rstrip(".")
            if s.highlightOf:
                hint += f". Must be words copied exactly from '{s.highlightOf}'"
            lines.append(f"    - {s.name} ({kind}{limit}{opt}): {hint}")
    lines += [
        "",
        "Rules: stay under every character limit; put only the slots listed for a scene type in its 'slots'; "
        "the narration is what the voiceover says, the slots are the words on screen, keep them short.",
    ]
    if extra_instructions:
        lines += ["", extra_instructions]
    return "\n".join(lines)
