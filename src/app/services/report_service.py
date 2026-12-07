from __future__ import annotations

from collections import Counter
from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.core.exceptions import BadRequestError
from app.models.user import User
from app.models.workout_session import SessionStatus
from app.repositories import prescription_repository, workout_session_repository
from app.schemas.care import DailyProgress, PatientReport
from app.services.patient_service import ensure_patient_access
from app.services.prescription_service import LOCAL_TZ, day_bounds, is_scheduled


def patient_report(
    db: Session, patient_id: int, actor: User, from_date: date, to_date: date
) -> PatientReport:
    ensure_patient_access(db, patient_id, actor)
    if to_date < from_date or (to_date - from_date).days > 92:
        raise BadRequestError("Report range must be 0 to 92 days.")
    start, _ = day_bounds(from_date)
    _, end = day_bounds(to_date)
    sessions = workout_session_repository.list_by_user_between(
        db, user_id=patient_id, start=start, end=end, with_attempts=True
    )
    prescriptions = prescription_repository.list_active_between(
        db, patient_id, from_date, to_date
    )
    completed = [s for s in sessions if s.status == SessionStatus.COMPLETED]
    attempts = [a for s in completed for a in s.attempts if a.is_valid_rep]
    wrong_exercise_reps = sum(
        a.is_wrong_exercise for s in completed for a in s.attempts
    )
    scores = [a.score for a in attempts if a.score is not None]
    daily: list[DailyProgress] = []
    day = from_date
    scheduled = done = 0
    while day <= to_date:
        today_sessions = [
            s for s in completed if s.created_at.astimezone(LOCAL_TZ).date() == day
        ]
        today_attempts = [
            a for s in today_sessions for a in s.attempts if a.is_valid_rep
        ]
        today_scores = [a.score for a in today_attempts if a.score is not None]
        daily.append(
            DailyProgress(
                date=day,
                sessions=len(today_sessions),
                valid_reps=len(today_attempts),
                correct_reps=sum(a.passed is True for a in today_attempts),
                wrong_exercise_reps=sum(
                    a.is_wrong_exercise for s in today_sessions for a in s.attempts
                ),
                average_score=round(sum(today_scores) / len(today_scores), 1)
                if today_scores
                else None,
            )
        )
        for prescription in prescriptions:
            if is_scheduled(prescription, day):
                scheduled += 1
                reps = sum(
                    s.valid_reps
                    for s in today_sessions
                    if s.prescription_id == prescription.id
                )
                done += reps >= prescription.target_reps * prescription.sets
        day += timedelta(days=1)
    return PatientReport(
        patient_id=patient_id,
        from_date=from_date,
        to_date=to_date,
        total_sessions=len(completed),
        valid_reps=len(attempts),
        correct_reps=sum(a.passed is True for a in attempts),
        wrong_exercise_reps=wrong_exercise_reps,
        attention_sessions=sum(s.needs_attention for s in completed),
        correct_rate_percent=(
            round(sum(a.passed is True for a in attempts) * 100 / len(attempts), 1)
            if attempts
            else None
        ),
        average_score=round(sum(scores) / len(scores), 1) if scores else None,
        scheduled_exercises=scheduled,
        completed_exercises=done,
        adherence_percent=round(done * 100 / scheduled, 1) if scheduled else None,
        error_types=dict(Counter(a.error_type for a in attempts if a.error_type)),
        body_parts=dict(Counter(a.body_part for a in attempts if a.body_part)),
        severities=dict(Counter(a.severity for a in attempts if a.severity)),
        daily=daily,
    )
