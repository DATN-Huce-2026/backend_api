from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, Query, UploadFile, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.exceptions import BadRequestError
from app.db.database import get_db
from app.models.user import User
from app.models.workout_session import SessionMode, SessionStatus, WorkoutSession
from app.routers.dependencies import get_ai_runtime, get_current_user, require_admin
from app.schemas.workout_session import (
    AttemptSkeletonRequest,
    AttemptSubmitResponse,
    SessionCreateRequest,
    SessionNotesUpdate,
    WorkoutSessionDetailResponse,
    WorkoutSessionResponse,
)
from app.services import ai_service, workout_session_service

router = APIRouter(prefix="/api/sessions", tags=["Workout Sessions"])

ALLOWED_VIDEO_EXTENSIONS = {".mp4", ".webm", ".avi", ".mov", ".mkv"}
UPLOAD_CHUNK_SIZE = 1024 * 1024  # 1 MB


async def _save_uploaded_video(upload: UploadFile) -> tuple[Path, str]:
    suffix = Path(upload.filename or "").suffix.lower()
    if suffix not in ALLOWED_VIDEO_EXTENSIONS:
        raise BadRequestError(
            f"Unsupported video format '{suffix}'. Allowed: {', '.join(sorted(ALLOWED_VIDEO_EXTENSIONS))}"
        )

    upload_dir = settings.resolved_upload_dir
    upload_dir.mkdir(parents=True, exist_ok=True)
    filename = f"{uuid.uuid4().hex}{suffix}"
    target_path = upload_dir / filename

    max_bytes = settings.MAX_VIDEO_SIZE_MB * 1024 * 1024
    written_bytes = 0
    try:
        with target_path.open("wb") as out_file:
            while chunk := await upload.read(UPLOAD_CHUNK_SIZE):
                written_bytes += len(chunk)
                if written_bytes > max_bytes:
                    raise BadRequestError(
                        f"Video exceeds maximum allowed size of {settings.MAX_VIDEO_SIZE_MB} MB."
                    )
                out_file.write(chunk)
    except Exception:
        if target_path.exists():
            target_path.unlink(missing_ok=True)
        raise
    finally:
        await upload.close()

    if written_bytes == 0:
        target_path.unlink(missing_ok=True)
        raise BadRequestError("Uploaded video file is empty.")

    relative_url = f"{settings.UPLOAD_DIR.rstrip('/')}/{filename}"
    return target_path, relative_url


@router.post("", response_model=WorkoutSessionResponse, status_code=status.HTTP_201_CREATED)
def create_realtime_session(
    payload: SessionCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> WorkoutSession:
    return workout_session_service.create_realtime_session(
        db,
        current_user=current_user,
        expected_exercise_code=payload.expected_exercise_code,
    )


@router.post("/{session_id}/attempts", response_model=AttemptSubmitResponse)
async def submit_skeleton_attempt(
    session_id: int,
    payload: AttemptSkeletonRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    runtime: ai_service.AIRuntime = Depends(get_ai_runtime),
) -> AttemptSubmitResponse:
    session, attempt_index, expected_code = workout_session_service.get_session_for_attempt(
        db,
        session_id=session_id,
        current_user=current_user,
        override_expected_code=payload.expected_exercise_code,
    )
    result = await run_in_threadpool(
        ai_service.assess_skeleton,
        runtime,
        timestamps=payload.timestamps,
        landmarks=payload.landmarks,
        expected_exercise=expected_code,
    )
    attempt, updated_session = workout_session_service.record_attempt_result(
        db,
        session=session,
        attempt_index=attempt_index,
        result=result,
    )
    return AttemptSubmitResponse(attempt=attempt, session=updated_session)


@router.post("/{session_id}/complete", response_model=WorkoutSessionDetailResponse)
def complete_realtime_session(
    session_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> WorkoutSession:
    return workout_session_service.complete_realtime_session(
        db,
        session_id=session_id,
        current_user=current_user,
    )


@router.post(
    "/video",
    response_model=WorkoutSessionResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def upload_offline_video(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    expected_exercise_code: str | None = Form(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    runtime: ai_service.AIRuntime = Depends(get_ai_runtime),
) -> WorkoutSession:
    # Fail fast before writing large uploads if model checkpoint is missing
    runtime.ensure_loaded()
    video_path, video_url = await _save_uploaded_video(file)
    try:
        session = workout_session_service.create_offline_video_session(
            db,
            current_user=current_user,
            video_url=video_url,
            expected_exercise_code=expected_exercise_code,
        )
    except Exception:
        video_path.unlink(missing_ok=True)
        raise

    background_tasks.add_task(
        workout_session_service.process_video_session_background,
        session_id=session.id,
        video_path=video_path,
        expected_exercise_code=session.expected_exercise_code,
        runtime=runtime,
    )
    return session


@router.get("/me", response_model=list[WorkoutSessionResponse])
def list_my_sessions(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    exercise_code: str | None = None,
    mode: SessionMode | None = None,
    session_status: SessionStatus | None = Query(default=None, alias="status"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[WorkoutSession]:
    return workout_session_service.list_user_sessions(
        db,
        user_id=current_user.id,
        exercise_code=exercise_code,
        mode=mode,
        status=session_status,
        skip=skip,
        limit=limit,
    )


@router.get("", response_model=list[WorkoutSessionResponse])
def list_all_sessions(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    user_id: int | None = None,
    exercise_code: str | None = None,
    mode: SessionMode | None = None,
    session_status: SessionStatus | None = Query(default=None, alias="status"),
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> list[WorkoutSession]:
    return workout_session_service.list_user_sessions(
        db,
        user_id=user_id,
        exercise_code=exercise_code,
        mode=mode,
        status=session_status,
        skip=skip,
        limit=limit,
    )


@router.get("/{session_id}", response_model=WorkoutSessionDetailResponse)
def get_session_detail(
    session_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> WorkoutSession:
    return workout_session_service.get_session_detail(
        db,
        session_id=session_id,
        current_user=current_user,
    )


@router.patch("/{session_id}/notes", response_model=WorkoutSessionResponse)
def update_session_notes(
    session_id: int,
    payload: SessionNotesUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> WorkoutSession:
    return workout_session_service.update_session_notes(
        db,
        session_id=session_id,
        notes=payload.notes,
    )

