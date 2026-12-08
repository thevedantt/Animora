import uuid
from datetime import datetime

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ScriptSection(BaseModel):
    """One part of the explainer. Narration is spoken; on-screen points appear as text.

    No extra="forbid" here: Gemini's response schema rejects additionalProperties.
    Length limits below are still enforced when the reply is parsed.
    """

    title: str = Field(min_length=1, max_length=120)
    narration: str = Field(min_length=1, max_length=1500)
    on_screen_points: list[str] = Field(default_factory=list, max_length=5)


class GeneratedScript(BaseModel):
    """The structure the AI must return. Anything else is rejected before saving."""

    title: str = Field(min_length=1, max_length=120)
    sections: list[ScriptSection] = Field(min_length=1, max_length=12)


class ScriptVersionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    version: int
    model: str
    origin: str
    content: GeneratedScript | dict  # dict = a template script (see video_templates.validate_script)
    created_at: datetime


class ScriptJobRead(BaseModel):
    """A queued script generation. Poll it until status is done (then load the script) or failed."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    status: Literal["queued", "running", "done", "failed"]
    script_version_id: uuid.UUID | None = None
    error: str | None = None
    error_status: int | None = None


UserMode = Literal["script", "spec"]


class UserText(BaseModel):
    """A pasted script (plain text) or scene spec (JSON). Limits are checked again after HTML is stripped."""

    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=60_000)
    mode: UserMode = "script"
    keep_language: bool = False  # the user confirmed: make it in the project's language anyway


class UserTextCheck(BaseModel):
    errors: list[str]
    title: str
    scenes: list[dict]
    detected_language: str | None
    estimated_seconds: float | None
    numbers: list[str]


class PolishSuggestion(BaseModel):
    scene: int
    before: str
    after: str
    why: str


class SceneEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    narration: str | None = Field(default=None, max_length=5000)
    slots: dict[str, str] | None = None


class ChatSend(BaseModel):
    mode: Literal["general", "script"] = "script"
    # 1,000 characters, except a script pasted as the first Script message (checked in the service)
    message: str = Field(min_length=1, max_length=12000)
    base_version_id: uuid.UUID | None = None  # required in Script mode once the project has a script


class ChatConfirm(BaseModel):
    base_version_id: uuid.UUID
    accept: bool = True


class SceneDiff(BaseModel):
    id: str
    number: int | None
    before: dict | None
    after: dict | None


class ChatTurn(BaseModel):
    message_id: uuid.UUID
    reply: str
    status: str  # applied | question | pending | rejected | discarded
    version_id: uuid.UUID | None
    changed_ids: list[str]
    diff: list[SceneDiff]
    question: str | None
    options: list[str]
    path: str | None = None  # first draft only: topic | script | spec


class ChatMessageRead(BaseModel):
    id: uuid.UUID
    mode: str
    role: str
    content: str
    status: str
    created_at: datetime


class ChatState(BaseModel):
    messages: list[ChatMessageRead]
    version_id: uuid.UUID | None
    can_undo: bool
    can_redo: bool
    changed_since_render: int | None
