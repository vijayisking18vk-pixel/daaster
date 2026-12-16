"""CapCut-style timeline renderer: take a JSON timeline from the Studio page and ffmpeg it out.

Shape of the request:

    {
      "width": 1080, "height": 1920, "fps": 30,
      "clips": [
        {"media_id": 31, "in": 1.2, "out": 5.0, "crop_x": 50,
         "transition": "fade", "trans_dur": 0.2,
         "speed": 1.0, "volume": 1.0, "text": "Hello",
         "text_at": 0.5, "text_dur": 2.0, "text_size": 72}
      ],
      "music_id": 12, "music_vol": 0.25,
      "name": "my_edit"
    }

Everything is optional except `clips`. The output lands in D:\\DAAS with a `.mp4` name.
"""

from __future__ import annotations

import subprocess
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.core.database import get_db
from app.services.export_dir import folder

router = APIRouter(prefix="/timeline", tags=["timeline"])

_JOBS: dict[str, dict[str, Any]] = {}


class Clip(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    media_id: int
    in_: float = Field(0.0, alias="in")
    out: float = 3.0
    crop_x: float = 50.0
    crop_y: float = 50.0
    speed: float = 1.0
    volume: float = 1.0
    transition: str = "cut"  # cut | fade | fadeblack | slideleft | slideright | wipe | flash
    trans_dur: float = 0.2
    text: str = ""
    text_at: float = 0.0
    text_dur: float = 2.0
    text_size: int = 72
    text_color: str = "white"


class TimelineRequest(BaseModel):
    width: int = 1080
    height: int = 1920
    fps: int = 30
    clips: list[Clip]
    music_id: int | None = None
    music_vol: float = 0.25
    name: str = "studio"


def _media_path(mid: int) -> Path:
    with get_db() as c:
        row = c.execute("SELECT file_path FROM source_media WHERE id=?", (mid,)).fetchone()
    if not row:
        raise HTTPException(404, f"media {mid} not found")
    return Path(row["file_path"])


def _music_path(mid: int) -> Path | None:
    with get_db() as c:
        row = c.execute("SELECT file_path FROM music_library WHERE id=?", (mid,)).fetchone()
    return Path(row["file_path"]) if row and row["file_path"] else None


def _esc(s: str) -> str:
    return s.replace("\\", "\\\\").replace(":", r"\:").replace("'", r"\'")


def _build(req: TimelineRequest) -> tuple[list[str], Path]:
    W, H, FPS = req.width, req.height, req.fps
    inputs: list[str] = []
    filters: list[str] = []
    audio_lbls: list[str] = []

    for i, c in enumerate(req.clips):
        src = _media_path(c.media_id)
        dur = max(0.05, c.out - c.in_)
        inputs += ["-ss", f"{c.in_:.3f}", "-t", f"{dur:.3f}", "-i", str(src)]
        crop_in = (
            f"[{i}:v]scale={W}:{H}:force_original_aspect_ratio=increase,"
            f"crop={W}:{H}:x='(iw-{W})*{c.crop_x/100:.3f}':y='(ih-{H})*{c.crop_y/100:.3f}',"
            f"setsar=1,fps={FPS}"
        )
        if c.speed and abs(c.speed - 1.0) > 0.01:
            crop_in += f",setpts=PTS/{c.speed:.3f}"
        if c.text:
            t0 = max(0.0, c.text_at)
            t1 = t0 + max(0.1, c.text_dur)
            crop_in += (
                f",drawtext=text='{_esc(c.text)}':fontcolor={c.text_color}:"
                f"fontsize={c.text_size}:x=(w-text_w)/2:y=h*0.78:"
                f"borderw=4:bordercolor=black@0.7:enable='between(t,{t0:.2f},{t1:.2f})'"
            )
        filters.append(f"{crop_in}[v{i}]")
        a_in = f"[{i}:a]aformat=sample_rates=48000:channel_layouts=stereo,volume={c.volume:.2f}"
        if c.speed and abs(c.speed - 1.0) > 0.01:
            a_in += f",atempo={max(0.5, min(2.0, c.speed)):.3f}"
        filters.append(f"{a_in}[a{i}]")
        audio_lbls.append(f"[a{i}]")

    # chain with transitions
    cur_v = "[v0]"
    cur_off = max(0.05, req.clips[0].out - req.clips[0].in_)
    for i in range(1, len(req.clips)):
        c = req.clips[i]
        d = max(0.05, c.out - c.in_)
        t = (c.transition or "cut").lower()
        td = max(0.05, min(c.trans_dur, 0.6))
        off = max(0.0, cur_off - td) if t != "cut" else cur_off
        nxt = f"[v{i}]"
        out_lbl = f"[vx{i}]"
        if t in ("fade", "fadeblack", "slideleft", "slideright", "wipeleft", "wiperight"):
            name = {"fade": "fade", "fadeblack": "fadeblack", "slideleft": "slideleft",
                    "slideright": "slideright", "wipeleft": "wipeleft", "wiperight": "wiperight"}[t]
            filters.append(f"{cur_v}{nxt}xfade=transition={name}:duration={td:.2f}:offset={off:.2f}{out_lbl}")
            cur_off = off + d
        elif t == "flash":
            filters.append(f"{cur_v}{nxt}xfade=transition=fadewhite:duration={td:.2f}:offset={off:.2f}{out_lbl}")
            cur_off = off + d
        else:
            filters.append(f"{cur_v}{nxt}concat=n=2:v=1:a=0{out_lbl}")
            cur_off = cur_off + d
        cur_v = out_lbl

    # concat audio
    a_cat = "".join(audio_lbls) + f"concat=n={len(audio_lbls)}:v=0:a=1[amix]"
    filters.append(a_cat)

    final_a = "[amix]"
    music_idx = None
    if req.music_id:
        mp = _music_path(req.music_id)
        if mp and mp.exists():
            music_idx = len(req.clips)
            inputs += ["-i", str(mp)]
            filters.append(
                f"[{music_idx}:a]volume={req.music_vol:.2f},aloop=loop=-1:size=2e9[mbed];"
                f"[amix][mbed]amix=inputs=2:duration=first:dropout_transition=0[aout]"
            )
            final_a = "[aout]"

    out = folder() / f"studio_{int(time.time())}_{req.name}.mp4"
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *inputs,
        "-filter_complex", ";".join(filters),
        "-map", cur_v, "-map", final_a,
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", "-preset", "veryfast",
        "-c:a", "aac", "-b:a", "192k", "-r", str(FPS), "-movflags", "+faststart",
        str(out),
    ]
    return cmd, out


def _run(job_id: str, req: TimelineRequest) -> None:
    try:
        cmd, out = _build(req)
        _JOBS[job_id] |= {"state": "rendering", "cmd": " ".join(cmd[:8]) + " ..."}
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
        if r.returncode != 0:
            _JOBS[job_id] |= {"state": "failed", "error": (r.stderr or "")[-2000:]}
            return
        _JOBS[job_id] |= {"state": "done", "file": out.name, "path": str(out)}
    except Exception as exc:  # noqa: BLE001
        _JOBS[job_id] |= {"state": "failed", "error": str(exc)}


@router.post("/render")
def render(req: TimelineRequest) -> dict[str, Any]:
    if not req.clips:
        raise HTTPException(400, "add at least one clip")
    job_id = f"studio-{uuid.uuid4().hex[:8]}"
    _JOBS[job_id] = {"state": "starting"}
    threading.Thread(target=_run, args=(job_id, req), daemon=True).start()
    return {"job_id": job_id}


@router.get("/render/{job_id}")
def status(job_id: str) -> dict[str, Any]:
    j = _JOBS.get(job_id)
    if not j:
        raise HTTPException(404, "no such job")
    return {"job_id": job_id, **j}
