from __future__ import annotations

import uuid
from pathlib import Path
from typing import Literal

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    Query,
    UploadFile,
    status,
)
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.exceptions import BadRequestError
from app.db.database import get_db
from app.models.user import User
from app.models.workout_session import SessionMode, SessionStatus, WorkoutSession
from app.routers.dependencies import (
    get_ai_runtime,
    get_current_user,
    get_storage_service,
    require_admin,
    require_clinician,
)
from app.schemas.workout_session import (
    AttemptSkeletonRequest,
    AttemptSubmitResponse,
    ReviewQueueItem,
    SessionCreateRequest,
    SessionNotesUpdate,
    SessionReviewRequest,
    SessionVideoUrlResponse,
    WorkoutSessionDetailResponse,
    WorkoutSessionResponse,
)
from app.services import ai_service, workout_session_service
from app.services.storage_service import LocalStorageService, StorageService

router = APIRouter(prefix="/api/sessions", tags=["Workout Sessions"])

ALLOWED_VIDEO_EXTENSIONS = {".mp4", ".webm", ".avi", ".mov", ".mkv"}
UPLOAD_CHUNK_SIZE = 1024 * 1024  # 1 MB


async def _save_temp_video(upload: UploadFile) -> tuple[Path, str, str | None]:
    suffix = Path(upload.filename or "").suffix.lower()
    if suffix not in ALLOWED_VIDEO_EXTENSIONS:
        raise BadRequestError(
            f"Unsupported video format '{suffix}'. Allowed: {', '.join(sorted(ALLOWED_VIDEO_EXTENSIONS))}"
        )

    tmp_dir = settings.resolved_upload_dir / "_tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    filename = f"{uuid.uuid4().hex}{suffix}"
    temp_path = tmp_dir / filename
    content_type = upload.content_type

    max_bytes = settings.MAX_VIDEO_SIZE_MB * 1024 * 1024
    written_bytes = 0
    try:
        with temp_path.open("wb") as out_file:
            while chunk := await upload.read(UPLOAD_CHUNK_SIZE):
                written_bytes += len(chunk)
                if written_bytes > max_bytes:
                    raise BadRequestError(
                        f"Video exceeds maximum allowed size of {settings.MAX_VIDEO_SIZE_MB} MB."
                    )
                out_file.write(chunk)
    except Exception:
        temp_path.unlink(missing_ok=True)
        raise
    finally:
        await upload.close()

    if written_bytes == 0:
        temp_path.unlink(missing_ok=True)
        raise BadRequestError("Uploaded video file is empty.")

    return temp_path, filename, content_type


@router.post(
    "", response_model=WorkoutSessionResponse, status_code=status.HTTP_201_CREATED
)
def create_realtime_session(
    payload: SessionCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> WorkoutSession:
    return workout_session_service.create_realtime_session(
        db,
        current_user=current_user,
        expected_exercise_code=payload.expected_exercise_code,
        prescription_id=payload.prescription_id,
    )


@router.post("/{session_id}/attempts", response_model=AttemptSubmitResponse)
async def submit_skeleton_attempt(
    session_id: int,
    payload: AttemptSkeletonRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    runtime: ai_service.AIRuntime = Depends(get_ai_runtime),
) -> AttemptSubmitResponse:
    session, attempt_index, expected_code, pass_score = (
        workout_session_service.get_session_for_attempt(
            db,
            session_id=session_id,
            current_user=current_user,
            override_expected_code=payload.expected_exercise_code,
        )
    )
    result = await run_in_threadpool(
        ai_service.assess_skeleton,
        runtime,
        timestamps=payload.timestamps,
        landmarks=payload.landmarks,
        expected_exercise=expected_code,
        pass_score=pass_score,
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
    prescription_id: int | None = Form(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    runtime: ai_service.AIRuntime = Depends(get_ai_runtime),
    storage: StorageService = Depends(get_storage_service),
) -> WorkoutSession:
    # Fail fast before writing large uploads if model checkpoint is missing
    runtime.ensure_loaded()
    ai_service.ensure_video_dependencies()
    temp_path, filename, content_type = await _save_temp_video(file)
    object_key = f"videos/user_{current_user.id}/{filename}"

    try:
        stored_key, ai_video_path, cleanup_after_ai = await run_in_threadpool(
            storage.save_from_temp,
            temp_path,
            object_key,
            content_type=content_type,
        )
    except Exception:
        temp_path.unlink(missing_ok=True)
        raise

    try:
        session = workout_session_service.create_offline_video_session(
            db,
            current_user=current_user,
            video_url=stored_key,
            expected_exercise_code=expected_exercise_code,
            prescription_id=prescription_id,
        )
    except Exception:
        if cleanup_after_ai:
            ai_video_path.unlink(missing_ok=True)
        storage.delete_object(stored_key)
        raise

    background_tasks.add_task(
        workout_session_service.process_video_session_background,
        session_id=session.id,
        video_path=ai_video_path,
        expected_exercise_code=session.expected_exercise_code,
        runtime=runtime,
        cleanup_video_file=cleanup_after_ai,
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


@router.get("/reviews", response_model=list[ReviewQueueItem])
def list_review_queue(
    review_status: Literal["pending", "reviewed"] = "pending",
    patient_id: int | None = None,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    actor: User = Depends(require_clinician),
) -> list[ReviewQueueItem]:
    return workout_session_service.list_review_queue(
        db,
        actor=actor,
        reviewed=review_status == "reviewed",
        patient_id=patient_id,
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


@router.get("/{session_id}/video-url", response_model=SessionVideoUrlResponse)
def get_session_video_url(
    session_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    storage: StorageService = Depends(get_storage_service),
) -> SessionVideoUrlResponse:
    object_key = workout_session_service.get_session_video_object_key(
        db,
        session_id=session_id,
        current_user=current_user,
    )
    url, expires_in = storage.get_video_url(object_key, session_id=session_id)
    return SessionVideoUrlResponse(
        video_url=url,
        expires_in=expires_in,
        storage_backend=storage.backend_name,
    )


@router.get("/{session_id}/video", response_model=None)
def stream_session_video(
    session_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    storage: StorageService = Depends(get_storage_service),
) -> FileResponse | RedirectResponse:
    object_key = workout_session_service.get_session_video_object_key(
        db,
        session_id=session_id,
        current_user=current_user,
    )
    if isinstance(storage, LocalStorageService):
        file_path = storage.resolve_local_path(object_key)
        return FileResponse(path=file_path)

    presigned_url, _ = storage.get_video_url(object_key, session_id=session_id)
    return RedirectResponse(
        url=presigned_url, status_code=status.HTTP_307_TEMPORARY_REDIRECT
    )


@router.patch("/{session_id}/notes", response_model=WorkoutSessionResponse)
def update_session_notes(
    session_id: int,
    payload: SessionNotesUpdate,
    db: Session = Depends(get_db),
    actor: User = Depends(require_clinician),
) -> WorkoutSession:
    return workout_session_service.update_session_notes(
        db,
        session_id=session_id,
        notes=payload.notes,
        actor=actor,
    )


@router.put("/{session_id}/review", response_model=WorkoutSessionResponse)
def review_session(
    session_id: int,
    payload: SessionReviewRequest,
    db: Session = Depends(get_db),
    actor: User = Depends(require_clinician),
) -> WorkoutSession:
    return workout_session_service.review_session(
        db,
        session_id=session_id,
        result=payload.result,
        comment=payload.comment,
        actor=actor,
    )
