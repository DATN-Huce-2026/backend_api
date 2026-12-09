from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.workout_session import ReviewResult, SessionMode, SessionStatus


class SessionCreateRequest(BaseModel):
    expected_exercise_code: str | None = Field(default=None, max_length=64)
    prescription_id: int | None = None


class AttemptSkeletonRequest(BaseModel):
    """Chuỗi khung xương MediaPipe Pose 3D (33 khớp/frame) cho 1 lần tập."""

    timestamps: list[float] = Field(min_length=2)
    # Mỗi frame gồm 33 khớp, mỗi khớp là [x, y, z, visibility]
    landmarks: list[list[list[float]]] = Field(min_length=2)
    expected_exercise_code: str | None = Field(default=None, max_length=64)

    @model_validator(mode="after")
    def validate_dimensions(self) -> AttemptSkeletonRequest:
        if len(self.timestamps) != len(self.landmarks):
            raise ValueError("timestamps and landmarks must have the same length.")
        for frame_idx, frame in enumerate(self.landmarks):
            if len(frame) != 33:
                raise ValueError(
                    f"Frame {frame_idx} must contain 33 MediaPipe landmarks."
                )
            for lm_idx, lm in enumerate(frame):
                if len(lm) not in (3, 4):
                    raise ValueError(
                        f"Landmark ({frame_idx}, {lm_idx}) must have 3 [x,y,z] or 4 [x,y,z,visibility] values."
                    )
        return self


class SessionNotesUpdate(BaseModel):
    notes: str | None = None


class SessionReviewRequest(BaseModel):
    result: ReviewResult
    comment: str | None = None


class WorkoutAttemptResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    session_id: int
    attempt_index: int
    duration_seconds: float
    visible_ratio: float
    skipped_reason: str | None
    detected_exercise_code: str | None
    exercise_name: str | None
    exercise_confidence: float | None
    verdict: str | None
    passed: bool | None
    score: float | None
    grade: str | None
    correctness: float | None
    quality: float | None
    error_type: str | None
    body_part: str | None
    severity: str | None
    error_detail: dict[str, Any] | None
    warnings: list[str]
    raw_assessment: dict[str, Any] | None
    created_at: datetime


class WorkoutSessionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int
    exercise_id: int | None
    prescription_id: int | None
    pass_score: float | None
    expected_exercise_code: str | None
    detected_exercise_code: str | None
    mode: SessionMode
    status: SessionStatus
    score: float | None
    is_correct: bool | None
    total_reps: int
    valid_reps: int
    correct_reps: int
    wrong_exercise_reps: int
    large_error_reps: int
    needs_attention: bool
    errors_detail: list[dict[str, Any]]
    duration_seconds: float
    video_url: str | None
    error_message: str | None
    notes: str | None
    review_status: Literal["pending", "reviewed"] | None
    review_result: ReviewResult | None
    reviewed_by_id: int | None
    reviewed_at: datetime | None
    created_at: datetime
    completed_at: datetime | None


class WorkoutSessionDetailResponse(WorkoutSessionResponse):
    attempts: list[WorkoutAttemptResponse] = Field(default_factory=list)


class ReviewQueueItem(BaseModel):
    session: WorkoutSessionResponse
    patient_id: int
    patient_full_name: str
    exercise_name: str | None
    course_id: int | None
    course_name: str | None
    day_index: int | None
    scheduled_date: date | None


class AttemptSubmitResponse(BaseModel):
    attempt: WorkoutAttemptResponse
    session: WorkoutSessionResponse


class SessionVideoUrlResponse(BaseModel):
    video_url: str
    expires_in: int | None = None
    storage_backend: str
