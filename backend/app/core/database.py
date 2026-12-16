"""Local SQLite fallback database for DAASTER."""

import sqlite3
from pathlib import Path
from contextlib import contextmanager
from typing import Iterator

from app.core.config import settings

DEFAULT_KEYWORDS = [
    '"Joseph Vijay"',
    '"Actor Joseph Vijay"',
    '"Thalapathy Vijay"',
    '"Actor Vijay" Tamil',
    '"Vijay" old interview',
    '"Joseph Vijay" rare interview',
    '"Vijay" early career interview',
    '"Vijay" old TV interview',
    '"Vijay" old speech',
    '"Vijay" old audio launch',
    '"Vijay" old press meet',
    '"Vijay" rare public appearance',
    '"Vijay" behind the scenes',
    '"Vijay" old event recording',
    '"Joseph Vijay" archive footage',
    'நடிகர் விஜய்',
    'ஜோசப் விஜய்',
    'தளபதி விஜய்',
    'விஜய் பழைய பேட்டி',
    'விஜய் அரிய காணொளி',
    'விஜய் பழைய நிகழ்ச்சி',
    'விஜய் பழைய பேச்சு',
    'விஜய் ஆரம்பகால பேட்டி',
]


def get_db_path() -> Path:
    """Return the path to the local SQLite database."""
    data_dir = Path(settings.DAASTER_DATA_DIR)
    data_dir.mkdir(parents=True, exist_ok=True)
    return data_dir / "daaster.db"


@contextmanager
def get_db() -> Iterator[sqlite3.Connection]:
    """Yield a SQLite connection with row factory enabled."""
    conn = sqlite3.connect(str(get_db_path()))
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def log_activity(module: str, message: str, level: str = "info") -> None:
    """Write an entry to activity_logs."""
    with get_db() as conn:
        conn.execute(
            "INSERT INTO activity_logs (level, module, message) VALUES (?, ?, ?)",
            (level, module, message),
        )


def init_db() -> None:
    """Initialize core SQLite tables and seed default discovery keywords & automation settings."""
    with get_db() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS discovery_keywords (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                keyword TEXT UNIQUE NOT NULL,
                is_default INTEGER DEFAULT 0,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS discovered_videos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                youtube_video_id TEXT UNIQUE NOT NULL,
                title TEXT NOT NULL,
                channel_name TEXT,
                published_at TEXT,
                view_count INTEGER DEFAULT 0,
                duration_seconds INTEGER,
                thumbnail_url TEXT,
                video_url TEXT NOT NULL,
                discovery_status TEXT DEFAULT 'candidate',
                fetched_at TEXT DEFAULT CURRENT_TIMESTAMP,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS source_media (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                file_name TEXT NOT NULL,
                file_path TEXT NOT NULL,
                file_hash TEXT UNIQUE NOT NULL,
                source_url TEXT,
                source_channel TEXT,
                rights_status TEXT DEFAULT 'pending_review',
                rights_notes TEXT,
                permission_confirmed INTEGER DEFAULT 0,
                duration_seconds REAL,
                width INTEGER,
                height INTEGER,
                fps REAL,
                video_codec TEXT,
                audio_codec TEXT,
                has_audio INTEGER DEFAULT 0,
                file_size_bytes INTEGER DEFAULT 0,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS transcripts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source_media_id INTEGER NOT NULL,
                language TEXT,
                model_used TEXT,
                full_text TEXT,
                segments_json TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS clip_candidates (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source_media_id INTEGER NOT NULL,
                transcript_id INTEGER NOT NULL,
                start_time REAL NOT NULL,
                end_time REAL NOT NULL,
                title TEXT NOT NULL,
                topic TEXT,
                opening_hook TEXT,
                transcript_excerpt TEXT,
                reason_for_selection TEXT,
                quality_score REAL DEFAULT 0,
                confidence REAL DEFAULT 0,
                status TEXT DEFAULT 'pending',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS music_library (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                file_name TEXT NOT NULL,
                file_path TEXT NOT NULL,
                category TEXT DEFAULT 'epic_cinematic',
                duration_seconds REAL,
                license_confirmed INTEGER DEFAULT 0,
                license_notes TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS render_jobs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source_media_id INTEGER,
                clip_candidate_id INTEGER,
                template_name TEXT DEFAULT 'cinematic_dialogue',
                status TEXT DEFAULT 'queued',
                progress_step TEXT DEFAULT 'queued',
                error_message TEXT,
                config_json TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS generated_clips (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                render_job_id INTEGER,
                source_media_id INTEGER,
                title TEXT NOT NULL,
                file_path TEXT NOT NULL,
                output_dir TEXT,
                captions_path TEXT,
                metadata_path TEXT,
                duration_seconds REAL,
                resolution TEXT,
                quality_warning TEXT,
                quality_status TEXT DEFAULT 'pending_review',
                captions_json TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS automation_settings (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                enabled INTEGER DEFAULT 1,
                paused INTEGER DEFAULT 0,
                schedule_morning TEXT DEFAULT '10:00',
                schedule_evening TEXT DEFAULT '18:00',
                daily_target INTEGER DEFAULT 2,
                last_run_at TEXT,
                next_run_at TEXT,
                last_status TEXT DEFAULT 'idle',
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS activity_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                level TEXT DEFAULT 'info',
                module TEXT NOT NULL,
                message TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS discovery_candidates (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                platform TEXT NOT NULL DEFAULT 'youtube',
                external_video_id TEXT NOT NULL,
                original_url TEXT NOT NULL,
                title TEXT NOT NULL,
                description TEXT DEFAULT '',
                thumbnail_url TEXT DEFAULT '',
                uploader_name TEXT DEFAULT '',
                upload_date TEXT DEFAULT '',
                view_count INTEGER,
                duration_seconds INTEGER,
                video_definition TEXT DEFAULT 'unknown',
                query_used TEXT DEFAULT '',
                identity_score REAL DEFAULT 0,
                source_credibility_score REAL DEFAULT 0,
                quality_score REAL DEFAULT 0,
                originality_score REAL DEFAULT 50,
                historical_rarity_score REAL DEFAULT 0,
                final_score REAL DEFAULT 0,
                classification TEXT DEFAULT 'Unclassified',
                authenticity_status TEXT DEFAULT 'Needs human verification',
                originality_status TEXT DEFAULT 'Insufficient evidence',
                metadata_quality_confidence TEXT DEFAULT 'Unknown',
                actual_source_quality TEXT DEFAULT 'Not inspected',
                final_export_quality TEXT DEFAULT 'Not rendered',
                discovery_status TEXT DEFAULT 'candidate',
                is_famous_repost INTEGER DEFAULT 0,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(platform, external_video_id)
            );

            CREATE TABLE IF NOT EXISTS video_fingerprints (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source_media_id INTEGER NOT NULL,
                sha256 TEXT NOT NULL,
                frame_phashes TEXT DEFAULT '[]',
                audio_fingerprint TEXT DEFAULT '',
                transcript_fingerprint TEXT DEFAULT '',
                duration REAL,
                resolution TEXT DEFAULT '',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS known_famous_clips (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                platform TEXT NOT NULL DEFAULT 'youtube',
                source_url TEXT NOT NULL UNIQUE,
                uploader TEXT DEFAULT '',
                upload_date TEXT DEFAULT '',
                event_name TEXT DEFAULT '',
                transcript_fingerprint TEXT DEFAULT '',
                audio_fingerprint TEXT DEFAULT '',
                frame_phashes TEXT DEFAULT '[]',
                fingerprint_reference TEXT DEFAULT '',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS candidate_review (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                candidate_id INTEGER NOT NULL UNIQUE,
                review_status TEXT DEFAULT 'pending',
                reviewer_notes TEXT DEFAULT '',
                rights_status TEXT DEFAULT 'unverified',
                final_decision TEXT DEFAULT 'pending',
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS apify_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                actor_id TEXT NOT NULL,
                input_json TEXT DEFAULT '{}',
                run_id TEXT DEFAULT '',
                dataset_id TEXT DEFAULT '',
                status TEXT DEFAULT 'pending',
                items_count INTEGER DEFAULT 0,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS document_imports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                document_name TEXT NOT NULL,
                file_type TEXT NOT NULL,
                extracted_count INTEGER DEFAULT 0,
                valid_count INTEGER DEFAULT 0,
                invalid_count INTEGER DEFAULT 0,
                duplicate_count INTEGER DEFAULT 0,
                unsupported_count INTEGER DEFAULT 0,
                items_json TEXT DEFAULT '[]',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS video_analysis_cache (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source_media_id INTEGER NOT NULL UNIQUE,
                file_hash TEXT NOT NULL,
                scenes_json TEXT DEFAULT '[]',
                audio_events_json TEXT DEFAULT '[]',
                visual_samples_json TEXT DEFAULT '[]',
                context_summary TEXT DEFAULT '',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS clip_feedback (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                generated_clip_id INTEGER NOT NULL,
                render_job_id INTEGER,
                rating_label TEXT NOT NULL,
                reason_category TEXT DEFAULT '',
                notes TEXT DEFAULT '',
                editing_config_json TEXT DEFAULT '{}',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS user_preferences (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                preferred_duration INTEGER DEFAULT 30,
                preferred_preset TEXT DEFAULT 'cinematic',
                preferred_font TEXT DEFAULT 'Arial',
                preferred_subtitle_style TEXT DEFAULT 'Classic White',
                preferred_subtitle_color TEXT DEFAULT '#FFFFFF',
                preferred_music_category TEXT DEFAULT 'epic_cinematic',
                preferred_crop_mode TEXT DEFAULT 'smart_subject',
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS quality_reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                generated_clip_id INTEGER NOT NULL,
                passed INTEGER DEFAULT 0,
                checks_json TEXT DEFAULT '[]',
                summary TEXT DEFAULT '',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS custom_fonts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                font_name TEXT NOT NULL,
                file_path TEXT NOT NULL,
                category TEXT DEFAULT 'sans',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS editorial_plans (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                highlight_id TEXT UNIQUE NOT NULL,
                source_media_id INTEGER NOT NULL,
                clip_candidate_id INTEGER,
                source_start REAL NOT NULL,
                source_end REAL NOT NULL,
                recommended_duration REAL NOT NULL,
                highlight_reason TEXT DEFAULT '',
                editorial_score REAL DEFAULT 0,
                context_summary TEXT DEFAULT '',
                plan_json TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS clip_versions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                editorial_plan_id INTEGER NOT NULL,
                generated_clip_id INTEGER,
                version_key TEXT NOT NULL,
                duration_seconds REAL DEFAULT 0,
                opening_strategy TEXT DEFAULT '',
                closing_strategy TEXT DEFAULT '',
                version_plan_json TEXT NOT NULL,
                status TEXT DEFAULT 'planned',
                rating INTEGER,
                is_best INTEGER DEFAULT 0,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );
            """
        )

        # Ensure new columns exist if upgrading from Phase 1 schema
        migrations = {
            "discovered_videos": [
                ("fetched_at", "TEXT"),
            ],
            "source_media": [
                ("permission_confirmed", "INTEGER DEFAULT 0"),
                ("fps", "REAL"),
                ("video_codec", "TEXT"),
                ("audio_codec", "TEXT"),
                ("has_audio", "INTEGER DEFAULT 0"),
                ("file_size_bytes", "INTEGER DEFAULT 0"),
            ],
            "transcripts": [
                ("model_used", "TEXT"),
            ],
            "render_jobs": [
                ("clip_candidate_id", "INTEGER"),
                ("template_name", "TEXT DEFAULT 'cinematic_dialogue'"),
                ("progress_step", "TEXT DEFAULT 'queued'"),
                ("config_json", "TEXT"),
            ],
            "generated_clips": [
                ("source_media_id", "INTEGER"),
                ("output_dir", "TEXT"),
                ("captions_path", "TEXT"),
                ("metadata_path", "TEXT"),
                ("quality_warning", "TEXT"),
                ("captions_json", "TEXT"),
            ],
            "discovery_candidates": [
                ("presence_classification", "TEXT DEFAULT 'UNCERTAIN'"),
                ("presence_evidence", "TEXT DEFAULT ''"),
                ("provenance_type", "TEXT DEFAULT 'Unknown provenance'"),
                ("event_date", "TEXT DEFAULT ''"),
            ],
            "clip_candidates": [
                ("editing_instructions", "TEXT DEFAULT ''"),
                ("score_breakdown_json", "TEXT DEFAULT '{}'"),
                ("duration_mode", "TEXT DEFAULT '30s'"),
                ("context_before", "TEXT DEFAULT ''"),
                ("context_after", "TEXT DEFAULT ''"),
                ("emotional_tone", "TEXT DEFAULT ''"),
            ],
            "clip_feedback": [
                ("rating_score", "INTEGER"),
                ("version_key", "TEXT DEFAULT ''"),
                ("is_best", "INTEGER DEFAULT 0"),
            ],
            "user_preferences": [
                ("preferred_duration_range", "TEXT DEFAULT '20-40s'"),
                ("preferred_transition_frequency", "TEXT DEFAULT 'low'"),
                ("preferred_zoom_frequency", "TEXT DEFAULT 'moderate'"),
                ("preferred_music_intensity", "TEXT DEFAULT 'subtle'"),
                ("preferred_colour_grading", "TEXT DEFAULT 'cinematic_neutral'"),
                ("preferred_opening_style", "TEXT DEFAULT 'strong_hook'"),
                ("preferred_ending_style", "TEXT DEFAULT 'natural_conclusion'"),
                ("preferred_cut_density", "TEXT DEFAULT 'balanced'"),
            ],
        }
        for table, cols in migrations.items():
            existing_cols = {
                row["name"]
                for row in conn.execute(f"PRAGMA table_info({table})").fetchall()
            }
            for col, col_type in cols:
                if col not in existing_cols:
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {col_type}")

        # Ensure all default entity-aware keywords exist without removing user keywords
        conn.executemany(
            "INSERT OR IGNORE INTO discovery_keywords (keyword, is_default) VALUES (?, 1)",
            [(kw,) for kw in DEFAULT_KEYWORDS],
        )

        # Seed automation_settings & user_preferences singleton rows
        conn.execute(
            """
            INSERT OR IGNORE INTO automation_settings (id, enabled, paused, schedule_morning, schedule_evening, daily_target)
            VALUES (1, 1, 0, '10:00', '18:00', ?)
            """,
            (settings.DAILY_TARGET,),
        )
        conn.execute(
            "INSERT OR IGNORE INTO user_preferences (id) VALUES (1)"
        )
