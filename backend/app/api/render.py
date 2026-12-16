"""Rendering, generated clips, quality control, and download endpoints."""

import json
import os
from pathlib import Path
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.core.config import settings
from app.core.database import get_db, log_activity
from app.core.progress import set_progress
from app.services.feedback_service import (
    get_preferences_and_feedback,
    record_clip_feedback,
    reset_editorial_preferences,
)
from app.services.gemini_ai import generate_social_metadata
from app.services.quality_control_service import run_post_render_quality_check
from app.services.subtitles import SUBTITLE_PRESETS, check_available_fonts
from app.services.video_editor import COLOR_PRESETS, TEMPLATES, render_vertical_clip

router = APIRouter(tags=["render"])


class RenderRequest(BaseModel):
    clip_candidate_id: int | None = None
    start_time: float = Field(ge=0)
    end_time: float = Field(gt=0)
    title: str = "DAASTER Clip"
    topic: str = "Cinema & Life"
    transcript_excerpt: str = ""
    template_name: str = "cinematic_dialogue"
    color_preset: str | None = None
    crop_x_ratio: float = Field(default=0.5, ge=0.0, le=1.0)
    music_id: int | None = None
    music_volume: float = Field(default=0.12, ge=0.05, le=0.35)
    contrast: float | None = None
    saturation: float | None = None
    brightness: float | None = None
    gamma: float | None = None
    temperature: float | None = None
    sharpness: float | None = None
    fade_in: bool | None = None
    fade_out: bool | None = None
    film_grain: bool | None = None
    vignette: bool | None = None
    subtitle_font: str = "Arial"
    subtitle_font_size: int | None = None
    subtitle_color: str = "#FFFFFF"
    subtitle_highlight: str = "#FACC15"
    subtitle_margin_v: int = 280
    subtitle_outline: int = 3
    subtitle_shadow: int = 1
    subtitle_max_chars: int = 28
    subtitle_preset: str | None = None
    subtitle_box: bool = False
    aspect_ratio: str = "9:16"
    crop_mode: str = "smart_subject"
    auto_edit_cuts: bool = True
    task_id: str | None = None
    override_segments: list[dict] | None = None


class ClipQualityUpdate(BaseModel):
    quality_status: str


@router.get("/render/presets")
def get_render_presets():
    """Return available colour presets and reusable editing templates."""
    return {"color_presets": COLOR_PRESETS, "templates": TEMPLATES}


@router.post("/render/{media_id}")
def render_clip(media_id: int, payload: RenderRequest):
    """Render a vertical 9:16 watermark-free MP4 clip from an approved source video."""
    if payload.end_time <= payload.start_time:
        raise HTTPException(status_code=400, detail="end_time must exceed start_time.")

    with get_db() as conn:
        media = conn.execute(
            "SELECT * FROM source_media WHERE id = ?", (media_id,)
        ).fetchone()
        if not media:
            raise HTTPException(status_code=404, detail="Source media not found.")
        if media["rights_status"] != "approved":
            raise HTTPException(
                status_code=403,
                detail="Source media must have 'approved' rights status before rendering.",
            )

        transcript = conn.execute(
            "SELECT * FROM transcripts WHERE source_media_id = ? ORDER BY id DESC LIMIT 1",
            (media_id,),
        ).fetchone()
        segments = (
            payload.override_segments
            if payload.override_segments is not None
            else (json.loads(transcript["segments_json"] or "[]") if transcript else [])
        )

        music_path = None
        if payload.music_id is not None:
            music = conn.execute(
                "SELECT * FROM music_library WHERE id = ?", (payload.music_id,)
            ).fetchone()
            if not music:
                raise HTTPException(status_code=404, detail="Music track not found.")
            if not music["license_confirmed"]:
                raise HTTPException(
                    status_code=403,
                    detail="Music track license must be confirmed.",
                )
            music_path = music["file_path"]

        job_cur = conn.execute(
            """
            INSERT INTO render_jobs (
                source_media_id, clip_candidate_id, template_name, status, progress_step, config_json
            ) VALUES (?, ?, ?, 'processing', 'rendering_ffmpeg', ?)
            """,
            (
                media_id,
                payload.clip_candidate_id,
                payload.template_name,
                payload.model_dump_json(),
            ),
        )
        job_id = job_cur.lastrowid

    try:
        render_result = render_vertical_clip(
            source_path=media["file_path"],
            source_width=media["width"],
            source_height=media["height"],
            source_fps=media["fps"],
            has_audio=bool(media["has_audio"]),
            start_time=payload.start_time,
            end_time=payload.end_time,
            segments=segments,
            music_path=music_path,
            music_volume=payload.music_volume,
            template_name=payload.template_name,
            color_preset=payload.color_preset,
            crop_x_ratio=payload.crop_x_ratio,
            contrast=payload.contrast,
            saturation=payload.saturation,
            brightness=payload.brightness,
            gamma=payload.gamma,
            temperature=payload.temperature,
            sharpness=payload.sharpness,
            fade_in=payload.fade_in,
            fade_out=payload.fade_out,
            film_grain=payload.film_grain,
            vignette=payload.vignette,
            subtitle_font=payload.subtitle_font,
            subtitle_font_size=payload.subtitle_font_size,
            subtitle_color=payload.subtitle_color,
            subtitle_highlight=payload.subtitle_highlight,
            subtitle_margin_v=payload.subtitle_margin_v,
            subtitle_outline=payload.subtitle_outline,
            subtitle_shadow=payload.subtitle_shadow,
            subtitle_max_chars=payload.subtitle_max_chars,
            subtitle_preset=payload.subtitle_preset,
            subtitle_box=payload.subtitle_box,
            aspect_ratio=payload.aspect_ratio,
            crop_mode=payload.crop_mode,
            auto_edit_cuts=payload.auto_edit_cuts,
            task_id=payload.task_id,
        )

        # Generate social metadata & write captions.txt + metadata.json
        excerpt = payload.transcript_excerpt or " ".join(
            s.get("text", "")
            for s in segments
            if float(s.get("end", 0)) > payload.start_time
            and float(s.get("start", 0)) < payload.end_time
        )
        social = generate_social_metadata(
            title=payload.title,
            transcript_excerpt=excerpt,
            topic=payload.topic,
        )

        from app.services.export_dir import export_render


        render_result = export_render(render_result)  # finished videos live in the export folder

        day_dir = Path(render_result["output_dir"])
        stem = Path(render_result["clip_filename"]).stem
        captions_path = day_dir / f"{stem}_captions.txt"
        metadata_path = day_dir / f"{stem}_metadata.json"

        captions_text = (
            f"TITLE: {social.short_title}\n\n"
            f"DESCRIPTION:\n{social.factual_description}\n\n"
            f"CAPTION:\n{social.engaging_caption}\n\n"
            f"THUMBNAIL TEXT: {social.suggested_thumbnail_text}\n\n"
            f"HASHTAGS: {' '.join(social.hashtags)}\n"
        )
        captions_path.write_text(captions_text, encoding="utf-8")
        # Also keep/append standard captions.txt in day_dir
        (day_dir / "captions.txt").write_text(captions_text, encoding="utf-8")

        meta_payload = {
            "clip_file": render_result["clip_filename"],
            "source_media_id": media_id,
            "start_time": payload.start_time,
            "end_time": payload.end_time,
            "duration_seconds": render_result["duration_seconds"],
            "resolution": render_result["resolution"],
            "template_name": payload.template_name,
            "quality_warning": render_result["quality_warning"],
            "social": social.model_dump(),
        }
        metadata_path.write_text(json.dumps(meta_payload, indent=2), encoding="utf-8")
        (day_dir / "metadata.json").write_text(
            json.dumps(meta_payload, indent=2), encoding="utf-8"
        )

        with get_db() as conn:
            conn.execute(
                "UPDATE render_jobs SET status = 'completed', progress_step = 'done', updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (job_id,),
            )
            clip_cur = conn.execute(
                """
                INSERT INTO generated_clips (
                    render_job_id, source_media_id, title, file_path, output_dir,
                    captions_path, metadata_path, duration_seconds, resolution,
                    quality_warning, quality_status, captions_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending_review', ?)
                """,
                (
                    job_id,
                    media_id,
                    social.short_title,
                    render_result["file_path"],
                    render_result["output_dir"],
                    str(captions_path),
                    str(metadata_path),
                    render_result["duration_seconds"],
                    render_result["resolution"],
                    render_result["quality_warning"],
                    json.dumps(social.model_dump()),
                ),
            )
            clip_row = conn.execute(
                "SELECT * FROM generated_clips WHERE id = ?", (clip_cur.lastrowid,)
            ).fetchone()

        qc_report = run_post_render_quality_check(
            generated_clip_id=clip_row["id"],
            file_path=render_result["file_path"],
            expected_duration=render_result["duration_seconds"],
            expected_resolution=render_result["resolution"],
            expect_audio=bool(media["has_audio"]) or music_path is not None,
        )
        set_progress(payload.task_id, "Export complete", 100, f"Saved {render_result['clip_filename']}", status="completed")

        log_activity(
            "render",
            f"Rendered {render_result['clip_filename']} ({render_result['duration_seconds']}s, QC={'PASS' if qc_report['passed'] else 'FAIL'}).",
        )
        return {"job_id": job_id, "status": "completed", "clip": dict(clip_row), "quality_check": qc_report}
    except Exception as exc:
        with get_db() as conn:
            conn.execute(
                "UPDATE render_jobs SET status = 'failed', error_message = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (str(exc), job_id),
            )
        log_activity("render", f"Render job {job_id} failed: {exc}", level="error")
        raise HTTPException(status_code=500, detail=f"Render failed: {exc}") from exc


@router.get("/render/status/{job_id}")
def get_render_status(job_id: int):
    """Return status for a render job."""
    with get_db() as conn:
        job = conn.execute(
            "SELECT * FROM render_jobs WHERE id = ?", (job_id,)
        ).fetchone()
    if not job:
        raise HTTPException(status_code=404, detail="Render job not found.")
    return dict(job)


@router.get("/clips")
def list_generated_clips():
    """List all generated clips."""
    with get_db() as conn:
        rows = conn.execute(
            "SELECT * FROM generated_clips ORDER BY created_at DESC, id DESC"
        ).fetchall()
    result = []
    for r in rows:
        item = dict(r)
        item["captions"] = json.loads(item["captions_json"] or "{}")
        result.append(item)
    return {"clips": result}


@router.post("/clips/{clip_id}/quality")
def update_clip_quality(clip_id: int, payload: ClipQualityUpdate):
    """Approve or reject a generated clip during quality control."""
    if payload.quality_status not in {"pending_review", "approved", "rejected"}:
        raise HTTPException(status_code=400, detail="Invalid quality_status.")
    with get_db() as conn:
        cur = conn.execute(
            "UPDATE generated_clips SET quality_status = ? WHERE id = ?",
            (payload.quality_status, clip_id),
        )
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Generated clip not found.")
        row = conn.execute(
            "SELECT * FROM generated_clips WHERE id = ?", (clip_id,)
        ).fetchone()
    return dict(row)


@router.get("/clips/{clip_id}/download")
def download_clip(clip_id: int):
    """Download the generated watermark-free MP4 file."""
    with get_db() as conn:
        row = conn.execute(
            "SELECT * FROM generated_clips WHERE id = ?", (clip_id,)
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Generated clip not found.")
    file_path = Path(row["file_path"])
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="Rendered MP4 file missing on disk.")
    return FileResponse(
        path=str(file_path),
        media_type="video/mp4",
        filename=file_path.name,
    )


@router.post("/clips/{clip_id}/open-folder")
def open_clip_folder(clip_id: int):
    """Open the containing output folder in Windows Explorer."""
    with get_db() as conn:
        row = conn.execute(
            "SELECT * FROM generated_clips WHERE id = ?", (clip_id,)
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Generated clip not found.")
    folder = Path(row["output_dir"] or Path(row["file_path"]).parent)
    if folder.exists() and os.name == "nt":
        os.startfile(str(folder))
    return {"opened": True, "folder": str(folder)}


class FeedbackCreateRequest(BaseModel):
    rating_label: str
    reason_category: str = ""
    notes: str = ""
    rating_score: int | None = Field(default=None, ge=1, le=5)
    version_key: str = ""
    is_best: bool = False


@router.get("/typography/fonts")
def list_typography_fonts():
    """Return available system & uploaded fonts for Typography Studio."""
    return {"fonts": check_available_fonts()}


@router.post("/typography/fonts/upload")
async def upload_custom_font(
    file: UploadFile = File(...),
    font_name: str = Form(...),
    category: str = Form(default="sans"),
):
    """Upload a licensed TTF/OTF font file."""
    ext = Path(file.filename or "font.ttf").suffix.lower()
    if ext not in {".ttf", ".otf"}:
        raise HTTPException(status_code=400, detail="Only .ttf and .otf font files are supported.")
    fonts_dir = Path(settings.DAASTER_DATA_DIR) / "fonts"
    fonts_dir.mkdir(parents=True, exist_ok=True)
    dest = fonts_dir / f"{font_name.strip().replace(' ', '_')}{ext}"
    with dest.open("wb") as out:
        out.write(await file.read())
    with get_db() as conn:
        conn.execute(
            "INSERT INTO custom_fonts (font_name, file_path, category) VALUES (?, ?, ?)",
            (font_name.strip(), str(dest), category),
        )
    return {"uploaded": True, "font_name": font_name.strip(), "file_path": str(dest)}


@router.get("/typography/presets")
def list_subtitle_presets():
    """Return all 12 subtitle style presets."""
    return {"presets": SUBTITLE_PRESETS}


@router.post("/clips/{clip_id}/feedback")
def submit_clip_feedback(clip_id: int, payload: FeedbackCreateRequest):
    """Submit approve/reject/editorial feedback for a generated clip."""
    try:
        return record_clip_feedback(
            generated_clip_id=clip_id,
            rating_label=payload.rating_label,
            reason_category=payload.reason_category,
            notes=payload.notes,
            rating_score=payload.rating_score,
            version_key=payload.version_key,
            is_best=payload.is_best,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/feedback/preferences")
def get_feedback_preferences():
    """Return learned editing preferences and feedback history."""
    return get_preferences_and_feedback()


@router.post("/feedback/reset")
def reset_preferences_endpoint():
    """Reset learned editorial preferences to defaults."""
    return {"reset": True, "preferences": reset_editorial_preferences()}
