"""Sequential daily production automation runner (DAASTER 2.0)."""

import json
from datetime import datetime, timezone
from pathlib import Path

from app.core.config import settings
from app.core.database import get_db, log_activity
from app.services.youtube import search_youtube_videos
from app.services.transcription import transcribe_video
from app.services.video_analysis_service import run_full_video_understanding
from app.services.highlight_detection_service import detect_highlights_full_video
from app.services.gemini_ai import generate_social_metadata
from app.services.video_editor import render_vertical_clip
from app.services.quality_control_service import run_post_render_quality_check
from app.api.discovery import _score_and_upsert_candidate


def run_production_cycle(force: bool = False) -> dict:
    """Run one sequential production cycle toward the daily target."""
    with get_db() as conn:
        auto = dict(
            conn.execute("SELECT * FROM automation_settings WHERE id = 1").fetchone()
        )
        prefs = dict(
            conn.execute("SELECT * FROM user_preferences WHERE id = 1").fetchone()
        )
        if auto["paused"] and not force:
            return {"status": "paused", "message": "Automation is currently paused."}

        daily_count = conn.execute(
            "SELECT COUNT(*) FROM generated_clips WHERE date(created_at) = date('now')"
        ).fetchone()[0]

        if daily_count >= auto["daily_target"] and not force:
            return {
                "status": "target_reached",
                "daily_count": daily_count,
                "daily_target": auto["daily_target"],
                "message": "Daily production target already reached.",
            }

    # Step 1: Discover new YouTube candidates into discovery_candidates with entity & presence filtering
    discovery_summary = {"fetched": 0, "inserted": 0, "rejected": 0}
    try:
        with get_db() as conn:
            kw_row = conn.execute(
                "SELECT keyword FROM discovery_keywords ORDER BY RANDOM() LIMIT 1"
            ).fetchone()
        kw = kw_row["keyword"] if kw_row else '"Joseph Vijay"'
        if settings.YOUTUBE_API_KEY.strip():
            items = search_youtube_videos(kw, max_results=10, order="relevance")
            discovery_summary["fetched"] = len(items)
            with get_db() as conn:
                for item in items:
                    created, row = _score_and_upsert_candidate(
                        conn,
                        platform="youtube",
                        external_video_id=item["youtube_video_id"],
                        original_url=item["video_url"],
                        title=item["title"],
                        description=item.get("description", ""),
                        thumbnail_url=item["thumbnail_url"],
                        uploader_name=item["channel_name"],
                        upload_date=item["published_at"],
                        view_count=item["view_count"],
                        duration_seconds=item["duration_seconds"],
                        video_definition=item.get("video_definition", "unknown"),
                        query_used=kw,
                    )
                    if created:
                        if row["discovery_status"] == "rejected":
                            discovery_summary["rejected"] += 1
                        else:
                            discovery_summary["inserted"] += 1
    except Exception as exc:
        log_activity("automation", f"Discovery step warning: {exc}", level="warning")

    # Step 2: Loop over approved local source videos (least-used first)
    with get_db() as conn:
        sources = conn.execute(
            """
            SELECT sm.* FROM source_media sm
            WHERE sm.rights_status = 'approved'
              AND sm.permission_confirmed = 1
              AND sm.has_audio = 1
            ORDER BY (
                SELECT COUNT(*) FROM generated_clips gc WHERE gc.source_media_id = sm.id
            ) ASC, sm.id ASC
            """
        ).fetchall()

    if not sources:
        now_iso = datetime.now(timezone.utc).isoformat()
        with get_db() as conn:
            conn.execute(
                "UPDATE automation_settings SET last_run_at = ?, last_status = 'no_approved_media', updated_at = CURRENT_TIMESTAMP WHERE id = 1",
                (now_iso,),
            )
        log_activity(
            "automation",
            "No approved local source media available. Skipping render (never downloads YouTube).",
            level="warning",
        )
        return {
            "status": "no_approved_media",
            "discovery": discovery_summary,
            "message": "No approved local source video available.",
        }

    source = sources[0]
    media_id = source["id"]

    # Step 3: Transcribe + Full Video Understanding if needed
    with get_db() as conn:
        transcript = conn.execute(
            "SELECT * FROM transcripts WHERE source_media_id = ? ORDER BY id DESC LIMIT 1",
            (media_id,),
        ).fetchone()

    if not transcript:
        tr = transcribe_video(source["file_path"])
        with get_db() as conn:
            cur = conn.execute(
                """
                INSERT INTO transcripts (source_media_id, language, model_used, full_text, segments_json)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    media_id,
                    tr["language"],
                    tr["model_used"],
                    tr["full_text"],
                    json.dumps(tr["segments"], ensure_ascii=False),
                ),
            )
            transcript = conn.execute(
                "SELECT * FROM transcripts WHERE id = ?", (cur.lastrowid,)
            ).fetchone()

    segments = json.loads(transcript["segments_json"] or "[]")
    understanding = run_full_video_understanding(media_id)

    # Step 4: Pick an unrendered highlight candidate or run full-video highlight detection
    with get_db() as conn:
        candidate = conn.execute(
            """
            SELECT cc.* FROM clip_candidates cc
            WHERE cc.source_media_id = ? AND cc.status != 'rejected'
              AND cc.id NOT IN (
                  SELECT COALESCE(rj.clip_candidate_id, -1) FROM render_jobs rj WHERE rj.status = 'completed'
              )
            ORDER BY cc.quality_score DESC, cc.id ASC LIMIT 1
            """,
            (media_id,),
        ).fetchone()

    if not candidate:
        duration = float(source["duration_seconds"] or (segments[-1]["end"] if segments else 0))
        selected = detect_highlights_full_video(
            source_media_id=media_id,
            segments=segments,
            scenes=understanding["scenes"],
            audio_events=understanding["audio_events"],
            video_duration=duration,
        )
        if not selected:
            return {"status": "no_clips_selected", "discovery": discovery_summary}
        with get_db() as conn:
            for c in selected:
                conn.execute(
                    """
                    INSERT INTO clip_candidates (
                        source_media_id, transcript_id, start_time, end_time,
                        title, topic, opening_hook, transcript_excerpt,
                        reason_for_selection, quality_score, confidence, status,
                        editing_instructions, score_breakdown_json, duration_mode
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'approved', ?, ?, ?)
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
                        c.get("duration_mode", "preferred_30"),
                    ),
                )
            candidate = conn.execute(
                "SELECT * FROM clip_candidates WHERE source_media_id = ? ORDER BY quality_score DESC, id ASC LIMIT 1",
                (media_id,),
            ).fetchone()

    # Step 5: Pick an optional licensed music track
    with get_db() as conn:
        music = conn.execute(
            "SELECT * FROM music_library WHERE license_confirmed = 1 ORDER BY RANDOM() LIMIT 1"
        ).fetchone()

    # Step 6: Render sequentially using learned user_preferences
    preset_to_use = prefs.get("preferred_preset") or "cinematic"
    crop_mode_to_use = prefs.get("preferred_crop_mode") or "smart_subject"
    sub_style_to_use = prefs.get("preferred_subtitle_style")

    render_result = render_vertical_clip(
        source_path=source["file_path"],
        source_width=source["width"],
        source_height=source["height"],
        source_fps=source["fps"],
        has_audio=bool(source["has_audio"]),
        start_time=float(candidate["start_time"]),
        end_time=float(candidate["end_time"]),
        segments=segments,
        music_path=music["file_path"] if music else None,
        template_name=preset_to_use,
        subtitle_preset=sub_style_to_use,
        crop_mode=crop_mode_to_use,
    )

    social = generate_social_metadata(
        title=candidate["title"],
        transcript_excerpt=candidate["transcript_excerpt"] or "",
        topic=candidate["topic"] or "Cinema & Life",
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
        f"HASHTAGS: {' '.join(social.hashtags)}\n"
    )
    captions_path.write_text(captions_text, encoding="utf-8")
    (day_dir / "captions.txt").write_text(captions_text, encoding="utf-8")
    meta_json = json.dumps(
        {
            "clip_file": render_result["clip_filename"],
            "source_media_id": media_id,
            "social": social.model_dump(),
        },
        indent=2,
    )
    metadata_path.write_text(meta_json, encoding="utf-8")
    (day_dir / "metadata.json").write_text(meta_json, encoding="utf-8")

    now_iso = datetime.now(timezone.utc).isoformat()
    with get_db() as conn:
        cur = conn.execute(
            """
            INSERT INTO generated_clips (
                source_media_id, title, file_path, output_dir,
                captions_path, metadata_path, duration_seconds, resolution,
                quality_warning, quality_status, captions_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending_review', ?)
            """,
            (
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
        clip_id = cur.lastrowid
        conn.execute(
            "UPDATE automation_settings SET last_run_at = ?, last_status = 'completed', updated_at = CURRENT_TIMESTAMP WHERE id = 1",
            (now_iso,),
        )

    qc = run_post_render_quality_check(
        generated_clip_id=clip_id,
        file_path=render_result["file_path"],
        expected_duration=render_result["duration_seconds"],
        expected_resolution=render_result["resolution"],
        expect_audio=bool(source["has_audio"]) or music is not None,
    )

    log_activity(
        "automation",
        f"Automated production completed: {render_result['clip_filename']} (QC={'PASS' if qc['passed'] else 'FAIL'}).",
    )
    return {
        "status": "completed",
        "discovery": discovery_summary,
        "output_file": render_result["file_path"],
        "quality_check": qc,
    }
