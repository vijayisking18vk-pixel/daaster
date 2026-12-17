"""Scene transition detection powered by PySceneDetect (AdaptiveDetector) with FFmpeg fallback."""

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
    """Detect visual scene transitions using PySceneDetect (AdaptiveDetector), with FFmpeg fallback."""
    scenes: list[dict[str, Any]] = []
    try:
        from scenedetect import AdaptiveDetector, open_video, SceneManager

        video = open_video(str(video_path))
        sm = SceneManager()
        sm.auto_downscale = True
        sm.add_detector(AdaptiveDetector())
        sm.detect_scenes(video=video, show_progress=False)
        scene_list = sm.get_scene_list()
        for start_tc, end_tc in scene_list[1:]:
            ts = round(float(start_tc.get_seconds()), 2)
            if not scenes or ts - scenes[-1]["timestamp"] >= 0.8:
                scenes.append({"timestamp": ts, "type": "pyscenedetect_cut"})
                if len(scenes) >= max_scenes:
                    break
        if scenes:
            return scenes
    except Exception:
        pass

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
