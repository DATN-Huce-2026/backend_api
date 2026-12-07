from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    APP_NAME: str
    APP_PORT: int

    DATABASE_URL: str

    JWT_SECRET_KEY: str
    JWT_ALGORITHM: str
    ACCESS_TOKEN_EXPIRE_MINUTES: int
    REFRESH_TOKEN_EXPIRE_DAYS: int = 30

    ADMIN_USERNAME: str
    ADMIN_PASSWORD: str
    ADMIN_FULL_NAME: str

    CORS_ORIGINS: list[str]

    # AI Model & Video Upload
    AI_MODEL_PATH: str
    AI_PASS_SCORE: float
    AI_MIN_ERROR_CONFIDENCE: float
    AI_QUALITY_WEIGHT: float
    AI_SCORING_MODE: str
    AI_MIN_VISIBILITY: float
    AI_CAMERA_PITCH_DEG: float
    UPLOAD_DIR: str
    MAX_VIDEO_SIZE_MB: int

    # Object Storage (local | s3)
    STORAGE_BACKEND: str
    S3_ENDPOINT_URL: str
    S3_PUBLIC_ENDPOINT_URL: str | None
    S3_ACCESS_KEY: str
    S3_SECRET_KEY: str
    S3_BUCKET_NAME: str
    S3_REGION: str
    S3_PRESIGNED_EXPIRE_SECONDS: int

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

