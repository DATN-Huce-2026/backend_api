from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.models.exercise import Exercise
from app.models.user import User
from app.routers.dependencies import get_current_user, require_admin
from app.schemas.exercise import ExerciseCreate, ExerciseResponse, ExerciseUpdate
from app.services import exercise_service

router = APIRouter(prefix="/api/exercises", tags=["Exercises"])


@router.get("", response_model=list[ExerciseResponse])
def list_exercises(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=200),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> list[Exercise]:
    return exercise_service.list_exercises(db, skip=skip, limit=limit)


@router.get("/{exercise_id}", response_model=ExerciseResponse)
def get_exercise(
    exercise_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> Exercise:
    return exercise_service.get_exercise(db, exercise_id)


@router.post("", response_model=ExerciseResponse, status_code=status.HTTP_201_CREATED)
def create_exercise(
    payload: ExerciseCreate,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> Exercise:
    return exercise_service.create_exercise(db, payload)


@router.patch("/{exercise_id}", response_model=ExerciseResponse)
def update_exercise(
    exercise_id: int,
    payload: ExerciseUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> Exercise:
    return exercise_service.update_exercise(db, exercise_id, payload)

