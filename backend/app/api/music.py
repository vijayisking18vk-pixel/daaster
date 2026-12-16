"""Licensed Music Library endpoints."""

from pathlib import Path
from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from app.core.config import settings
from app.core.database import get_db, log_activity
from app.services.ffprobe import probe_media

router = APIRouter(prefix="/music", tags=["music"])

ALLOWED_AUDIO_EXTENSIONS = {".mp3", ".wav", ".aac", ".m4a"}
ALLOWED_CATEGORIES = {
    "epic_cinematic",
    "emotional",
    "motivational",
    "dramatic",
    "inspirational",
    "documentary",
}


@router.post("/upload")
async def upload_music(
    file: UploadFile = File(...),
    title: str = Form(...),
    category: str = Form(default="epic_cinematic"),
    license_confirmed: bool = Form(default=False),
    license_notes: str | None = Form(default=None),
):
    """Import a licensed background music track (MP3, WAV, AAC, M4A)."""
    if category not in ALLOWED_CATEGORIES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid category. Allowed: {', '.join(sorted(ALLOWED_CATEGORIES))}",
        )
    if not license_confirmed:
        raise HTTPException(
            status_code=400,
            detail="You must confirm that the music track is licensed for publishing.",
        )

    file_name = Path(file.filename or "track.mp3").name
    ext = Path(file_name).suffix.lower()
    if ext not in ALLOWED_AUDIO_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported audio format '{ext}'. Allowed: MP3, WAV, AAC, M4A.",
        )

    music_dir = Path(settings.DAASTER_MUSIC_DIR)
    music_dir.mkdir(parents=True, exist_ok=True)
    dest_path = music_dir / file_name
    if dest_path.exists():
        dest_path = music_dir / f"{dest_path.stem}_{abs(hash(title)) % 10000}{ext}"

    with dest_path.open("wb") as out:
        while chunk := await file.read(1024 * 1024):
            out.write(chunk)

    try:
        meta = probe_media(dest_path)
    except Exception as exc:
        dest_path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=f"Invalid audio file: {exc}") from exc

    with get_db() as conn:
        cur = conn.execute(
            """
            INSERT INTO music_library (
                title, file_name, file_path, category, duration_seconds,
                license_confirmed, license_notes
            ) VALUES (?, ?, ?, ?, ?, 1, ?)
            """,
            (
                title.strip(),
                dest_path.name,
                str(dest_path),
                category,
                meta.get("duration_seconds"),
                license_notes,
            ),
        )
        row = conn.execute(
            "SELECT * FROM music_library WHERE id = ?", (cur.lastrowid,)
        ).fetchone()

    log_activity("music", f"Added licensed track '{title.strip()}' ({category}).")
    return dict(row)


@router.get("")
def list_music():
    """List all tracks in the Music Library."""
    with get_db() as conn:
        rows = conn.execute(
            "SELECT * FROM music_library ORDER BY created_at DESC, id DESC"
        ).fetchall()
    return {"tracks": [dict(r) for r in rows]}


@router.delete("/{track_id}")
def delete_music(track_id: int):
    """Remove a music track from the library."""
    with get_db() as conn:
        row = conn.execute(
            "SELECT * FROM music_library WHERE id = ?", (track_id,)
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Music track not found.")
        Path(row["file_path"]).unlink(missing_ok=True)
        conn.execute("DELETE FROM music_library WHERE id = ?", (track_id,))
    return {"deleted": True, "id": track_id}
