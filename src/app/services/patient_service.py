from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.core.exceptions import BadRequestError, ForbiddenError, NotFoundError
from app.models.course import CourseStatus
from app.models.patient_profile import PatientProfile
from app.models.user import User, UserRole
from app.repositories import (
    course_repository,
    patient_profile_repository,
    prescription_repository,
    user_repository,
)
from app.schemas.care import (
    PatientProfileResponse,
    PatientProfileUpdate,
    PatientSummary,
)
from app.services import notification_service


def get_patient(db: Session, patient_id: int) -> User:
    patient = user_repository.get_by_id(db, patient_id)
    if patient is None or patient.role != UserRole.PATIENT:
        raise NotFoundError(f"Patient {patient_id} not found.")
    return patient


def get_profile(db: Session, patient_id: int) -> PatientProfile | None:
    return patient_profile_repository.get_by_patient_id(db, patient_id)


def ensure_patient_access(
    db: Session, patient_id: int, actor: User, *, clinician: bool = False
) -> User:
    patient = get_patient(db, patient_id)
    if actor.role == UserRole.ADMIN:
        return patient
    if not clinician and actor.id == patient_id:
        return patient
    profile = get_profile(db, patient_id)
    if actor.role == UserRole.DOCTOR and profile and profile.doctor_id == actor.id:
        return patient
    raise ForbiddenError("You are not assigned to this patient.")


def profile_response(
    db: Session, patient_id: int, profile: PatientProfile | None
) -> PatientProfileResponse:
    doctor = (
        user_repository.get_by_id(db, profile.doctor_id)
        if profile and profile.doctor_id
        else None
    )
    return PatientProfileResponse(
        patient_id=patient_id,
        doctor_id=profile.doctor_id if profile else None,
        doctor_full_name=doctor.full_name if doctor else None,
        diagnosis=profile.diagnosis if profile else None,
        injury_history=profile.injury_history if profile else None,
        treatment_goals=profile.treatment_goals if profile else None,
        safety_notes=profile.safety_notes if profile else None,
    )


def update_profile(
    db: Session, patient_id: int, actor: User, payload: PatientProfileUpdate
) -> PatientProfileResponse:
    ensure_patient_access(db, patient_id, actor, clinician=True)
    changes = payload.model_dump(exclude_unset=True)
    if "doctor_id" in changes:
        if actor.role != UserRole.ADMIN:
            raise ForbiddenError("Only an admin can assign a doctor.")
        doctor_id = changes["doctor_id"]
        if doctor_id is not None:
            doctor = user_repository.get_by_id(db, doctor_id)
            if doctor is None or doctor.role != UserRole.DOCTOR or not doctor.is_active:
                raise BadRequestError(
                    "Assigned doctor must be an active doctor account."
                )
    profile = get_profile(db, patient_id)
    if profile is None:
        profile = PatientProfile(patient_id=patient_id)
    for key, value in changes.items():
        setattr(profile, key, value)
    active_prescriptions = []
    cancelled_course = None
    if "doctor_id" in changes:
        active_prescriptions = prescription_repository.list_active_by_patient(
            db, patient_id
        )
        for prescription in active_prescriptions:
            if changes["doctor_id"] is None:
                prescription.is_active = False
            else:
                prescription.doctor_id = changes["doctor_id"]
        course = course_repository.get_active_for_patient(db, patient_id)
        if course is not None:
            if changes["doctor_id"] is None:
                course.status = CourseStatus.CANCELLED
                course.cancelled_at = datetime.now(UTC)
                cancelled_course = course
            else:
                course.doctor_id = changes["doctor_id"]
    patient_profile_repository.save(db, profile, prescriptions=active_prescriptions)
    if cancelled_course is not None:
        notification_service.notify_course_cancelled(db, cancelled_course)
    return profile_response(db, patient_id, profile)


def list_patients(
    db: Session, actor: User, *, search: str | None, skip: int, limit: int
) -> list[PatientSummary]:
    if actor.role not in (UserRole.ADMIN, UserRole.DOCTOR):
        raise ForbiddenError("Clinician privileges required.")
    rows = patient_profile_repository.list_patients(
        db,
        doctor_id=actor.id if actor.role == UserRole.DOCTOR else None,
        search=search,
        skip=skip,
        limit=limit,
    )
    return [
        PatientSummary(user=user, doctor_id=profile.doctor_id if profile else None)
        for user, profile in rows
    ]
