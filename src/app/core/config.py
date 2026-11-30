from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    """Application settings loaded from environment variables or root .env."""

    APP_NAME: str
    APP_PORT: int

    DATABASE_URL: str

    JWT_SECRET_KEY: str
    JWT_ALGORITHM: str
    ACCESS_TOKEN_EXPIRE_MINUTES: int

    ADMIN_USERNAME: str
    ADMIN_PASSWORD: str
    ADMIN_FULL_NAME: str

    CORS_ORIGINS: list[str]

    # AI Model & Video Upload
    AI_MODEL_PATH: str = "../physiotherapy_multi_task_learning/artifacts/Model v11/best_model.pt"
    AI_PASS_SCORE: float = 40.0
    AI_MIN_ERROR_CONFIDENCE: float = 0.40
    AI_QUALITY_WEIGHT: float = 0.3
    AI_SCORING_MODE: str = "penalty"
    AI_MIN_VISIBILITY: float = 0.5
    AI_CAMERA_PITCH_DEG: float = 8.0
    UPLOAD_DIR: str = "uploads/videos"
    MAX_VIDEO_SIZE_MB: int = 100

    # Object Storage (local | s3)
    STORAGE_BACKEND: str = "local"
    S3_ENDPOINT_URL: str = "http://localhost:9000"
    S3_PUBLIC_ENDPOINT_URL: str | None = None
    S3_ACCESS_KEY: str = "admin"
    S3_SECRET_KEY: str = "admin123"
    S3_BUCKET_NAME: str = "physio-videos"
    S3_REGION: str = "us-east-1"
    S3_PRESIGNED_EXPIRE_SECONDS: int = 900

    @property
    def resolved_model_path(self) -> Path:
        path = Path(self.AI_MODEL_PATH)
        return (path if path.is_absolute() else BASE_DIR / path).resolve()

    @property
    def resolved_upload_dir(self) -> Path:
        path = Path(self.UPLOAD_DIR)
        return (path if path.is_absolute() else BASE_DIR / path).resolve()

    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()

