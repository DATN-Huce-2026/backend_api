from __future__ import annotations

import logging
import shutil
import threading
from abc import ABC, abstractmethod
from pathlib import Path

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from app.core.config import BASE_DIR, settings
from app.core.exceptions import NotFoundError, ServiceUnavailableError

logger = logging.getLogger(__name__)


class StorageService(ABC):
    backend_name: str

    @abstractmethod
    def ensure_ready(self) -> None:
        """Khởi tạo hoặc kiểm tra bucket/thư mục lưu trữ."""

    @abstractmethod
    def save_from_temp(
        self,
        temp_path: Path,
        object_key: str,
        *,
        content_type: str | None = None,
    ) -> tuple[str, Path, bool]:
        """Lưu file từ temp_path.

        Trả về `(stored_key, local_path_for_ai, cleanup_after_ai)`.
        """

    @abstractmethod
    def delete_object(self, object_key: str) -> None:
        """Xóa object/file khi có lỗi phát sinh."""

    @abstractmethod
    def get_video_url(
        self,
        object_key: str,
        *,
        session_id: int,
        expires_in: int | None = None,
    ) -> tuple[str, int | None]:
        """Trả về `(url, expires_in_seconds)` để client xem lại video."""


class LocalStorageService(StorageService):
    backend_name = "local"

    def __init__(self, upload_dir: Path) -> None:
        self.upload_dir = upload_dir

    def ensure_ready(self) -> None:
        self.upload_dir.mkdir(parents=True, exist_ok=True)

    def save_from_temp(
        self,
        temp_path: Path,
        object_key: str,
        *,
        content_type: str | None = None,  # noqa: ARG002
    ) -> tuple[str, Path, bool]:
        self.ensure_ready()
        filename = Path(object_key).name
        target_path = self.upload_dir / filename
        shutil.move(str(temp_path), str(target_path))
        relative_key = f"{settings.UPLOAD_DIR.rstrip('/')}/{filename}"
        return relative_key, target_path, False

    def delete_object(self, object_key: str) -> None:
        target = self.resolve_local_path(object_key)
        target.unlink(missing_ok=True)

    def resolve_local_path(self, object_key: str) -> Path:
        raw = Path(object_key)
        candidate = raw if raw.is_absolute() else (BASE_DIR / raw).resolve()
        if not candidate.is_file():
            # Fallback to upload_dir/<basename>
            alt = (self.upload_dir / raw.name).resolve()
            if alt.is_file():
                return alt
            raise NotFoundError("Video file not found on local storage.")
        return candidate

    def get_video_url(
        self,
        object_key: str,
        *,
        session_id: int,
        expires_in: int | None = None,  # noqa: ARG002
    ) -> tuple[str, int | None]:
        self.resolve_local_path(object_key)
        return f"/api/sessions/{session_id}/video", None


class S3StorageService(StorageService):
    backend_name = "s3"

    def __init__(
        self,
        *,
        endpoint_url: str,
        public_endpoint_url: str | None,
        access_key: str,
        secret_key: str,
        bucket_name: str,
        region_name: str,
        default_expire_seconds: int,
    ) -> None:
        self.endpoint_url = endpoint_url
        self.public_endpoint_url = (
            public_endpoint_url.strip() if public_endpoint_url and public_endpoint_url.strip() else endpoint_url
        )
        self.bucket_name = bucket_name
        self.default_expire_seconds = default_expire_seconds
        self._bucket_checked = False
        self._lock = threading.Lock()

        s3_config = Config(
            signature_version="s3v4",
            s3={"addressing_style": "path"},
        )
        self._client = boto3.client(
            "s3",
            endpoint_url=self.endpoint_url,
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
            region_name=region_name,
            config=s3_config,
        )
        self._signing_client = (
            self._client
            if self.public_endpoint_url == self.endpoint_url
            else boto3.client(
                "s3",
                endpoint_url=self.public_endpoint_url,
                aws_access_key_id=access_key,
                aws_secret_access_key=secret_key,
                region_name=region_name,
                config=s3_config,
            )
        )

    def ensure_ready(self) -> None:
        if self._bucket_checked:
            return
        with self._lock:
            if self._bucket_checked:
                return
            try:
                self._client.head_bucket(Bucket=self.bucket_name)
                self._bucket_checked = True
            except ClientError as exc:
                error_code = str(exc.response.get("Error", {}).get("Code", ""))
                if error_code in ("404", "NoSuchBucket", "NotFound"):
                    self._client.create_bucket(Bucket=self.bucket_name)
                    self._bucket_checked = True
                    logger.info("Created S3/MinIO bucket '%s'.", self.bucket_name)
                else:
                    raise ServiceUnavailableError(
                        f"Cannot access S3/MinIO bucket '{self.bucket_name}': {exc}"
                    ) from exc
            except BotoCoreError as exc:
                raise ServiceUnavailableError(
                    f"Cannot connect to S3/MinIO at '{self.endpoint_url}': {exc}"
                ) from exc

    def save_from_temp(
        self,
        temp_path: Path,
        object_key: str,
        *,
        content_type: str | None = None,
    ) -> tuple[str, Path, bool]:
        self.ensure_ready()
        extra_args = {"ContentType": content_type} if content_type else None
        try:
            self._client.upload_file(
                str(temp_path),
                self.bucket_name,
                object_key,
                ExtraArgs=extra_args,
            )
        except (BotoCoreError, ClientError) as exc:
            raise ServiceUnavailableError(f"Failed to upload media to S3/MinIO: {exc}") from exc
        return object_key, temp_path, True

    def delete_object(self, object_key: str) -> None:
        try:
            self._client.delete_object(Bucket=self.bucket_name, Key=object_key)
        except (BotoCoreError, ClientError):
            logger.warning("Failed deleting S3 object '%s'", object_key, exc_info=True)

    def get_video_url(
        self,
        object_key: str,
        *,
        session_id: int,  # noqa: ARG002
        expires_in: int | None = None,
    ) -> tuple[str, int | None]:
        return self.get_object_url(object_key, expires_in=expires_in)

    def get_object_url(
        self,
        object_key: str,
        *,
        expires_in: int | None = None,
    ) -> tuple[str, int | None]:
        self.ensure_ready()
        ttl = expires_in or self.default_expire_seconds
        try:
            url = self._signing_client.generate_presigned_url(
                ClientMethod="get_object",
                Params={"Bucket": self.bucket_name, "Key": object_key},
                ExpiresIn=ttl,
            )
        except (BotoCoreError, ClientError) as exc:
            raise ServiceUnavailableError(
                f"Failed to generate presigned URL for media: {exc}"
            ) from exc
        return url, ttl


def init_storage_service() -> StorageService:
    backend = settings.STORAGE_BACKEND.strip().lower()
    if backend == "s3":
        service: StorageService = S3StorageService(
            endpoint_url=settings.S3_ENDPOINT_URL,
            public_endpoint_url=settings.S3_PUBLIC_ENDPOINT_URL,
            access_key=settings.S3_ACCESS_KEY,
            secret_key=settings.S3_SECRET_KEY,
            bucket_name=settings.S3_BUCKET_NAME,
            region_name=settings.S3_REGION,
            default_expire_seconds=settings.S3_PRESIGNED_EXPIRE_SECONDS,
        )
        try:
            service.ensure_ready()
            logger.info(
                "Initialized S3/MinIO storage at '%s' (bucket='%s').",
                settings.S3_ENDPOINT_URL,
                settings.S3_BUCKET_NAME,
            )
        except ServiceUnavailableError as exc:
            logger.warning("%s File upload/view will return 503 until MinIO/S3 is up.", exc.message)
        return service

    if backend == "local":
        local_service = LocalStorageService(settings.resolved_upload_dir)
        local_service.ensure_ready()
        return local_service

    raise ValueError(f"Unsupported STORAGE_BACKEND '{settings.STORAGE_BACKEND}'. Use 'local' or 's3'.")
