"""DAASTER 3.0 Editing Preferences & Feedback Engine (learns from ratings & editorial directives)."""

import json
from typing import Any

from app.core.database import get_db, log_activity

FEEDBACK_LABELS = [
    "Excellent",
    "Good",
    "Average",
    "Bad",
    "Wrong moment",
    "Wrong beginning",
    "Wrong ending",
    "Bad subtitles",
    "Bad crop",
    "Bad music",
    "Too many effects",
    "Not cinematic enough",
    "Duplicate content",
    "More cinematic editing",
    "Faster cuts",
    "Fewer transitions",
    "Stronger opening hooks",
    "Better subtitle styles",
    "Shorter clips",
    "Longer clips",
    "Less background music",
    "More natural editing",
    "Incorrect cut",
    "Missed moment",
]


def record_clip_feedback(
    generated_clip_id: int,
    rating_label: str,
    reason_category: str = "",
    notes: str = "",
    rating_score: int | None = None,
    version_key: str = "",
    is_best: bool = False,
) -> dict[str, Any]:
    """Save feedback/rating and update user_preferences so future plans adapt."""
    with get_db() as conn:
        clip = conn.execute(
            "SELECT * FROM generated_clips WHERE id = ?", (generated_clip_id,)
        ).fetchone()
        if not clip:
            raise ValueError("Generated clip not found.")

        job = None
        if clip["render_job_id"]:
            job = conn.execute(
                "SELECT * FROM render_jobs WHERE id = ?", (clip["render_job_id"],)
            ).fetchone()

        config_json = job["config_json"] if job and job["config_json"] else "{}"
        conn.execute(
            """
            INSERT INTO clip_feedback (
                generated_clip_id, render_job_id, rating_label, reason_category, notes,
                editing_config_json, rating_score, version_key, is_best
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                generated_clip_id,
                clip["render_job_id"],
                rating_label,
                reason_category,
                notes,
                config_json,
                rating_score,
                version_key,
                1 if is_best else 0,
            ),
        )

        is_positive = rating_label in {"Excellent", "Good"} or (rating_score is not None and rating_score >= 4) or is_best
        new_q_status = "approved" if is_positive else ("rejected" if rating_label != "Average" else "pending_review")
        conn.execute(
            "UPDATE generated_clips SET quality_status = ? WHERE id = ?",
            (new_q_status, generated_clip_id),
        )

        prefs = dict(conn.execute("SELECT * FROM user_preferences WHERE id = 1").fetchone())
        cur_dur = int(prefs.get("preferred_duration") or 30)

        # Apply explicit editorial directives
        if rating_label == "More cinematic editing":
            conn.execute("UPDATE user_preferences SET preferred_preset = 'cinematic' WHERE id = 1")
        elif rating_label == "Faster cuts":
            conn.execute("UPDATE user_preferences SET preferred_cut_density = 'fast', preferred_preset = 'mass' WHERE id = 1")
        elif rating_label == "Fewer transitions":
            conn.execute("UPDATE user_preferences SET preferred_transition_frequency = 'minimal' WHERE id = 1")
        elif rating_label == "Less background music":
            conn.execute("UPDATE user_preferences SET preferred_music_intensity = 'minimal' WHERE id = 1")
        elif rating_label == "More natural editing":
            conn.execute("UPDATE user_preferences SET preferred_preset = 'documentary', preferred_zoom_frequency = 'minimal' WHERE id = 1")
        elif rating_label == "Too many effects":
            conn.execute("UPDATE user_preferences SET preferred_zoom_frequency = 'minimal', preferred_transition_frequency = 'minimal' WHERE id = 1")
        elif rating_label == "Shorter clips":
            conn.execute(
                "UPDATE user_preferences SET preferred_duration = ?, preferred_duration_range = '15-25s' WHERE id = 1",
                (max(12, cur_dur - 6),),
            )
        elif rating_label == "Longer clips":
            conn.execute(
                "UPDATE user_preferences SET preferred_duration = ?, preferred_duration_range = '30-50s' WHERE id = 1",
                (min(55, cur_dur + 8),),
            )
        elif rating_label == "Stronger opening hooks":
            conn.execute("UPDATE user_preferences SET preferred_opening_style = 'strong_cold_open' WHERE id = 1")

        # Reinforce positive/best version choices
        if is_positive:
            dur = int(round(float(clip["duration_seconds"] or cur_dur)))
            learned_preset = version_key if version_key in {"cinematic", "mass", "documentary"} else None
            conn.execute(
                """
                UPDATE user_preferences SET
                    preferred_duration = ?,
                    preferred_preset = COALESCE(?, preferred_preset),
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = 1
                """,
                (max(10, min(60, dur)), learned_preset),
            )

        updated_prefs = dict(conn.execute("SELECT * FROM user_preferences WHERE id = 1").fetchone())

    log_activity("feedback", f"Recorded '{rating_label}' (score={rating_score}) for clip {generated_clip_id}.")
    return {
        "clip_id": generated_clip_id,
        "rating_label": rating_label,
        "quality_status": new_q_status,
        "preferences": updated_prefs,
    }


def reset_editorial_preferences() -> dict[str, Any]:
    """Reset user editorial preferences back to balanced defaults."""
    with get_db() as conn:
        conn.execute(
            """
            UPDATE user_preferences SET
                preferred_duration = 30,
                preferred_preset = 'cinematic',
                preferred_font = 'Arial',
                preferred_subtitle_style = 'Classic White',
                preferred_subtitle_color = '#FFFFFF',
                preferred_music_category = 'epic_cinematic',
                preferred_crop_mode = 'smart_subject',
                preferred_duration_range = '20-40s',
                preferred_transition_frequency = 'low',
                preferred_zoom_frequency = 'moderate',
                preferred_music_intensity = 'subtle',
                preferred_colour_grading = 'cinematic_neutral',
                preferred_opening_style = 'strong_hook',
                preferred_ending_style = 'natural_conclusion',
                preferred_cut_density = 'balanced',
                updated_at = CURRENT_TIMESTAMP
            WHERE id = 1
            """
        )
        prefs = dict(conn.execute("SELECT * FROM user_preferences WHERE id = 1").fetchone())
    log_activity("feedback", "Editorial preferences reset to defaults.")
    return prefs


def get_preferences_and_feedback() -> dict[str, Any]:
    with get_db() as conn:
        prefs = dict(conn.execute("SELECT * FROM user_preferences WHERE id = 1").fetchone())
        history = [
            dict(r)
            for r in conn.execute(
                """
                SELECT cf.*, gc.title as clip_title
                FROM clip_feedback cf
                LEFT JOIN generated_clips gc ON gc.id = cf.generated_clip_id
                ORDER BY cf.id DESC LIMIT 50
                """
            ).fetchall()
        ]
    return {"preferences": prefs, "feedback": history, "labels": FEEDBACK_LABELS}
