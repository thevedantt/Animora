import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.providers.llm.base import LLMError, LLMProvider
from app.providers.llm.factory import get_llm_provider
from app.schemas.script import (PolishSuggestion, SceneEdit, ScriptJobRead,
                                ScriptVersionRead, UserText, UserTextCheck)
from app.services import projects as project_service
from app.services import scripts as script_service
from app.services import chat, generation_log, script_jobs, template_scripts, user_scripts
from app.video_templates import ScriptValidationError

router = APIRouter(prefix="/projects/{project_id}/script", tags=["scripts"])


def _owned_project(db: Session, user: User, project_id: uuid.UUID):
    project = project_service.get_project(db, user.id, project_id)
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
    return project


@router.post("/generate", response_model=ScriptJobRead, status_code=status.HTTP_202_ACCEPTED)
def generate(
    project_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Queues the AI script; the worker writes it (about a minute). Poll GET /jobs/{job_id}."""
    return script_jobs.create(db, _owned_project(db, user, project_id))


@router.get("/jobs/{job_id}", response_model=ScriptJobRead)
def get_job(
    project_id: uuid.UUID,
    job_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _owned_project(db, user, project_id)
    job = script_jobs.get(db, project_id, job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    return job


@router.get("", response_model=ScriptVersionRead)
def get_latest(
    project_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _owned_project(db, user, project_id)
    script = script_service.latest_script(db, project_id)
    if script is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No script yet")
    return script


@router.get("/versions", response_model=list[ScriptVersionRead])
def list_versions(
    project_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _owned_project(db, user, project_id)
    return script_service.list_scripts(db, project_id)


def _user_errors(exc: Exception) -> HTTPException:
    if isinstance(exc, template_scripts.LanguageMismatch):
        return HTTPException(status_code=409, detail={
            "code": "language_mismatch", "detected": exc.detected, "selected": exc.selected, "message": str(exc)})
    if isinstance(exc, user_scripts.UserScriptError):
        return HTTPException(status_code=422, detail={"code": "script_errors", "errors": exc.errors})
    if isinstance(exc, template_scripts.UnknownTemplateError):
        return HTTPException(status_code=422, detail=str(exc))
    if isinstance(exc, ScriptValidationError):
        return HTTPException(status_code=502, detail="The AI could not stage this script. Please try again.")
    if isinstance(exc, LLMError):
        return HTTPException(status_code=exc.status_code, detail=exc.message)
    raise exc


_USER_ERRORS = (template_scripts.LanguageMismatch, user_scripts.UserScriptError, template_scripts.UnknownTemplateError,
                ScriptValidationError, LLMError)


@router.post("/check-text", response_model=UserTextCheck)
def check_text(project_id: uuid.UUID, data: UserText, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Before making anything: errors per scene and slot, detected language, estimated length, stated numbers."""
    project = _owned_project(db, user, project_id)
    try:
        return template_scripts.check_user_text(project, data.text, data.mode)
    except _USER_ERRORS as exc:
        raise _user_errors(exc) from exc


@router.post("/from-text", response_model=ScriptVersionRead, status_code=status.HTTP_201_CREATED)
def from_text(
    project_id: uuid.UUID,
    data: UserText,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    provider: LLMProvider = Depends(get_llm_provider),
):
    """The user's script (one AI call to stage it) or spec (no AI). 409 language_mismatch asks the user first."""
    project = _owned_project(db, user, project_id)
    try:
        return template_scripts.create_from_user_text(db, provider, project, data.text, data.mode, data.keep_language)
    except _USER_ERRORS as exc:
        raise _user_errors(exc) from exc


@router.post("/suggest", response_model=list[PolishSuggestion])
def suggest(
    project_id: uuid.UUID,
    data: UserText,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    provider: LLMProvider = Depends(get_llm_provider),
):
    """"Polish my script": suggestions the user accepts or rejects one by one. Nothing is applied here."""
    project = _owned_project(db, user, project_id)
    try:
        template = template_scripts.template_of(project)
        parsed = user_scripts.parse_script(user_scripts.clean_text(data.text), template, project.language)
        return user_scripts.suggest_polish(provider, project, template, parsed, generation_log.new_run_dir(project.id, "suggest"))
    except _USER_ERRORS as exc:
        raise _user_errors(exc) from exc


@router.patch("/scenes/{index}", response_model=ScriptVersionRead)
def edit_scene(
    project_id: uuid.UUID,
    index: int,
    data: SceneEdit,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Studio edit of one scene (0-based index): saved as a new version; make the video again to hear it."""
    project = _owned_project(db, user, project_id)
    base = script_service.latest_script(db, project_id)
    if base is None or "templateId" not in base.content:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No template script to edit")
    try:
        return template_scripts.edit_scene(db, project, base, index, data.narration, data.slots)
    except _USER_ERRORS as exc:
        raise _user_errors(exc) from exc


def _chat_errors(exc: Exception) -> HTTPException:
    if isinstance(exc, chat.ChatConflict):
        return HTTPException(status_code=409, detail={"code": "conflict",
                                                      "message": "The script changed since you opened it. Reloading."})
    if isinstance(exc, chat.MessageTooLong):
        return HTTPException(status_code=422, detail=str(exc))
    if isinstance(exc, chat.ChatRateLimited):
        return HTTPException(status_code=429, detail=str(exc))
    if isinstance(exc, LookupError):
        return HTTPException(status_code=404, detail=str(exc))
    return _user_errors(exc)


_CHAT_ERRORS = (chat.ChatConflict, chat.ChatRateLimited, chat.MessageTooLong, LookupError, *_USER_ERRORS)


@router.post("/undo", response_model=ScriptVersionRead)
def undo(project_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        return chat.move(db, _owned_project(db, user, project_id), "undo")
    except LookupError as exc:
        raise _chat_errors(exc) from exc


@router.post("/redo", response_model=ScriptVersionRead)
def redo(project_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        return chat.move(db, _owned_project(db, user, project_id), "redo")
    except LookupError as exc:
        raise _chat_errors(exc) from exc
