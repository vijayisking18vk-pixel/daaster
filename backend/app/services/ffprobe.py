"""FFmpeg / FFprobe discovery and media inspection utilities."""

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any


def find_binary(name: str) -> str | None:
    """Locate ffmpeg or ffprobe on PATH or in common WinGet/Windows locations."""
    found = shutil.which(name)
    if found:
        return found

    exe = f"{name}.exe" if os.name == "nt" and not name.endswith(".exe") else name
    local_app = os.environ.get("LOCALAPPDATA", "")
    search_roots = [
        Path(local_app) / "Microsoft" / "WinGet" / "Packages",
        Path(local_app) / "Microsoft" / "WinGet" / "Links",
        Path("C:/ffmpeg/bin"),
        Path("C:/Program Files/ffmpeg/bin"),
    ]
    for root in search_roots:
        if not root.exists():
            continue
        direct = root / exe
        if direct.exists():
            return str(direct)
        for match in root.rglob(exe):
            if match.is_file():
                return str(match)
    return None


def _parse_fps(rate_str: str | None) -> float | None:
    if not rate_str or rate_str == "0/0":
        return None
    if "/" in rate_str:
        num, den = rate_str.split("/", 1)
        try:
            d = float(den)
            return round(float(num) / d, 2) if d != 0 else None
        except ValueError:
            return None
    try:
        return round(float(rate_str), 2)
    except ValueError:
        return None


def probe_media(file_path: str | Path) -> dict[str, Any]:
    """Run ffprobe on a media file and extract video/audio metadata."""
    ffprobe_bin = find_binary("ffprobe")
    if not ffprobe_bin:
        raise RuntimeError("ffprobe is not installed or not found on PATH.")

    cmd = [
        ffprobe_bin,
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
        raise RuntimeError(f"ffprobe failed: {proc.stderr.strip() or 'unknown error'}")

    data = json.loads(proc.stdout or "{}")
    streams = data.get("streams", [])
    fmt = data.get("format", {})

    video_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)

    duration_raw = fmt.get("duration") or (video_stream or {}).get("duration")
    duration_seconds = round(float(duration_raw), 2) if duration_raw else None

    return {
        "duration_seconds": duration_seconds,
        "width": int(video_stream["width"]) if video_stream and video_stream.get("width") else None,
        "height": int(video_stream["height"]) if video_stream and video_stream.get("height") else None,
        "fps": _parse_fps((video_stream or {}).get("r_frame_rate")),
        "video_codec": (video_stream or {}).get("codec_name"),
        "audio_codec": (audio_stream or {}).get("codec_name"),
        "has_audio": audio_stream is not None,
    }
