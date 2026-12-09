from __future__ import annotations

import enum
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Index, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.database import Base


class NotificationType(str, enum.Enum):
    COURSE_ASSIGNED = "course_assigned"
    COURSE_CANCELLED = "course_cancelled"
    DAILY_REMINDER = "daily_reminder"
    AI_RESULT_READY = "ai_result_ready"
    AI_RESULT_FAILED = "ai_result_failed"
    SESSION_REVIEWED = "session_reviewed"
    VIDEO_SUBMITTED = "video_submitted"
    VIDEO_NEEDS_ATTENTION = "video_needs_attention"
    SESSION_MISSED = "session_missed"


class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = (
        Index("ix_notifications_user_id_created_at", "user_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    type: Mapped[str] = mapped_column(String(50))
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    data: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    dedupe_key: Mapped[str | None] = mapped_column(String(150), unique=True)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
