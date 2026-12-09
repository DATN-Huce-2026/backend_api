from __future__ import annotations

import logging
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app.core.exceptions import BadRequestError, ForbiddenError, NotFoundError
from app.db.database import SessionLocal
from app.models.user import User, UserRole
from app.models.workout_attempt import WorkoutAttempt
from app.models.workout_session import (
    ReviewResult,
    SessionMode,
    SessionStatus,
    WorkoutSession,
)
from app.repositories import exercise_repository, workout_session_repository
from app.schemas.workout_session import ReviewQueueItem, WorkoutSessionResponse
from app.services import (
    ai_service,
    notification_service,
    patient_service,
    prescription_service,
)

logger = logging.getLogger(__name__)


def _resolve_expected_exercise(
    db: Session,
    expected_exercise_code: str | None,
) -> tuple[str | None, int | None]:
    if expected_exercise_code is None or not expected_exercise_code.strip():
        return None, None
    normalized = expected_exercise_code.strip().upper()
    exercise = exercise_repository.get_by_code(db, normalized)
    if exercise is None:
        raise BadRequestError(f"Exercise '{normalized}' does not exist.")
    if normalized not in ai_service.supported_exercise_codes():
        raise BadRequestError(
            f"Exercise '{normalized}' is not supported by the installed AI model."
        )
    return exercise.code, exercise.id


def _ensure_session_access(
    db: Session,
    session: WorkoutSession,
    current_user: User,
    *,
    owner_only: bool = False,
) -> None:
    if session.user_id == current_user.id:
        return
    if not owner_only and current_user.role == UserRole.ADMIN:
        return
    if not owner_only and current_user.role == UserRole.DOCTOR:
        patient_service.ensure_patient_access(
            db, session.user_id, current_user, clinician=True
        )
        return
    raise ForbiddenError("You do not have permission to access this workout session.")


def _resolve_prescription(
    db: Session,
    *,
    patient_id: int,
    prescription_id: int | None,
    expected_exercise_code: str | None,
) -> tuple[str | None, int | None, int | None, float | None]:
    code, exercise_id = _resolve_expected_exercise(db, expected_exercise_code)
    if prescription_id is None:
        return code, exercise_id, None, None
    prescription = prescription_service.get_prescription(db, prescription_id)
    if prescription.patient_id != patient_id or not prescription_service.is_scheduled(
        prescription, datetime.now(prescription_service.LOCAL_TZ).date()
    ):
        raise BadRequestError("Prescription is not scheduled for this patient today.")
    exercise = exercise_repository.get_by_id(db, prescription.exercise_id)
    if exercise.code not in ai_service.supported_exercise_codes():
        raise BadRequestError(
            f"Exercise '{exercise.code}' is not supported by the installed AI model."
        )
    if code is not None and code != exercise.code:
        raise BadRequestError("Expected exercise does not match prescription.")
    return exercise.code, exercise.id, prescription.id, prescription.pass_score


def _build_attempt_from_result(
    *,
    session_id: int,
    attempt_index: int,
    result: dict[str, Any],
) -> WorkoutAttempt:
    assessment: dict[str, Any] | None = result.get("assessment")
    error_info: dict[str, Any] | None = assessment.get("error") if assessment else None

    return WorkoutAttempt(
        session_id=session_id,
        attempt_index=attempt_index,
        duration_seconds=float(result.get("duration_seconds", 0.0)),
        visible_ratio=float(result.get("visible_ratio", 0.0)),
        skipped_reason=result.get("skipped"),
        detected_exercise_code=(
            assessment.get("predicted_exercise") or assessment.get("exercise")
        )
        if assessment
        else None,
        exercise_name=assessment.get("exercise_name") if assessment else None,
        exercise_confidence=assessment.get("exercise_confidence")
        if assessment
        else None,
        verdict=assessment.get("verdict") if assessment else None,
        passed=assessment.get("passed") if assessment else None,
        score=assessment.get("score") if assessment else None,
        grade=assessment.get("grade") if assessment else None,
        correctness=assessment.get("correctness") if assessment else None,
        quality=assessment.get("quality") if assessment else None,
        error_type=error_info.get("error_type") if error_info else None,
        body_part=error_info.get("body_part") if error_info else None,
        severity=error_info.get("severity") if error_info else None,
        error_detail=error_info,
        warnings=assessment.get("warnings", []) if assessment else [],
        raw_assessment=assessment,
    )


def _recompute_session_aggregates(db: Session, session: WorkoutSession) -> None:
    workout_session_repository.refresh(db, session)
    attempts = session.attempts
    assessed = [attempt for attempt in attempts if attempt.is_valid_rep]

    session.total_reps = len(attempts)
    session.valid_reps = len(assessed)
    session.correct_reps = sum(1 for attempt in assessed if attempt.passed)
    session.wrong_exercise_reps = sum(
        1 for attempt in attempts if attempt.is_wrong_exercise
    )
    session.large_error_reps = sum(1 for attempt in attempts if attempt.is_large_error)
    session.duration_seconds = round(
        sum(attempt.duration_seconds for attempt in attempts), 2
    )

    scores = [attempt.score for attempt in assessed if attempt.score is not None]
    session.score = round(sum(scores) / len(scores), 1) if scores else None
    if session.valid_reps > 0:
        session.is_correct = session.correct_reps * 2 >= session.valid_reps
    else:
        session.is_correct = False if session.wrong_exercise_reps else None

    detected_codes = [
        attempt.detected_exercise_code
        for attempt in attempts
        if attempt.detected_exercise_code
    ]
    if detected_codes:
        most_common_code = Counter(detected_codes).most_common(1)[0][0]
        session.detected_exercise_code = most_common_code
        if session.exercise_id is None:
            matched = exercise_repository.get_by_code(db, most_common_code)
            if matched is not None:
                session.exercise_id = matched.id

    session.errors_detail = [
        {
            "attempt_index": attempt.attempt_index,
            "duration_seconds": attempt.duration_seconds,
            "visible_ratio": attempt.visible_ratio,
            "skipped": attempt.skipped_reason,
            "detected_exercise": attempt.detected_exercise_code,
            "verdict": attempt.verdict,
            "passed": attempt.passed,
            "score": attempt.score,
            "grade": attempt.grade,
            "warnings": attempt.warnings,
            "error": attempt.error_detail,
        }
        for attempt in attempts
    ]


def create_realtime_session(
    db: Session,
    *,
    current_user: User,
    expected_exercise_code: str | None = None,
    prescription_id: int | None = None,
) -> WorkoutSession:
    normalized_code, exercise_id, prescription_id, pass_score = _resolve_prescription(
        db,
        patient_id=current_user.id,
        prescription_id=prescription_id,
        expected_exercise_code=expected_exercise_code,
    )
    return workout_session_repository.create_session(
        db,
        user_id=current_user.id,
        exercise_id=exercise_id,
        expected_exercise_code=normalized_code,
        mode=SessionMode.REALTIME,
        status=SessionStatus.IN_PROGRESS,
        prescription_id=prescription_id,
        pass_score=pass_score,
    )


def get_session_for_attempt(
    db: Session,
    *,
    session_id: int,
    current_user: User,
    override_expected_code: str | None = None,
) -> tuple[WorkoutSession, int, str | None, float | None]:
    session = workout_session_repository.get_by_id(db, session_id, with_attempts=True)
    if session is None:
        raise NotFoundError(f"Workout session {session_id} not found.")
    _ensure_session_access(db, session, current_user, owner_only=True)

    if session.mode != SessionMode.REALTIME:
        raise BadRequestError("Attempts can only be submitted to realtime sessions.")
    if session.status != SessionStatus.IN_PROGRESS:
        raise BadRequestError(f"Session is already {session.status.value}.")

    expected_code = session.expected_exercise_code
    if override_expected_code is not None and override_expected_code.strip():
        expected_code, _ = _resolve_expected_exercise(db, override_expected_code)
        if (
            session.prescription_id is not None
            and expected_code != session.expected_exercise_code
        ):
            raise BadRequestError("Attempt exercise does not match prescription.")

    next_index = len(session.attempts) + 1
    return session, next_index, expected_code, session.pass_score


def record_attempt_result(
    db: Session,
    *,
    session: WorkoutSession,
    attempt_index: int,
    result: dict[str, Any],
) -> tuple[WorkoutAttempt, WorkoutSession]:
    attempt = _build_attempt_from_result(
        session_id=session.id,
        attempt_index=attempt_index,
        result=result,
    )
    workout_session_repository.add_attempt(db, attempt)
    _recompute_session_aggregates(db, session)
    updated_session = workout_session_repository.save_session(db, session)
    return attempt, updated_session


def complete_realtime_session(
    db: Session,
    *,
    session_id: int,
    current_user: User,
) -> WorkoutSession:
    session = workout_session_repository.get_by_id(db, session_id, with_attempts=True)
    if session is None:
        raise NotFoundError(f"Workout session {session_id} not found.")
    _ensure_session_access(db, session, current_user, owner_only=True)

    if session.mode != SessionMode.REALTIME:
        raise BadRequestError("Only realtime sessions can be completed manually.")
    if session.status == SessionStatus.COMPLETED:
        return session
    if session.status != SessionStatus.IN_PROGRESS:
        raise BadRequestError(
            f"Cannot complete session in '{session.status.value}' status."
        )

    _recompute_session_aggregates(db, session)
    session.status = SessionStatus.COMPLETED
    session.completed_at = datetime.now(UTC)
    return workout_session_repository.save_session(db, session)


def create_offline_video_session(
    db: Session,
    *,
    current_user: User,
    video_url: str,
    expected_exercise_code: str | None = None,
    prescription_id: int | None = None,
) -> WorkoutSession:
    normalized_code, exercise_id, prescription_id, pass_score = _resolve_prescription(
        db,
        patient_id=current_user.id,
        prescription_id=prescription_id,
        expected_exercise_code=expected_exercise_code,
    )
    return workout_session_repository.create_session(
        db,
        user_id=current_user.id,
        exercise_id=exercise_id,
        expected_exercise_code=normalized_code,
        mode=SessionMode.OFFLINE_VIDEO,
        status=SessionStatus.PROCESSING,
        video_url=video_url,
        prescription_id=prescription_id,
        pass_score=pass_score,
    )


def process_video_session_background(
    *,
    session_id: int,
    video_path: Path,
    expected_exercise_code: str | None,
    runtime: ai_service.AIRuntime,
    cleanup_video_file: bool = False,
) -> None:
    try:
        with SessionLocal() as db:
            session = workout_session_repository.get_by_id(
                db, session_id, with_attempts=True
            )
            if session is None:
                logger.error("Background video task: session %s not found.", session_id)
                return

            try:
                results = ai_service.assess_video(
                    runtime,
                    video_path=video_path,
                    expected_exercise=expected_exercise_code,
                    pass_score=session.pass_score,
                )
                attempts = [
                    _build_attempt_from_result(
                        session_id=session.id,
                        attempt_index=index,
                        result=result,
                    )
                    for index, result in enumerate(results, start=1)
                ]
                for attempt in attempts:
                    workout_session_repository.add_attempt(db, attempt)
                _recompute_session_aggregates(db, session)

                if all(attempt.skipped_reason for attempt in attempts):
                    session.status = SessionStatus.FAILED
                    session.error_message = attempts[0].skipped_reason
                else:
                    session.status = SessionStatus.COMPLETED
                session.completed_at = datetime.now(UTC)
                workout_session_repository.save_session(db, session)
            except Exception as exc:
                logger.exception("Failed processing video for session %s", session_id)
                session.status = SessionStatus.FAILED
                session.error_message = str(exc)
                session.completed_at = datetime.now(UTC)
                workout_session_repository.save_session(db, session)
            notification_service.notify_video_processed(db, session)
    finally:
        if cleanup_video_file:
            video_path.unlink(missing_ok=True)


def list_user_sessions(
    db: Session,
    *,
    user_id: int | None = None,
    exercise_code: str | None = None,
    mode: SessionMode | None = None,
    status: SessionStatus | None = None,
    skip: int = 0,
    limit: int = 100,
) -> list[WorkoutSession]:
    return workout_session_repository.list_sessions(
        db,
        skip=skip,
        limit=limit,
        user_id=user_id,
        exercise_code=exercise_code,
        mode=mode,
        status=status,
    )


def get_session_detail(
    db: Session,
    *,
    session_id: int,
    current_user: User,
) -> WorkoutSession:
    session = workout_session_repository.get_by_id(db, session_id, with_attempts=True)
    if session is None:
        raise NotFoundError(f"Workout session {session_id} not found.")
    _ensure_session_access(db, session, current_user, owner_only=False)
    return session


def update_session_notes(
    db: Session,
    *,
    session_id: int,
    notes: str | None,
    actor: User,
) -> WorkoutSession:
    session = workout_session_repository.get_by_id(db, session_id)
    if session is None:
        raise NotFoundError(f"Workout session {session_id} not found.")
    patient_service.ensure_patient_access(db, session.user_id, actor, clinician=True)
    session.notes = notes.strip() if notes is not None and notes.strip() else None
    return workout_session_repository.save_session(db, session)


def review_session(
    db: Session,
    *,
    session_id: int,
    result: ReviewResult,
    comment: str | None,
    actor: User,
) -> WorkoutSession:
    session = workout_session_repository.get_by_id(db, session_id)
    if session is None:
        raise NotFoundError(f"Workout session {session_id} not found.")
    patient_service.ensure_patient_access(db, session.user_id, actor, clinician=True)
    if not session.is_reviewable:
        raise BadRequestError(
            "Only uploaded video sessions that finished AI processing can be reviewed."
        )
    session.review_result = result
    session.notes = comment.strip() if comment is not None and comment.strip() else None
    session.reviewed_by_id = actor.id
    session.reviewed_at = datetime.now(UTC)
    session = workout_session_repository.save_session(db, session)
    notification_service.notify_session_reviewed(db, session, actor)
    return session


def list_review_queue(
    db: Session,
    *,
    actor: User,
    reviewed: bool,
    patient_id: int | None,
    skip: int,
    limit: int,
) -> list[ReviewQueueItem]:
    if patient_id is not None:
        patient_service.ensure_patient_access(db, patient_id, actor, clinician=True)
    rows = workout_session_repository.list_review_queue(
        db,
        reviewed=reviewed,
        doctor_id=actor.id if actor.role == UserRole.DOCTOR else None,
        patient_id=patient_id,
        skip=skip,
        limit=limit,
    )
    return [
        ReviewQueueItem(
            session=WorkoutSessionResponse.model_validate(session),
            patient_id=patient.id,
            patient_full_name=patient.full_name,
            exercise_name=exercise.name if exercise else None,
            course_id=course.id if course else None,
            course_name=course.name if course else None,
            day_index=prescription.day_index if prescription else None,
            scheduled_date=prescription.start_date
            if prescription and prescription.course_id
            else None,
        )
        for session, patient, prescription, course, exercise in rows
    ]


def get_session_video_object_key(
    db: Session,
    *,
    session_id: int,
    current_user: User,
) -> str:
    session = workout_session_repository.get_by_id(db, session_id)
    if session is None:
        raise NotFoundError(f"Workout session {session_id} not found.")
    _ensure_session_access(db, session, current_user, owner_only=False)
    if not session.video_url:
        raise NotFoundError(f"Workout session {session_id} does not have a video.")
    return session.video_url
