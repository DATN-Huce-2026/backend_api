from fastapi import APIRouter, Depends, Path, status
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.models.user import User
from app.routers.dependencies import get_current_user
from app.schemas.course import (
    MAX_COURSE_DAYS,
    CourseCreate,
    CourseDayUpdate,
    CourseResponse,
    CourseUpdate,
)
from app.services import course_service

router = APIRouter(prefix="/api", tags=["Courses"])


@router.post(
    "/courses", response_model=CourseResponse, status_code=status.HTTP_201_CREATED
)
def create_course(
    payload: CourseCreate,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> CourseResponse:
    return course_service.create_course(db, actor, payload)


@router.get("/courses/me/current", response_model=CourseResponse | None)
def get_my_current_course(
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> CourseResponse | None:
    return course_service.get_my_current_course(db, actor)


@router.get("/patients/{patient_id}/courses", response_model=list[CourseResponse])
def list_patient_courses(
    patient_id: int,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> list[CourseResponse]:
    return course_service.list_patient_courses(db, patient_id, actor)


@router.get("/courses/{course_id}", response_model=CourseResponse)
def get_course(
    course_id: int,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> CourseResponse:
    return course_service.get_course(db, course_id, actor)


@router.patch("/courses/{course_id}", response_model=CourseResponse)
def update_course(
    course_id: int,
    payload: CourseUpdate,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> CourseResponse:
    return course_service.update_course(db, course_id, actor, payload)


@router.put("/courses/{course_id}/days/{day}", response_model=CourseResponse)
def update_course_day(
    course_id: int,
    payload: CourseDayUpdate,
    day: int = Path(ge=1, le=MAX_COURSE_DAYS),
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> CourseResponse:
    return course_service.update_course_day(db, course_id, day, actor, payload)


@router.post("/courses/{course_id}/cancel", response_model=CourseResponse)
def cancel_course(
    course_id: int,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> CourseResponse:
    return course_service.cancel_course(db, course_id, actor)
