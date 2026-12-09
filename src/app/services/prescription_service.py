from __future__ import annotations

from collections import defaultdict
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy.orm import Session

from app.core.exceptions import BadRequestError, ConflictError, NotFoundError
from app.core.timezone import LOCAL_TZ
from app.models.prescription import Prescription
from app.models.user import User
from app.models.workout_session import SessionStatus, WorkoutSession
from app.repositories import (
    exercise_repository,
    prescription_repository,
    workout_session_repository,
)
from app.schemas.care import (
    PlanItem,
    PrescriptionResponse,
    PrescriptionUpdate,
)
from app.services.patient_service import ensure_patient_access


def prescription_response(
    db: Session, prescription: Prescription
) -> PrescriptionResponse:
    exercise = exercise_repository.get_by_id(db, prescription.exercise_id)
    return PrescriptionResponse(
        id=prescription.id,
        patient_id=prescription.patient_id,
        doctor_id=prescription.doctor_id,
        exercise_id=prescription.exercise_id,
        course_id=prescription.course_id,
        day_index=prescription.day_index,
        exercise_code=exercise.code,
        exercise_name=exercise.name,
        guide_url=exercise.guide_url,
        guide_image_url=exercise.guide_image_url,
        guide_video_url=exercise.guide_video_url,
        target_reps=prescription.target_reps,
        sets=prescription.sets,
        rest_seconds=prescription.rest_seconds,
        weekdays=prescription.weekdays,
        start_date=prescription.start_date,
        end_date=prescription.end_date,
        pass_score=prescription.pass_score,
        notes=prescription.notes,
        is_active=prescription.is_active,
        created_at=prescription.created_at,
    )


def ensure_no_overlapping_prescription(
    db: Session,
    *,
    patient_id: int,
    exercise_id: int,
    start_date: date,
    end_date: date,
    exclude_id: int | None = None,
) -> None:
    if prescription_repository.has_active_overlap(
        db,
        patient_id=patient_id,
        exercise_id=exercise_id,
        start_date=start_date,
        end_date=end_date,
        exclude_id=exclude_id,
    ):
        raise ConflictError(
            "An active prescription for this exercise already overlaps these dates."
        )


def get_prescription(db: Session, prescription_id: int) -> Prescription:
    prescription = prescription_repository.get_by_id(db, prescription_id)
    if prescription is None:
        raise NotFoundError(f"Prescription {prescription_id} not found.")
    return prescription


def update_prescription(
    db: Session, prescription_id: int, actor: User, payload: PrescriptionUpdate
) -> PrescriptionResponse:
    prescription = get_prescription(db, prescription_id)
    ensure_patient_access(db, prescription.patient_id, actor, clinician=True)
    if prescription.course_id is not None:
        raise BadRequestError("Change course exercises through the course API.")
    changes = payload.model_dump(exclude_unset=True)
    for key in (
        "target_reps",
        "sets",
        "rest_seconds",
        "weekdays",
        "start_date",
        "end_date",
        "is_active",
    ):
        if key in changes and changes[key] is None:
            raise BadRequestError(f"{key} cannot be null.")
    if "weekdays" in changes and (
        len(set(changes["weekdays"])) != len(changes["weekdays"])
        or any(day < 0 or day > 6 for day in changes["weekdays"])
    ):
        raise BadRequestError("weekdays must contain unique values from 0 to 6.")
    if changes.get("end_date", prescription.end_date) < changes.get(
        "start_date", prescription.start_date
    ):
        raise BadRequestError("end_date must not be before start_date.")
    if changes.get("is_active", prescription.is_active):
        ensure_no_overlapping_prescription(
            db,
            patient_id=prescription.patient_id,
            exercise_id=prescription.exercise_id,
            start_date=changes.get("start_date", prescription.start_date),
            end_date=changes.get("end_date", prescription.end_date),
            exclude_id=prescription.id,
        )
    for key, value in changes.items():
        setattr(prescription, key, value)
    prescription_repository.save(db, prescription)
    return prescription_response(db, prescription)


def list_prescriptions(
    db: Session, patient_id: int, actor: User
) -> list[PrescriptionResponse]:
    ensure_patient_access(db, patient_id, actor)
    rows = prescription_repository.list_by_patient(db, patient_id)
    return [prescription_response(db, row) for row in rows]


def is_scheduled(prescription: Prescription, day: date) -> bool:
    return (
        prescription.is_active
        and prescription.start_date <= day <= prescription.end_date
        and (not prescription.weekdays or day.weekday() in prescription.weekdays)
    )


def day_bounds(day: date) -> tuple[datetime, datetime]:
    start = datetime.combine(day, time.min, tzinfo=LOCAL_TZ).astimezone(UTC)
    end = datetime.combine(
        day + timedelta(days=1), time.min, tzinfo=LOCAL_TZ
    ).astimezone(UTC)
    return start, end


def daily_plan(db: Session, patient_id: int, day: date) -> list[PlanItem]:
    prescriptions = prescription_repository.list_active_on_date(db, patient_id, day)
    start, end = day_bounds(day)
    sessions = workout_session_repository.list_by_user_between(
        db, user_id=patient_id, start=start, end=end
    )
    by_prescription: dict[int, list[WorkoutSession]] = defaultdict(list)
    for session in sessions:
        if session.prescription_id is not None:
            by_prescription[session.prescription_id].append(session)
    result = []
    for prescription in prescriptions:
        if not is_scheduled(prescription, day):
            continue
        training = by_prescription[prescription.id]
        valid_reps = sum(
            s.valid_reps for s in training if s.status == SessionStatus.COMPLETED
        )
        target = prescription.target_reps * prescription.sets
        status = (
            "completed"
            if valid_reps >= target
            else "in_progress"
            if training
            else "not_started"
        )
        result.append(
            PlanItem(
                prescription=prescription_response(db, prescription),
                status=status,
                valid_reps=valid_reps,
                target_total_reps=target,
            )
        )
    return result
