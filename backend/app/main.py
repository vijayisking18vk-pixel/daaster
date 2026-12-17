"""FastAPI application entry point for DAASTER."""

from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.core.database import init_db
from app.api.health import router as health_router
from app.api.settings import router as settings_router
from app.api.discovery import router as discovery_router
from app.api.media import router as media_router
from app.api.analysis import router as analysis_router
from app.api.music import router as music_router
from app.api.render import router as render_router
from app.api.automation import router as automation_router
from app.api.editorial import router as editorial_router
from app.api.quick import router as quick_router


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings.ensure_directories()
    init_db()
    # Larger thread pool so many parallel uploads/renders can run at once
    # (default AnyIO limit is 40 which is fine, but we raise it to be safe).
    try:
        from anyio import to_thread as _to_thread
        _to_thread.current_default_thread_limiter().total_tokens = 128
    except Exception:
        pass
    yield


app = FastAPI(
    title="DAASTER API",
    description="Local AI-powered cinematic video discovery, clipping, and editing engine.",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:3001",
        "http://127.0.0.1:3001",
        "http://localhost:3005",
        "http://127.0.0.1:3005",
    ],
    allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Range", "Accept-Ranges", "Content-Length"],
)

app.include_router(health_router, prefix="/api")
app.include_router(settings_router, prefix="/api")
app.include_router(discovery_router, prefix="/api")
app.include_router(media_router, prefix="/api")
app.include_router(analysis_router, prefix="/api")
app.include_router(music_router, prefix="/api")
app.include_router(render_router, prefix="/api")
app.include_router(automation_router, prefix="/api")
app.include_router(editorial_router, prefix="/api")
app.include_router(quick_router, prefix="/api")
from app.api.clients import router as clients_router  # noqa: E402

app.include_router(clients_router, prefix="/api")

from app.api.timeline import router as timeline_router  # noqa: E402
app.include_router(timeline_router, prefix="/api")
