from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.patient_profile import PatientProfile
from app.models.user import User, UserRole


def get_by_id(db: Session, user_id: int) -> User | None:
    return db.get(User, user_id)


def get_by_username(db: Session, username: str) -> User | None:
    return db.scalar(select(User).where(User.username == username))


def list_users(
    db: Session,
    *,
    skip: int = 0,
    limit: int = 100,
    role: UserRole | None = None,
) -> list[User]:
    stmt = select(User).order_by(User.id.asc())
    if role is not None:
        stmt = stmt.where(User.role == role)
    return list(db.scalars(stmt.offset(skip).limit(limit)).all())


def create(
    db: Session,
    *,
    username: str,
    full_name: str,
    password_hash: str,
    role: UserRole,
    created_by_id: int | None = None,
    patient_doctor_id: int | None = None,
) -> User:
    user = User(
        username=username,
        full_name=full_name,
        password_hash=password_hash,
        role=role,
        is_active=True,
        created_by_id=created_by_id,
    )
    db.add(user)
    db.flush()
    if role == UserRole.PATIENT:
        db.add(PatientProfile(patient_id=user.id, doctor_id=patient_doctor_id))
    db.commit()
    db.refresh(user)
    return user


def update_status(db: Session, user: User, is_active: bool) -> User:
    user.is_active = is_active
    db.add(user)
    db.commit()
    db.refresh(user)
    return user
