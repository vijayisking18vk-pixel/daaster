"""DAASTER Video Quality Checker: post-render validation of duration, resolution, codecs, black frames, audio."""

import json
import re
import subprocess
from pathlib import Path
from typing import Any

from app.core.database import get_db, log_activity
from app.services.ffprobe import find_binary, probe_media

_BLACK_DUR_RE = re.compile(r"black_duration:([0-9.]+)")
_MAX_VOL_RE = re.compile(r"max_volume:\s*([-\d.]+)\s*dB")


def run_post_render_quality_check(
    generated_clip_id: int,
    file_path: str | Path,
    expected_duration: float,
    expected_resolution: str = "1080x1920",
    expect_audio: bool = True,
) -> dict[str, Any]:
    """Validate rendered MP4 before marking it production-ready."""
    path = Path(file_path)
    checks: list[dict[str, Any]] = []
    passed = True

    if not path.exists() or path.stat().st_size < 10_000:
        checks.append({"check": "file_exists", "ok": False, "detail": "Output MP4 missing or empty."})
        passed = False
        meta = {}
    else:
        checks.append({"check": "file_exists", "ok": True, "detail": f"{path.stat().st_size} bytes"})
        meta = probe_media(path)

        # 1. Duration
        actual_dur = float(meta.get("duration_seconds") or 0.0)
        dur_ok = abs(actual_dur - expected_duration) <= 1.5
        checks.append({"check": "duration", "ok": dur_ok, "detail": f"{actual_dur}s (expected ~{expected_duration}s)"})
        if not dur_ok:
            passed = False

        # 2. Resolution
        actual_res = f"{meta.get('width')}x{meta.get('height')}"
        res_ok = actual_res == expected_resolution
        checks.append({"check": "resolution", "ok": res_ok, "detail": actual_res})
        if not res_ok:
            passed = False

        # 3. Codecs & FPS
        v_ok = meta.get("video_codec") == "h264"
        checks.append({"check": "video_codec", "ok": v_ok, "detail": str(meta.get("video_codec"))})
        if not v_ok:
            passed = False

        fps_ok = (meta.get("fps") or 0) >= 24
        checks.append({"check": "frame_rate", "ok": fps_ok, "detail": f"{meta.get('fps')} fps"})
        if not fps_ok:
            passed = False

        if expect_audio:
            a_ok = bool(meta.get("has_audio")) and meta.get("audio_codec") == "aac"
            checks.append({"check": "audio_codec", "ok": a_ok, "detail": str(meta.get("audio_codec"))})
            if not a_ok:
                passed = False

        # 4. Black frame check & audio peak check via FFmpeg
        ffmpeg = find_binary("ffmpeg")
        if ffmpeg:
            bf_proc = subprocess.run(
                [ffmpeg, "-i", str(path), "-vf", "blackdetect=d=0.6:pix_th=0.10", "-an", "-f", "null", "-"],
                capture_output=True, text=True, check=False,
            )
            black_durs = [float(x) for x in _BLACK_DUR_RE.findall(bf_proc.stderr or "")]
            max_black = max(black_durs) if black_durs else 0.0
            bf_ok = max_black <= 1.2
            checks.append({"check": "black_frames", "ok": bf_ok, "detail": f"max black segment {max_black:.2f}s"})
            if not bf_ok:
                passed = False

            if expect_audio and meta.get("has_audio"):
                vol_proc = subprocess.run(
                    [ffmpeg, "-i", str(path), "-vn", "-af", "volumedetect", "-f", "null", "-"],
                    capture_output=True, text=True, check=False,
                )
                m_vol = _MAX_VOL_RE.search(vol_proc.stderr or "")
                max_db = float(m_vol.group(1)) if m_vol else -10.0
                clip_ok = max_db <= 0.0
                checks.append({"check": "audio_clipping", "ok": clip_ok, "detail": f"max_volume {max_db} dB"})

    summary = "All quality checks passed." if passed else "One or more quality checks failed; review required."
    with get_db() as conn:
        conn.execute(
            "INSERT INTO quality_reports (generated_clip_id, passed, checks_json, summary) VALUES (?, ?, ?, ?)",
            (generated_clip_id, 1 if passed else 0, json.dumps(checks), summary),
        )
        if not passed:
            conn.execute(
                "UPDATE generated_clips SET quality_status = 'qc_failed' WHERE id = ?",
                (generated_clip_id,),
            )

    log_activity("quality_control", f"Clip {generated_clip_id} QC {'PASSED' if passed else 'FAILED'}: {summary}")
    return {"generated_clip_id": generated_clip_id, "passed": passed, "summary": summary, "checks": checks}
