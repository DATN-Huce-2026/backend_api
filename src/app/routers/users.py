from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.models.user import User, UserRole
from app.routers.dependencies import require_admin, require_clinician
from app.schemas.user import UserCreate, UserResponse, UserStatusUpdate
from app.services import user_service

router = APIRouter(prefix="/api/users", tags=["Users (Admin)"])


@router.post("", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def create_user(
    payload: UserCreate,
    db: Session = Depends(get_db),
    current_actor: User = Depends(require_clinician),
) -> User:
    return user_service.create_user(db, payload, created_by=current_actor)


@router.get("", response_model=list[UserResponse])
def list_users(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=200),
    role: UserRole | None = None,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> list[User]:
    return user_service.list_users(db, skip=skip, limit=limit, role=role)


@router.patch("/{user_id}/status", response_model=UserResponse)
def update_user_status(
    user_id: int,
    payload: UserStatusUpdate,
    db: Session = Depends(get_db),
    current_admin: User = Depends(require_admin),
) -> User:
    return user_service.update_user_status(
        db,
        user_id=user_id,
        is_active=payload.is_active,
        current_admin=current_admin,
    )
