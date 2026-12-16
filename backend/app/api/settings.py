"""Settings and overview endpoints."""

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.core.config import settings
from app.core.database import get_db
from app.services.gemini_ai import test_gemini_connection

router = APIRouter(tags=["settings"])


class SettingsResponse(BaseModel):
    gemini_configured: bool
    youtube_configured: bool
    supabase_configured: bool
    gemini_model: str
    transcription_model: str
    transcription_device: str
    transcription_compute_type: str
    clip_duration: int
    daily_target: int
    max_concurrent_jobs: int
    data_dir: str
    output_dir: str
    media_dir: str
    music_dir: str


class SettingsUpdateRequest(BaseModel):
    gemini_model: str | None = None
    transcription_model: str | None = Field(default=None, pattern="^(base|small)$")
    clip_duration: int | None = Field(default=None, ge=15, le=60)
    daily_target: int | None = Field(default=None, ge=1, le=10)


class OverviewResponse(BaseModel):
    discovered_candidates: int
    approved_sources: int
    videos_analysed: int
    clips_generated: int
    daily_production_count: int
    daily_target: int
    queued_jobs: int
    failed_jobs: int


@router.get("/settings", response_model=SettingsResponse)
def get_settings() -> SettingsResponse:
    """Return non-secret application settings and API configuration flags."""
    return SettingsResponse(
        gemini_configured=bool(settings.GEMINI_API_KEY.strip()),
        youtube_configured=bool(settings.YOUTUBE_API_KEY.strip()),
        supabase_configured=bool(
            settings.SUPABASE_URL.strip() and settings.SUPABASE_SECRET_KEY.strip()
        ),
        gemini_model=settings.GEMINI_MODEL,
        transcription_model=settings.TRANSCRIPTION_MODEL,
        transcription_device=settings.TRANSCRIPTION_DEVICE,
        transcription_compute_type=settings.TRANSCRIPTION_COMPUTE_TYPE,
        clip_duration=settings.CLIP_DURATION,
        daily_target=settings.DAILY_TARGET,
        max_concurrent_jobs=settings.MAX_CONCURRENT_JOBS,
        data_dir=settings.DAASTER_DATA_DIR,
        output_dir=settings.DAASTER_OUTPUT_DIR,
        media_dir=settings.DAASTER_MEDIA_DIR,
        music_dir=settings.DAASTER_MUSIC_DIR,
    )


@router.post("/settings", response_model=SettingsResponse)
def update_settings(payload: SettingsUpdateRequest) -> SettingsResponse:
    """Update mutable runtime settings in memory for the active session."""
    if payload.gemini_model is not None:
        settings.GEMINI_MODEL = payload.gemini_model
    if payload.transcription_model is not None:
        settings.TRANSCRIPTION_MODEL = payload.transcription_model
    if payload.clip_duration is not None:
        settings.CLIP_DURATION = payload.clip_duration
    if payload.daily_target is not None:
        settings.DAILY_TARGET = payload.daily_target
    return get_settings()


@router.post("/settings/test-gemini")
def test_gemini():
    """Test live Google Gemini API connectivity and return token usage."""
    return test_gemini_connection()


@router.get("/overview", response_model=OverviewResponse)
def get_overview() -> OverviewResponse:
    """Return real database counts for the dashboard overview."""
    with get_db() as conn:
        discovered = conn.execute(
            "SELECT COUNT(*) FROM discovery_candidates WHERE discovery_status != 'rejected'"
        ).fetchone()[0]
        approved = conn.execute(
            "SELECT COUNT(*) FROM source_media WHERE rights_status = 'approved'"
        ).fetchone()[0]
        analysed = conn.execute("SELECT COUNT(*) FROM transcripts").fetchone()[0]
        clips = conn.execute("SELECT COUNT(*) FROM generated_clips").fetchone()[0]
        daily = conn.execute(
            "SELECT COUNT(*) FROM generated_clips WHERE date(created_at) = date('now')"
        ).fetchone()[0]
        queued = conn.execute(
            "SELECT COUNT(*) FROM render_jobs WHERE status IN ('queued', 'processing')"
        ).fetchone()[0]
        failed = conn.execute(
            "SELECT COUNT(*) FROM render_jobs WHERE status = 'failed'"
        ).fetchone()[0]

    return OverviewResponse(
        discovered_candidates=discovered,
        approved_sources=approved,
        videos_analysed=analysed,
        clips_generated=clips,
        daily_production_count=daily,
        daily_target=settings.DAILY_TARGET,
        queued_jobs=queued,
        failed_jobs=failed,
    )
