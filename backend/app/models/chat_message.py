import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class ChatMessage(Base):
    """One turn of the Studio chat. An assistant turn keeps the edits it proposed and the versions around
    them, so every change the chat made can be traced and undone."""

    __tablename__ = "chat_messages"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    # general (questions and brainstorming, never changes the project) | script (writes and edits the script)
    mode: Mapped[str] = mapped_column(String(8), default="script", server_default="script")
    role: Mapped[str] = mapped_column(String(16))  # user | assistant | summary (General chat carried into Script)
    content: Mapped[str] = mapped_column(Text)
    edits: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, server_default="[]")
    # user turns: sent. assistant turns: applied | question | pending | discarded | rejected | error
    status: Mapped[str] = mapped_column(String(16))
    version_before_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("script_versions.id", ondelete="SET NULL"))
    version_after_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("script_versions.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
