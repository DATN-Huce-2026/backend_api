import jwt
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.exceptions import ForbiddenError, UnauthorizedError
from app.core.security import decode_access_token
from app.db.database import get_db
from app.models.user import User, UserRole
from app.repositories import user_repository
from app.services.ai_service import AIRuntime
from app.services.storage_service import StorageService

bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None or not credentials.credentials:
        raise UnauthorizedError("Missing authentication token.")

    try:
        payload = decode_access_token(credentials.credentials)
        user_id = int(payload["sub"])
    except (jwt.PyJWTError, KeyError, TypeError, ValueError) as exc:
        raise UnauthorizedError("Invalid or expired authentication token.") from exc

    user = user_repository.get_by_id(db, user_id)
    if user is None:
        raise UnauthorizedError("Authenticated user no longer exists.")
    if not user.is_active:
        raise ForbiddenError("User account is locked.")
    return user


def require_admin(current_user: User = Depends(get_current_user)) -> User:
    if current_user.role != UserRole.ADMIN:
        raise ForbiddenError("Admin privileges required.")
    return current_user


def require_clinician(current_user: User = Depends(get_current_user)) -> User:
    if current_user.role not in (UserRole.ADMIN, UserRole.DOCTOR):
        raise ForbiddenError("Clinician privileges required.")
    return current_user


def get_ai_runtime(request: Request) -> AIRuntime:
    return request.app.state.ai_runtime


def get_storage_service(request: Request) -> StorageService:
    return request.app.state.storage_service
