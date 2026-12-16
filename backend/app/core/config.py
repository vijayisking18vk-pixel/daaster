"""Core configuration for DAASTER backend."""

from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


BACKEND_DIR = Path(__file__).resolve().parent.parent.parent
PROJECT_ROOT = BACKEND_DIR.parent
ENV_FILE = BACKEND_DIR / ".env"


class Settings(BaseSettings):
    """Application settings loaded from backend/.env."""

    model_config = SettingsConfigDict(
        env_file=str(ENV_FILE),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # API Keys (backend-only, never exposed to frontend)
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-3.5-flash-lite"
    YOUTUBE_API_KEY: str = ""
    APIFY_API_TOKEN: str = ""
    ELEVENLABS_API_KEY: str = ""

    SUPABASE_URL: str = ""
    SUPABASE_SECRET_KEY: str = ""

    # Local Storage Directories
    DAASTER_DATA_DIR: str = str(PROJECT_ROOT / "data")
    DAASTER_OUTPUT_DIR: str = str(PROJECT_ROOT / "output")
    DAASTER_EXPORT_DIR: str = r"D:\DAAS"  # every finished video is saved here
    DAASTER_MEDIA_DIR: str = str(PROJECT_ROOT / "media")
    DAASTER_MUSIC_DIR: str = str(PROJECT_ROOT / "music")

    # Production & Processing Defaults
    CLIP_DURATION: int = 30
    DAILY_TARGET: int = 2

    TRANSCRIPTION_MODEL: str = "base"
    TRANSCRIPTION_DEVICE: str = "cpu"
    TRANSCRIPTION_COMPUTE_TYPE: str = "int8"

    MAX_CONCURRENT_JOBS: int = 1

    def ensure_directories(self) -> None:
        """Ensure required local directories exist."""
        for raw_path in (
            self.DAASTER_DATA_DIR,
            self.DAASTER_OUTPUT_DIR,
            self.DAASTER_MEDIA_DIR,
            self.DAASTER_MUSIC_DIR,
        ):
            Path(raw_path).mkdir(parents=True, exist_ok=True)
        Path(self.DAASTER_MEDIA_DIR, "original").mkdir(parents=True, exist_ok=True)
        Path(self.DAASTER_MEDIA_DIR, "approved").mkdir(parents=True, exist_ok=True)


settings = Settings()
