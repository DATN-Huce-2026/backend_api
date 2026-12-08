from sqlalchemy import select
from sqlalchemy.orm import Session

import app.models  # noqa: F401 - ensure all models register with Base.metadata
from app.core.config import settings
from app.core.security import hash_password
from app.db.database import SessionLocal
from app.models.exercise import Exercise
from app.models.user import User, UserRole
from app.repositories import user_repository

DEFAULT_EXERCISES: tuple[dict[str, str], ...] = (
    {
        "code": "CTK",
        "name": "CTK - Che mặt (Cache-tête)",
        "description": "Gập hai tay đưa lên che mặt hoặc chạm đầu rồi hạ xuống.",
    },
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
    {
        "code": "SFL",
        "name": "SFL - Gập nâng vai trái ra trước",
        "description": "Nâng cánh tay trái ra trước rồi hạ xuống.",
    },
    {
        "code": "SFR",
        "name": "SFR - Gập nâng vai phải ra trước",
        "description": "Nâng cánh tay phải ra trước rồi hạ xuống.",
    },
    {
        "code": "SAL",
        "name": "SAL - Dang vai trái sang ngang",
        "description": "Dang cánh tay trái sang ngang rồi hạ xuống.",
    },
    {
        "code": "SAR",
        "name": "SAR - Dang vai phải sang ngang",
        "description": "Dang cánh tay phải sang ngang rồi hạ xuống.",
    },
    {
        "code": "SFE",
        "name": "SFE - Đan hai tay nâng lên cao",
        "description": "Đan hai tay và nâng thẳng qua đầu rồi hạ xuống.",
    },
)

COMMON_ERRORS: dict[str, dict[str, str]] = {
    "ELK": {
        "Error1": "Tay đối diện không giữ dọc theo thân",
        "Error2": "Thân chưa nghiêng đủ",
        "Error3": "Tay phía trên chưa gập đúng",
    },
    "RTK": {
        "Error1": "Hai tay nâng chưa đủ cao",
        "Error2": "Mức xoay thân chưa đủ",
        "Error3": "Thân bị nghiêng sang bên",
    },
    "SFL": {
        "Error1": "Biên độ nâng vai trái ra trước chưa đủ cao",
        "Error2": "Thân mình bị nghiêng hoặc ngửa bù trừ khi nâng tay",
        "Error3": "Khuỷu tay trái gập quá mức hoặc tay phải không giữ yên",
    },
    "SFR": {
        "Error1": "Biên độ nâng vai phải ra trước chưa đủ cao",
        "Error2": "Thân mình bị nghiêng hoặc ngửa bù trừ khi nâng tay",
        "Error3": "Khuỷu tay phải gập quá mức hoặc tay trái không giữ yên",
    },
    "SAL": {
        "Error1": "Biên độ dang vai trái sang ngang chưa đủ cao",
        "Error2": "Thân mình bị nghiêng sang bên bù trừ khi dang tay",
        "Error3": "Khuỷu tay trái không duỗi thẳng hoặc tay phải di chuyển",
    },
    "SAR": {
        "Error1": "Biên độ dang vai phải sang ngang chưa đủ cao",
        "Error2": "Thân mình bị nghiêng sang bên bù trừ khi dang tay",
        "Error3": "Khuỷu tay phải không duỗi thẳng hoặc tay trái di chuyển",
    },
    "SFE": {
        "Error1": "Hai tay nâng qua đầu chưa đạt biên độ yêu cầu",
        "Error2": "Lưng bị ưỡn hoặc thân nghiêng bù trừ khi nâng hai tay",
        "Error3": "Hai tay nâng không đều hoặc khuỷu tay gập quá mức",
    },
}


def seed_default_admin(db: Session) -> bool:
    admin_username = settings.ADMIN_USERNAME.strip().lower()
    existing_admin = db.scalar(select(User).where(User.username == admin_username))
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
            if not existing.common_errors and item["code"] in COMMON_ERRORS:
                existing.common_errors = COMMON_ERRORS[item["code"]]
                db.add(existing)
            continue
        db.add(
            Exercise(
                code=item["code"],
                name=item["name"],
                description=item["description"],
                common_errors=COMMON_ERRORS.get(item["code"], {}),
            )
        )
        created_codes.append(item["code"])

    db.commit()
    return created_codes


def seed_users(db: Session) -> list[str]:
    admin = user_repository.get_by_username(db, settings.ADMIN_USERNAME.strip().lower())
    created_usernames: list[str] = []
    for item in sorted(settings.SEED_USERS, key=lambda seed_user: seed_user.role == "patient"):
        if user_repository.get_by_username(db, item.username) is not None:
            continue

        doctor_id = None
        if item.doctor:
            doctor = user_repository.get_by_username(db, item.doctor)
            if doctor is None or doctor.role != UserRole.DOCTOR:
                raise ValueError(f"Seed user '{item.username}': doctor '{item.doctor}' not found.")
            doctor_id = doctor.id

        user_repository.create(
            db,
            username=item.username,
            full_name=item.full_name,
            password_hash=hash_password(item.password),
            role=UserRole(item.role),
            created_by_id=admin.id if admin else None,
            patient_doctor_id=doctor_id,
        )
        created_usernames.append(item.username)
    return created_usernames


def seed_all() -> None:
    with SessionLocal() as db:
        created = seed_default_admin(db)
        if created:
            print(f"Seeded default admin user: '{settings.ADMIN_USERNAME}'")
        else:
            print(f"Default admin user '{settings.ADMIN_USERNAME}' already exists.")

        created_users = seed_users(db)
        if created_users:
            print(f"Seeded users: {', '.join(created_users)}")

        created_exercises = seed_default_exercises(db)
        if created_exercises:
            print(f"Seeded default exercises: {', '.join(created_exercises)}")


if __name__ == "__main__":
    seed_all()
