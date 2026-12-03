import logging
import mimetypes
import uuid
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, File, Query, UploadFile, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.exceptions import BadRequestError, NotFoundError
from app.db.database import get_db
from app.models.exercise import Exercise
from app.models.user import User
from app.routers.dependencies import (
    get_current_user,
    get_storage_service,
    require_admin,
)
from app.schemas.exercise import ExerciseCreate, ExerciseResponse, ExerciseUpdate
from app.services import exercise_service
from app.services.storage_service import (
    LocalStorageService,
    S3StorageService,
    StorageService,
)

router = APIRouter(prefix="/api/exercises", tags=["Exercises"])
logger = logging.getLogger(__name__)

ALLOWED_GUIDE_MEDIA = {
    "image": {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".webp": "image/webp",
    },
    "video": {
        ".mp4": "video/mp4",
        ".webm": "video/webm",
        ".mov": "video/quicktime",
        ".avi": "video/x-msvideo",
        ".mkv": "video/x-matroska",
    },
}
UPLOAD_CHUNK_SIZE = 1024 * 1024
MAX_GUIDE_IMAGE_SIZE_BYTES = 10 * 1024 * 1024


async def _save_temp_guide_media(
    upload: UploadFile,
    *,
    kind: Literal["image", "video"],
) -> tuple[Path, str, str]:
    suffix = Path(upload.filename or "").suffix.lower()
    expected_content_type = ALLOWED_GUIDE_MEDIA[kind].get(suffix)
    if expected_content_type is None:
        await upload.close()
        allowed = ", ".join(sorted(ALLOWED_GUIDE_MEDIA[kind]))
        raise BadRequestError(f"Unsupported {kind} format. Allowed: {allowed}")

    uploaded_content_type = (upload.content_type or "").split(";")[0].lower()
    if uploaded_content_type not in (
        "",
        "application/octet-stream",
        expected_content_type,
    ):
        await upload.close()
        raise BadRequestError(
            f"Uploaded {kind} content type does not match its file extension."
        )

    tmp_dir = settings.resolved_upload_dir / "_tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    filename = f"{uuid.uuid4().hex}{suffix}"
    temp_path = tmp_dir / filename
    max_bytes = (
        MAX_GUIDE_IMAGE_SIZE_BYTES
        if kind == "image"
        else settings.MAX_VIDEO_SIZE_MB * 1024 * 1024
    )
    max_size_label = "10 MB" if kind == "image" else f"{settings.MAX_VIDEO_SIZE_MB} MB"
    written_bytes = 0

    try:
        with temp_path.open("wb") as out_file:
            while chunk := await upload.read(UPLOAD_CHUNK_SIZE):
                written_bytes += len(chunk)
                if written_bytes > max_bytes:
                    raise BadRequestError(
                        f"Uploaded {kind} exceeds maximum allowed size of {max_size_label}."
                    )
                out_file.write(chunk)
    except Exception:
        temp_path.unlink(missing_ok=True)
        raise
    finally:
        await upload.close()

    if written_bytes == 0:
        temp_path.unlink(missing_ok=True)
        raise BadRequestError(f"Uploaded {kind} file is empty.")

    return temp_path, filename, expected_content_type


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


@router.get("/{exercise_id}/media/{kind}", name="get_exercise_media")
def get_exercise_media(
    exercise_id: int,
    kind: Literal["image", "video"],
    db: Session = Depends(get_db),
    storage: StorageService = Depends(get_storage_service),
):
    """Serve public exercise guidance media; only admins can upload it."""
    exercise = exercise_service.get_exercise(db, exercise_id)
    object_key = (
        exercise.guide_image_key if kind == "image" else exercise.guide_video_key
    )
    if object_key is None:
        raise NotFoundError(f"Exercise {exercise_id} has no guide {kind}.")

    if isinstance(storage, S3StorageService):
        url, _ = storage.get_object_url(object_key)
        return RedirectResponse(url)
    if isinstance(storage, LocalStorageService):
        path = storage.resolve_local_path(object_key)
        media_type = mimetypes.guess_type(object_key)[0]
        return FileResponse(
            path,
            media_type=media_type,
            content_disposition_type="inline",
        )
    raise RuntimeError(f"Unsupported storage service '{storage.backend_name}'.")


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


@router.post(
    "/{exercise_id}/media",
    response_model=ExerciseResponse,
    status_code=status.HTTP_200_OK,
)
async def upload_exercise_media(
    exercise_id: int,
    image: UploadFile | None = File(default=None),
    video: UploadFile | None = File(default=None),
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
    storage: StorageService = Depends(get_storage_service),
) -> Exercise:
    if image is None and video is None:
        raise BadRequestError("Upload at least one guide image or video.")

    exercise = exercise_service.get_exercise(db, exercise_id)
    old_keys = {
        "image": exercise.guide_image_key,
        "video": exercise.guide_video_key,
    }
    uploads: tuple[
        tuple[Literal["image", "video"], UploadFile | None], ...
    ] = (("image", image), ("video", video))
    updated_keys: dict[str, str] = {}
    stored_keys: list[str] = []

    try:
        for kind, upload in uploads:
            if upload is None:
                continue
            temp_path, filename, content_type = await _save_temp_guide_media(
                upload,
                kind=kind,
            )
            object_key = f"exercise-guides/{exercise_id}/{kind}/{filename}"
            try:
                stored_key, _, _ = await run_in_threadpool(
                    storage.save_from_temp,
                    temp_path,
                    object_key,
                    content_type=content_type,
                )
            finally:
                temp_path.unlink(missing_ok=True)
            updated_keys[f"guide_{kind}_key"] = stored_key
            stored_keys.append(stored_key)

        updated_exercise = exercise_service.update_guide_media(
            db,
            exercise_id,
            updated_keys,
        )
    except Exception:
        for stored_key in stored_keys:
            try:
                await run_in_threadpool(storage.delete_object, stored_key)
            except Exception:
                logger.warning(
                    "Failed cleaning up exercise guide media '%s'.",
                    stored_key,
                    exc_info=True,
                )
        raise

    for kind, upload in uploads:
        if upload is None:
            continue
        old_key = old_keys[kind]
        if old_key is not None and old_key != updated_keys[f"guide_{kind}_key"]:
            try:
                await run_in_threadpool(storage.delete_object, old_key)
            except Exception:
                logger.warning(
                    "Failed deleting replaced exercise guide media '%s'.",
                    old_key,
                    exc_info=True,
                )

    return updated_exercise

