from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.database import Base

if TYPE_CHECKING:
    from app.models.workout_session import WorkoutSession

WRONG_EXERCISE_ERROR = "WrongExercise"
LARGE_ERROR_SEVERITY = "LargeError"


class WorkoutAttempt(Base):
    __tablename__ = "workout_attempts"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    session_id: Mapped[int] = mapped_column(
        ForeignKey("workout_sessions.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    attempt_index: Mapped[int] = mapped_column(Integer, nullable=False)
    duration_seconds: Mapped[float] = mapped_column(Float, nullable=False)
    visible_ratio: Mapped[float] = mapped_column(Float, nullable=False)
    skipped_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    detected_exercise_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    exercise_name: Mapped[str | None] = mapped_column(String(150), nullable=True)
    exercise_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    verdict: Mapped[str | None] = mapped_column(String(32), nullable=True)
    passed: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    grade: Mapped[str | None] = mapped_column(String(32), nullable=True)
    correctness: Mapped[float | None] = mapped_column(Float, nullable=True)
    quality: Mapped[float | None] = mapped_column(Float, nullable=True)

    error_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    body_part: Mapped[str | None] = mapped_column(String(32), nullable=True)
    severity: Mapped[str | None] = mapped_column(String(32), nullable=True)
    error_detail: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    warnings: Mapped[list[str]] = mapped_column(JSONB, default=list, nullable=False)
    raw_assessment: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    session: Mapped[WorkoutSession] = relationship(back_populates="attempts")

    @property
    def is_wrong_exercise(self) -> bool:
        return self.skipped_reason is None and self.error_type == WRONG_EXERCISE_ERROR

    @property
    def is_valid_rep(self) -> bool:
        return (
            self.skipped_reason is None
            and self.passed is not None
            and not self.is_wrong_exercise
        )

    @property
    def is_large_error(self) -> bool:
        return self.is_valid_rep and self.severity == LARGE_ERROR_SEVERITY

