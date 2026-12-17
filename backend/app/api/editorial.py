"""DAASTER 3.0 Editorial Plan & Three-Version Rendering API."""

import json
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.core.database import get_db, log_activity
from app.core.progress import set_progress
from app.services.editorial_engine import VersionEditPlan, generate_three_version_plan
from app.services.quality_control_service import run_post_render_quality_check
from app.services.video_analysis_service import run_full_video_understanding
from app.services.video_editor import render_from_version_plan

router = APIRouter(prefix="/editorial", tags=["editorial"])


class GeneratePlanRequest(BaseModel):
    clip_candidate_id: int | None = None
    source_start: float | None = None
    source_end: float | None = None
    highlight_reason: str = ""
    editorial_score: float = 80.0
    burn_subtitles: bool = False
    instructions: str = ""
    task_id: str | None = None


class RenderVersionsRequest(BaseModel):
    music_id: int | None = None
    task_id: str | None = None


class UpdateVersionPlanRequest(BaseModel):
    version_plan: dict


class VersionFeedbackRequest(BaseModel):
    status: str | None = None
    rating: int | None = None
    is_best: bool | None = None


@router.post("/{media_id}/plan")
def create_editorial_plan(media_id: int, payload: GeneratePlanRequest):
    """Generate a structured 3-version Edit Decision Plan (cinematic, mass, documentary) before rendering."""
    with get_db() as conn:
        media = conn.execute("SELECT * FROM source_media WHERE id = ?", (media_id,)).fetchone()
        if not media:
            raise HTTPException(status_code=404, detail="Source media not found.")
        if media["rights_status"] != "approved":
            raise HTTPException(status_code=403, detail="Source media rights must be approved first.")

        transcript = conn.execute(
            "SELECT * FROM transcripts WHERE source_media_id = ? ORDER BY id DESC LIMIT 1",
            (media_id,),
        ).fetchone()
        segments = json.loads(transcript["segments_json"] or "[]") if transcript else []

        st = payload.source_start
        en = payload.source_end
        reason = payload.highlight_reason
        score = payload.editorial_score

        if payload.clip_candidate_id is not None:
            cand = conn.execute(
                "SELECT * FROM clip_candidates WHERE id = ?", (payload.clip_candidate_id,)
            ).fetchone()
            if cand:
                st = st if st is not None else float(cand["start_time"])
                en = en if en is not None else float(cand["end_time"])
                reason = reason or cand["reason_for_selection"] or cand["title"]
                score = float(cand["quality_score"] or 8.0) * 10.0

    duration = float(media["duration_seconds"] or (segments[-1]["end"] if segments else 15.0))
    if st is None:
        st = 0.0
    if en is None or en <= st:
        en = min(duration, st + 30.0) if duration > st else duration

    set_progress(payload.task_id, "Planning 3-version editorial cut", 35, "Analysing scene cuts & context")
    understanding = run_full_video_understanding(media_id)
    set_progress(payload.task_id, "Generating 3 distinct EDL plans", 70, "Cinematic, Mass, Documentary")

    plan = generate_three_version_plan(
        source_media_id=media_id,
        source_start=st,
        source_end=en,
        segments=segments,
        scenes=understanding["scenes"],
        video_duration=duration,
        highlight_reason=reason,
        editorial_score=score,
        clip_candidate_id=payload.clip_candidate_id,
        video_path=media["file_path"],
        burn_subtitles=payload.burn_subtitles,
        user_instructions=payload.instructions,
    )
    set_progress(payload.task_id, "3-version editorial plan ready", 100, plan["highlight_id"], status="completed")
    return plan


@router.get("/{media_id}")
def get_editorial_plans(media_id: int):
    """Return all editorial plans and their 3 versions for a source video."""
    with get_db() as conn:
        plans = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM editorial_plans WHERE source_media_id = ? ORDER BY id DESC",
                (media_id,),
            ).fetchall()
        ]
        for p in plans:
            versions = [
                dict(v)
                for v in conn.execute(
                    "SELECT * FROM clip_versions WHERE editorial_plan_id = ? ORDER BY id ASC",
                    (p["id"],),
                ).fetchall()
            ]
            for v in versions:
                v["version_plan"] = json.loads(v["version_plan_json"] or "{}")
            p["clip_versions"] = versions
            p["plan"] = json.loads(p["plan_json"] or "{}")
    return {"plans": plans}


def _render_single_version(plan_id: int, version_key: str, music_id: int | None, task_id: str | None) -> dict:
    with get_db() as conn:
        plan_row = conn.execute("SELECT * FROM editorial_plans WHERE id = ?", (plan_id,)).fetchone()
        if not plan_row:
            raise HTTPException(status_code=404, detail="Editorial plan not found.")
        ver_row = conn.execute(
            "SELECT * FROM clip_versions WHERE editorial_plan_id = ? AND version_key = ?",
            (plan_id, version_key),
        ).fetchone()
        if not ver_row:
            raise HTTPException(status_code=404, detail=f"Version '{version_key}' not found in plan.")

        media = conn.execute(
            "SELECT * FROM source_media WHERE id = ?", (plan_row["source_media_id"],)
        ).fetchone()
        transcript = conn.execute(
            "SELECT * FROM transcripts WHERE source_media_id = ? ORDER BY id DESC LIMIT 1",
            (plan_row["source_media_id"],),
        ).fetchone()
        segments = json.loads(transcript["segments_json"] or "[]") if transcript else []

        music_path = None
        if music_id is not None:
            mus = conn.execute("SELECT * FROM music_library WHERE id = ?", (music_id,)).fetchone()
            if mus and mus["license_confirmed"]:
                music_path = mus["file_path"]
        elif version_key != "documentary":
            mus = conn.execute(
                "SELECT * FROM music_library WHERE license_confirmed = 1 ORDER BY RANDOM() LIMIT 1"
            ).fetchone()
            if mus:
                music_path = mus["file_path"]

    v_plan = json.loads(ver_row["version_plan_json"])
    res = render_from_version_plan(
        source_path=media["file_path"],
        source_width=media["width"],
        source_height=media["height"],
        has_audio=bool(media["has_audio"]),
        segments=segments,
        version_plan=v_plan,
        music_path=music_path,
        task_id=task_id,
    )

    with get_db() as conn:
        clip_cur = conn.execute(
            """
            INSERT INTO generated_clips (
                source_media_id, title, file_path, output_dir,
                duration_seconds, resolution, quality_status
            ) VALUES (?, ?, ?, ?, ?, ?, 'pending_review')
            """,
            (
                media["id"],
                f"{plan_row['highlight_id']} [{version_key.upper()}]",
                res["file_path"],
                res["output_dir"],
                res["duration_seconds"],
                res["resolution"],
            ),
        )
        gen_clip_id = clip_cur.lastrowid
        conn.execute(
            "UPDATE clip_versions SET generated_clip_id = ?, duration_seconds = ?, status = 'rendered' WHERE id = ?",
            (gen_clip_id, res["duration_seconds"], ver_row["id"]),
        )

    qc = run_post_render_quality_check(
        generated_clip_id=gen_clip_id,
        file_path=res["file_path"],
        expected_duration=res["duration_seconds"],
        expected_resolution=res["resolution"],
        expect_audio=bool(media["has_audio"]),
    )
    return {"version": version_key, "generated_clip_id": gen_clip_id, **res, "quality_check": qc}


@router.post("/plans/{plan_id}/render-all")
def render_all_three_versions(plan_id: int, payload: RenderVersionsRequest | None = None):
    """Sequentially render all 3 distinct versions (cinematic, mass, documentary) from the plan."""
    task_id = payload.task_id if payload else None
    music_id = payload.music_id if payload else None
    results = []
    for idx, v_key in enumerate(("cinematic", "mass", "documentary")):
        set_progress(task_id, f"Rendering Version {idx + 1}/3: {v_key.upper()}", 15 + idx * 28, "Sequential FFmpeg render")
        results.append(_render_single_version(plan_id, v_key, music_id, None))
    set_progress(task_id, "All 3 versions rendered", 100, "Ready for comparison", status="completed")
    log_activity("editorial", f"Rendered all 3 versions for plan {plan_id}.")
    return {"plan_id": plan_id, "versions": results}


@router.post("/plans/{plan_id}/render-version/{version_key}")
def render_single_version_endpoint(plan_id: int, version_key: str, payload: RenderVersionsRequest | None = None):
    """Render or regenerate a single version without repeating full-video analysis."""
    if version_key not in {"cinematic", "mass", "documentary"}:
        raise HTTPException(status_code=400, detail="version_key must be cinematic, mass, or documentary.")
    task_id = payload.task_id if payload else None
    music_id = payload.music_id if payload else None
    res = _render_single_version(plan_id, version_key, music_id, task_id)
    set_progress(task_id, f"{version_key.upper()} rendered", 100, res["clip_filename"], status="completed")
    return res


@router.post("/plans/{plan_id}/versions/{version_key}")
def update_version_plan(plan_id: int, version_key: str, payload: UpdateVersionPlanRequest):
    """Allow manual editing of cuts, transitions, subtitles, audio, or colour in a VersionEditPlan."""
    validated = VersionEditPlan.model_validate(payload.version_plan)
    with get_db() as conn:
        cur = conn.execute(
            "UPDATE clip_versions SET version_plan_json = ?, duration_seconds = ? WHERE editorial_plan_id = ? AND version_key = ?",
            (validated.model_dump_json(), validated.duration, plan_id, version_key),
        )
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Version not found.")
    return {"updated": True, "version_key": version_key}


@router.post("/versions/{version_id}/evaluate")
def evaluate_version(version_id: int, payload: VersionFeedbackRequest):
    """Approve/reject/rate (1-5) or mark a version as best."""
    with get_db() as conn:
        ver = conn.execute("SELECT * FROM clip_versions WHERE id = ?", (version_id,)).fetchone()
        if not ver:
            raise HTTPException(status_code=404, detail="Clip version not found.")
        if payload.is_best:
            conn.execute("UPDATE clip_versions SET is_best = 0 WHERE editorial_plan_id = ?", (ver["editorial_plan_id"],))
        conn.execute(
            """
            UPDATE clip_versions SET
                status = COALESCE(?, status),
                rating = COALESCE(?, rating),
                is_best = COALESCE(?, is_best)
            WHERE id = ?
            """,
            (
                payload.status,
                payload.rating,
                1 if payload.is_best else (0 if payload.is_best is False else None),
                version_id,
            ),
        )
    return {"version_id": version_id, "status": payload.status, "rating": payload.rating, "is_best": payload.is_best}
