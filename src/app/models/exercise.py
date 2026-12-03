from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.database import Base

if TYPE_CHECKING:
    from app.models.workout_session import WorkoutSession


class Exercise(Base):
    __tablename__ = "exercises"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    code: Mapped[str] = mapped_column(
        String(64), unique=True, index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    guide_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    guide_image_key: Mapped[str | None] = mapped_column(String(500), nullable=True)
    guide_video_key: Mapped[str | None] = mapped_column(String(500), nullable=True)
    common_errors: Mapped[dict[str, str]] = mapped_column(
        JSONB, default=dict, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    sessions: Mapped[list[WorkoutSession]] = relationship(back_populates="exercise")

    @property
    def guide_image_url(self) -> str | None:
        if self.guide_image_key is None:
            return None
        return f"/api/exercises/{self.id}/media/image"

    @property
    def guide_video_url(self) -> str | None:
        if self.guide_video_key is None:
            return None
        return f"/api/exercises/{self.id}/media/video"
