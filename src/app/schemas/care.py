from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.user import UserResponse


class PatientProfileUpdate(BaseModel):
    doctor_id: int | None = None
    diagnosis: str | None = Field(default=None, max_length=500)
    injury_history: str | None = None
    treatment_goals: str | None = None
    safety_notes: str | None = None


class PatientProfileResponse(PatientProfileUpdate):
    patient_id: int
    doctor_full_name: str | None = None


class PatientSummary(BaseModel):
    user: UserResponse
    doctor_id: int | None


class PrescriptionCreate(BaseModel):
    patient_id: int
    exercise_id: int
    target_reps: int = Field(ge=1, le=100)
    sets: int = Field(ge=1, le=20)
    rest_seconds: int = Field(default=0, ge=0, le=3600)
    weekdays: list[int] = Field(default_factory=list)
    start_date: date
    end_date: date
    pass_score: float | None = Field(default=None, ge=0, le=100)
    notes: str | None = None

    @model_validator(mode="after")
    def validate_schedule(self) -> PrescriptionCreate:
        if self.end_date < self.start_date:
            raise ValueError("end_date must not be before start_date")
        if len(set(self.weekdays)) != len(self.weekdays) or any(
            day < 0 or day > 6 for day in self.weekdays
        ):
            raise ValueError(
                "weekdays must contain unique values from 0 (Monday) to 6 (Sunday)"
            )
        return self


class PrescriptionUpdate(BaseModel):
    target_reps: int | None = Field(default=None, ge=1, le=100)
    sets: int | None = Field(default=None, ge=1, le=20)
    rest_seconds: int | None = Field(default=None, ge=0, le=3600)
    weekdays: list[int] | None = None
    start_date: date | None = None
    end_date: date | None = None
    pass_score: float | None = Field(default=None, ge=0, le=100)
    notes: str | None = None
    is_active: bool | None = None


class PrescriptionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    patient_id: int
    doctor_id: int
    exercise_id: int
    exercise_code: str
    exercise_name: str
    guide_url: str | None
    target_reps: int
    sets: int
    rest_seconds: int
    weekdays: list[int]
    start_date: date
    end_date: date
    pass_score: float | None
    notes: str | None
    is_active: bool
    created_at: datetime
    guide_image_url: str | None = None
    guide_video_url: str | None = None


class PlanItem(BaseModel):
    prescription: PrescriptionResponse
    status: Literal["not_started", "in_progress", "completed"]
    valid_reps: int
    target_total_reps: int


class DailyProgress(BaseModel):
    date: date
    sessions: int
    valid_reps: int
    correct_reps: int
    wrong_exercise_reps: int
    average_score: float | None


class PatientReport(BaseModel):
    patient_id: int
    from_date: date
    to_date: date
    total_sessions: int
    valid_reps: int
    correct_reps: int
    wrong_exercise_reps: int
    attention_sessions: int
    correct_rate_percent: float | None
    average_score: float | None
    scheduled_exercises: int
    completed_exercises: int
    adherence_percent: float | None
    error_types: dict[str, int]
    body_parts: dict[str, int]
    severities: dict[str, int]
    daily: list[DailyProgress]
