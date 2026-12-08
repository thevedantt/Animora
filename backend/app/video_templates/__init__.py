"""Template packs: fixed designs that the AI fills with content.

Usage:
    from app.video_templates import registry
    template = registry.get("template1")
"""

from __future__ import annotations

import os
from pathlib import Path

from .ai_schema import build_prompt, build_response_schema
from .loader import TemplateError, load_all, load_template
from .models import Template
from .validate import ScriptValidationError, validate_script

# backend/app/video_templates/__init__.py -> repo root is three levels up
_DEFAULT_DIR = Path(__file__).resolve().parents[3] / "templates"


class TemplateRegistry:
    def __init__(self, root: Path | None = None):
        self.root = Path(root or os.getenv("TEMPLATES_DIR") or _DEFAULT_DIR)
        self._templates: dict[str, Template] = {}

    def reload(self) -> None:
        self._templates = load_all(self.root)

    def all(self) -> list[Template]:
        if not self._templates:
            self.reload()
        return list(self._templates.values())

    def get(self, template_id: str) -> Template | None:
        if not self._templates:
            self.reload()
        return self._templates.get(template_id)


registry = TemplateRegistry()

__all__ = [
    "Template",
    "TemplateError",
    "TemplateRegistry",
    "ScriptValidationError",
    "build_prompt",
    "build_response_schema",
    "load_all",
    "load_template",
    "registry",
    "validate_script",
]
