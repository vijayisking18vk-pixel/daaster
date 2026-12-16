"""Automation endpoints."""

from fastapi import APIRouter

from app.core.database import get_db, log_activity
from app.services.automation_runner import run_production_cycle

router = APIRouter(prefix="/automation", tags=["automation"])


@router.get("/status")
def get_automation_status():
    """Return automation schedule, pause state, daily count, and queue status."""
    with get_db() as conn:
        auto = dict(
            conn.execute("SELECT * FROM automation_settings WHERE id = 1").fetchone()
        )
        daily_count = conn.execute(
            "SELECT COUNT(*) FROM generated_clips WHERE date(created_at) = date('now')"
        ).fetchone()[0]
        queued = conn.execute(
            "SELECT COUNT(*) FROM render_jobs WHERE status IN ('queued', 'processing')"
        ).fetchone()[0]
        logs = conn.execute(
            "SELECT * FROM activity_logs ORDER BY id DESC LIMIT 30"
        ).fetchall()

    return {
        **auto,
        "paused": bool(auto["paused"]),
        "enabled": bool(auto["enabled"]),
        "daily_production_count": daily_count,
        "queued_jobs": queued,
        "logs": [dict(l) for l in logs],
    }


@router.post("/pause")
def pause_automation():
    """Pause scheduled automation."""
    with get_db() as conn:
        conn.execute(
            "UPDATE automation_settings SET paused = 1, updated_at = CURRENT_TIMESTAMP WHERE id = 1"
        )
    log_activity("automation", "Automation paused by user.")
    return {"paused": True}


@router.post("/resume")
def resume_automation():
    """Resume scheduled automation."""
    with get_db() as conn:
        conn.execute(
            "UPDATE automation_settings SET paused = 0, updated_at = CURRENT_TIMESTAMP WHERE id = 1"
        )
    log_activity("automation", "Automation resumed by user.")
    return {"paused": False}


@router.post("/run")
def run_now():
    """Trigger one sequential production cycle immediately."""
    return run_production_cycle(force=True)
