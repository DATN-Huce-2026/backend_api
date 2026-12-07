from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.exceptions import ForbiddenError, UnauthorizedError
from app.core.security import (
    create_access_token,
    generate_refresh_token,
    hash_refresh_token,
    verify_password,
)
from app.models.user import User
from app.repositories import refresh_token_repository, user_repository
from app.schemas.auth import TokenResponse


def _issue_tokens(db: Session, user: User, now: datetime) -> TokenResponse:
    refresh_token = generate_refresh_token()
    refresh_token_repository.create(
        db,
        user_id=user.id,
        token_hash=hash_refresh_token(refresh_token),
        expires_at=now + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
    )
    db.commit()
    return TokenResponse(
        access_token=create_access_token(subject=str(user.id), role=user.role.value),
        refresh_token=refresh_token,
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )


def login(db: Session, *, username: str, password: str) -> TokenResponse:
    normalized_username = username.strip().lower()
    user = user_repository.get_by_username(db, normalized_username)
    if user is None or not verify_password(password, user.password_hash):
        raise UnauthorizedError("Invalid username or password.")
    if not user.is_active:
        raise ForbiddenError("User account is locked.")

    now = datetime.now(UTC)
    refresh_token_repository.delete_expired_for_user(db, user.id, now)
    return _issue_tokens(db, user, now)


def refresh(db: Session, *, refresh_token: str) -> TokenResponse:
    now = datetime.now(UTC)
    stored = refresh_token_repository.get_by_hash_for_update(
        db, hash_refresh_token(refresh_token)
    )
    if stored is None:
        raise UnauthorizedError("Invalid refresh token.")
    if stored.revoked_at is not None:
        refresh_token_repository.revoke_all_for_user(db, stored.user_id, now)
        db.commit()
        raise UnauthorizedError("Refresh token has been revoked.")
    if stored.expires_at <= now:
        db.rollback()
        raise UnauthorizedError("Refresh token has expired.")

    user = user_repository.get_by_id(db, stored.user_id)
    if user is None:
        db.rollback()
        raise UnauthorizedError("Authenticated user no longer exists.")
    if not user.is_active:
        refresh_token_repository.revoke_all_for_user(db, user.id, now)
        db.commit()
        raise ForbiddenError("User account is locked.")

    stored.revoked_at = now
    return _issue_tokens(db, user, now)


def logout(db: Session, *, refresh_token: str) -> None:
    stored = refresh_token_repository.get_by_hash_for_update(
        db, hash_refresh_token(refresh_token)
    )
    if stored is not None and stored.revoked_at is None:
        stored.revoked_at = datetime.now(UTC)
    db.commit()


def revoke_user_tokens(db: Session, user_id: int) -> None:
    refresh_token_repository.revoke_all_for_user(db, user_id, datetime.now(UTC))
    db.commit()
