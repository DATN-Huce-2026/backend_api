from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.exercise import Exercise


def get_by_id(db: Session, exercise_id: int) -> Exercise | None:
    return db.get(Exercise, exercise_id)


def get_by_code(db: Session, code: str) -> Exercise | None:
    normalized = code.strip().upper()
    return db.scalar(select(Exercise).where(func.upper(Exercise.code) == normalized))


def list_all(db: Session, *, skip: int = 0, limit: int = 100) -> list[Exercise]:
    stmt = select(Exercise).order_by(Exercise.id.asc()).offset(skip).limit(limit)
    return list(db.scalars(stmt).all())


def create(
    db: Session,
    *,
    code: str,
    name: str,
    description: str | None = None,
    guide_url: str | None = None,
    common_errors: dict[str, str] | None = None,
) -> Exercise:
    exercise = Exercise(
        code=code,
        name=name,
        description=description,
        guide_url=guide_url,
        common_errors=common_errors or {},
    )
    db.add(exercise)
    db.commit()
    db.refresh(exercise)
    return exercise


def update(db: Session, exercise: Exercise, updates: dict[str, object]) -> Exercise:
    for field, value in updates.items():
        setattr(exercise, field, value)
    db.add(exercise)
    db.commit()
    db.refresh(exercise)
    return exercise
