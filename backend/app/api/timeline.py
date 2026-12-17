"""CapCut-style multi-track timeline renderer: frame-accurate video transitions, locked audio acrossfade,
individual extracted-audio / music tracks, optional Pic-Editor image overlays, and optional text.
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

from app.core.config import settings
from app.core.database import get_db
from app.services.export_dir import folder
from app.services.ffprobe import find_binary

router = APIRouter(prefix="/timeline", tags=["timeline"])

_JOBS: dict[str, dict[str, Any]] = {}


class Clip(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    media_id: int
    in_: float = Field(0.0, alias="in")
    out: float = 5.0
    crop_x: float = 50.0
    crop_y: float = 50.0
    framing_mode: str = "fill"  # fill | fit_blur
    speed: float = 1.0
    volume: float = 1.0
    mute: bool = False
    contrast: float = 1.0
    saturation: float = 1.0
    brightness: float = 0.0
    transition: str = "cut"  # cut | fade | fadeblack | slideleft | slideright | wipeleft | wiperight | zoomin | flash
    trans_dur: float = 0.25
    text: str = ""
    text_at: float = 0.0
    text_dur: float = 2.0
    text_size: int = 72
    text_color: str = "white"


class AudioClip(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    track_id: int
    start_at: float = 0.0
    in_: float = Field(0.0, alias="in")
    out: float | None = None
    volume: float = 0.85
    fade_in: float = 0.2
    fade_out: float = 0.3


class ImageOverlay(BaseModel):
    ref_id: str
    at: float = 0.0
    duration: float = 3.0
    x: float = 50.0  # percent 0-100
    y: float = 25.0  # percent 0-100
    scale: float = 0.35  # fraction of canvas width
    opacity: float = 1.0
    contrast: float = 1.0
    saturation: float = 1.0
    brightness: float = 0.0


class TextOverlay(BaseModel):
    text: str
    start: float = 0.0
    end: float = 3.0
    x: float = 0.5  # normalized 0-1
    y: float = 0.72  # normalized 0-1
    size: float = 8.0  # percent of canvas height
    color: str = "#ffffff"
    bg: str = "#000000"
    style: str = "shadow"  # plain | shadow | outline | box


class TimelineRequest(BaseModel):
    width: int = 1080
    height: int = 1920
    fps: int = 30
    clips: list[Clip]
    audio_clips: list[AudioClip] = []
    image_overlays: list[ImageOverlay] = []
    texts: list[TextOverlay] = []
    music_id: int | None = None
    music_vol: float = 0.25
    remove_original_audio: bool = False
    zoom: float = 1.0
    rotate: int = 0
    flip: bool = False
    warmth: float = 0.0
    vignette: float = 0.0
    fade_in: float = 0.0
    fade_out: float = 0.0
    name: str = "studio"


def _media_row(mid: int) -> dict[str, Any]:
    with get_db() as c:
        row = c.execute("SELECT file_path, has_audio FROM source_media WHERE id=?", (mid,)).fetchone()
    if not row:
        raise HTTPException(404, f"media {mid} not found")
    return dict(row)


def _music_path(mid: int) -> Path | None:
    with get_db() as c:
        row = c.execute("SELECT file_path FROM music_library WHERE id=?", (mid,)).fetchone()
    return Path(row["file_path"]) if row and row["file_path"] else None


def _esc(s: str) -> str:
    return s.replace("\\", "\\\\").replace(":", r"\:").replace("'", r"\'")


def _build(req: TimelineRequest) -> tuple[list[str], Path]:
    ffmpeg = find_binary("ffmpeg") or "ffmpeg"
    W, H, FPS = req.width, req.height, req.fps
    inputs: list[str] = []
    filters: list[str] = []
    eff_durs: list[float] = []

    for i, c in enumerate(req.clips):
        m = _media_row(c.media_id)
        src = Path(m["file_path"])
        if not src.exists():
            raise HTTPException(404, f"media {c.media_id} file missing on disk")
        spd = max(0.5, min(2.0, float(c.speed or 1.0)))
        raw_dur = max(0.2, c.out - c.in_)
        eff_dur = max(0.15, raw_dur / spd)
        eff_durs.append(eff_dur)
        inputs += ["-ss", f"{max(0.0, c.in_):.3f}", "-t", f"{raw_dur:.3f}", "-i", str(src)]

        eq_str = ""
        if abs(c.contrast - 1.0) > 0.01 or abs(c.saturation - 1.0) > 0.01 or abs(c.brightness) > 0.005:
            eq_str = f",eq=contrast={c.contrast:.2f}:saturation={c.saturation:.2f}:brightness={c.brightness:.2f}"

        rot = ((int(req.rotate) % 360) + 360) % 360
        rot_flt = {90: "transpose=1,", 180: "transpose=1,transpose=1,", 270: "transpose=2,"}.get(rot, "")
        flip_flt = "hflip," if req.flip else ""
        pre_xform = f"{rot_flt}{flip_flt}"

        fmode = c.framing_mode or "fill"
        z = max(1.0, min(4.0, float(req.zoom or 1.0)))
        if fmode == "fit_blur":
            v_chain = (
                f"[{i}:v]{pre_xform}split=2[bg_{i}][fg_{i}];"
                f"[bg_{i}]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
                f"boxblur=24:4,eq=brightness=-0.16,setsar=1,fps={FPS}[bgf_{i}];"
                f"[fg_{i}]scale={W}:{H}:force_original_aspect_ratio=decrease,setsar=1,fps={FPS}[fgf_{i}];"
                f"[bgf_{i}][fgf_{i}]overlay=(W-w)/2:(H-h)/2,setsar=1,fps={FPS}{eq_str}"
            )
        elif fmode in ("fit", "fit_bars"):
            v_chain = (
                f"[{i}:v]{pre_xform}scale={W}:{H}:force_original_aspect_ratio=decrease,"
                f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:black,setsar=1,fps={FPS}{eq_str}"
            )
        else:
            zw = max(W, int(round(W * z)) & ~1)
            zh = max(H, int(round(H * z)) & ~1)
            zoom_tail = f",crop={W}:{H}:(iw-{W})*{c.crop_x/100:.3f}:(ih-{H})*{c.crop_y/100:.3f}" if z > 1.01 else ""
            if z > 1.01:
                v_chain = (
                    f"[{i}:v]{pre_xform}scale={zw}:{zh}:force_original_aspect_ratio=increase,"
                    f"crop={zw}:{zh}:x='(iw-{zw})*{c.crop_x/100:.3f}':y='(ih-{zh})*{c.crop_y/100:.3f}'{zoom_tail},"
                    f"setsar=1,fps={FPS}{eq_str}"
                )
            else:
                v_chain = (
                    f"[{i}:v]{pre_xform}scale={W}:{H}:force_original_aspect_ratio=increase,"
                    f"crop={W}:{H}:x='(iw-{W})*{c.crop_x/100:.3f}':y='(ih-{H})*{c.crop_y/100:.3f}',"
                    f"setsar=1,fps={FPS}{eq_str}"
                )

        if abs(spd - 1.0) > 0.01:
            v_chain += f",setpts=PTS/{spd:.3f}"
        if c.text and c.text.strip():
            t0 = max(0.0, c.text_at)
            t1 = t0 + max(0.1, c.text_dur)
            v_chain += (
                f",drawtext=text='{_esc(c.text.strip())}':fontcolor={c.text_color}:"
                f"fontsize={c.text_size}:x=(w-text_w)/2:y=h*0.78:"
                f"borderw=4:bordercolor=black@0.75:enable='between(t,{t0:.2f},{t1:.2f})'"
            )
        filters.append(f"{v_chain}[v{i}]")

        has_aud = bool(m.get("has_audio")) and not req.remove_original_audio and not c.mute and c.volume > 0.001
        if has_aud:
            a_in = f"[{i}:a]aformat=sample_rates=48000:channel_layouts=stereo,volume={c.volume:.2f}"
            if abs(spd - 1.0) > 0.01:
                a_in += f",atempo={spd:.3f}"
            a_in += f",atrim=0:{eff_dur:.3f},asetpts=PTS-STARTPTS"
        else:
            a_in = f"anullsrc=r=48000:cl=stereo:d={eff_dur:.3f}"
        filters.append(f"{a_in}[a{i}]")

    # Chain video and audio with synchronized xfade + acrossfade
    XFADE_MAP = {
        "fade": "fade",
        "fadeblack": "fadeblack",
        "slideleft": "slideleft",
        "slideright": "slideright",
        "wipeleft": "wipeleft",
        "wiperight": "wiperight",
        "zoomin": "zoomin",
        "flash": "fadewhite",
    }
    cur_v, cur_a = "[v0]", "[a0]"
    cur_off = eff_durs[0]
    for i in range(1, len(req.clips)):
        c = req.clips[i]
        d = eff_durs[i]
        t = (c.transition or "cut").lower()
        out_v = f"[vx{i}]"
        out_a = f"[ax{i}]"
        if t in XFADE_MAP:
            td = max(0.1, min(float(c.trans_dur), cur_off * 0.45, d * 0.45))
            off = max(0.05, round(cur_off - td, 3))
            filters.append(f"{cur_v}[v{i}]xfade=transition={XFADE_MAP[t]}:duration={td:.2f}:offset={off:.3f}{out_v}")
            filters.append(f"{cur_a}[a{i}]acrossfade=d={td:.2f}{out_a}")
            cur_off = off + d
        else:
            filters.append(f"{cur_v}[a{i}_tmp_noop]" if False else f"{cur_v}[v{i}]concat=n=2:v=1:a=0{out_v}")
            filters.append(f"{cur_a}[a{i}]concat=n=2:v=0:a=1{out_a}")
            cur_off = cur_off + d
        cur_v, cur_a = out_v, out_a

    total_timeline_dur = round(cur_off, 3)

    # Timeline-wide look: warmth, vignette, fade-in/out, and positioned text overlays
    post_fx: list[str] = []
    if abs(float(req.warmth or 0.0)) > 1.0:
        wm = max(-1.0, min(1.0, float(req.warmth) / 100.0))
        rs_ = round(wm * 0.14, 3)
        bs_ = round(-wm * 0.14, 3)
        post_fx.append(f"colorbalance=rs={rs_}:gs={round(wm*0.04, 3)}:bs={bs_}")
    if float(req.vignette or 0.0) > 1.0:
        ang = min(0.55, 0.18 + float(req.vignette) / 100.0 * 0.37)
        post_fx.append(f"vignette=angle={ang:.3f}")
    for tx in req.texts:
        if not tx.text or not tx.text.strip():
            continue
        fs = max(18, int(round(H * float(tx.size) / 100.0)))
        t0 = max(0.0, float(tx.start))
        t1 = max(t0 + 0.1, float(tx.end))
        px = max(0.05, min(0.95, float(tx.x)))
        py = max(0.05, min(0.95, float(tx.y)))
        extra = ""
        if tx.style == "box":
            extra = f":box=1:boxcolor={tx.bg}@0.82:boxborderw=14"
        elif tx.style == "outline":
            extra = f":borderw=5:bordercolor={tx.bg}@0.9"
        elif tx.style == "shadow":
            extra = f":shadowcolor=black@0.75:shadowx=2:shadowy=4"
        post_fx.append(
            f"drawtext=text='{_esc(tx.text.strip())}':fontcolor={tx.color}:fontsize={fs}:"
            f"x='w*{px:.3f}-text_w/2':y='h*{py:.3f}-text_h/2'{extra}:"
            f"enable='between(t,{t0:.2f},{t1:.2f})'"
        )
    if float(req.fade_in or 0.0) > 0.05:
        fi = min(float(req.fade_in), total_timeline_dur * 0.45)
        post_fx.append(f"fade=t=in:st=0:d={fi:.2f}")
    if float(req.fade_out or 0.0) > 0.05:
        fo = min(float(req.fade_out), total_timeline_dur * 0.45)
        post_fx.append(f"fade=t=out:st={max(0.0, total_timeline_dur - fo):.2f}:d={fo:.2f}")
    if post_fx:
        filters.append(f"{cur_v}{','.join(post_fx)}[vfx]")
        cur_v = "[vfx]"

    # Optional Pic-Editor image overlays
    refs_dir = Path(settings.DAASTER_OUTPUT_DIR) / "quick" / "refs"
    next_input_idx = len(req.clips)
    for k, ov in enumerate(req.image_overlays):
        img_path = refs_dir / f"{ov.ref_id}.jpg"
        if not img_path.exists():
            # also check .png
            alt = refs_dir / f"{ov.ref_id}.png"
            if alt.exists():
                img_path = alt
            else:
                continue
        inputs += ["-loop", "1", "-t", f"{max(0.2, ov.duration):.2f}", "-i", str(img_path)]
        ov_w = max(80, int(round(W * max(0.1, min(1.0, ov.scale)))))
        eq_p = f"eq=contrast={ov.contrast:.2f}:saturation={ov.saturation:.2f}:brightness={ov.brightness:.2f},"
        alpha_p = f"format=rgba,colorchannelmixer=aa={max(0.1, min(1.0, ov.opacity)):.2f}," if ov.opacity < 0.99 else "format=rgba,"
        ov_lbl = f"[ovimg_{k}]"
        filters.append(f"[{next_input_idx}:v]{eq_p}{alpha_p}scale={ov_w}:-2{ov_lbl}")
        out_ov = f"[vov_{k}]"
        t0 = max(0.0, ov.at)
        t1 = t0 + max(0.2, ov.duration)
        filters.append(
            f"{cur_v}{ov_lbl}overlay=x='(W-w)*{ov.x/100:.3f}':y='(H-h)*{ov.y/100:.3f}':"
            f"enable='between(t,{t0:.2f},{t1:.2f})':eof_action=pass{out_ov}"
        )
        cur_v = out_ov
        next_input_idx += 1

    # Individual extracted audio / music tracks + legacy music_id
    audio_mix_inputs = [cur_a]
    all_audio_clips = list(req.audio_clips)
    if req.music_id and not any(a.track_id == req.music_id for a in all_audio_clips):
        all_audio_clips.append(AudioClip(track_id=req.music_id, start_at=0.0, in_=0.0, out=total_timeline_dur, volume=req.music_vol))

    for k, ac in enumerate(all_audio_clips):
        mp = _music_path(ac.track_id)
        if not mp or not mp.exists():
            continue
        trim_in = max(0.0, ac.in_)
        trim_out = max(trim_in + 0.2, ac.out) if ac.out is not None else (trim_in + total_timeline_dur)
        span = min(total_timeline_dur - ac.start_at, trim_out - trim_in)
        if span <= 0.1:
            continue
        inputs += ["-stream_loop", "-1", "-i", str(mp)]
        delay_ms = max(0, int(round(ac.start_at * 1000)))
        fade_out_st = max(0.0, span - max(0.1, ac.fade_out))
        lbl = f"[atrk_{k}]"
        filters.append(
            f"[{next_input_idx}:a]atrim={trim_in:.3f}:{trim_in + span:.3f},asetpts=PTS-STARTPTS,"
            f"aformat=sample_rates=48000:channel_layouts=stereo,volume={ac.volume:.2f},"
            f"afade=t=in:st=0:d={min(ac.fade_in, span/2):.2f},afade=t=out:st={fade_out_st:.2f}:d={min(ac.fade_out, span/2):.2f},"
            f"adelay={delay_ms}|{delay_ms}:all=1{lbl}"
        )
        audio_mix_inputs.append(lbl)
        next_input_idx += 1

    if len(audio_mix_inputs) > 1:
        filters.append(
            "".join(audio_mix_inputs)
            + f"amix=inputs={len(audio_mix_inputs)}:duration=first:normalize=0,alimiter=limit=0.95[aout]"
        )
        final_a = "[aout]"
    else:
        filters.append(f"{cur_a}alimiter=limit=0.95[aout]")
        final_a = "[aout]"

    out = folder() / f"studio_{int(time.time())}_{req.name}.mp4"
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg, "-y", "-hide_banner", "-loglevel", "error", *inputs,
        "-filter_complex", ";".join(filters),
        "-map", cur_v, "-map", final_a,
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "19", "-preset", "veryfast",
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
