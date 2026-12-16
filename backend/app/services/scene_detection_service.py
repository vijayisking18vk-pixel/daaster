"""FFmpeg-based lightweight scene transition detection across full video duration."""

import re
import subprocess
from pathlib import Path
from typing import Any

from app.services.ffprobe import find_binary

_PTS_TIME_RE = re.compile(r"pts_time:([0-9.]+)")


def detect_scene_transitions(
    video_path: str | Path,
    threshold: float = 0.35,
    max_scenes: int = 120,
) -> list[dict[str, Any]]:
    """Detect visual scene transitions using FFmpeg without loading video into RAM."""
    ffmpeg = find_binary("ffmpeg")
    if not ffmpeg:
        return []

    cmd = [
        ffmpeg,
        "-v",
        "info",
        "-i",
        str(video_path),
        "-vf",
        f"scale=320:-1,select='gt(scene,{threshold})',showinfo",
        "-f",
        "null",
        "-",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    output = proc.stderr or ""

    scenes: list[dict[str, Any]] = []
    for line in output.splitlines():
        if "showinfo" in line and "pts_time:" in line:
            m = _PTS_TIME_RE.search(line)
            if m:
                ts = round(float(m.group(1)), 2)
                if not scenes or ts - scenes[-1]["timestamp"] >= 1.0:
                    scenes.append({"timestamp": ts, "type": "scene_cut"})
                    if len(scenes) >= max_scenes:
                        break
    return scenes
