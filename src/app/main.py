import asyncio
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core.config import settings
from app.core.exceptions import AppError
from app.jobs.notification_jobs import notification_job_loop
from app.routers import auth, care, courses, exercises, notifications, sessions, users
from app.services.ai_service import init_ai_runtime
from app.services.storage_service import init_storage_service


@asynccontextmanager
async def lifespan(fastapi_app: FastAPI) -> AsyncGenerator[None, None]:
    fastapi_app.state.ai_runtime = init_ai_runtime()
    fastapi_app.state.storage_service = init_storage_service()
    job_task = (
        asyncio.create_task(
            notification_job_loop(settings.NOTIFICATION_JOB_INTERVAL_SECONDS)
        )
        if settings.NOTIFICATION_JOBS_ENABLED
        else None
    )
    yield
    if job_task is not None:
        job_task.cancel()
        with suppress(asyncio.CancelledError):
            await job_task


app = FastAPI(title=settings.APP_NAME, lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(AppError)
async def app_error_handler(_: Request, exc: AppError) -> JSONResponse:
    headers = {"WWW-Authenticate": "Bearer"} if exc.status_code == 401 else None
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.message},
        headers=headers,
    )


@app.get("/health", tags=["Health"])
def health_check() -> dict[str, str]:
    return {"status": "ok"}


app.include_router(auth.router)
app.include_router(users.router)
app.include_router(care.router)
app.include_router(courses.router)
app.include_router(exercises.router)
app.include_router(sessions.router)
app.include_router(notifications.router)
