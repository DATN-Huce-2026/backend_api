from sqlalchemy import select
from sqlalchemy.orm import Session

import app.models  # noqa: F401 - ensure all models register with Base.metadata
from app.core.config import settings
from app.core.security import hash_password
from app.db.database import Base, SessionLocal, engine
from app.models.user import User, UserRole


def seed_default_admin(db: Session) -> bool:
    admin_username = settings.ADMIN_USERNAME.strip().lower()
    existing_admin = db.scalar(
        select(User).where(User.username == admin_username)
    )
    if existing_admin is not None:
        return False

    admin_user = User(
        username=admin_username,
        full_name=settings.ADMIN_FULL_NAME.strip(),
        password_hash=hash_password(settings.ADMIN_PASSWORD),
        role=UserRole.ADMIN,
        is_active=True,
    )
    db.add(admin_user)
    db.commit()
    return True


def init_db() -> None:
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        created = seed_default_admin(db)
        if created:
            print(f"Seeded default admin user: '{settings.ADMIN_USERNAME}'")
        else:
            print(f"Default admin user '{settings.ADMIN_USERNAME}' already exists.")


if __name__ == "__main__":
    init_db()

