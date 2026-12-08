"""HTTP endpoints for template packs.

Mount in app/main.py:
    from app.video_templates.router import router as templates_router
    app.include_router(templates_router, prefix="/api/v1")
"""

from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from . import registry

router = APIRouter(prefix="/templates", tags=["templates"])


@router.get("")
def list_templates() -> list[dict]:
    """Templates for the picker."""
    return [
        {
            "id": t.id,
            "version": t.manifest.version,
            "name": t.manifest.name,
            "description": t.manifest.description,
            "preview": t.manifest.preview,
            "scenes": t.manifest.scenes,
        }
        for t in registry.all()
    ]


@router.get("/{template_id}")
def get_template(template_id: str) -> dict:
    """Everything the frontend renderer needs: manifest, scenes and styles."""
    t = registry.get(template_id)
    if t is None:
        raise HTTPException(status_code=404, detail="Template not found")
    return t.public_dict()


@router.get("/{template_id}/spec-prompt")
def get_spec_prompt(template_id: str, language: str = "en") -> dict:
    """"Copy a prompt for your AI": schema, scene catalogue and writing rules for any chatbot."""
    from app.services.user_scripts import spec_prompt

    t = registry.get(template_id)
    if t is None:
        raise HTTPException(status_code=404, detail="Template not found")
    return {"prompt": spec_prompt(t, language if language in ("en", "hi", "mr", "hinglish") else "en")}


@router.get("/{template_id}/sample")
def get_sample(template_id: str) -> dict:
    """The pack's sample-content.json, for previewing a template without the AI."""
    t = registry.get(template_id)
    path = Path(t.root) / "sample-content.json" if t else None
    if path is None or not path.is_file():
        raise HTTPException(status_code=404, detail="No sample for this template")
    return json.loads(path.read_text(encoding="utf-8"))


@router.get("/{template_id}/assets/{asset_path:path}")
def get_asset(template_id: str, asset_path: str) -> FileResponse:
    """Backgrounds, components and fonts. Only files inside the pack folder are served."""
    t = registry.get(template_id)
    if t is None:
        raise HTTPException(status_code=404, detail="Template not found")
    root = Path(t.root).resolve()
    file = (root / asset_path).resolve()
    if not file.is_relative_to(root) or not file.is_file() or file.name.endswith(".json"):
        raise HTTPException(status_code=404, detail="Asset not found")
    return FileResponse(file, headers={"Cache-Control": "public, max-age=3600"})
