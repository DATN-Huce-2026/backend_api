from __future__ import annotations

from datetime import date

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.course import Course, CourseStatus
from app.models.prescription import Prescription


def get_by_id(db: Session, course_id: int) -> Course | None:
    return db.get(Course, course_id)


def get_active_for_patient(db: Session, patient_id: int) -> Course | None:
    stmt = select(Course).where(
        Course.patient_id == patient_id,
        Course.status == CourseStatus.ACTIVE,
    )
    return db.scalar(stmt)


def list_by_patient(db: Session, patient_id: int) -> list[Course]:
    stmt = (
        select(Course)
        .where(Course.patient_id == patient_id)
        .order_by(Course.start_date.desc(), Course.id.desc())
    )
    return list(db.scalars(stmt).all())


def list_items(db: Session, course_id: int) -> list[Prescription]:
    stmt = (
        select(Prescription)
        .where(Prescription.course_id == course_id)
        .order_by(Prescription.day_index, Prescription.id)
    )
    return list(db.scalars(stmt).all())


def list_items_on(
    db: Session, day: date, *, active_course_only: bool
) -> list[tuple[Prescription, Course]]:
    stmt = (
        select(Prescription, Course)
        .join(Course, Course.id == Prescription.course_id)
        .where(Prescription.is_active.is_(True), Prescription.start_date == day)
        .order_by(Course.id, Prescription.id)
    )
    if active_course_only:
        stmt = stmt.where(Course.status == CourseStatus.ACTIVE)
    return list(db.execute(stmt).tuples().all())


def create(db: Session, course: Course, items: list[Prescription]) -> Course:
    db.add(course)
    db.flush()
    for item in items:
        item.course_id = course.id
    db.add_all(items)
    db.commit()
    db.refresh(course)
    return course


def replace_day(
    db: Session, course: Course, day_index: int, items: list[Prescription]
) -> Course:
    db.execute(
        delete(Prescription).where(
            Prescription.course_id == course.id,
            Prescription.day_index == day_index,
        )
    )
    for item in items:
        item.course_id = course.id
    db.add_all(items)
    db.add(course)
    db.commit()
    db.refresh(course)
    return course


def save(db: Session, course: Course) -> Course:
    db.add(course)
    db.commit()
    db.refresh(course)
    return course
