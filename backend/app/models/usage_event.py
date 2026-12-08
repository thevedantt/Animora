import uuid
from datetime import datetime

from sqlalchemy import BigInteger, DateTime, Float, ForeignKey, Index, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class UsageEvent(Base):
    """One counted action (a generate, a render, an AI call...) and what it cost. Rate limits and the daily
    AI budget are counts and sums over these rows, so every API and worker process sees the same numbers."""

    __tablename__ = "usage_events"
    __table_args__ = (Index("ix_usage_events_user_action_time", "user_id", "action", "created_at"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), default=None)
    action: Mapped[str] = mapped_column(String(64))  # "rpm:<model>" for shared per-minute limits
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
