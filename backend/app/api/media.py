"""Authorised local video library endpoints."""

import hashlib
import shutil
from pathlib import Path
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app.core.config import settings
from app.core.database import get_db, log_activity
from app.services.ffprobe import probe_media
from app.services.originality import evaluate_source_originality
from app.services.quality_inspector import assess_source_quality

router = APIRouter(prefix="/media", tags=["media"])

ALLOWED_EXTENSIONS = {".mp4", ".mov", ".mkv"}
ALLOWED_RIGHTS_STATUSES = {
    "pending_review",
    "approved",
    "rejected",
    "permission_expired",
}


class RightsUpdateRequest(BaseModel):
    rights_status: str
    rights_notes: str | None = None
    permission_confirmed: bool = False


class FolderImportRequest(BaseModel):
    folder_path: str
    source_url: str | None = None
    source_channel: str | None = None
    rights_notes: str | None = None
    permission_confirmed: bool = False


def _compute_sha256(file_path: Path) -> str:
    h = hashlib.sha256()
    with file_path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _register_original_file(
    dest_path: Path,
    file_name: str,
    file_hash: str,
    source_url: str | None,
    source_channel: str | None,
    rights_notes: str | None,
    permission_confirmed: bool,
) -> dict:
    try:
        meta = probe_media(dest_path)
    except Exception as exc:
        dest_path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=f"Invalid media file: {exc}") from exc

    if not meta.get("has_audio"):
        log_activity(
            "media",
            f"Uploaded {file_name} has no audio track (transcription will not be available).",
            level="warning",
        )

    rights_status = "approved" if permission_confirmed else "pending_review"
    file_size = dest_path.stat().st_size

    with get_db() as conn:
        cur = conn.execute(
            """
            INSERT INTO source_media (
                file_name, file_path, file_hash, source_url, source_channel,
                rights_status, rights_notes, permission_confirmed,
                duration_seconds, width, height, fps, video_codec, audio_codec,
                has_audio, file_size_bytes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                file_name,
                str(dest_path),
                file_hash,
                source_url,
                source_channel,
                rights_status,
                rights_notes,
                1 if permission_confirmed else 0,
                meta["duration_seconds"],
                meta["width"],
                meta["height"],
                meta["fps"],
                meta["video_codec"],
                meta["audio_codec"],
                1 if meta["has_audio"] else 0,
                file_size,
            ),
        )
        row = conn.execute(
            "SELECT * FROM source_media WHERE id = ?", (cur.lastrowid,)
        ).fetchone()

    log_activity("media", f"Registered authorised source '{file_name}' ({rights_status}).")
    orig = evaluate_source_originality(
        file_path=dest_path,
        source_media_id=row["id"],
        duration=meta.get("duration_seconds"),
        resolution=f"{meta.get('width') or 0}x{meta.get('height') or 0}",
    )
    qual = assess_source_quality(dest_path)
    res_dict = dict(row)
    res_dict["originality"] = orig
    res_dict["technical_quality"] = qual
    return res_dict


@router.post("/upload")
def upload_media(
    file: UploadFile = File(...),
    source_url: str | None = Form(default=None),
    source_channel: str | None = Form(default=None),
    rights_notes: str | None = Form(default=None),
    permission_confirmed: bool = Form(default=False),
):
    """Upload an MP4, MOV, or MKV into media/original/ with SHA-256 dedup and FFprobe.

    Synchronous so FastAPI runs each call in its own worker thread — this lets many
    uploads actually proceed in parallel instead of serialising on the asyncio loop.
    """
    import hashlib
    import uuid as _uuid

    original_name = Path(file.filename or "upload.mp4").name
    ext = Path(original_name).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported format '{ext}'. Allowed: MP4, MOV, MKV.",
        )

    original_dir = Path(settings.DAASTER_MEDIA_DIR) / "original"
    original_dir.mkdir(parents=True, exist_ok=True)
    # per-request temp name so parallel uploads of the same filename don't collide
    temp_path = original_dir / f".tmp_{_uuid.uuid4().hex[:8]}_{original_name}"

    try:
        # Stream directly off the UploadFile's SpooledTemporaryFile and hash in the same pass
        h = hashlib.sha256()
        src = file.file  # sync file-like
        with temp_path.open("wb") as out:
            while True:
                chunk = src.read(4 * 1024 * 1024)  # 4 MiB chunks
                if not chunk:
                    break
                out.write(chunk)
                h.update(chunk)
        file_hash = h.hexdigest()
        with get_db() as conn:
            existing = conn.execute(
                "SELECT id, file_name FROM source_media WHERE file_hash = ?",
                (file_hash,),
            ).fetchone()
        if existing:
            temp_path.unlink(missing_ok=True)
            raise HTTPException(
                status_code=409,
                detail=f"Duplicate file already exists as '{existing['file_name']}' (ID {existing['id']}).",
            )

        dest_path = original_dir / f"{file_hash[:12]}_{original_name}"
        temp_path.rename(dest_path)
    except HTTPException:
        raise
    except Exception as exc:
        temp_path.unlink(missing_ok=True)
        raise HTTPException(status_code=500, detail=f"Upload failed: {exc}") from exc

    return _register_original_file(
        dest_path=dest_path,
        file_name=original_name,
        file_hash=file_hash,
        source_url=source_url,
        source_channel=source_channel,
        rights_notes=rights_notes,
        permission_confirmed=permission_confirmed,
    )


@router.post("/import-folder")
def import_from_folder(payload: FolderImportRequest):
    """Import MP4/MOV/MKV files from a local computer folder into media/original/."""
    folder = Path(payload.folder_path)
    if not folder.exists() or not folder.is_dir():
        raise HTTPException(status_code=400, detail="Folder path does not exist.")

    original_dir = Path(settings.DAASTER_MEDIA_DIR) / "original"
    original_dir.mkdir(parents=True, exist_ok=True)

    imported = []
    skipped = []
    for item in sorted(folder.iterdir()):
        if not item.is_file() or item.suffix.lower() not in ALLOWED_EXTENSIONS:
            continue
        file_hash = _compute_sha256(item)
        with get_db() as conn:
            existing = conn.execute(
                "SELECT id FROM source_media WHERE file_hash = ?", (file_hash,)
            ).fetchone()
        if existing:
            skipped.append(item.name)
            continue

        dest_path = original_dir / f"{file_hash[:12]}_{item.name}"
        shutil.copy2(item, dest_path)
        rec = _register_original_file(
            dest_path=dest_path,
            file_name=item.name,
            file_hash=file_hash,
            source_url=payload.source_url,
            source_channel=payload.source_channel,
            rights_notes=payload.rights_notes,
            permission_confirmed=payload.permission_confirmed,
        )
        imported.append(rec)

    return {"imported_count": len(imported), "skipped_duplicates": skipped, "imported": imported}


@router.get("")
def list_media():
    """List all authorised/uploaded source videos."""
    with get_db() as conn:
        rows = conn.execute(
            "SELECT * FROM source_media ORDER BY created_at DESC, id DESC"
        ).fetchall()
    return {"media": [dict(r) for r in rows]}


@router.post("/{media_id}/approve-rights")
def approve_rights(media_id: int, payload: RightsUpdateRequest):
    """Update rights status and permission confirmation for a source video."""
    if payload.rights_status not in ALLOWED_RIGHTS_STATUSES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid rights_status. Allowed: {', '.join(sorted(ALLOWED_RIGHTS_STATUSES))}",
        )
    if payload.rights_status == "approved" and not payload.permission_confirmed:
        raise HTTPException(
            status_code=400,
            detail="Permission to edit and publish must be confirmed before approving.",
        )

    with get_db() as conn:
        cur = conn.execute(
            """
            UPDATE source_media
            SET rights_status = ?, rights_notes = COALESCE(?, rights_notes), permission_confirmed = ?
            WHERE id = ?
            """,
            (
                payload.rights_status,
                payload.rights_notes,
                1 if payload.permission_confirmed else 0,
                media_id,
            ),
        )
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Source media not found.")
        row = conn.execute("SELECT * FROM source_media WHERE id = ?", (media_id,)).fetchone()

    log_activity("media", f"Source media ID {media_id} rights updated to '{payload.rights_status}'.")
    return dict(row)


@router.get("/{media_id}/stream")
def stream_media(media_id: int):
    """Stream an authorised source video file with Range support for the Clip Editor preview."""
    with get_db() as conn:
        media = conn.execute(
            "SELECT file_path, file_name FROM source_media WHERE id = ?", (media_id,)
        ).fetchone()
    if not media:
        raise HTTPException(status_code=404, detail="Source media not found.")
    path = Path(media["file_path"])
    if not path.exists():
        raise HTTPException(status_code=404, detail="Source video file missing on disk.")
    return FileResponse(path=str(path), filename=media["file_name"], media_type="video/mp4")


@router.delete("/{media_id}")
def delete_media(media_id: int):
    """Remove a source video file and its associated generated clips."""
    with get_db() as conn:
        media = conn.execute(
            "SELECT * FROM source_media WHERE id = ?", (media_id,)
        ).fetchone()
        if not media:
            raise HTTPException(status_code=404, detail="Source media not found.")

        clips = conn.execute(
            "SELECT id, file_path, captions_path, metadata_path FROM generated_clips WHERE source_media_id = ?",
            (media_id,),
        ).fetchall()

        for clip in clips:
            for p_col in ("file_path", "captions_path", "metadata_path"):
                if clip[p_col]:
                    Path(clip[p_col]).unlink(missing_ok=True)

        Path(media["file_path"]).unlink(missing_ok=True)
        conn.execute("DELETE FROM generated_clips WHERE source_media_id = ?", (media_id,))
        conn.execute("DELETE FROM clip_candidates WHERE source_media_id = ?", (media_id,))
        conn.execute("DELETE FROM transcripts WHERE source_media_id = ?", (media_id,))
        conn.execute("DELETE FROM render_jobs WHERE source_media_id = ?", (media_id,))
        conn.execute("DELETE FROM source_media WHERE id = ?", (media_id,))

    log_activity("media", f"Deleted source media '{media['file_name']}' and {len(clips)} associated clips.")
    return {"deleted": True, "id": media_id, "clips_removed": len(clips)}
