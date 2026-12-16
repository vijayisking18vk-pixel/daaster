"""Technical video quality assessment using FFprobe and FFmpeg."""

import json
import subprocess
from pathlib import Path
from typing import Any

from app.services.ffprobe import find_binary


def assess_source_quality(file_path: str | Path) -> dict[str, Any]:
    """Measure resolution, bitrate, fps, aspect ratio, audio availability, and quality tier."""
    ffprobe = find_binary("ffprobe")
    if not ffprobe:
        return {
            "actual_source_quality": "FFprobe unavailable",
            "quality_score": 50.0,
            "reject_recommended": False,
            "warnings": ["FFprobe not found."],
        }

    cmd = [
        ffprobe,
        "-v",
        "quiet",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(file_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        return {
            "actual_source_quality": "Inspection failed",
            "quality_score": 0.0,
            "reject_recommended": True,
            "warnings": ["Could not probe media streams."],
        }

    data = json.loads(proc.stdout or "{}")
    streams = data.get("streams", [])
    fmt = data.get("format", {})
    v = next((s for s in streams if s.get("codec_type") == "video"), None)
    a = next((s for s in streams if s.get("codec_type") == "audio"), None)

    width = int(v["width"]) if v and v.get("width") else 0
    height = int(v["height"]) if v and v.get("height") else 0
    bitrate = int(fmt.get("bit_rate") or 0)
    fps = 0.0
    if v and v.get("r_frame_rate") and "/" in v["r_frame_rate"]:
        num, den = v["r_frame_rate"].split("/", 1)
        if float(den) > 0:
            fps = round(float(num) / float(den), 2)

    warnings: list[str] = []
    score = 50.0
    reject = False

    min_dim = min(width, height) if width and height else 0
    if min_dim >= 1080:
        score = 92.0
        tier = f"Preferred HD ({width}x{height})"
    elif min_dim >= 720:
        score = 75.0
        tier = f"Secondary HD ({width}x{height})"
    elif min_dim >= 480:
        score = 50.0
        tier = f"Low resolution ({width}x{height})"
        warnings.append("Source is below 720p.")
    else:
        score = 20.0
        tier = f"Reject: pixelated ({width}x{height})"
        warnings.append("Source resolution is too low for clean vertical export.")
        reject = True

    if fps and fps < 24:
        score -= 10
        warnings.append(f"Low frame rate ({fps} fps).")

    if bitrate and bitrate < 400_000:
        score -= 15
        warnings.append("Heavy compression detected (low bitrate < 400 kbps).")

    if a is None:
        score -= 20
        warnings.append("No audio stream present.")

    aspect = round(width / height, 2) if width and height else 0.0

    return {
        "actual_source_quality": tier,
        "quality_score": max(0.0, min(100.0, score)),
        "width": width,
        "height": height,
        "fps": fps,
        "bitrate_kbps": round(bitrate / 1000, 1) if bitrate else None,
        "aspect_ratio": aspect,
        "has_audio": a is not None,
        "reject_recommended": reject,
        "warnings": warnings,
    }
