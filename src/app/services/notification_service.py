from __future__ import annotations

import logging
from datetime import date
from typing import Any

from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError
from app.core.timezone import LOCAL_TZ
from app.models.course import Course
from app.models.notification import Notification, NotificationType
from app.models.prescription import Prescription
from app.models.user import User
from app.models.workout_session import (
    ReviewResult,
    SessionMode,
    SessionStatus,
    WorkoutSession,
)
from app.repositories import (
    course_repository,
    exercise_repository,
    notification_repository,
    patient_profile_repository,
    prescription_repository,
    user_repository,
)

logger = logging.getLogger(__name__)

REVIEW_RESULT_LABELS = {
    ReviewResult.PASSED: "Đạt",
    ReviewResult.NEEDS_RETRY: "Cần tập lại",
}


def format_date(value: date) -> str:
    return value.strftime("%d/%m/%Y")


def format_score(score: float | None) -> str:
    if score is None:
        return "chưa có điểm"
    return f"{round(score, 1):g} điểm"


def exercise_dose(prescription: Prescription, exercise_name: str) -> str:
    return f"{exercise_name} × {prescription.target_reps * prescription.sets} rep"


def send(
    db: Session,
    *,
    user_id: int | None,
    type: NotificationType,
    title: str,
    body: str,
    data: dict[str, Any],
    dedupe_key: str | None = None,
) -> bool:
    if user_id is None:
        return False
    try:
        return notification_repository.create(
            db,
            user_id=user_id,
            type=type.value,
            title=title,
            body=body,
            data=data,
            dedupe_key=dedupe_key,
        )
    except Exception:
        db.rollback()
        logger.exception("Failed creating %s notification for user %s", type.value, user_id)
        return False


def _full_name(db: Session, user_id: int | None, fallback: str) -> str:
    user = user_repository.get_by_id(db, user_id) if user_id else None
    return user.full_name if user else fallback


def notify_course_assigned(db: Session, course: Course) -> None:
    doctor = _full_name(db, course.doctor_id, "Bác sĩ")
    total_days = (course.end_date - course.start_date).days + 1
    send(
        db,
        user_id=course.patient_id,
        type=NotificationType.COURSE_ASSIGNED,
        title="Bạn có khóa tập mới",
        body=(
            f'{doctor} đã giao khóa "{course.name}" ({total_days} ngày), '
            f"bắt đầu {format_date(course.start_date)}."
        ),
        data={"course_id": course.id},
        dedupe_key=f"course_assigned:{course.id}",
    )


def notify_course_cancelled(db: Session, course: Course) -> None:
    send(
        db,
        user_id=course.patient_id,
        type=NotificationType.COURSE_CANCELLED,
        title="Khóa tập đã bị huỷ",
        body=f'Khóa "{course.name}" đã bị huỷ. Các bài từ hôm nay không còn trong lịch tập.',
        data={"course_id": course.id},
        dedupe_key=f"course_cancelled:{course.id}",
    )


def _session_context(
    db: Session, session: WorkoutSession
) -> tuple[str, Prescription | None, Course | None]:
    exercise = (
        exercise_repository.get_by_id(db, session.exercise_id)
        if session.exercise_id
        else None
    )
    exercise_name = (
        exercise.name if exercise else session.detected_exercise_code or "bài tập"
    )
    prescription = (
        prescription_repository.get_by_id(db, session.prescription_id)
        if session.prescription_id
        else None
    )
    course = (
        course_repository.get_by_id(db, prescription.course_id)
        if prescription and prescription.course_id
        else None
    )
    return exercise_name, prescription, course


def _session_data(
    session: WorkoutSession, prescription: Prescription | None, course: Course | None
) -> dict[str, Any]:
    return {
        "session_id": session.id,
        "patient_id": session.user_id,
        "course_id": course.id if course else None,
        "day_index": prescription.day_index if prescription else None,
    }


def notify_video_processed(db: Session, session: WorkoutSession) -> None:
    if session.mode != SessionMode.OFFLINE_VIDEO:
        return
    exercise_name, prescription, course = _session_context(db, session)
    data = _session_data(session, prescription, course)
    if session.status == SessionStatus.FAILED:
        reason = session.error_message or "không nhận diện được động tác"
        send(
            db,
            user_id=session.user_id,
            type=NotificationType.AI_RESULT_FAILED,
            title="Không chấm được video",
            body=f"Video {exercise_name} chưa chấm được: {reason}. Hãy quay lại và nộp lại.",
            data=data,
            dedupe_key=f"ai_result:{session.id}",
        )
        return
    if session.status != SessionStatus.COMPLETED:
        return
    send(
        db,
        user_id=session.user_id,
        type=NotificationType.AI_RESULT_READY,
        title="AI đã chấm xong video",
        body=(
            f"Video {exercise_name}: {format_score(session.score)}, "
            f"{session.valid_reps}/{session.total_reps} rep hợp lệ. Đang chờ bác sĩ đánh giá."
        ),
        data=data,
        dedupe_key=f"ai_result:{session.id}",
    )
    profile = patient_profile_repository.get_by_patient_id(db, session.user_id)
    if profile is None or profile.doctor_id is None:
        return
    patient = _full_name(db, session.user_id, "Bệnh nhân")
    where = (
        f' (ngày {prescription.day_index}, khóa "{course.name}")'
        if course and prescription
        else ""
    )
    if session.needs_attention:
        type_ = NotificationType.VIDEO_NEEDS_ATTENTION
        title = "Video cần chú ý"
        body = (
            f"{patient} đã nộp video {exercise_name}{where}: {format_score(session.score)}, "
            f"{session.large_error_reps} rep lỗi nặng."
        )
    else:
        type_ = NotificationType.VIDEO_SUBMITTED
        title = "Video mới chờ đánh giá"
        body = f"{patient} đã nộp video {exercise_name}{where}: {format_score(session.score)}."
    send(
        db,
        user_id=profile.doctor_id,
        type=type_,
        title=title,
        body=body,
        data=data,
        dedupe_key=f"video_review:{session.id}",
    )


def notify_session_reviewed(db: Session, session: WorkoutSession, reviewer: User) -> None:
    exercise_name, prescription, course = _session_context(db, session)
    submitted = session.created_at.astimezone(LOCAL_TZ).date()
    body = (
        f"{reviewer.full_name} đánh giá video {exercise_name} "
        f"nộp ngày {format_date(submitted)}: {REVIEW_RESULT_LABELS[session.review_result]}."
    )
    if session.notes:
        body += f" Nhận xét: {session.notes}"
    send(
        db,
        user_id=session.user_id,
        type=NotificationType.SESSION_REVIEWED,
        title="Bác sĩ đã đánh giá video",
        body=body,
        data={
            **_session_data(session, prescription, course),
            "review_result": session.review_result.value,
        },
    )


def list_notifications(
    db: Session, actor: User, *, unread_only: bool, skip: int, limit: int
) -> list[Notification]:
    return notification_repository.list_for_user(
        db, actor.id, unread_only=unread_only, skip=skip, limit=limit
    )


def unread_count(db: Session, actor: User) -> int:
    return notification_repository.count_unread(db, actor.id)


def mark_read(db: Session, actor: User, notification_id: int) -> Notification:
    notification = notification_repository.get_for_user(db, notification_id, actor.id)
    if notification is None:
        raise NotFoundError(f"Notification {notification_id} not found.")
    return notification_repository.mark_read(db, notification)


def mark_all_read(db: Session, actor: User) -> int:
    return notification_repository.mark_all_read(db, actor.id)
