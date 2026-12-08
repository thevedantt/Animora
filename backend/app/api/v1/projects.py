import uuid

from typing import Annotated

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request, Response, status
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.providers.llm.base import LLMError, LLMProvider
from app.providers.llm.factory import get_llm_provider
from app.db.session import get_db
from app.models.user import User
from app.schemas.project import MAX_PRONUNCIATIONS, Language, Pronunciation, ProjectCreate, ProjectRead, ProjectUpdate, Voice
from app.services import growth, limits, narration, pronunciation_list, sources
from app.services import projects as project_service
from app.services import scripts as script_service
from app.video_templates import registry
from app.services import videos as video_service

router = APIRouter(prefix="/projects", tags=["projects"])


def _get_owned_project(db: Session, user: User, project_id: uuid.UUID):
    project = project_service.get_project(db, user.id, project_id)
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
    return project


@router.post("", response_model=ProjectRead, status_code=status.HTTP_201_CREATED)
def create_project(
    data: ProjectCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _check_template(data.template_id)
    return project_service.create_project(db, user.id, data)


def _check_template(template_id: str) -> None:
    if template_id and registry.get(template_id) is None:
        raise HTTPException(status_code=422, detail=f"Template '{template_id}' does not exist.")


@router.get("", response_model=list[ProjectRead])
def list_projects(
    include_archived: bool = False,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return project_service.list_projects(db, user.id, include_archived=include_archived)


@router.get("/{project_id}", response_model=ProjectRead)
def get_project(
    project_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _get_owned_project(db, user, project_id)


@router.patch("/{project_id}", response_model=ProjectRead)
def update_project(
    project_id: uuid.UUID,
    data: ProjectUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = _get_owned_project(db, user, project_id)
    return project_service.update_project(db, project, data)


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(
    project_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = _get_owned_project(db, user, project_id)
    video_service.remove_project_media(db, project.id)
    project_service.delete_project(db, project)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


class DetectRequest(BaseModel):
    text: str | None = Field(default=None, max_length=60_000)  # none: the latest script's narration


class PreviewRequest(BaseModel):
    spoken: str = Field(min_length=1, max_length=80)


@router.post("/{project_id}/pronunciations/detect")
def detect_pronunciations(
    project_id: uuid.UUID,
    data: DetectRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict]:
    """Terms to check, each with the spoken form the voice will use and its source (you, lexicon, ai, spelled)."""
    project = _get_owned_project(db, user, project_id)
    script = script_service.latest_script(db, project_id)
    content = script.content if script else {}
    text = data.text if data.text is not None else " ".join(s.get("narration", "") for s in content.get("scenes") or [])
    return pronunciation_list.detect(text, project.language, content.get("pronunciations"), project.pronunciations)


@router.put("/{project_id}/pronunciations", response_model=list[Pronunciation])
def save_pronunciations(
    project_id: uuid.UUID,
    entries: Annotated[list[Pronunciation], Body(max_length=MAX_PRONUNCIATIONS)],
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Replaces the project's list. Used by the next voiceover; captions keep the written terms."""
    project = _get_owned_project(db, user, project_id)
    try:
        project.pronunciations = pronunciation_list.clean_entries([e.model_dump() for e in entries])
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    db.commit()
    return project.pronunciations


@router.post("/{project_id}/pronunciations/preview")
def preview_pronunciation(
    project_id: uuid.UUID,
    data: PreviewRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """The voice saying one spoken form (cached, like every clip)."""
    project = _get_owned_project(db, user, project_id)
    spoken = pronunciation_list.TAG.sub("", data.spoken).strip()
    if not spoken:
        raise HTTPException(status_code=422, detail="Nothing to say.")
    return Response(content=narration.synthesize(spoken, project.language, voice=project.voice), media_type="audio/mpeg")


class VoicePreviewRequest(BaseModel):
    voice: Voice
    language: Language = "en"


@router.post("/voice/preview")
def preview_voice(
    data: VoicePreviewRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """A voice saying one fixed line in a language, for the New video page (cached, so each voice and language
    costs one call, once)."""
    limits.hit(db, user.id, "voice_preview")
    text = narration.PREVIEW_TEXT[data.language]
    try:
        audio = narration.synthesize(text, data.language, voice=data.voice)
    except narration.VoiceError:  # Gemini quota: the same voice name, from Chirp
        audio = narration.synthesize(text, data.language, voice=data.voice, engine="chirp")
    return Response(content=audio, media_type="audio/mpeg")


# Source documents ---------------------------------------------------------------------------------------

class SourceUrl(BaseModel):
    url: str = Field(min_length=4, max_length=2000)


class SourceRead(BaseModel):
    title: str
    origin: str
    chars: int
    preview: str


def _attach_source(db: Session, project, title: str, origin: str, text: str) -> SourceRead:
    """The project is now built from this document: research reads it instead of the model's memory."""
    project.source_mode = "document"
    project.source_text = sources.stored(title, origin, text)
    if not project.topic.strip():
        project.topic = f"Explain: {title}"[:2000]
    if project.title in ("", "Untitled video"):
        project.title = title[:120]
    db.commit()
    return SourceRead(title=title, origin=origin, chars=len(text), preview=text[:600])


async def _read_limited(request: Request, limit: int) -> bytes:
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > limit:
        raise HTTPException(status_code=413, detail="The PDF is larger than 15 MB.")
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > limit:
            raise HTTPException(status_code=413, detail="The PDF is larger than 15 MB.")
    return bytes(data)


@router.put("/{project_id}/source/pdf", response_model=SourceRead)
async def attach_pdf(
    project_id: uuid.UUID,
    request: Request,
    filename: str = Query(default="document.pdf", max_length=200),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Send the PDF itself as the request body (Content-Type: application/pdf)."""
    # async only to read the body; database work and parsing go to the threadpool, off the event loop.
    project = await run_in_threadpool(_get_owned_project, db, user, project_id)
    await run_in_threadpool(limits.hit, db, user.id, "source")
    data = await _read_limited(request, sources.MAX_PDF_BYTES)
    try:
        title, text = await run_in_threadpool(sources.pdf_text, data, filename)
    except sources.SourceError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return await run_in_threadpool(_attach_source, db, project, title, filename, text)


@router.put("/{project_id}/source/url", response_model=SourceRead)
def attach_url(
    project_id: uuid.UUID,
    data: SourceUrl,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = _get_owned_project(db, user, project_id)
    limits.hit(db, user.id, "source")
    try:
        title, text = sources.url_text(data.url)
    except sources.SourceError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return _attach_source(db, project, title, data.url.strip(), text)


@router.delete("/{project_id}/source", status_code=status.HTTP_204_NO_CONTENT)
def detach_source(
    project_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    project = _get_owned_project(db, user, project_id)
    if project.source_mode == "document":
        project.source_mode, project.source_text = "topic", ""
        db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# After the video ----------------------------------------------------------------------------------------

class SocialPost(BaseModel):
    platform: str
    title: str
    text: str
    hashtags: list[str]


class TopicIdea(BaseModel):
    topic: str
    why: str


def _growth_call(db: Session, user: User, call):
    limits.hit(db, user.id, "growth")
    try:
        return call()
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except LLMError as exc:
        raise HTTPException(status_code=502, detail="The AI service is busy. Try again in a minute.") from exc


@router.post("/ideas", response_model=list[TopicIdea])
def topic_ideas(
    language: str = Query(default="en", pattern="^(en|hi|mr|hinglish)$"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    provider: LLMProvider = Depends(get_llm_provider),
):
    """What to make next, built on the user's past videos."""
    projects = project_service.list_projects(db, user.id)
    return _growth_call(db, user, lambda: growth.next_topics(provider, projects, language))


@router.post("/{project_id}/social", response_model=list[SocialPost])
def social_posts(
    project_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    provider: LLMProvider = Depends(get_llm_provider),
):
    """Ready-to-paste posts for YouTube Shorts, Instagram Reels and LinkedIn, from the current script."""
    project = _get_owned_project(db, user, project_id)
    script = script_service.latest_script(db, project.id)
    if script is None or not isinstance(script.content, dict):
        raise HTTPException(status_code=422, detail="Write the script first.")
    return _growth_call(db, user, lambda: growth.social_posts(provider, project, script.content))
