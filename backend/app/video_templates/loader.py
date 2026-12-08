"""Finds template packs in a folder and checks them.

A broken pack is skipped and reported; it never stops the app from starting.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from pydantic import ValidationError

from .models import Manifest, Scene, Template

log = logging.getLogger(__name__)


class TemplateError(Exception):
    def __init__(self, template_dir: Path, problems: list[str]):
        self.template_dir = template_dir
        self.problems = problems
        super().__init__(f"{template_dir.name}: " + "; ".join(problems))


def _read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise TemplateError(path.parent, [f"missing file {path.name}"]) from None
    except json.JSONDecodeError as e:
        raise TemplateError(path.parent, [f"{path.name} is not valid JSON: {e}"]) from None


def _safe_file(root: Path, rel: str) -> bool:
    p = (root / rel).resolve()
    return p.is_relative_to(root.resolve()) and p.is_file()


def load_template(template_dir: Path) -> Template:
    """Load one pack. Raises TemplateError listing every problem found."""
    template_dir = Path(template_dir)
    problems: list[str] = []

    try:
        manifest = Manifest.model_validate(_read_json(template_dir / "manifest.json"))
    except ValidationError as e:
        raise TemplateError(template_dir, [f"manifest.json: {err['loc']}: {err['msg']}" for err in e.errors()]) from None

    if manifest.id != template_dir.name:
        problems.append(f"manifest id '{manifest.id}' must match the folder name '{template_dir.name}'")

    for font in manifest.fonts:
        if not _safe_file(template_dir, font.src):
            problems.append(f"font file not found: {font.src}")
    if manifest.preview and not _safe_file(template_dir, manifest.preview):
        problems.append(f"preview image not found: {manifest.preview}")
    if manifest.music and not _safe_file(template_dir, manifest.music):
        problems.append(f"music file not found: {manifest.music}")

    scenes: dict[str, Scene] = {}
    W, H = manifest.canvas.width, manifest.canvas.height
    for name in manifest.scenes:
        path = template_dir / "scenes" / f"{name}.json"
        try:
            scene = Scene.model_validate(_read_json(path))
        except TemplateError as e:
            problems.extend(e.problems)
            continue
        except ValidationError as e:
            problems.extend(f"scenes/{name}.json: {err['loc']}: {err['msg']}" for err in e.errors())
            continue
        if scene.type != name:
            problems.append(f"scenes/{name}.json: type '{scene.type}' must be '{name}'")

        seen: set[str] = set()
        for i, layer in enumerate(scene.layers):
            where = f"scenes/{name}.json layer {i}"
            x, y, w, h = layer.box
            if w <= 0 or h <= 0 or x < 0 or y < 0 or x + w > W or y + h > H:
                problems.append(f"{where}: box {list(layer.box)} is outside the {W}x{H} canvas")
            for asset in (layer.src, layer.fallback, *(layer.choices or {}).values()):
                if asset and not _safe_file(template_dir, asset):
                    problems.append(f"{where}: asset not found: {asset}")
            if layer.text and layer.text.startswith("i18n:") and "en" not in manifest.strings.get(layer.text[5:], {}):
                problems.append(f"{where}: string '{layer.text[5:]}' needs an 'en' entry in manifest.strings")
            for style in (layer.style, layer.highlight.style if layer.highlight else None):
                if style and style not in manifest.styles:
                    problems.append(f"{where}: unknown style '{style}'")
            for slot in filter(None, [layer.slot, layer.highlight.slot if layer.highlight else None]):
                if slot in seen:
                    problems.append(f"{where}: slot '{slot}' is used twice in this scene")
                seen.add(slot)
        if scene.duration.min > scene.duration.max:
            problems.append(f"scenes/{name}.json: duration min is above max")
        scenes[name] = scene

    rules = manifest.rules
    for key in ("first", "last"):
        val = getattr(rules, key)
        if val and val not in manifest.scenes:
            problems.append(f"rules.{key} '{val}' is not one of the scenes")
    if rules.minScenes > rules.maxScenes:
        problems.append("rules.minScenes is above rules.maxScenes")

    if problems:
        raise TemplateError(template_dir, problems)
    return Template(manifest=manifest, scenes=scenes, root=str(template_dir.resolve()))


def load_all(templates_root: Path) -> dict[str, Template]:
    """Load every pack folder under templates_root. Bad packs are logged and skipped."""
    found: dict[str, Template] = {}
    root = Path(templates_root)
    if not root.is_dir():
        log.warning("templates folder not found: %s", root)
        return found
    for d in sorted(p for p in root.iterdir() if p.is_dir() and (p / "manifest.json").exists()):
        try:
            t = load_template(d)
        except TemplateError as e:
            log.error("skipping template %s: %s", d.name, "; ".join(e.problems))
            continue
        found[t.id] = t
        log.info("loaded template %s v%s (%d scenes)", t.id, t.manifest.version, len(t.scenes))
    return found
