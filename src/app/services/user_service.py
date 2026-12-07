from sqlalchemy.orm import Session

from app.core.exceptions import BadRequestError, ConflictError, NotFoundError
from app.core.security import hash_password
from app.models.user import User, UserRole
from app.repositories import user_repository
from app.schemas.user import UserCreate
from app.services import auth_service


def create_user(db: Session, payload: UserCreate, *, created_by: User) -> User:
    username = payload.username.strip().lower()
    full_name = payload.full_name.strip()
    if not full_name:
        raise BadRequestError("Full name cannot be blank.")

    if user_repository.get_by_username(db, username) is not None:
        raise ConflictError(f"Username '{username}' already exists.")
    if created_by.role == UserRole.DOCTOR and payload.role != UserRole.PATIENT:
        raise BadRequestError("Doctors can only create patient accounts.")

    user = user_repository.create(
        db,
        username=username,
        full_name=full_name,
        password_hash=hash_password(payload.password),
        role=payload.role,
        created_by_id=created_by.id,
        patient_doctor_id=created_by.id if created_by.role == UserRole.DOCTOR else None,
    )
    return user


def list_users(
    db: Session,
    *,
    skip: int = 0,
    limit: int = 100,
    role: UserRole | None = None,
) -> list[User]:
    return user_repository.list_users(db, skip=skip, limit=limit, role=role)


def update_user_status(
    db: Session,
    *,
    user_id: int,
    is_active: bool,
    current_admin: User,
) -> User:
    target_user = user_repository.get_by_id(db, user_id)
    if target_user is None:
        raise NotFoundError(f"User {user_id} not found.")

    if target_user.id == current_admin.id and not is_active:
        raise BadRequestError("Cannot lock your own admin account.")

    updated = user_repository.update_status(db, target_user, is_active)
    if not is_active:
        auth_service.revoke_user_tokens(db, updated.id)
    return updated
