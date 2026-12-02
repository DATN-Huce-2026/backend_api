from datetime import date, datetime

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.models.user import User
from app.models.workout_session import WorkoutSession
from app.routers.dependencies import get_current_user
from app.schemas.care import (
    PatientProfileResponse,
    PatientProfileUpdate,
    PatientReport,
    PatientSummary,
    PlanItem,
    PrescriptionCreate,
    PrescriptionResponse,
    PrescriptionUpdate,
)
from app.schemas.workout_session import WorkoutSessionResponse
from app.services import (
    patient_service,
    prescription_service,
    report_service,
    workout_session_service,
)

router = APIRouter(prefix="/api", tags=["Care"])


@router.get("/patients", response_model=list[PatientSummary])
def list_patients(
    search: str | None = None,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> list[PatientSummary]:
    return patient_service.list_patients(
        db, actor, search=search, skip=skip, limit=limit
    )


@router.get("/patients/{patient_id}/profile", response_model=PatientProfileResponse)
def get_patient_profile(
    patient_id: int,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> PatientProfileResponse:
    patient_service.ensure_patient_access(db, patient_id, actor)
    return patient_service.profile_response(
        db, patient_id, patient_service.get_profile(db, patient_id)
    )


@router.patch("/patients/{patient_id}/profile", response_model=PatientProfileResponse)
def update_patient_profile(
    patient_id: int,
    payload: PatientProfileUpdate,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> PatientProfileResponse:
    return patient_service.update_profile(db, patient_id, actor, payload)


@router.post(
    "/prescriptions",
    response_model=PrescriptionResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_prescription(
    payload: PrescriptionCreate,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> PrescriptionResponse:
    return prescription_service.create_prescription(db, actor, payload)


@router.patch("/prescriptions/{prescription_id}", response_model=PrescriptionResponse)
def update_prescription(
    prescription_id: int,
    payload: PrescriptionUpdate,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> PrescriptionResponse:
    return prescription_service.update_prescription(db, prescription_id, actor, payload)


@router.get(
    "/patients/{patient_id}/prescriptions", response_model=list[PrescriptionResponse]
)
def list_patient_prescriptions(
    patient_id: int,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> list[PrescriptionResponse]:
    return prescription_service.list_prescriptions(db, patient_id, actor)


@router.get("/prescriptions/me/today", response_model=list[PlanItem])
def get_my_plan(
    day: date | None = None,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> list[PlanItem]:
    patient_service.get_patient(db, actor.id)
    return prescription_service.daily_plan(
        db, actor.id, day or datetime.now(prescription_service.LOCAL_TZ).date()
    )


@router.get(
    "/patients/{patient_id}/sessions", response_model=list[WorkoutSessionResponse]
)
def list_patient_sessions(
    patient_id: int,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> list[WorkoutSession]:
    patient_service.ensure_patient_access(db, patient_id, actor, clinician=True)
    return workout_session_service.list_user_sessions(
        db, user_id=patient_id, skip=skip, limit=limit
    )


@router.get("/patients/{patient_id}/report", response_model=PatientReport)
def get_patient_report(
    patient_id: int,
    from_date: date = Query(alias="from"),
    to_date: date = Query(alias="to"),
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> PatientReport:
    return report_service.patient_report(db, patient_id, actor, from_date, to_date)
