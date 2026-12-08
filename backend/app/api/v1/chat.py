"""One chat, two modes. General answers questions (streamed text, never changes the project); Script
writes the first draft and then edits it, a new script version per message."""

import json
import uuid

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.api.v1.scripts import _CHAT_ERRORS, _chat_errors, _owned_project
from app.db.session import SessionLocal, get_db
from app.models.user import User
from app.providers.llm.base import LLMError, LLMProvider
from app.providers.llm.factory import get_llm_provider
from app.schemas.script import ChatConfirm, ChatSend, ChatState, ChatTurn
from app.services import chat

router = APIRouter(prefix="/projects/{project_id}/chat", tags=["chat"])


def _sse(event: dict) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False, default=str)}\n\n"


@router.get("", response_model=ChatState)
def state(project_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return chat.state(db, _owned_project(db, user, project_id))


@router.post("", response_model=ChatTurn, responses={200: {"content": {"text/event-stream": {}}}})
def send(
    project_id: uuid.UUID,
    data: ChatSend,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    provider: LLMProvider = Depends(get_llm_provider),
):
    """General: Server-Sent Events, {"type": "text", "text"} chunks then {"type": "done", "suggest_script",
    "message_id"} (or {"type": "error", "message"}). Script: a ChatTurn; 409 when base_version_id is stale."""
    project = _owned_project(db, user, project_id)
    try:
        if data.mode == "script":
            return chat.send(db, provider, project, data.message, data.base_version_id)
        prompt, _, suggest = chat.start_general(db, project, data.message)
    except _CHAT_ERRORS as exc:
        raise _chat_errors(exc) from exc

    def events():
        parts: list[str] = []
        try:
            for text in provider.stream_text(prompt):
                parts.append(text)
                yield _sse({"type": "text", "text": text})
        except LLMError as exc:
            yield _sse({"type": "error", "message": exc.message})
            with SessionLocal() as own:  # the request's session may be closed while streaming
                chat.finish_general(own, project_id, exc.message, "error")
            return
        with SessionLocal() as own:
            answer = chat.finish_general(own, project_id, "".join(parts).strip())
        yield _sse({"type": "done", "suggest_script": suggest, "message_id": answer.id})

    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


@router.post("/{message_id}/confirm", response_model=ChatTurn)
def confirm(project_id: uuid.UUID, message_id: uuid.UUID, data: ChatConfirm,
            user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    project = _owned_project(db, user, project_id)
    try:
        return chat.confirm(db, project, message_id, data.base_version_id, data.accept)
    except _CHAT_ERRORS as exc:
        raise _chat_errors(exc) from exc
