from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.patient_profile import PatientProfile
from app.models.prescription import Prescription
from app.models.user import User, UserRole


def get_by_patient_id(db: Session, patient_id: int) -> PatientProfile | None:
    return db.get(PatientProfile, patient_id)


def list_patients(
    db: Session,
    *,
    doctor_id: int | None,
    search: str | None,
    skip: int,
    limit: int,
) -> list[tuple[User, PatientProfile | None]]:
    stmt = (
        select(User, PatientProfile)
        .outerjoin(PatientProfile, PatientProfile.patient_id == User.id)
        .where(User.role == UserRole.PATIENT)
    )
    if doctor_id is not None:
        stmt = stmt.where(PatientProfile.doctor_id == doctor_id)
    if search:
        term = f"%{search.strip()}%"
        stmt = stmt.where(User.full_name.ilike(term) | User.username.ilike(term))
    return list(db.execute(stmt.order_by(User.id).offset(skip).limit(limit)).all())


def save(
    db: Session,
    profile: PatientProfile,
    *,
    prescriptions: list[Prescription] | None = None,
) -> PatientProfile:
    db.add(profile)
    if prescriptions:
        db.add_all(prescriptions)
    db.commit()
    db.refresh(profile)
    return profile
