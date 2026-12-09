from __future__ import annotations

import enum
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.database import Base

if TYPE_CHECKING:
    from app.models.exercise import Exercise
    from app.models.user import User
    from app.models.workout_attempt import WorkoutAttempt


ATTENTION_LARGE_ERROR_REPS = 3
ATTENTION_SCORE_BELOW = 50.0


class SessionMode(str, enum.Enum):
    REALTIME = "realtime"
    OFFLINE_VIDEO = "offline_video"


class SessionStatus(str, enum.Enum):
    IN_PROGRESS = "in_progress"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class ReviewResult(str, enum.Enum):
    PASSED = "passed"
    NEEDS_RETRY = "needs_retry"


REVIEWABLE_STATUSES = (SessionStatus.COMPLETED, SessionStatus.FAILED)


class WorkoutSession(Base):
    __tablename__ = "workout_sessions"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    exercise_id: Mapped[int | None] = mapped_column(
        ForeignKey("exercises.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    prescription_id: Mapped[int | None] = mapped_column(
        ForeignKey("prescriptions.id", ondelete="SET NULL"), index=True, nullable=True
    )
    pass_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    expected_exercise_code: Mapped[str | None] = mapped_column(
        String(64), nullable=True
    )
    detected_exercise_code: Mapped[str | None] = mapped_column(
        String(64), nullable=True
    )
    mode: Mapped[SessionMode] = mapped_column(
        Enum(
            SessionMode,
            name="session_mode",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
        ),
        default=SessionMode.REALTIME,
        nullable=False,
    )
    status: Mapped[SessionStatus] = mapped_column(
        Enum(
            SessionStatus,
            name="session_status",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
        ),
        default=SessionStatus.IN_PROGRESS,
        nullable=False,
    )
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    is_correct: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    total_reps: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    valid_reps: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    correct_reps: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    wrong_exercise_reps: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0", nullable=False
    )
    large_error_reps: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0", nullable=False
    )
    errors_detail: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB,
        default=list,
        nullable=False,
    )
    duration_seconds: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    video_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    review_result: Mapped[ReviewResult | None] = mapped_column(
        Enum(
            ReviewResult,
            name="review_result",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
        ),
        nullable=True,
    )
    reviewed_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        index=True,
        nullable=True,
    )

    user: Mapped[User] = relationship(
        back_populates="sessions", foreign_keys=[user_id]
    )
    exercise: Mapped[Exercise | None] = relationship(back_populates="sessions")
    attempts: Mapped[list[WorkoutAttempt]] = relationship(
        back_populates="session",
        cascade="all, delete-orphan",
        order_by="WorkoutAttempt.attempt_index.asc()",
    )

    @property
    def needs_attention(self) -> bool:
        return (self.large_error_reps or 0) >= ATTENTION_LARGE_ERROR_REPS or (
            self.score is not None and self.score < ATTENTION_SCORE_BELOW
        )

    @property
    def is_reviewable(self) -> bool:
        return (
            self.mode == SessionMode.OFFLINE_VIDEO
            and self.status in REVIEWABLE_STATUSES
        )

    @property
    def review_status(self) -> str | None:
        if self.reviewed_at is not None:
            return "reviewed"
        if self.is_reviewable:
            return "pending"
        return None
