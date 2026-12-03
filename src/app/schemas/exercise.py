from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ExerciseCreate(BaseModel):
    code: str = Field(min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$")
    name: str = Field(min_length=1, max_length=150)
    description: str | None = None
    guide_url: str | None = Field(default=None, max_length=500)
    common_errors: dict[str, str] = Field(default_factory=dict)


class ExerciseUpdate(BaseModel):
    code: str | None = Field(
        default=None, min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$"
    )
    name: str | None = Field(default=None, min_length=1, max_length=150)
    description: str | None = None
    guide_url: str | None = Field(default=None, max_length=500)
    common_errors: dict[str, str] | None = None


class ExerciseResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    description: str | None
    guide_url: str | None
    common_errors: dict[str, str]
    created_at: datetime
    guide_image_url: str | None = None
    guide_video_url: str | None = None
