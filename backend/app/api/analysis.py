"""Transcription and Claude AI clip selection endpoints."""

import json
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.core.database import get_db, log_activity
from app.core.progress import set_progress
from app.services.transcription import transcribe_video
from app.services.video_analysis_service import run_full_video_understanding
from app.services.highlight_detection_service import detect_highlights_full_video

router = APIRouter(prefix="/analysis", tags=["analysis"])


class TranscribeRequest(BaseModel):
    model_size: str | None = None
    task_id: str | None = None


class SelectClipsRequest(BaseModel):
    duration_mode: str = "variable_ai"
    task_id: str | None = None


class ClipCandidateUpdate(BaseModel):
    start_time: float | None = None
    end_time: float | None = None
    title: str | None = None
    status: str | None = None


@router.post("/{media_id}/transcribe")
def run_transcription(media_id: int, payload: TranscribeRequest | None = None):
    """Extract audio and transcribe an approved source video using Faster-Whisper."""
    with get_db() as conn:
        media = conn.execute(
            "SELECT * FROM source_media WHERE id = ?", (media_id,)
        ).fetchone()

    if not media:
        raise HTTPException(status_code=404, detail="Source media not found.")
    if media["rights_status"] != "approved":
        raise HTTPException(
            status_code=403,
            detail="Source media must have 'approved' rights status before analysis.",
        )
    if not media["has_audio"]:
        raise HTTPException(
            status_code=400,
            detail="Source video has no audio track to transcribe.",
        )

    model_size = payload.model_size if payload else None
    task_id = payload.task_id if payload else None
    set_progress(task_id, "Extracting audio & transcribing (Faster-Whisper)", 25, "Running CPU INT8 transcription")
    try:
        result = transcribe_video(media["file_path"], model_size=model_size)
    except Exception as exc:
        set_progress(task_id, "Transcription failed", 100, str(exc), status="failed")
        log_activity("analysis", f"Transcription failed for media {media_id}: {exc}", "error")
        raise HTTPException(status_code=500, detail=f"Transcription failed: {exc}") from exc
    set_progress(task_id, "Transcription complete", 100, f"{len(result['segments'])} segments", status="completed")

    with get_db() as conn:
        cur = conn.execute(
            """
            INSERT INTO transcripts (source_media_id, language, model_used, full_text, segments_json)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                media_id,
                result["language"],
                result["model_used"],
                result["full_text"],
                json.dumps(result["segments"], ensure_ascii=False),
            ),
        )
        row = conn.execute(
            "SELECT * FROM transcripts WHERE id = ?", (cur.lastrowid,)
        ).fetchone()

    log_activity(
        "analysis",
        f"Transcribed media {media_id} ({result['language']}, {len(result['segments'])} segments).",
    )
    return {
        **dict(row),
        "segments": result["segments"],
    }


@router.post("/{media_id}/full-analyze")
def full_video_understanding(media_id: int, force: bool = False):
    """Run full-video scene detection, audio reaction analysis, and adaptive frame sampling (cached)."""
    try:
        return run_full_video_understanding(media_id, force=force)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/{media_id}/select-clips")
def run_clip_selection(media_id: int, payload: SelectClipsRequest | None = None):
    """Analyse full video & transcript with Gemini, snap natural boundaries, score, and deduplicate."""
    with get_db() as conn:
        media = conn.execute(
            "SELECT * FROM source_media WHERE id = ?", (media_id,)
        ).fetchone()
        if not media:
            raise HTTPException(status_code=404, detail="Source media not found.")

        transcript = conn.execute(
            "SELECT * FROM transcripts WHERE source_media_id = ? ORDER BY id DESC LIMIT 1",
            (media_id,),
        ).fetchone()
        if not transcript:
            raise HTTPException(
                status_code=400,
                detail="No transcript found. Run transcription first.",
            )

    segments = json.loads(transcript["segments_json"] or "[]")
    duration = float(media["duration_seconds"] or 0.0)
    if duration <= 0 and segments:
        duration = float(segments[-1]["end"])

    task_id = payload.task_id if payload else None
    set_progress(task_id, "Understanding full video (scenes & audio)", 30, "Analyzing scene cuts & reactions")
    understanding = run_full_video_understanding(media_id)
    duration_mode = payload.duration_mode if payload else "variable_ai"
    set_progress(task_id, "Detecting highlights with Gemini", 65, f"Duration mode: {duration_mode}")
    clips = detect_highlights_full_video(
        source_media_id=media_id,
        segments=segments,
        scenes=understanding["scenes"],
        audio_events=understanding["audio_events"],
        video_duration=duration,
        duration_mode=duration_mode,
    )
    set_progress(task_id, "Highlights ready", 100, f"{len(clips)} clip(s) selected", status="completed")

    saved: list[dict] = []
    with get_db() as conn:
        for c in clips:
            cur = conn.execute(
                """
                INSERT INTO clip_candidates (
                    source_media_id, transcript_id, start_time, end_time,
                    title, topic, opening_hook, transcript_excerpt,
                    reason_for_selection, quality_score, confidence, status,
                    editing_instructions, score_breakdown_json, duration_mode,
                    context_before, context_after, emotional_tone
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?, ?, ?, ?)
                """,
                (
                    media_id,
                    transcript["id"],
                    c["start_time"],
                    c["end_time"],
                    c["title"],
                    c["topic"],
                    c["opening_hook"],
                    c["transcript_excerpt"],
                    c["reason_for_selection"],
                    c["quality_score"],
                    c["confidence"],
                    c.get("editing_instructions", ""),
                    json.dumps(c.get("score_breakdown", {})),
                    c.get("duration_mode", duration_mode),
                    c.get("context_before", ""),
                    c.get("context_after", ""),
                    c.get("emotional_tone", ""),
                ),
            )
            row = conn.execute(
                "SELECT * FROM clip_candidates WHERE id = ?", (cur.lastrowid,)
            ).fetchone()
            saved.append(dict(row))

    log_activity(
        "analysis",
        f"Highlight engine selected {len(saved)} boundary-snapped clip(s) for media {media_id}.",
    )
    return {"media_id": media_id, "transcript_id": transcript["id"], "clips": saved}


@router.get("/{media_id}")
def get_analysis(media_id: int):
    """Return source media details, latest transcript, and clip candidates."""
    with get_db() as conn:
        media = conn.execute(
            "SELECT * FROM source_media WHERE id = ?", (media_id,)
        ).fetchone()
        if not media:
            raise HTTPException(status_code=404, detail="Source media not found.")

        transcript = conn.execute(
            "SELECT * FROM transcripts WHERE source_media_id = ? ORDER BY id DESC LIMIT 1",
            (media_id,),
        ).fetchone()
        clips = conn.execute(
            "SELECT * FROM clip_candidates WHERE source_media_id = ? ORDER BY quality_score DESC, id DESC",
            (media_id,),
        ).fetchall()
        cache = conn.execute(
            "SELECT scenes_json, audio_events_json, context_summary FROM video_analysis_cache WHERE source_media_id = ?",
            (media_id,),
        ).fetchone()

    transcript_dict = None
    if transcript:
        transcript_dict = dict(transcript)
        transcript_dict["segments"] = json.loads(transcript["segments_json"] or "[]")

    return {
        "media": dict(media),
        "transcript": transcript_dict,
        "clips": [dict(c) for c in clips],
        "video_analysis": (
            {
                "scenes": json.loads(cache["scenes_json"] or "[]"),
                "audio_events": json.loads(cache["audio_events_json"] or "[]"),
                "context_summary": cache["context_summary"],
            }
            if cache
            else None
        ),
    }


@router.post("/clips/{clip_id}")
def update_clip_candidate(clip_id: int, payload: ClipCandidateUpdate):
    """Approve, reject, or manually adjust timestamps/title of a clip candidate."""
    with get_db() as conn:
        existing = conn.execute(
            "SELECT * FROM clip_candidates WHERE id = ?", (clip_id,)
        ).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="Clip candidate not found.")

        start_time = payload.start_time if payload.start_time is not None else existing["start_time"]
        end_time = payload.end_time if payload.end_time is not None else existing["end_time"]
        if end_time <= start_time:
            raise HTTPException(status_code=400, detail="end_time must be greater than start_time.")

        title = payload.title if payload.title is not None else existing["title"]
        status = payload.status if payload.status is not None else existing["status"]
        if status not in {"pending", "approved", "rejected"}:
            raise HTTPException(status_code=400, detail="Invalid status.")

        conn.execute(
            """
            UPDATE clip_candidates
            SET start_time = ?, end_time = ?, title = ?, status = ?
            WHERE id = ?
            """,
            (start_time, end_time, title, status, clip_id),
        )
        updated = conn.execute(
            "SELECT * FROM clip_candidates WHERE id = ?", (clip_id,)
        ).fetchone()
    return dict(updated)
