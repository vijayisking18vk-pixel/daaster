"""Full-video understanding engine: FFprobe, Scene Detection, Audio Events, Adaptive Frame Sampling, and Cache."""

import json
import subprocess
import uuid
import wave
from pathlib import Path
from typing import Any
import numpy as np

from app.core.config import settings
from app.core.database import get_db, log_activity
from app.services.ffprobe import find_binary, probe_media
from app.services.scene_detection_service import detect_scene_transitions
from app.services.transcription import extract_audio_wav


def analyze_audio_events(video_path: str | Path) -> list[dict[str, Any]]:
    """Detect high-energy peaks (laughter/applause/excitement) and silences across full audio."""
    temp_dir = Path(settings.DAASTER_DATA_DIR).parent / "temp"
    try:
        wav_path = extract_audio_wav(video_path, temp_dir)
    except Exception:
        return []

    events: list[dict[str, Any]] = []
    try:
        with wave.open(str(wav_path), "rb") as wf:
            rate = wf.getframerate()
            raw = wf.readframes(wf.getnframes())
        samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
        if len(samples) < rate:
            return []

        win = rate  # 1-second windows
        rms_values = [
            float(np.sqrt(np.mean(samples[i : i + win] ** 2)))
            for i in range(0, len(samples) - win + 1, win)
        ]
        if not rms_values:
            return []

        median_rms = float(np.median(rms_values)) or 0.01
        for sec_idx, rms in enumerate(rms_values):
            if rms > max(0.08, median_rms * 2.1):
                events.append({"timestamp": float(sec_idx), "type": "high_energy_reaction", "rms": round(rms, 3)})
            elif rms < 0.006:
                events.append({"timestamp": float(sec_idx), "type": "silence_pause", "rms": round(rms, 4)})
    finally:
        wav_path.unlink(missing_ok=True)
    return events[:200]


def sample_representative_frames(
    video_path: str | Path,
    duration: float,
    scenes: list[dict[str, Any]],
    max_frames: int = 12,
) -> list[str]:
    """Sample low-resolution (480px) analytical frames across the full video duration."""
    ffmpeg = find_binary("ffmpeg")
    if not ffmpeg or duration <= 0:
        return []

    temp_dir = Path(settings.DAASTER_DATA_DIR).parent / "temp" / f"frames_{uuid.uuid4().hex[:8]}"
    temp_dir.mkdir(parents=True, exist_ok=True)

    # Uniform timestamps across entire video + up to 4 scene-cut timestamps
    step = max(2.0, duration / max(1, max_frames - 4))
    timestamps = [round(t, 2) for t in np.arange(min(1.0, duration * 0.1), duration, step)]
    for sc in scenes[:4]:
        timestamps.append(float(sc["timestamp"]))
    timestamps = sorted(set(timestamps))[:max_frames]

    saved_paths: list[str] = []
    for idx, ts in enumerate(timestamps):
        out_jpg = temp_dir / f"frame_{idx:02d}_{ts:.1f}.jpg"
        cmd = [
            ffmpeg,
            "-y",
            "-ss",
            f"{ts:.2f}",
            "-i",
            str(video_path),
            "-vframes",
            "1",
            "-vf",
            "scale=480:-1",
            "-q:v",
            "5",
            str(out_jpg),
        ]
        proc = subprocess.run(cmd, capture_output=True, check=False)
        if proc.returncode == 0 and out_jpg.exists():
            saved_paths.append(str(out_jpg))
    return saved_paths


def run_full_video_understanding(source_media_id: int, force: bool = False) -> dict[str, Any]:
    """Run Stages A-E and cache full-video analysis so repeated edits don't re-pay AI/CPU costs."""
    with get_db() as conn:
        media = conn.execute(
            "SELECT * FROM source_media WHERE id = ?", (source_media_id,)
        ).fetchone()
        if not media:
            raise ValueError(f"Source media {source_media_id} not found.")

        cached = conn.execute(
            "SELECT * FROM video_analysis_cache WHERE source_media_id = ?",
            (source_media_id,),
        ).fetchone()
        if cached and not force and cached["file_hash"] == media["file_hash"]:
            return {
                "cached": True,
                "source_media_id": source_media_id,
                "scenes": json.loads(cached["scenes_json"] or "[]"),
                "audio_events": json.loads(cached["audio_events_json"] or "[]"),
                "visual_samples": json.loads(cached["visual_samples_json"] or "[]"),
                "context_summary": cached["context_summary"],
            }

    file_path = media["file_path"]
    meta = probe_media(file_path)
    duration = float(meta.get("duration_seconds") or media["duration_seconds"] or 0.0)
    scenes = detect_scene_transitions(file_path)
    audio_events = analyze_audio_events(file_path) if media["has_audio"] else []
    visual_samples = sample_representative_frames(file_path, duration, scenes, max_frames=10)

    context_summary = (
        f"Duration: {duration:.1f}s | Resolution: {meta.get('width')}x{meta.get('height')} | "
        f"Detected {len(scenes)} scene cuts and {len(audio_events)} audio energy/pause markers."
    )

    with get_db() as conn:
        conn.execute(
            """
            INSERT INTO video_analysis_cache (
                source_media_id, file_hash, scenes_json, audio_events_json,
                visual_samples_json, context_summary
            ) VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(source_media_id) DO UPDATE SET
                file_hash = excluded.file_hash,
                scenes_json = excluded.scenes_json,
                audio_events_json = excluded.audio_events_json,
                visual_samples_json = excluded.visual_samples_json,
                context_summary = excluded.context_summary,
                created_at = CURRENT_TIMESTAMP
            """,
            (
                source_media_id,
                media["file_hash"],
                json.dumps(scenes),
                json.dumps(audio_events),
                json.dumps(visual_samples),
                context_summary,
            ),
        )

    log_activity("video_analysis", f"Full video understanding cached for media {source_media_id}: {context_summary}")
    return {
        "cached": False,
        "source_media_id": source_media_id,
        "scenes": scenes,
        "audio_events": audio_events,
        "visual_samples": visual_samples,
        "context_summary": context_summary,
    }
