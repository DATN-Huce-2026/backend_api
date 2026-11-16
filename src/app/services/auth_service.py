from sqlalchemy.orm import Session

from app.core.exceptions import ForbiddenError, UnauthorizedError
from app.core.security import create_access_token, verify_password
from app.repositories import user_repository
from app.schemas.auth import TokenResponse


def login(db: Session, *, username: str, password: str) -> TokenResponse:
    normalized_username = username.strip().lower()
    user = user_repository.get_by_username(db, normalized_username)
    if user is None or not verify_password(password, user.password_hash):
        raise UnauthorizedError("Invalid username or password.")
    if not user.is_active:
        raise ForbiddenError("User account is locked.")

    token = create_access_token(subject=str(user.id), role=user.role.value)
    return TokenResponse(access_token=token)

