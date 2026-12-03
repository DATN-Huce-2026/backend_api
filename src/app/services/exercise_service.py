from sqlalchemy.orm import Session

from app.core.exceptions import BadRequestError, ConflictError, NotFoundError
from app.models.exercise import Exercise
from app.repositories import exercise_repository
from app.schemas.exercise import ExerciseCreate, ExerciseUpdate


def list_exercises(db: Session, *, skip: int = 0, limit: int = 100) -> list[Exercise]:
    return exercise_repository.list_all(db, skip=skip, limit=limit)


def get_exercise(db: Session, exercise_id: int) -> Exercise:
    exercise = exercise_repository.get_by_id(db, exercise_id)
    if exercise is None:
        raise NotFoundError(f"Exercise {exercise_id} not found.")
    return exercise


def create_exercise(db: Session, payload: ExerciseCreate) -> Exercise:
    code = payload.code.strip().upper()
    name = payload.name.strip()
    if not name:
        raise BadRequestError("Exercise name cannot be blank.")

    if exercise_repository.get_by_code(db, code) is not None:
        raise ConflictError(f"Exercise code '{code}' already exists.")

    return exercise_repository.create(
        db,
        code=code,
        name=name,
        description=payload.description,
        guide_url=payload.guide_url,
        common_errors=payload.common_errors,
    )


def update_exercise(
    db: Session,
    exercise_id: int,
    payload: ExerciseUpdate,
) -> Exercise:
    exercise = get_exercise(db, exercise_id)
    updates = payload.model_dump(exclude_unset=True)

    if "code" in updates:
        raw_code = updates["code"]
        if raw_code is None:
            raise BadRequestError("Exercise code cannot be null.")
        normalized_code = raw_code.strip().upper()
        existing = exercise_repository.get_by_code(db, normalized_code)
        if existing is not None and existing.id != exercise.id:
            raise ConflictError(f"Exercise code '{normalized_code}' already exists.")
        updates["code"] = normalized_code

    if "name" in updates:
        raw_name = updates["name"]
        if raw_name is None or not raw_name.strip():
            raise BadRequestError("Exercise name cannot be blank.")
        updates["name"] = raw_name.strip()

    if not updates:
        return exercise

    if "common_errors" in updates and updates["common_errors"] is None:
        raise BadRequestError("common_errors cannot be null.")

    return exercise_repository.update(db, exercise, updates)


def update_guide_media(
    db: Session,
    exercise_id: int,
    updates: dict[str, str],
) -> Exercise:
    exercise = get_exercise(db, exercise_id)
    return exercise_repository.update(db, exercise, updates)
