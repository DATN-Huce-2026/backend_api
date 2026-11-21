from sqlalchemy import select
from sqlalchemy.orm import Session

import app.models  # noqa: F401 - ensure all models register with Base.metadata
from app.core.config import settings
from app.core.security import hash_password
from app.db.database import Base, SessionLocal, engine
from app.models.exercise import Exercise
from app.models.user import User, UserRole

DEFAULT_EXERCISES: tuple[dict[str, str], ...] = (
    {
        "code": "ELK",
        "name": "ELK - Kéo giãn bên (Étirement latéral)",
        "description": "Nghiêng thân mình sang bên kết hợp nâng tay kéo giãn.",
    },
    {
        "code": "RTK",
        "name": "RTK - Xoay thân (Rotation du tronc)",
        "description": "Giơ tay và xoay vặn thân trên sang hai bên.",
    },
)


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


def seed_default_exercises(db: Session) -> list[str]:
    created_codes: list[str] = []
    for item in DEFAULT_EXERCISES:
        existing = db.scalar(select(Exercise).where(Exercise.code == item["code"]))
        if existing is not None:
            continue
        db.add(
            Exercise(
                code=item["code"],
                name=item["name"],
                description=item["description"],
            )
        )
        created_codes.append(item["code"])

    if created_codes:
        db.commit()
    return created_codes


def init_db() -> None:
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        created = seed_default_admin(db)
        if created:
            print(f"Seeded default admin user: '{settings.ADMIN_USERNAME}'")
        else:
            print(f"Default admin user '{settings.ADMIN_USERNAME}' already exists.")

        created_exercises = seed_default_exercises(db)
        if created_exercises:
            print(f"Seeded default exercises: {', '.join(created_exercises)}")


if __name__ == "__main__":
    init_db()

