from __future__ import annotations

from datetime import datetime

from sqlalchemy import and_, case, or_, select
from sqlalchemy.orm import Session, selectinload

from app.models.course import Course
from app.models.exercise import Exercise
from app.models.patient_profile import PatientProfile
from app.models.prescription import Prescription
from app.models.user import User
from app.models.workout_attempt import WorkoutAttempt
from app.models.workout_session import (
    ATTENTION_LARGE_ERROR_REPS,
    ATTENTION_SCORE_BELOW,
    REVIEWABLE_STATUSES,
    SessionMode,
    SessionStatus,
    WorkoutSession,
)


def get_by_id(
    db: Session, session_id: int, *, with_attempts: bool = False
) -> WorkoutSession | None:
    if not with_attempts:
        return db.get(WorkoutSession, session_id)
    stmt = (
        select(WorkoutSession)
        .where(WorkoutSession.id == session_id)
        .options(selectinload(WorkoutSession.attempts))
    )
    return db.scalar(stmt)


def list_sessions(
    db: Session,
    *,
    skip: int = 0,
    limit: int = 100,
    user_id: int | None = None,
    exercise_code: str | None = None,
    mode: SessionMode | None = None,
    status: SessionStatus | None = None,
) -> list[WorkoutSession]:
    stmt = select(WorkoutSession).order_by(
        WorkoutSession.created_at.desc(), WorkoutSession.id.desc()
    )
    if user_id is not None:
        stmt = stmt.where(WorkoutSession.user_id == user_id)
    if exercise_code is not None:
        normalized = exercise_code.strip().upper()
        stmt = stmt.where(
            (WorkoutSession.detected_exercise_code == normalized)
            | (WorkoutSession.expected_exercise_code == normalized)
        )
    if mode is not None:
        stmt = stmt.where(WorkoutSession.mode == mode)
    if status is not None:
        stmt = stmt.where(WorkoutSession.status == status)
    return list(db.scalars(stmt.offset(skip).limit(limit)).all())


def list_by_user_between(
    db: Session,
    *,
    user_id: int,
    start: datetime,
    end: datetime,
    with_attempts: bool = False,
) -> list[WorkoutSession]:
    stmt = select(WorkoutSession).where(
        WorkoutSession.user_id == user_id,
        WorkoutSession.created_at >= start,
        WorkoutSession.created_at < end,
    )
    if with_attempts:
        stmt = stmt.options(selectinload(WorkoutSession.attempts))
    return list(db.scalars(stmt).all())


def list_by_prescription_ids(
    db: Session, prescription_ids: list[int]
) -> list[WorkoutSession]:
    if not prescription_ids:
        return []
    stmt = (
        select(WorkoutSession)
        .where(WorkoutSession.prescription_id.in_(prescription_ids))
        .order_by(WorkoutSession.created_at, WorkoutSession.id)
    )
    return list(db.scalars(stmt).all())


def list_review_queue(
    db: Session,
    *,
    reviewed: bool,
    doctor_id: int | None = None,
    patient_id: int | None = None,
    skip: int = 0,
    limit: int = 50,
) -> list[tuple[WorkoutSession, User, Prescription | None, Course | None, Exercise | None]]:
    needs_attention = or_(
        WorkoutSession.large_error_reps >= ATTENTION_LARGE_ERROR_REPS,
        and_(
            WorkoutSession.score.is_not(None),
            WorkoutSession.score < ATTENTION_SCORE_BELOW,
        ),
    )
    stmt = (
        select(WorkoutSession, User, Prescription, Course, Exercise)
        .join(User, User.id == WorkoutSession.user_id)
        .outerjoin(PatientProfile, PatientProfile.patient_id == WorkoutSession.user_id)
        .outerjoin(Prescription, Prescription.id == WorkoutSession.prescription_id)
        .outerjoin(Course, Course.id == Prescription.course_id)
        .outerjoin(Exercise, Exercise.id == WorkoutSession.exercise_id)
        .where(
            WorkoutSession.mode == SessionMode.OFFLINE_VIDEO,
            WorkoutSession.status.in_(REVIEWABLE_STATUSES),
        )
    )
    if reviewed:
        stmt = stmt.where(WorkoutSession.reviewed_at.is_not(None)).order_by(
            WorkoutSession.reviewed_at.desc(), WorkoutSession.id.desc()
        )
    else:
        stmt = stmt.where(WorkoutSession.reviewed_at.is_(None)).order_by(
            case((needs_attention, 0), else_=1),
            WorkoutSession.created_at,
            WorkoutSession.id,
        )
    if doctor_id is not None:
        stmt = stmt.where(PatientProfile.doctor_id == doctor_id)
    if patient_id is not None:
        stmt = stmt.where(WorkoutSession.user_id == patient_id)
    return list(db.execute(stmt.offset(skip).limit(limit)).tuples().all())


def refresh(db: Session, session: WorkoutSession) -> None:
    db.refresh(session)


def create_session(
    db: Session,
    *,
    user_id: int,
    exercise_id: int | None = None,
    expected_exercise_code: str | None = None,
    mode: SessionMode = SessionMode.REALTIME,
    status: SessionStatus = SessionStatus.IN_PROGRESS,
    video_url: str | None = None,
    prescription_id: int | None = None,
    pass_score: float | None = None,
) -> WorkoutSession:
    session = WorkoutSession(
        user_id=user_id,
        exercise_id=exercise_id,
        expected_exercise_code=expected_exercise_code,
        mode=mode,
        status=status,
        video_url=video_url,
        prescription_id=prescription_id,
        pass_score=pass_score,
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    return session


def add_attempt(db: Session, attempt: WorkoutAttempt) -> WorkoutAttempt:
    db.add(attempt)
    db.commit()
    db.refresh(attempt)
    return attempt


def save_session(db: Session, session: WorkoutSession) -> WorkoutSession:
    db.add(session)
    db.commit()
    db.refresh(session)
    return session
