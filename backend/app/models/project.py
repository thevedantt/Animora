import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Project(Base):
    """An explainer video project owned by one user. Every query must filter by owner_id."""

    __tablename__ = "projects"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    owner_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str] = mapped_column(String(120))
    topic: Mapped[str] = mapped_column(Text, default="", server_default="")
    audience: Mapped[str] = mapped_column(String(32))
    explanation_level: Mapped[str] = mapped_column(String(32))
    duration_seconds: Mapped[int] = mapped_column(Integer)
    language: Mapped[str] = mapped_column(String(8))
    aspect_ratio: Mapped[str] = mapped_column(String(8))
    visual_style: Mapped[str] = mapped_column(String(32))
    template_id: Mapped[str] = mapped_column(String(64), default="template1", server_default="template1")
    status: Mapped[str] = mapped_column(String(16), default="draft", server_default="draft")
    # How the video starts: from a topic (the AI writes everything), a pasted script (the user's narration,
    # the AI directs the screen) or a pasted scene spec (no AI). source_text keeps what was pasted.
    source_mode: Mapped[str] = mapped_column(String(8), default="topic", server_default="topic")
    source_text: Mapped[str] = mapped_column(Text, default="", server_default="")
    # The user's pronunciation list: [{"term": "RAG", "spoken": "rag"}], at most 50. Beats the lexicon and the AI.
    # Narrator voice name ("" = the language's classic voice); see app/services/narration.py VOICE_CHOICES.
    voice: Mapped[str] = mapped_column(String(16), default="", server_default="")
    web_research: Mapped[str] = mapped_column(String(8), default="auto", server_default="auto")  # auto | on | off
    use_library: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")  # research reads the user's library
    sound_effects: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")  # whoosh, pop, ding
    pronunciations: Mapped[list[dict[str, str]]] = mapped_column(JSONB, default=list, server_default="[]")
    # The script version the Studio shows and renders. Undo and redo move it; a new version moves it forward.
    current_script_version_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("script_versions.id", ondelete="SET NULL", use_alter=True), default=None
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
