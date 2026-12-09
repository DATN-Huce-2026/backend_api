from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta

from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.timezone import LOCAL_TZ
from app.db.database import SessionLocal
from app.models.course import Course
from app.models.notification import NotificationType
from app.models.prescription import Prescription
from app.models.workout_session import SessionStatus
from app.repositories import (
    course_repository,
    exercise_repository,
    user_repository,
    workout_session_repository,
)
from app.services.notification_service import exercise_dose, format_date, send

logger = logging.getLogger(__name__)

MISSED_LOOKBACK_DAYS = 2


def _group_by_course(
    rows: list[tuple[Prescription, Course]],
) -> list[tuple[Course, list[Prescription]]]:
    courses: dict[int, Course] = {}
    items: dict[int, list[Prescription]] = defaultdict(list)
    for prescription, course in rows:
        courses[course.id] = course
        items[course.id].append(prescription)
    return [(courses[course_id], items[course_id]) for course_id in courses]


def _unfinished(db: Session, items: list[Prescription]) -> list[Prescription]:
    reps: dict[int, int] = defaultdict(int)
    for session in workout_session_repository.list_by_prescription_ids(
        db, [item.id for item in items]
    ):
        if session.status == SessionStatus.COMPLETED:
            reps[session.prescription_id] += session.valid_reps
    return [item for item in items if reps[item.id] < item.target_reps * item.sets]


def _doses(db: Session, items: list[Prescription]) -> str:
    names: dict[int, str] = {}
    for item in items:
        if item.exercise_id not in names:
            exercise = exercise_repository.get_by_id(db, item.exercise_id)
            names[item.exercise_id] = exercise.name if exercise else "bài tập"
    return ", ".join(exercise_dose(item, names[item.exercise_id]) for item in items)


def send_daily_reminders(db: Session, now: datetime) -> int:
    local_now = now.astimezone(LOCAL_TZ)
    if local_now.hour < settings.DAILY_REMINDER_HOUR:
        return 0
    today = local_now.date()
    sent = 0
    rows = course_repository.list_items_on(db, today, active_course_only=True)
    for course, items in _group_by_course(rows):
        remaining = _unfinished(db, items)
        if not remaining:
            continue
        patient = user_repository.get_by_id(db, course.patient_id)
        if patient is None or not patient.is_active:
            continue
        total_days = (course.end_date - course.start_date).days + 1
        sent += send(
            db,
            user_id=course.patient_id,
            type=NotificationType.DAILY_REMINDER,
            title="Nhắc lịch tập hôm nay",
            body=(
                f'Hôm nay là ngày {remaining[0].day_index}/{total_days} của khóa "{course.name}": '
                f"{_doses(db, remaining)}."
            ),
            data={
                "course_id": course.id,
                "day_index": remaining[0].day_index,
                "date": today.isoformat(),
            },
            dedupe_key=f"daily_reminder:{course.id}:{today.isoformat()}",
        )
    return sent


def notify_missed_days(db: Session, today: date) -> int:
    sent = 0
    for offset in range(1, MISSED_LOOKBACK_DAYS + 1):
        day = today - timedelta(days=offset)
        rows = course_repository.list_items_on(db, day, active_course_only=False)
        for course, items in _group_by_course(rows):
            if course.doctor_id is None:
                continue
            missed = _unfinished(db, items)
            if not missed:
                continue
            patient = user_repository.get_by_id(db, course.patient_id)
            day_index = missed[0].day_index
            sent += send(
                db,
                user_id=course.doctor_id,
                type=NotificationType.SESSION_MISSED,
                title="Bệnh nhân bỏ buổi tập",
                body=(
                    f"{patient.full_name if patient else 'Bệnh nhân'} chưa hoàn thành ngày {day_index} "
                    f'({format_date(day)}) của khóa "{course.name}": {_doses(db, missed)}.'
                ),
                data={
                    "course_id": course.id,
                    "patient_id": course.patient_id,
                    "day_index": day_index,
                    "date": day.isoformat(),
                },
                dedupe_key=f"session_missed:{course.id}:{day_index}",
            )
    return sent


def run_notification_jobs(now: datetime | None = None) -> None:
    now = now or datetime.now(UTC)
    with SessionLocal() as db:
        for job in (
            lambda: send_daily_reminders(db, now),
            lambda: notify_missed_days(db, now.astimezone(LOCAL_TZ).date()),
        ):
            try:
                job()
            except Exception:
                db.rollback()
                logger.exception("Notification job failed.")


async def notification_job_loop(interval_seconds: int) -> None:
    while True:
        try:
            await run_in_threadpool(run_notification_jobs)
        except Exception:
            logger.exception("Notification job loop iteration failed.")
        await asyncio.sleep(interval_seconds)
