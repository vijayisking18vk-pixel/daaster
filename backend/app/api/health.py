"""Health check endpoint."""

from datetime import datetime, timezone
from pathlib import Path
import psutil
from fastapi import APIRouter
from pydantic import BaseModel

from app.core.config import settings
from app.core.database import get_db_path
from app.core.progress import get_progress
from app.services.ffprobe import find_binary

router = APIRouter(tags=["health"])


class MemoryInfo(BaseModel):
    total_gb: float
    available_gb: float
    used_percent: float


class ToolsInfo(BaseModel):
    ffmpeg_installed: bool
    ffprobe_installed: bool
    ffmpeg_path: str | None = None
    ffprobe_path: str | None = None


class ConfigStatus(BaseModel):
    gemini_configured: bool
    youtube_configured: bool
    supabase_configured: bool
    database_mode: str


class HealthResponse(BaseModel):
    status: str
    service: str
    timestamp: str
    memory: MemoryInfo
    tools: ToolsInfo
    config: ConfigStatus
    directories_ready: bool


@router.get("/health", response_model=HealthResponse)
def get_health() -> HealthResponse:
    """Return real system, tool, database, and configuration health status."""
    vm = psutil.virtual_memory()
    ffmpeg_path = find_binary("ffmpeg")
    ffprobe_path = find_binary("ffprobe")

    supabase_configured = bool(
        settings.SUPABASE_URL.strip() and settings.SUPABASE_SECRET_KEY.strip()
    )

    dirs_ready = all(
        Path(p).exists()
        for p in (
            settings.DAASTER_DATA_DIR,
            settings.DAASTER_OUTPUT_DIR,
            settings.DAASTER_MEDIA_DIR,
            settings.DAASTER_MUSIC_DIR,
        )
    ) and get_db_path().exists()

    return HealthResponse(
        status="ok",
        service="DAASTER Backend",
        timestamp=datetime.now(timezone.utc).isoformat(),
        memory=MemoryInfo(
            total_gb=round(vm.total / (1024**3), 2),
            available_gb=round(vm.available / (1024**3), 2),
            used_percent=vm.percent,
        ),
        tools=ToolsInfo(
            ffmpeg_installed=ffmpeg_path is not None,
            ffprobe_installed=ffprobe_path is not None,
            ffmpeg_path=ffmpeg_path,
            ffprobe_path=ffprobe_path,
        ),
        config=ConfigStatus(
            gemini_configured=bool(settings.GEMINI_API_KEY.strip()),
            youtube_configured=bool(settings.YOUTUBE_API_KEY.strip()),
            supabase_configured=supabase_configured,
            database_mode="supabase" if supabase_configured else "sqlite_fallback",
        ),
        directories_ready=dirs_ready,
    )


@router.get("/progress/{task_id}")
def read_task_progress(task_id: str):
    """Return live progress for a running transcription, analysis, or render task."""
    return get_progress(task_id)
