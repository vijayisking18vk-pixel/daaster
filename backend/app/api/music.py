"""Licensed Music Library endpoints."""

from pathlib import Path
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.core.config import settings
from app.core.database import get_db, log_activity
from app.services.ffprobe import probe_media

router = APIRouter(prefix="/music", tags=["music"])

ALLOWED_AUDIO_EXTENSIONS = {".mp3", ".wav", ".aac", ".m4a", ".ogg", ".flac"}
AUDIO_MIME_TYPES = {
    ".mp3": "audio/mpeg",
    ".wav": "audio/wav",
    ".aac": "audio/aac",
    ".m4a": "audio/mp4",
    ".ogg": "audio/ogg",
    ".flac": "audio/flac",
}
ALLOWED_CATEGORIES = {
    "epic_cinematic",
    "emotional",
    "motivational",
    "dramatic",
    "inspirational",
    "documentary",
    "extracted_audio",
    "voiceover",
}


class VoiceGenerateRequest(BaseModel):
    text: str = Field(min_length=2, max_length=4000)
    title: str = Field(default="ElevenLabs Voiceover", max_length=120)
    voice_id: str = Field(default="21m00Tcm4TlvDq8ikWAM")


@router.post("/upload")
async def upload_music(
    file: UploadFile = File(...),
    title: str | None = Form(default=None),
    category: str = Form(default="epic_cinematic"),
    license_confirmed: bool = Form(default=False),
    license_notes: str | None = Form(default=None),
):
    """Import a licensed background music or standalone audio track (MP3, WAV, AAC, M4A, OGG, FLAC)."""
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
    clean_title = (title or "").strip() or Path(file_name).stem or "Uploaded Audio"
    ext = Path(file_name).suffix.lower()
    if ext not in ALLOWED_AUDIO_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported audio format '{ext}'. Allowed: MP3, WAV, AAC, M4A, OGG, FLAC.",
        )

    music_dir = Path(settings.DAASTER_MUSIC_DIR)
    music_dir.mkdir(parents=True, exist_ok=True)
    dest_path = music_dir / file_name
    if dest_path.exists():
        dest_path = music_dir / f"{dest_path.stem}_{abs(hash(clean_title)) % 10000}{ext}"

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
                clean_title,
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

    log_activity("music", f"Added licensed track '{clean_title}' ({category}).")
    return dict(row)


@router.get("")
def list_music():
    """List all tracks in the Music Library."""
    with get_db() as conn:
        rows = conn.execute(
            "SELECT * FROM music_library ORDER BY created_at DESC, id DESC"
        ).fetchall()
    return {"tracks": [dict(r) for r in rows]}


@router.get("/{track_id}/stream")
def stream_music(track_id: int):
    """Stream an audio/extracted-audio track from the library."""
    with get_db() as conn:
        row = conn.execute("SELECT file_path, file_name FROM music_library WHERE id = ?", (track_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Audio track not found.")
    path = Path(row["file_path"])
    if not path.exists():
        raise HTTPException(status_code=404, detail="Audio file missing on disk.")
    media_type = AUDIO_MIME_TYPES.get(path.suffix.lower(), "application/octet-stream")
    return FileResponse(path=str(path), filename=row["file_name"], media_type=media_type)


@router.post("/generate-voice")
def generate_voiceover(payload: VoiceGenerateRequest):
    """Generate a multilingual ElevenLabs voiceover MP3 using ELEVENLABS_API_KEY and save to Audio Library."""
    import uuid as _uuid
    from app.services import elevenlabs_service as el

    if not el.key():
        raise HTTPException(status_code=400, detail="ELEVENLABS_API_KEY is not configured in backend/.env.")
    vo_dir = Path(settings.DAASTER_MUSIC_DIR) / "voiceover"
    vo_dir.mkdir(parents=True, exist_ok=True)
    dest = vo_dir / f"vo_{_uuid.uuid4().hex[:8]}.mp3"
    try:
        el.text_to_speech(payload.text, dest, voice_id=payload.voice_id)
    except Exception as exc:
        dest.unlink(missing_ok=True)
        raise HTTPException(status_code=502, detail=f"ElevenLabs voice generation failed: {exc}") from exc

    meta = probe_media(dest)
    with get_db() as conn:
        cur = conn.execute(
            """
            INSERT INTO music_library (
                title, file_name, file_path, category, duration_seconds,
                license_confirmed, license_notes
            ) VALUES (?, ?, ?, 'voiceover', ?, 1, 'Generated via ElevenLabs')
            """,
            (payload.title.strip(), dest.name, str(dest), meta.get("duration_seconds")),
        )
        row = conn.execute("SELECT * FROM music_library WHERE id = ?", (cur.lastrowid,)).fetchone()
    log_activity("music", f"Generated ElevenLabs voiceover '{payload.title.strip()}'.")
    return dict(row)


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
