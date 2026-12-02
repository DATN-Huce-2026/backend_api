from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.prescription import Prescription


def get_by_id(db: Session, prescription_id: int) -> Prescription | None:
    return db.get(Prescription, prescription_id)


def list_by_patient(db: Session, patient_id: int) -> list[Prescription]:
    stmt = (
        select(Prescription)
        .where(Prescription.patient_id == patient_id)
        .order_by(Prescription.start_date.desc(), Prescription.id.desc())
    )
    return list(db.scalars(stmt).all())


def list_active_by_patient(db: Session, patient_id: int) -> list[Prescription]:
    stmt = select(Prescription).where(
        Prescription.patient_id == patient_id,
        Prescription.is_active.is_(True),
    )
    return list(db.scalars(stmt).all())


def list_active_on_date(db: Session, patient_id: int, day: date) -> list[Prescription]:
    stmt = (
        select(Prescription)
        .where(
            Prescription.patient_id == patient_id,
            Prescription.is_active.is_(True),
            Prescription.start_date <= day,
            Prescription.end_date >= day,
        )
        .order_by(Prescription.id)
    )
    return list(db.scalars(stmt).all())


def list_active_between(
    db: Session, patient_id: int, from_date: date, to_date: date
) -> list[Prescription]:
    stmt = select(Prescription).where(
        Prescription.patient_id == patient_id,
        Prescription.is_active.is_(True),
        Prescription.start_date <= to_date,
        Prescription.end_date >= from_date,
    )
    return list(db.scalars(stmt).all())


def has_active_overlap(
    db: Session,
    *,
    patient_id: int,
    exercise_id: int,
    start_date: date,
    end_date: date,
    exclude_id: int | None = None,
) -> bool:
    stmt = select(Prescription.id).where(
        Prescription.patient_id == patient_id,
        Prescription.exercise_id == exercise_id,
        Prescription.is_active.is_(True),
        Prescription.start_date <= end_date,
        Prescription.end_date >= start_date,
    )
    if exclude_id is not None:
        stmt = stmt.where(Prescription.id != exclude_id)
    return db.scalar(stmt) is not None


def save(db: Session, prescription: Prescription) -> Prescription:
    db.add(prescription)
    db.commit()
    db.refresh(prescription)
    return prescription
