import uuid
from datetime import datetime

from sqlalchemy import Computed, DateTime, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import ARRAY, REAL, TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class LibraryDoc(Base):
    """A document in a user's knowledge base (a PDF, a web page or pasted text). Every query filters by owner_id."""

    __tablename__ = "library_docs"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    origin: Mapped[str] = mapped_column(String(2000))  # file name or URL
    chars: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class LibraryChunk(Base):
    """About 1,200 characters of a library document, with its embedding and a full-text index (hybrid search)."""

    __tablename__ = "library_chunks"

    id: Mapped[int] = mapped_column(primary_key=True)
    doc_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("library_docs.id", ondelete="CASCADE"), index=True)
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    # ponytail: REAL[] and cosine in Python, fine for a few thousand chunks per user; move to pgvector (HNSW
    # index) when one user's library passes ~20k chunks.
    embedding: Mapped[list[float]] = mapped_column(ARRAY(REAL))
    tsv: Mapped[str] = mapped_column(TSVECTOR, Computed("to_tsvector('simple', text)", persisted=True))

    __table_args__ = (Index("ix_library_chunks_tsv", "tsv", postgresql_using="gin"),)
