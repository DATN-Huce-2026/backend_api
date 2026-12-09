from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.models.course import CourseStatus
from app.models.workout_session import ReviewResult, SessionStatus

MAX_COURSE_DAYS = 365

CourseItemStatus = Literal[
    "upcoming", "not_started", "in_progress", "completed", "missed", "cancelled"
]


class CourseExerciseInput(BaseModel):
    exercise_id: int
    target_reps: int = Field(ge=1, le=100)
    pass_score: float | None = Field(default=None, ge=0, le=100)
    notes: str | None = None


def _ensure_unique_exercises(exercises: list[CourseExerciseInput]) -> None:
    ids = [exercise.exercise_id for exercise in exercises]
    if len(set(ids)) != len(ids):
        raise ValueError("An exercise can appear only once per day.")


class CourseDayInput(BaseModel):
    day: int = Field(ge=1, le=MAX_COURSE_DAYS)
    exercises: list[CourseExerciseInput] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_exercises(self) -> CourseDayInput:
        _ensure_unique_exercises(self.exercises)
        return self


class CourseCreate(BaseModel):
    patient_id: int
    name: str = Field(min_length=1, max_length=150)
    start_date: date
    notes: str | None = None
    days: list[CourseDayInput] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_days(self) -> CourseCreate:
        numbers = [day.day for day in self.days]
        if len(set(numbers)) != len(numbers):
            raise ValueError("Each course day can appear only once.")
        return self


class CourseUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=150)
    notes: str | None = None


class CourseDayUpdate(BaseModel):
    exercises: list[CourseExerciseInput] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_exercises(self) -> CourseDayUpdate:
        _ensure_unique_exercises(self.exercises)
        return self


class CourseSessionBrief(BaseModel):
    id: int
    status: SessionStatus
    score: float | None
    valid_reps: int
    correct_reps: int
    needs_attention: bool
    review_status: Literal["pending", "reviewed"] | None
    review_result: ReviewResult | None
    reviewed_at: datetime | None
    created_at: datetime


class CourseItemResponse(BaseModel):
    prescription_id: int
    exercise_id: int
    exercise_code: str
    exercise_name: str
    guide_url: str | None
    guide_image_url: str | None
    guide_video_url: str | None
    target_reps: int
    pass_score: float | None
    notes: str | None
    status: CourseItemStatus
    valid_reps: int
    sessions: list[CourseSessionBrief]


class CourseDayResponse(BaseModel):
    day: int
    date: date
    status: CourseItemStatus
    items: list[CourseItemResponse]


class CourseResponse(BaseModel):
    id: int
    patient_id: int
    doctor_id: int | None
    doctor_full_name: str | None
    name: str
    notes: str | None
    start_date: date
    end_date: date
    status: CourseStatus
    total_days: int
    current_day: int | None
    total_items: int
    completed_items: int
    missed_items: int
    cancelled_at: datetime | None
    created_at: datetime
    days: list[CourseDayResponse]
