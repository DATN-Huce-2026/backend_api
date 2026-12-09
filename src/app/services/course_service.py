from __future__ import annotations

from collections import defaultdict
from datetime import UTC, date, datetime, timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import BadRequestError, ConflictError, NotFoundError
from app.models.course import Course, CourseStatus
from app.models.exercise import Exercise
from app.models.prescription import Prescription
from app.models.user import User
from app.models.workout_session import SessionStatus, WorkoutSession
from app.repositories import (
    course_repository,
    exercise_repository,
    user_repository,
    workout_session_repository,
)
from app.schemas.course import (
    CourseCreate,
    CourseDayResponse,
    CourseDayUpdate,
    CourseExerciseInput,
    CourseItemResponse,
    CourseItemStatus,
    CourseResponse,
    CourseSessionBrief,
    CourseUpdate,
)
from app.services import ai_service, notification_service, patient_service
from app.services.prescription_service import LOCAL_TZ


def local_today() -> date:
    return datetime.now(LOCAL_TZ).date()


def day_date(course: Course, day_index: int) -> date:
    return course.start_date + timedelta(days=day_index - 1)


def _load_exercises(
    db: Session, exercises: list[CourseExerciseInput]
) -> dict[int, Exercise]:
    supported = ai_service.supported_exercise_codes()
    loaded: dict[int, Exercise] = {}
    for item in exercises:
        if item.exercise_id in loaded:
            continue
        exercise = exercise_repository.get_by_id(db, item.exercise_id)
        if exercise is None:
            raise NotFoundError(f"Exercise {item.exercise_id} not found.")
        if exercise.code not in supported:
            raise BadRequestError(
                f"Exercise '{exercise.code}' is not supported by the installed AI model."
            )
        loaded[exercise.id] = exercise
    return loaded


def _build_items(
    course: Course, day_index: int, exercises: list[CourseExerciseInput]
) -> list[Prescription]:
    scheduled = day_date(course, day_index)
    return [
        Prescription(
            patient_id=course.patient_id,
            doctor_id=course.doctor_id,
            exercise_id=item.exercise_id,
            day_index=day_index,
            target_reps=item.target_reps,
            sets=1,
            rest_seconds=0,
            weekdays=[],
            start_date=scheduled,
            end_date=scheduled,
            pass_score=item.pass_score,
            notes=item.notes,
            is_active=True,
        )
        for item in exercises
    ]


def _close_if_finished(db: Session, course: Course) -> Course:
    if course.status == CourseStatus.ACTIVE and course.end_date < local_today():
        course.status = CourseStatus.COMPLETED
        return course_repository.save(db, course)
    return course


def close_finished_courses(db: Session, patient_id: int) -> None:
    active = course_repository.get_active_for_patient(db, patient_id)
    if active is not None:
        _close_if_finished(db, active)


def _get_course(db: Session, course_id: int) -> Course:
    course = course_repository.get_by_id(db, course_id)
    if course is None:
        raise NotFoundError(f"Course {course_id} not found.")
    return _close_if_finished(db, course)


def _get_active_course_for_change(db: Session, course_id: int, actor: User) -> Course:
    course = course_repository.get_by_id(db, course_id)
    if course is None:
        raise NotFoundError(f"Course {course_id} not found.")
    patient_service.ensure_patient_access(db, course.patient_id, actor, clinician=True)
    course = _close_if_finished(db, course)
    if course.status != CourseStatus.ACTIVE:
        raise BadRequestError(f"Course is already {course.status.value}.")
    return course


def _item_status(
    item: Prescription,
    scheduled: date,
    today: date,
    valid_reps: int,
    sessions: list[WorkoutSession],
) -> CourseItemStatus:
    if valid_reps >= item.target_reps * item.sets:
        return "completed"
    if not item.is_active:
        return "cancelled"
    if scheduled > today:
        return "upcoming"
    if scheduled < today:
        return "missed"
    return "in_progress" if sessions else "not_started"


def _day_status(
    statuses: list[CourseItemStatus], scheduled: date, today: date
) -> CourseItemStatus:
    active = [status for status in statuses if status != "cancelled"]
    if not active:
        return "cancelled"
    if all(status == "completed" for status in active):
        return "completed"
    if scheduled > today:
        return "upcoming"
    if scheduled < today:
        return "missed"
    if any(status in ("in_progress", "completed") for status in active):
        return "in_progress"
    return "not_started"


def course_response(db: Session, course: Course) -> CourseResponse:
    today = local_today()
    items = course_repository.list_items(db, course.id)
    sessions_by_item: dict[int, list[WorkoutSession]] = defaultdict(list)
    for session in workout_session_repository.list_by_prescription_ids(
        db, [item.id for item in items]
    ):
        sessions_by_item[session.prescription_id].append(session)
    exercises: dict[int, Exercise] = {}
    by_day: dict[int, list[CourseItemResponse]] = defaultdict(list)
    for item in items:
        if item.exercise_id not in exercises:
            exercises[item.exercise_id] = exercise_repository.get_by_id(
                db, item.exercise_id
            )
        exercise = exercises[item.exercise_id]
        sessions = sessions_by_item[item.id]
        valid_reps = sum(
            s.valid_reps for s in sessions if s.status == SessionStatus.COMPLETED
        )
        by_day[item.day_index].append(
            CourseItemResponse(
                prescription_id=item.id,
                exercise_id=exercise.id,
                exercise_code=exercise.code,
                exercise_name=exercise.name,
                guide_url=exercise.guide_url,
                guide_image_url=exercise.guide_image_url,
                guide_video_url=exercise.guide_video_url,
                target_reps=item.target_reps,
                pass_score=item.pass_score,
                notes=item.notes,
                status=_item_status(
                    item, item.start_date, today, valid_reps, sessions
                ),
                valid_reps=valid_reps,
                sessions=[
                    CourseSessionBrief.model_validate(s, from_attributes=True)
                    for s in sessions
                ],
            )
        )
    days = []
    for index in sorted(by_day):
        scheduled = day_date(course, index)
        day_items = by_day[index]
        days.append(
            CourseDayResponse(
                day=index,
                date=scheduled,
                status=_day_status([i.status for i in day_items], scheduled, today),
                items=day_items,
            )
        )
    statuses = [item.status for day in days for item in day.items]
    doctor = (
        user_repository.get_by_id(db, course.doctor_id) if course.doctor_id else None
    )
    current_day = (
        (today - course.start_date).days + 1
        if course.status == CourseStatus.ACTIVE
        and course.start_date <= today <= course.end_date
        else None
    )
    return CourseResponse(
        id=course.id,
        patient_id=course.patient_id,
        doctor_id=course.doctor_id,
        doctor_full_name=doctor.full_name if doctor else None,
        name=course.name,
        notes=course.notes,
        start_date=course.start_date,
        end_date=course.end_date,
        status=course.status,
        total_days=(course.end_date - course.start_date).days + 1,
        current_day=current_day,
        total_items=sum(status != "cancelled" for status in statuses),
        completed_items=statuses.count("completed"),
        missed_items=statuses.count("missed"),
        cancelled_at=course.cancelled_at,
        created_at=course.created_at,
        days=days,
    )


def create_course(db: Session, actor: User, payload: CourseCreate) -> CourseResponse:
    patient_service.ensure_patient_access(db, payload.patient_id, actor, clinician=True)
    profile = patient_service.get_profile(db, payload.patient_id)
    if profile is None or profile.doctor_id is None:
        raise BadRequestError("Assign an active doctor before assigning a course.")
    if payload.start_date < local_today():
        raise BadRequestError("start_date must not be in the past.")
    close_finished_courses(db, payload.patient_id)
    if course_repository.get_active_for_patient(db, payload.patient_id) is not None:
        raise ConflictError(
            "The patient already has an active course. Finish or cancel it first."
        )
    _load_exercises(db, [ex for day in payload.days for ex in day.exercises])
    last_day = max(day.day for day in payload.days)
    course = Course(
        patient_id=payload.patient_id,
        doctor_id=profile.doctor_id,
        name=payload.name.strip(),
        notes=payload.notes,
        start_date=payload.start_date,
        end_date=payload.start_date + timedelta(days=last_day - 1),
        status=CourseStatus.ACTIVE,
    )
    items = [
        item
        for day in payload.days
        for item in _build_items(course, day.day, day.exercises)
    ]
    try:
        course_repository.create(db, course, items)
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError(
            "The patient already has an active course. Finish or cancel it first."
        ) from exc
    notification_service.notify_course_assigned(db, course)
    return course_response(db, course)


def list_patient_courses(
    db: Session, patient_id: int, actor: User
) -> list[CourseResponse]:
    patient_service.ensure_patient_access(db, patient_id, actor)
    close_finished_courses(db, patient_id)
    return [
        course_response(db, course)
        for course in course_repository.list_by_patient(db, patient_id)
    ]


def get_course(db: Session, course_id: int, actor: User) -> CourseResponse:
    course = _get_course(db, course_id)
    patient_service.ensure_patient_access(db, course.patient_id, actor)
    return course_response(db, course)


def get_my_current_course(db: Session, actor: User) -> CourseResponse | None:
    patient_service.get_patient(db, actor.id)
    close_finished_courses(db, actor.id)
    course = course_repository.get_active_for_patient(db, actor.id)
    return course_response(db, course) if course else None


def update_course(
    db: Session, course_id: int, actor: User, payload: CourseUpdate
) -> CourseResponse:
    course = _get_active_course_for_change(db, course_id, actor)
    changes = payload.model_dump(exclude_unset=True)
    if "name" in changes:
        if changes["name"] is None:
            raise BadRequestError("name cannot be null.")
        course.name = changes["name"].strip()
    if "notes" in changes:
        course.notes = changes["notes"]
    course_repository.save(db, course)
    return course_response(db, course)


def update_course_day(
    db: Session,
    course_id: int,
    day_index: int,
    actor: User,
    payload: CourseDayUpdate,
) -> CourseResponse:
    course = _get_active_course_for_change(db, course_id, actor)
    if day_date(course, day_index) <= local_today():
        raise BadRequestError("Only upcoming course days can be changed.")
    _load_exercises(db, payload.exercises)
    remaining_days = {
        item.day_index
        for item in course_repository.list_items(db, course.id)
        if item.is_active and item.day_index != day_index
    }
    if payload.exercises:
        remaining_days.add(day_index)
    if not remaining_days:
        raise BadRequestError("A course must keep at least one exercise.")
    course.end_date = day_date(course, max(remaining_days))
    course_repository.replace_day(
        db, course, day_index, _build_items(course, day_index, payload.exercises)
    )
    return course_response(db, course)


def cancel_course(db: Session, course_id: int, actor: User) -> CourseResponse:
    course = _get_active_course_for_change(db, course_id, actor)
    today = local_today()
    for item in course_repository.list_items(db, course.id):
        if item.start_date >= today:
            item.is_active = False
    course.status = CourseStatus.CANCELLED
    course.cancelled_at = datetime.now(UTC)
    course_repository.save(db, course)
    notification_service.notify_course_cancelled(db, course)
    return course_response(db, course)
