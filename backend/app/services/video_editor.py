"""FFmpeg cinematic 9:16 vertical video editing, grading, subtitles, and audio mixing engine."""

import json
import subprocess
import threading
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from app.core.config import settings
from app.core.progress import set_progress
from app.services.ffprobe import find_binary
from app.services.smart_reframe_service import ASPECT_DIMENSIONS, build_reframe_filters
from app.services.subtitles import SUBTITLE_PRESETS, generate_ass_subtitles

# Enforce sequential single-job rendering for 8 GB RAM safety
RENDER_LOCK = threading.Lock()

COLOR_PRESETS: dict[str, dict[str, float]] = {
    "cinematic_neutral": {
        "contrast": 1.06,
        "saturation": 1.04,
        "brightness": 0.0,
        "gamma": 1.0,
        "temperature": 0.0,
        "sharpness": 0.4,
    },
    "warm_cinematic": {
        "contrast": 1.08,
        "saturation": 1.08,
        "brightness": 0.01,
        "gamma": 1.02,
        "temperature": 0.08,
        "sharpness": 0.4,
    },
    "cool_cinematic": {
        "contrast": 1.08,
        "saturation": 0.96,
        "brightness": -0.01,
        "gamma": 0.98,
        "temperature": -0.08,
        "sharpness": 0.5,
    },
    "dark_contrast": {
        "contrast": 1.15,
        "saturation": 0.90,
        "brightness": -0.03,
        "gamma": 0.95,
        "temperature": 0.0,
        "sharpness": 0.6,
    },
    "natural_documentary": {
        "contrast": 1.02,
        "saturation": 1.0,
        "brightness": 0.0,
        "gamma": 1.0,
        "temperature": 0.0,
        "sharpness": 0.2,
    },
}

TEMPLATES: dict[str, dict[str, Any]] = {
    "cinematic": {
        "label": "Cinematic",
        "color_preset": "cinematic_neutral",
        "fade_in": True,
        "fade_out": True,
        "vignette": True,
        "film_grain": False,
        "subtitle_font_size": 58,
    },
    "mass_moment": {
        "label": "Mass Moment",
        "color_preset": "dark_contrast",
        "fade_in": True,
        "fade_out": True,
        "vignette": False,
        "film_grain": False,
        "subtitle_font_size": 64,
    },
    "vintage_archive": {
        "label": "Vintage Archive",
        "color_preset": "natural_documentary",
        "fade_in": False,
        "fade_out": False,
        "vignette": False,
        "film_grain": True,
        "subtitle_font_size": 52,
    },
    "emotional": {
        "label": "Emotional",
        "color_preset": "warm_cinematic",
        "fade_in": True,
        "fade_out": True,
        "vignette": True,
        "film_grain": False,
        "subtitle_font_size": 54,
    },
    "interview": {
        "label": "Interview",
        "color_preset": "cinematic_neutral",
        "fade_in": True,
        "fade_out": True,
        "vignette": False,
        "film_grain": False,
        "subtitle_font_size": 56,
    },
    "documentary": {
        "label": "Documentary",
        "color_preset": "natural_documentary",
        "fade_in": True,
        "fade_out": True,
        "vignette": False,
        "film_grain": False,
        "subtitle_font_size": 52,
    },
    # Legacy template aliases
    "cinematic_dialogue": {
        "label": "Cinematic Dialogue",
        "color_preset": "cinematic_neutral",
        "fade_in": True,
        "fade_out": True,
        "vignette": True,
        "film_grain": False,
        "subtitle_font_size": 58,
    },
    "emotional_moment": {
        "label": "Emotional Moment",
        "color_preset": "warm_cinematic",
        "fade_in": True,
        "fade_out": True,
        "vignette": True,
        "film_grain": False,
        "subtitle_font_size": 54,
    },
    "powerful_statement": {
        "label": "Powerful Statement",
        "color_preset": "dark_contrast",
        "fade_in": True,
        "fade_out": True,
        "vignette": False,
        "film_grain": False,
        "subtitle_font_size": 64,
    },
}


def _escape_ffmpeg_filter_path(path: Path) -> str:
    """Escape Windows path for FFmpeg subtitles/ass filter."""
    s = path.resolve().as_posix()
    return s.replace(":", "\\:")


def build_auto_edit_cuts(
    start_time: float,
    end_time: float,
    segments: list[dict[str, Any]],
    template_name: str,
) -> list[dict[str, Any]]:
    """Create multi-cut Edit Decision List (EDL) with pause removal & emphasis punch-in cuts."""
    dur = end_time - start_time
    if dur < 6.0:
        return [{"start": start_time, "end": end_time, "effect": "normal", "transition": "none"}]

    in_range = [
        {"start": max(start_time, float(s["start"])), "end": min(end_time, float(s["end"]))}
        for s in segments
        if float(s.get("end", 0)) > start_time and float(s.get("start", 0)) < end_time
    ]

    # Merge adjacent speech segments; split only at pauses > 0.9s
    merged: list[dict[str, Any]] = []
    for seg in in_range:
        if not merged:
            merged.append(dict(seg))
        elif seg["start"] - merged[-1]["end"] <= 0.9:
            merged[-1]["end"] = max(merged[-1]["end"], seg["end"])
        else:
            merged.append(dict(seg))

    use_punch = template_name in {"cinematic", "mass_moment", "cinematic_dialogue", "powerful_statement"}

    if len(merged) >= 2:
        cuts = []
        for idx, m in enumerate(merged[:4]):
            if m["end"] - m["start"] < 1.2:
                continue
            cuts.append(
                {
                    "start": round(m["start"], 2),
                    "end": round(m["end"], 2),
                    "effect": "punch_in" if (use_punch and idx % 2 == 1) else "normal",
                    "transition": "fade" if idx > 0 else "none",
                }
            )
        if len(cuts) >= 2:
            return cuts

    # If continuous speech >= 8s in dynamic modes, create a 2-cut Hook + Emphasis assembly
    if use_punch and dur >= 8.0:
        split_pt = round(start_time + dur * 0.45, 2)
        if in_range:
            # Snap split to nearest segment boundary near midpoint
            mid = start_time + dur * 0.45
            best = min(in_range, key=lambda s: abs(s["end"] - mid))
            if start_time + 2.5 < best["end"] < end_time - 2.5:
                split_pt = round(best["end"], 2)
        return [
            {"start": start_time, "end": split_pt, "effect": "normal", "transition": "none"},
            {"start": split_pt, "end": end_time, "effect": "punch_in", "transition": "fade"},
        ]

    return [{"start": start_time, "end": end_time, "effect": "normal", "transition": "none"}]


def render_vertical_clip(
    source_path: str | Path,
    source_width: int | None,
    source_height: int | None,
    source_fps: float | None,
    has_audio: bool,
    start_time: float,
    end_time: float,
    segments: list[dict[str, Any]],
    music_path: str | Path | None = None,
    music_volume: float = 0.12,
    template_name: str = "cinematic_dialogue",
    color_preset: str | None = None,
    crop_x_ratio: float = 0.5,
    contrast: float | None = None,
    saturation: float | None = None,
    brightness: float | None = None,
    gamma: float | None = None,
    temperature: float | None = None,
    sharpness: float | None = None,
    fade_in: bool | None = None,
    fade_out: bool | None = None,
    film_grain: bool | None = None,
    vignette: bool | None = None,
    subtitle_font: str = "Arial",
    subtitle_font_size: int | None = None,
    subtitle_color: str = "#FFFFFF",
    subtitle_highlight: str = "#FACC15",
    subtitle_margin_v: int = 280,
    subtitle_outline: int = 3,
    subtitle_shadow: int = 1,
    subtitle_max_chars: int = 28,
    subtitle_preset: str | None = None,
    subtitle_box: bool = False,
    aspect_ratio: str = "9:16",
    crop_mode: str = "smart_subject",
    auto_edit_cuts: bool = True,
    task_id: str | None = None,
) -> dict[str, Any]:
    """Render a watermark-free 1080x1920 MP4 using FFmpeg sequentially."""
    ffmpeg_bin = find_binary("ffmpeg")
    if not ffmpeg_bin:
        raise RuntimeError("FFmpeg is not installed or not found on PATH.")

    set_progress(task_id, "Preparing render profile", 10, "Validating parameters")
    duration = round(end_time - start_time, 2)
    if duration <= 0:
        raise ValueError("Clip duration must be positive.")

    tpl = TEMPLATES.get(template_name, TEMPLATES["cinematic_dialogue"])
    preset_key = color_preset or tpl["color_preset"]
    preset = COLOR_PRESETS.get(preset_key, COLOR_PRESETS["cinematic_neutral"])

    c_contrast = contrast if contrast is not None else preset["contrast"]
    c_sat = saturation if saturation is not None else preset["saturation"]
    c_bright = brightness if brightness is not None else preset["brightness"]
    c_gamma = gamma if gamma is not None else preset["gamma"]
    c_temp = temperature if temperature is not None else preset["temperature"]
    c_sharp = sharpness if sharpness is not None else preset["sharpness"]

    use_fade_in = fade_in if fade_in is not None else tpl["fade_in"]
    use_fade_out = fade_out if fade_out is not None else tpl["fade_out"]
    use_grain = film_grain if film_grain is not None else tpl["film_grain"]
    use_vignette = vignette if vignette is not None else tpl["vignette"]
    sub_size = subtitle_font_size if subtitle_font_size is not None else tpl["subtitle_font_size"]

    quality_warning = None
    if source_width and source_height and min(source_width, source_height) < 720:
        quality_warning = (
            f"Source resolution ({source_width}x{source_height}) is below 720p; "
            "output is formatted to 1080x1920 without claiming true HD restoration."
        )

    # Prepare daily output folder: output/YYYY-MM-DD/DAASTER_XX.mp4
    date_folder = datetime.now().strftime("%Y-%m-%d")
    day_dir = Path(settings.DAASTER_OUTPUT_DIR) / date_folder
    day_dir.mkdir(parents=True, exist_ok=True)

    existing_mp4s = sorted(day_dir.glob("DAASTER_*.mp4"))
    next_idx = len(existing_mp4s) + 1
    clip_filename = f"DAASTER_{next_idx:02d}.mp4"
    output_mp4 = day_dir / clip_filename

    sub_dir = Path(settings.DAASTER_DATA_DIR).parent / "subtitles"
    sub_dir.mkdir(parents=True, exist_ok=True)
    ass_path = sub_dir / f"sub_{uuid.uuid4().hex[:10]}.ass"

    if subtitle_preset and subtitle_preset in SUBTITLE_PRESETS:
        sp = SUBTITLE_PRESETS[subtitle_preset]
        subtitle_font = sp["font"]
        sub_size = sp["size"]
        subtitle_color = sp["primary"]
        subtitle_highlight = sp["highlight"]
        subtitle_outline = sp["outline"]
        subtitle_shadow = sp["shadow"]
        subtitle_box = sp["box"]

    generate_ass_subtitles(
        segments=segments,
        clip_start=start_time,
        clip_end=end_time,
        output_path=ass_path,
        font_name=subtitle_font,
        font_size=sub_size,
        primary_color=subtitle_color,
        highlight_color=subtitle_highlight,
        margin_v=subtitle_margin_v,
        outline=subtitle_outline,
        shadow=subtitle_shadow,
        max_chars_per_line=subtitle_max_chars,
        background_box=subtitle_box,
    )

    set_progress(task_id, "Tracking subject & smart framing", 25, f"Mode: {crop_mode} ({aspect_ratio})")
    # Smart Reframe (OpenCV subject tracking or manual) + multi-aspect
    reframe_filters, reframe_info = build_reframe_filters(
        source_path=source_path,
        source_width=source_width,
        source_height=source_height,
        start_time=start_time,
        end_time=end_time,
        aspect_ratio=aspect_ratio,
        crop_mode=crop_mode,
        manual_crop_x=crop_x_ratio,
    )

    set_progress(task_id, "Building multi-cut edit & transitions", 45, f"Template: {template_name}")
    edit_cuts = (
        build_auto_edit_cuts(start_time, end_time, segments, template_name)
        if auto_edit_cuts
        else [{"start": start_time, "end": end_time, "effect": "normal", "transition": "none"}]
    )

    target_w, target_h = ASPECT_DIMENSIONS.get(aspect_ratio, (1080, 1920))

    # Build post-edit grading + subtitle filters
    post_filters: list[str] = [
        f"eq=contrast={c_contrast:.2f}:saturation={c_sat:.2f}:brightness={c_bright:.2f}:gamma={c_gamma:.2f}"
    ]
    if abs(c_temp) > 0.005:
        rs = max(-0.3, min(0.3, c_temp))
        bs = max(-0.3, min(0.3, -c_temp))
        post_filters.append(f"colorbalance=rs={rs:.2f}:bs={bs:.2f}")
    if c_sharp > 0.05:
        post_filters.append(f"unsharp=5:5:{min(1.5, c_sharp):.2f}:5:5:0.0")

    if use_vignette:
        post_filters.append("vignette=PI/5")
    if use_grain:
        post_filters.append("noise=alls=6:allf=t+u")
    if use_fade_in:
        post_filters.append("fade=t=in:st=0:d=0.35")

    escaped_ass = _escape_ffmpeg_filter_path(ass_path)
    post_filters.append(f"ass='{escaped_ass}'")
    post_chain = ",".join(post_filters)

    reframe_chain = ",".join(list(reframe_filters) + ["setsar=1", "fps=30"])

    set_progress(task_id, "Encoding 1080x1920 MP4 (FFmpeg)", 65, f"{len(edit_cuts)} cut(s) with transitions")
    with RENDER_LOCK:
        cmd: list[str] = [
            ffmpeg_bin,
            "-y",
            "-i",
            str(source_path),
        ]

        has_music = music_path is not None and Path(music_path).exists()
        if has_music:
            cmd.extend(["-stream_loop", "-1", "-i", str(music_path)])

        filter_complex_parts: list[str] = []

        # Assemble multi-cut video + audio with xfade / acrossfade transitions
        if len(edit_cuts) == 1:
            c0 = edit_cuts[0]
            c_dur = round(c0["end"] - c0["start"], 3)
            filter_complex_parts.append(
                f"[0:v]trim=start={c0['start']:.3f}:end={c0['end']:.3f},setpts=PTS-STARTPTS,{reframe_chain},{post_chain}[vout]"
            )
            if has_audio:
                filter_complex_parts.append(
                    f"[0:a]atrim=start={c0['start']:.3f}:end={c0['end']:.3f},asetpts=PTS-STARTPTS[speech_raw]"
                )
            total_out_dur = c_dur
        else:
            xfade_dur = 0.25
            n_cuts = len(edit_cuts)
            v_splits = "".join(f"[vs{i}]" for i in range(n_cuts))
            filter_complex_parts.append(f"[0:v]{reframe_chain},split={n_cuts}{v_splits}")
            if has_audio:
                a_splits = "".join(f"[as{i}]" for i in range(n_cuts))
                filter_complex_parts.append(f"[0:a]asplit={n_cuts}{a_splits}")

            cut_durs: list[float] = []
            for i, c in enumerate(edit_cuts):
                cd = round(c["end"] - c["start"], 3)
                cut_durs.append(cd)
                punch = ""
                if c.get("effect") == "punch_in":
                    pw = int(round(target_w * 1.10))
                    ph = int(round(target_h * 1.10))
                    ox = (pw - target_w) // 2
                    oy = (ph - target_h) // 2
                    punch = f",scale={pw}:{ph},crop={target_w}:{target_h}:{ox}:{oy}"
                filter_complex_parts.append(
                    f"[vs{i}]trim=start={c['start']:.3f}:end={c['end']:.3f},setpts=PTS-STARTPTS{punch}[vc{i}]"
                )
                if has_audio:
                    filter_complex_parts.append(
                        f"[as{i}]atrim=start={c['start']:.3f}:end={c['end']:.3f},asetpts=PTS-STARTPTS[ac{i}]"
                    )

            # Chain xfade & acrossfade
            cur_v = "[vc0]"
            cur_a = "[ac0]"
            acc_dur = cut_durs[0]
            for i in range(1, n_cuts):
                offset = max(0.1, round(acc_dur - xfade_dur, 3))
                out_v = "[vmerged]" if i == n_cuts - 1 else f"[vx{i}]"
                filter_complex_parts.append(
                    f"{cur_v}[vc{i}]xfade=transition=fade:duration={xfade_dur}:offset={offset:.3f}{out_v}"
                )
                cur_v = out_v
                if has_audio:
                    out_a = "[speech_raw]" if i == n_cuts - 1 else f"[ax{i}]"
                    filter_complex_parts.append(
                        f"{cur_a}[ac{i}]acrossfade=d={xfade_dur}{out_a}"
                    )
                    cur_a = out_a
                acc_dur = acc_dur + cut_durs[i] - xfade_dur
            total_out_dur = round(acc_dur, 2)
            filter_complex_parts.append(f"{cur_v}{post_chain}[vout]")

        audio_map = []
        if has_audio and has_music:
            vol = max(0.05, min(0.35, music_volume))
            fade_out_st = max(0.0, total_out_dur - 1.0)
            filter_complex_parts.append(
                f"[speech_raw]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo,asplit=2[speech_main][speech_sc];"
                f"[1:a]atrim=0:{total_out_dur:.3f},asetpts=PTS-STARTPTS,"
                f"aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo,"
                f"volume={vol:.2f},afade=t=in:st=0:d=0.8,afade=t=out:st={fade_out_st:.2f}:d=1.0[mus_base];"
                f"[mus_base][speech_sc]sidechaincompress=threshold=0.03:ratio=4:attack=25:release=300[mus_duck];"
                f"[speech_main][mus_duck]amix=inputs=2:duration=first:dropout_transition=2,"
                f"alimiter=limit=0.95[aout]"
            )
            audio_map = ["-map", "[aout]"]
        elif has_audio:
            filter_complex_parts.append(
                "[speech_raw]aresample=44100,alimiter=limit=0.95[aout]"
            )
            audio_map = ["-map", "[aout]"]
        elif has_music:
            vol = max(0.05, min(0.35, music_volume))
            fade_out_st = max(0.0, total_out_dur - 1.0)
            filter_complex_parts.append(
                f"[1:a]atrim=0:{total_out_dur:.3f},asetpts=PTS-STARTPTS,"
                f"volume={vol:.2f},afade=t=in:st=0:d=0.8,afade=t=out:st={fade_out_st:.2f}:d=1.0[aout]"
            )
            audio_map = ["-map", "[aout]"]

        cmd.extend(["-filter_complex", ";".join(filter_complex_parts)])
        cmd.extend(["-map", "[vout]"])
        cmd.extend(audio_map)

        cmd.extend(
            [
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "18",
                "-pix_fmt",
                "yuv420p",
                "-r",
                "30",
            ]
        )
        if audio_map:
            cmd.extend(["-c:a", "aac", "-b:a", "192k"])
        else:
            cmd.append("-an")

        cmd.extend(["-movflags", "+faststart", str(output_mp4)])

        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc.returncode != 0 or not output_mp4.exists():
            output_mp4.unlink(missing_ok=True)
            set_progress(task_id, "Render failed", 100, proc.stderr.strip()[-200:], status="failed")
            raise RuntimeError(
                f"FFmpeg render failed: {proc.stderr.strip()[-500:]}"
            )

    set_progress(task_id, "Render complete", 92, "Running quality control")
    return {
        "file_path": str(output_mp4),
        "output_dir": str(day_dir),
        "clip_filename": clip_filename,
        "duration_seconds": total_out_dur,
        "resolution": f"{target_w}x{target_h}",
        "quality_warning": quality_warning,
        "ass_path": str(ass_path),
        "reframe_info": reframe_info,
        "edit_cuts": edit_cuts,
    }


def remap_segments_to_edl(
    segments: list[dict[str, Any]],
    cuts: list[dict[str, Any]],
    transitions: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], float]:
    """Remap source-timeline transcript segments/words onto the assembled EDL timeline."""
    trans_map = {int(t["at_cut_index"]): t for t in transitions}
    t_cursor = 0.0
    cut_windows: list[tuple[float, float, float]] = []

    for idx, c in enumerate(cuts):
        s_in = float(c["source_in"])
        s_out = float(c["source_out"])
        dur = max(0.5, s_out - s_in)
        overlap = 0.0
        if idx > 0 and idx in trans_map and trans_map[idx].get("transition_type") in {"cross_dissolve", "dip_to_black"}:
            overlap = min(dur * 0.3, float(trans_map[idx].get("duration_sec", 0.25)))
        tl_start = max(0.0, t_cursor - overlap)
        cut_windows.append((s_in, s_out, tl_start))
        t_cursor = tl_start + dur

    remapped: list[dict[str, Any]] = []
    for seg in segments:
        st = float(seg.get("start", 0))
        en = float(seg.get("end", 0))
        for s_in, s_out, tl_start in cut_windows:
            if en <= s_in or st >= s_out:
                continue
            new_st = tl_start + max(0.0, st - s_in)
            new_en = tl_start + min(s_out - s_in, en - s_in)
            if new_en <= new_st:
                continue
            new_words = []
            for w in seg.get("words") or []:
                ws, we = float(w.get("start", 0)), float(w.get("end", 0))
                if we > s_in and ws < s_out:
                    new_words.append(
                        {
                            "word": w["word"],
                            "start": round(tl_start + max(0.0, ws - s_in), 2),
                            "end": round(tl_start + min(s_out - s_in, we - s_in), 2),
                        }
                    )
            remapped.append(
                {
                    "start": round(new_st, 2),
                    "end": round(new_en, 2),
                    "text": seg.get("text", ""),
                    "words": new_words,
                }
            )
    return remapped, round(t_cursor, 2)


def render_from_version_plan(
    source_path: str | Path,
    source_width: int | None,
    source_height: int | None,
    has_audio: bool,
    segments: list[dict[str, Any]],
    version_plan: dict[str, Any],
    music_path: str | Path | None = None,
    task_id: str | None = None,
) -> dict[str, Any]:
    """Execute a structured VersionEditPlan (cuts, transitions, zooms, colour, subtitles, audio) with FFmpeg."""
    ffmpeg_bin = find_binary("ffmpeg")
    if not ffmpeg_bin:
        raise RuntimeError("FFmpeg is not installed or not found on PATH.")

    version_key = version_plan.get("version", "cinematic")
    cuts = version_plan.get("cuts", [])
    transitions = version_plan.get("transitions", [])
    sub_plan = version_plan.get("subtitle_plan", {})
    audio_plan = version_plan.get("audio_plan", {})
    colour_plan = version_plan.get("colour_plan", {})
    reframe_plan = version_plan.get("reframing_plan", {})

    if not cuts:
        raise ValueError("VersionEditPlan has no cuts to render.")

    set_progress(task_id, f"Framing {version_key}", 20, "Running subject tracking & smart crop")
    min_in = min(float(c["source_in"]) for c in cuts)
    max_out = max(float(c["source_out"]) for c in cuts)
    aspect_ratio = reframe_plan.get("aspect_ratio", "9:16")
    target_w, target_h = ASPECT_DIMENSIONS.get(aspect_ratio, (1080, 1920))

    reframe_filters, reframe_info = build_reframe_filters(
        source_path=source_path,
        source_width=source_width,
        source_height=source_height,
        start_time=min_in,
        end_time=max_out,
        aspect_ratio=aspect_ratio,
        crop_mode=reframe_plan.get("crop_mode", "smart_subject"),
        manual_crop_x=float(reframe_plan.get("crop_x_ratio", 0.5)),
    )
    reframe_chain = ",".join(list(reframe_filters) + ["setsar=1", "fps=30"])

    set_progress(task_id, f"Syncing subtitles ({version_key})", 40, "Remapping timestamps to EDL timeline")
    remapped_segs, total_out_dur = remap_segments_to_edl(segments, cuts, transitions)

    date_folder = datetime.now().strftime("%Y-%m-%d")
    day_dir = Path(settings.DAASTER_OUTPUT_DIR) / date_folder
    day_dir.mkdir(parents=True, exist_ok=True)
    existing_mp4s = sorted(day_dir.glob("DAASTER_*.mp4"))
    next_idx = len(existing_mp4s) + 1
    clip_filename = f"DAASTER_{next_idx:02d}_{version_key}.mp4"
    output_mp4 = day_dir / clip_filename

    sub_dir = Path(settings.DAASTER_DATA_DIR).parent / "subtitles"
    sub_dir.mkdir(parents=True, exist_ok=True)
    ass_path = sub_dir / f"sub_{version_key}_{uuid.uuid4().hex[:8]}.ass"

    burn_subs = bool(sub_plan.get("burn_subtitles", True))
    if burn_subs:
        generate_ass_subtitles(
            segments=remapped_segs,
            clip_start=0.0,
            clip_end=total_out_dur,
            output_path=ass_path,
            font_name=sub_plan.get("font", "Arial"),
            font_size=int(sub_plan.get("font_size", 58)),
            primary_color=sub_plan.get("primary_color", "#FFFFFF"),
            highlight_color=sub_plan.get("highlight_color", "#FACC15"),
            margin_v=int(sub_plan.get("margin_v", 280)),
            background_box=bool(sub_plan.get("background_box", False)),
        )

    post_filters: list[str] = [
        f"eq=contrast={float(colour_plan.get('contrast', 1.06)):.2f}:"
        f"saturation={float(colour_plan.get('saturation', 1.04)):.2f}:"
        f"brightness={float(colour_plan.get('brightness', 0.0)):.2f}:"
        f"gamma={float(colour_plan.get('gamma', 1.0)):.2f}"
    ]
    if colour_plan.get("vignette"):
        post_filters.append("vignette=PI/5")
    if colour_plan.get("film_grain"):
        post_filters.append("noise=alls=6:allf=t+u")
    if burn_subs:
        post_filters.append(f"ass='{_escape_ffmpeg_filter_path(ass_path)}'")
    post_chain = ",".join(post_filters)

    use_music = (
        bool(audio_plan.get("use_music", False))
        and not bool(audio_plan.get("original_audio_only", False))
        and music_path is not None
        and Path(music_path).exists()
    )

    set_progress(task_id, f"Rendering {version_key} MP4", 65, f"{len(cuts)} cut(s), {len(transitions)} transition(s)")
    with RENDER_LOCK:
        n_cuts = len(cuts)
        cmd: list[str] = [ffmpeg_bin, "-y"]
        cut_durs: list[float] = []
        for c in cuts:
            s_in = max(0.0, float(c["source_in"]))
            s_out = max(s_in + 0.5, float(c["source_out"]))
            spd = max(0.5, min(1.5, float(c.get("speed", 1.0))))
            dur = round((s_out - s_in) / spd, 3)
            cut_durs.append(dur)
            cmd.extend(["-ss", f"{s_in:.3f}", "-t", f"{s_out - s_in:.3f}", "-i", str(source_path)])

        music_idx = n_cuts
        if use_music:
            cmd.extend(["-stream_loop", "-1", "-i", str(music_path)])

        def _cut_video_chain(idx: int, c: dict[str, Any], out_label: str) -> list[str]:
            spd = max(0.5, min(1.5, float(c.get("speed", 1.0))))
            pts_f = f"setpts=PTS/{spd:.3f}," if abs(spd - 1.0) >= 0.02 else ""
            f_mode = c.get("framing_mode", "fill")
            zoom = str(c.get("zoom_instruction", "none")).lower()
            z_filter = ""
            if any(k in zoom for k in ("punch", "rapid", "pulse", "1.22", "1.12")):
                zw, zh = int(round(target_w * 1.22)), int(round(target_h * 1.22))
                z_filter = f",scale={zw}:{zh},crop={target_w}:{target_h}:{(zw-target_w)//2}:{(zh-target_h)//2},setsar=1"
            elif any(k in zoom for k in ("subtle", "slow", "push", "zoom", "1.06")):
                zw, zh = int(round(target_w * 1.12)), int(round(target_h * 1.12))
                z_filter = f",scale={zw}:{zh},crop={target_w}:{target_h}:{(zw-target_w)//2}:{(zh-target_h)//2},setsar=1"

            if f_mode == "fit_blur" and source_width and source_height and source_width > source_height:
                return [
                    f"[{idx}:v]{pts_f}split=2[bg{idx}][fg{idx}];"
                    f"[bg{idx}]scale={target_w}:{target_h}:force_original_aspect_ratio=increase,crop={target_w}:{target_h},boxblur=24:4,eq=brightness=-0.18,setsar=1,fps=30[bgf{idx}];"
                    f"[fg{idx}]scale={target_w}:-2:force_original_aspect_ratio=decrease,setsar=1,fps=30[fgf{idx}];"
                    f"[bgf{idx}][fgf{idx}]overlay=(W-w)/2:(H-h)/2,setsar=1,fps=30{z_filter}{out_label}"
                ]
            return [f"[{idx}:v]{pts_f}{reframe_chain}{z_filter}{out_label}"]

        def _cut_audio_chain(idx: int, c: dict[str, Any], out_label: str) -> str:
            spd = max(0.5, min(1.5, float(c.get("speed", 1.0))))
            atempo = f"atempo={spd:.3f}," if abs(spd - 1.0) >= 0.02 else ""
            return f"[{idx}:a]{atempo}aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo{out_label}"

        filter_parts: list[str] = []
        if n_cuts == 1:
            c0 = cuts[0]
            filter_parts.extend(_cut_video_chain(0, c0, "[vsingle]"))
            filter_parts.append(f"[vsingle]{post_chain}[vout]")
            if has_audio:
                filter_parts.append(_cut_audio_chain(0, c0, "[speech_raw]"))
        else:
            trans_map = {int(t["at_cut_index"]): t for t in transitions}
            for i, c in enumerate(cuts):
                filter_parts.extend(_cut_video_chain(i, c, f"[vc{i}]"))
                if has_audio:
                    filter_parts.append(_cut_audio_chain(i, c, f"[ac{i}]"))

            XFADE_MAP = {
                "cross_dissolve": "fade",
                "dip_to_black": "fadeblack",
                "zoomin": "zoomin",
                "slideleft": "slideleft",
                "wiperight": "wiperight",
            }
            has_xfade = any(
                trans_map.get(i, {}).get("transition_type", "straight_cut") in XFADE_MAP
                and float(trans_map.get(i, {}).get("duration_sec", 0.0)) >= 0.1
                for i in range(1, n_cuts)
            )

            if not has_xfade:
                if has_audio:
                    pairs = "".join(f"[vc{i}][ac{i}]" for i in range(n_cuts))
                    filter_parts.append(f"{pairs}concat=n={n_cuts}:v=1:a=1[vmerged][speech_raw]")
                else:
                    v_inputs = "".join(f"[vc{i}]" for i in range(n_cuts))
                    filter_parts.append(f"{v_inputs}concat=n={n_cuts}:v=1:a=0[vmerged]")
                total_out_dur = round(sum(cut_durs), 2)
                cur_v = "[vmerged]"
            else:
                cur_v, cur_a = "[vc0]", "[ac0]"
                acc_dur = cut_durs[0]
                for i in range(1, n_cuts):
                    t_info = trans_map.get(i, {})
                    t_type = t_info.get("transition_type", "straight_cut")
                    t_dur = min(
                        float(t_info.get("duration_sec", 0.0)),
                        cut_durs[i - 1] * 0.45,
                        cut_durs[i] * 0.45,
                    )
                    out_v = "[vmerged]" if i == n_cuts - 1 else f"[vx{i}]"
                    out_a = "[speech_raw]" if i == n_cuts - 1 else f"[ax{i}]"

                    if t_type in XFADE_MAP and t_dur >= 0.1:
                        xf = XFADE_MAP[t_type]
                        offset = max(0.1, round(acc_dur - t_dur, 3))
                        filter_parts.append(
                            f"{cur_v}[vc{i}]xfade=transition={xf}:duration={t_dur:.2f}:offset={offset:.3f}{out_v}"
                        )
                        if has_audio:
                            filter_parts.append(f"{cur_a}[ac{i}]acrossfade=d={t_dur:.2f}{out_a}")
                        acc_dur = acc_dur + cut_durs[i] - t_dur
                    else:
                        if has_audio:
                            filter_parts.append(f"{cur_v}{cur_a}[vc{i}][ac{i}]concat=n=2:v=1:a=1{out_v}{out_a}")
                        else:
                            filter_parts.append(f"{cur_v}[vc{i}]concat=n=2:v=1:a=0{out_v}")
                        acc_dur = acc_dur + cut_durs[i]
                    cur_v, cur_a = out_v, out_a
                total_out_dur = round(acc_dur, 2)
            if version_key == "cinematic" and total_out_dur > 2.5:
                fade_out_v = round(max(0.5, total_out_dur - 0.5), 2)
                filter_parts.append(f"{cur_v}{post_chain},fade=t=in:st=0:d=0.45,fade=t=out:st={fade_out_v:.2f}:d=0.50[vout]")
            else:
                filter_parts.append(f"{cur_v}{post_chain}[vout]")

        audio_map = []
        if has_audio and use_music:
            vol = max(0.05, min(0.30, float(audio_plan.get("volume", 0.12))))
            fade_out_st = max(0.0, total_out_dur - 1.0)
            filter_parts.append(
                f"[speech_raw]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo,asplit=2[speech_main][speech_sc];"
                f"[{music_idx}:a]atrim=0:{total_out_dur:.3f},asetpts=PTS-STARTPTS,"
                f"aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo,"
                f"volume={vol:.2f},afade=t=in:st=0:d=0.8,afade=t=out:st={fade_out_st:.2f}:d=1.0[mus_base];"
                f"[mus_base][speech_sc]sidechaincompress=threshold=0.03:ratio=4:attack=25:release=300[mus_duck];"
                f"[speech_main][mus_duck]amix=inputs=2:duration=first:dropout_transition=2,alimiter=limit=0.95[aout]"
            )
            audio_map = ["-map", "[aout]"]
        elif has_audio:
            filter_parts.append("[speech_raw]aresample=44100,alimiter=limit=0.95[aout]")
            audio_map = ["-map", "[aout]"]

        cmd.extend(["-filter_complex", ";".join(filter_parts), "-map", "[vout]"])
        cmd.extend(audio_map)
        cmd.extend(["-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", "-r", "30"])
        if audio_map:
            cmd.extend(["-c:a", "aac", "-b:a", "192k"])
        else:
            cmd.append("-an")
        cmd.extend(["-movflags", "+faststart", str(output_mp4)])

        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc.returncode != 0 or not output_mp4.exists():
            output_mp4.unlink(missing_ok=True)
            raise RuntimeError(f"FFmpeg {version_key} render failed: {proc.stderr.strip()[-400:]}")

    return {
        "version": version_key,
        "file_path": str(output_mp4),
        "output_dir": str(day_dir),
        "clip_filename": clip_filename,
        "duration_seconds": total_out_dur,
        "resolution": f"{target_w}x{target_h}",
        "reframe_info": reframe_info,
    }
