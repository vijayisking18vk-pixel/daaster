"""One-click auto edit: shot detection + beat detection + beat-synced transitions."""

from __future__ import annotations

import math
import subprocess
from pathlib import Path

import numpy as np

from app.core.progress import set_progress
from app.services.ffprobe import find_binary
from app.services.scene_detection_service import detect_scene_transitions

TRANSITIONS = [
    "fade", "smoothleft", "circleopen", "wipeleft", "dissolve", "slideup", "zoomin",
    "fadeblack", "smoothright", "radial", "hblur", "circlecrop", "slideleft", "fadewhite",
]
FORMATS = {"landscape": (1920, 1080), "vertical": (1080, 1920), "square": (1080, 1080)}


HIGH_IMPACT_TRANSITIONS = {"zoomin", "fadewhite", "slideleft", "slideright", "wipeleft", "fadeblack", "radial"}


def analyze_audio_dynamics(ffmpeg: str, src: Path, max_seconds: float, start: float = 0.0) -> dict:
    """Detect tempo (BPM), first beat, and prominent audio highs / drops using spectral flux + RMS surges."""
    sr, hop, nfft = 22050, 512, 2048
    raw = subprocess.run(
        [ffmpeg, "-v", "error", "-ss", f"{start:.3f}", "-t", str(max_seconds), "-i", str(src), "-ac", "1",
         "-ar", str(sr), "-f", "f32le", "-"],
        capture_output=True, check=False,
    ).stdout
    y = np.frombuffer(raw, dtype=np.float32)
    if len(y) < nfft + hop:
        return {"bpm": 120, "period": 0.5, "first_beat": 0.0, "highs": [], "valleys": [], "duration_analyzed": 0.0}
    n = 1 + (len(y) - nfft) // hop
    frames = np.lib.stride_tricks.as_strided(y, (n, nfft), (y.strides[0] * hop, y.strides[0]))
    mag = np.abs(np.fft.rfft(frames * np.hanning(nfft), axis=1))
    spec = np.log1p(10 * mag)
    # Weight higher-frequency transients + overall spectral flux for crisp drop/beat detection
    diff = np.maximum(0, np.diff(spec, axis=0))
    freqs = np.linspace(0.0, 1.0, diff.shape[1], dtype=np.float32)
    flux_raw = (diff * (0.7 + 0.6 * freqs)).sum(axis=1)
    flux = np.concatenate([[0.0], flux_raw])
    flux_hp = np.maximum(0.0, flux - np.convolve(flux, np.ones(16) / 16, mode="same"))
    flux_norm = flux_hp / flux_hp.max() if flux_hp.max() > 0 else flux_hp

    # Frame RMS energy + surge relative to ~1.5s moving average
    rms = np.sqrt(np.mean(frames ** 2, axis=1) + 1e-12)
    rms_norm = rms / rms.max() if rms.max() > 0 else rms
    win_frames = max(9, int(round(1.5 * sr / hop)))
    rms_base = np.convolve(rms_norm, np.ones(win_frames) / win_frames, mode="same")
    rms_surge = np.maximum(0.0, rms_norm - rms_base)
    if rms_surge.max() > 0:
        rms_surge /= rms_surge.max()

    fps = sr / hop
    period, first_beat = 0.5, 0.0
    if len(y) >= sr * 4 and flux_norm.max() > 0:
        ac = np.correlate(flux_norm, flux_norm, mode="full")[len(flux_norm) - 1:]
        lags = np.arange(max(1, int(fps * 60 / 180)), max(2, int(fps * 60 / 70)))
        if len(lags) > 0:
            period = float(lags[int(np.argmax(ac[lags]))] / fps)
            best = (-1.0, period, 0.0)
            for p in np.linspace(period * 0.98, period * 1.02, 41):
                for ph in np.linspace(0, p, 40, endpoint=False):
                    idx = (np.arange(ph, len(flux_norm) / fps, p) * fps).astype(int)
                    score = float(flux_norm[idx[idx < len(flux_norm)]].sum())
                    if score > best[0]:
                        best = (score, float(p), float(ph))
            period, first_beat = float(best[1]), float(best[2])

    # Combined transient + energy-surge score for audio highs & drops
    high_score = 0.55 * flux_norm + 0.45 * rms_surge
    if high_score.max() > 0:
        high_score /= high_score.max()
    thresh = max(0.32, float(np.percentile(high_score, 78)), float(high_score.mean() + 0.8 * high_score.std()))
    min_gap_frames = max(1, int(round(0.65 * fps)))
    cand_indices = [
        i for i in range(2, len(high_score) - 2)
        if high_score[i] >= thresh
        and high_score[i] >= high_score[i - 1]
        and high_score[i] >= high_score[i + 1]
    ]
    # Greedy peak selection by score descending, enforcing min_gap_frames separation
    selected: list[int] = []
    for idx in sorted(cand_indices, key=lambda i: float(high_score[i]), reverse=True):
        if all(abs(idx - s) >= min_gap_frames for s in selected):
            selected.append(idx)
        if len(selected) >= 48:
            break
    selected.sort()
    highs = []
    for idx in selected:
        t_val = round(float(idx / fps), 3)
        strength = round(float(high_score[idx]), 3)
        is_drop = strength >= 0.72 and rms_surge[idx] >= 0.45
        highs.append({"t": t_val, "strength": strength, "kind": "drop" if is_drop else "high"})

    valleys: list[float] = []
    smooth_e = np.convolve(rms_norm, np.ones(max(5, int(0.8 * fps))) / max(5, int(0.8 * fps)), mode="same")
    low_thresh = float(np.percentile(smooth_e, 22))
    v_gap = max(1, int(round(2.5 * fps)))
    last_v = -v_gap
    for i in range(4, len(smooth_e) - 4):
        if smooth_e[i] <= low_thresh and smooth_e[i] <= smooth_e[i - 1] and smooth_e[i] <= smooth_e[i + 1]:
            if i - last_v >= v_gap:
                valleys.append(round(float(i / fps), 3))
                last_v = i

    return {
        "bpm": int(round(60.0 / max(0.2, period))),
        "period": round(period, 4),
        "first_beat": round(first_beat, 4),
        "highs": highs,
        "valleys": valleys[:16],
        "duration_analyzed": round(len(y) / sr, 2),
    }


def _detect_beats(ffmpeg: str, src: Path, max_seconds: float, start: float = 0.0) -> tuple[float, float]:
    """Return (beat_period_seconds, first_beat_seconds) using spectral-flux + autocorrelation."""
    dyn = analyze_audio_dynamics(ffmpeg, src, max_seconds, start)
    return float(dyn["period"]), float(dyn["first_beat"])


def _build_high_synced_beats(
    target: float,
    period: float,
    first_beat: float,
    pace: str,
    highs: list[dict],
) -> tuple[list[float], int, list[bool]]:
    """Build cut timestamps locked onto real audio highs/drops when nearby, returning (beats, synced_count, high_flags)."""
    bar = period * 4
    while bar < 1.5:
        bar *= 2
    bar *= {"slow": 1.5, "medium": 1.0, "fast": 0.5}[pace]
    bar = max(0.8, bar)
    n_clips = max(2, min(40, round(target / bar)))
    raw = [0.0] + [first_beat + bar * i for i in range(1, n_clips)] + [target]
    while len(raw) > 3 and raw[-1] - raw[-2] < bar * 0.5:
        raw.pop(-2)

    valid_highs = [h for h in highs if 0.7 <= float(h["t"]) <= target - 0.7]
    used_highs: set[float] = set()
    beats: list[float] = [0.0]
    high_flags: list[bool] = [False]
    synced = 0
    tol = max(0.35, min(0.85, bar * 0.45))

    for idx in range(1, len(raw) - 1):
        nom = raw[idx]
        cands = [
            h for h in valid_highs
            if h["t"] not in used_highs
            and abs(float(h["t"]) - nom) <= tol
            and float(h["t"]) - beats[-1] >= 0.70
            and target - float(h["t"]) >= 0.70
        ]
        if cands:
            best = max(cands, key=lambda h: float(h["strength"]) + (0.25 if h.get("kind") == "drop" else 0.0))
            t_snap = round(float(best["t"]), 3)
            used_highs.add(best["t"])
            beats.append(t_snap)
            high_flags.append(True)
            synced += 1
        else:
            t_nom = round(float(max(beats[-1] + 0.70, min(target - 0.70, nom))), 3)
            beats.append(t_nom)
            high_flags.append(False)

    # Inject a strong climax drop if a gap > 1.9s contains an unused drop/strong high (when pace != slow)
    if pace != "slow":
        extras = sorted(
            [h for h in valid_highs if h["t"] not in used_highs and float(h["strength"]) >= 0.72],
            key=lambda h: float(h["strength"]),
            reverse=True,
        )
        for ex in extras[:3]:
            t_ex = round(float(ex["t"]), 3)
            for j in range(len(beats)):
                nxt = beats[j + 1] if j + 1 < len(beats) else target
                if beats[j] + 0.75 <= t_ex <= nxt - 0.75 and (nxt - beats[j]) >= 1.75:
                    beats.insert(j + 1, t_ex)
                    high_flags.insert(j + 1, True)
                    used_highs.add(ex["t"])
                    synced += 1
                    break

    beats.append(target)
    high_flags.append(False)
    return beats, synced, high_flags


def _detect_crop(ffmpeg: str, src: Path, duration: float) -> str:
    """Find baked-in letterbox bars (cropdetect over a few points) and return 'crop=..,' or ''."""
    import re as _re
    best = None
    for t in (duration * 0.2, duration * 0.5, duration * 0.8):
        out = subprocess.run(
            [ffmpeg, "-v", "info", "-ss", f"{t:.2f}", "-i", str(src), "-t", "2",
             "-vf", "cropdetect=limit=24:round=2:reset=0", "-f", "null", "-"],
            capture_output=True, text=True, check=False,
        ).stderr
        found = _re.findall(r"crop=(\d+):(\d+):(\d+):(\d+)", out)
        if found:
            w, h, x, y = map(int, found[-1])
            if best is None or w * h > best[0] * best[1]:
                best = (w, h, x, y)
    if not best:
        return ""
    return f"crop={best[0]}:{best[1]}:{best[2]}:{best[3]},"


def _clip_range(shots: list[tuple[float, float]], rs: float, re_: float) -> list[tuple[float, float]]:
    out = [(max(a, rs), min(b, re_)) for a, b in shots if b > rs and a < re_]
    return [(a, b) for a, b in out if b - a >= 0.5] or [(rs, re_)]


def _shots(src: Path, duration: float) -> list[tuple[float, float]]:
    """Real shots (spec §4): hard cuts and fades only - camera moves and pans are not new shots."""
    from app.services.shot_service import detect_shots

    try:
        return [(float(a), float(b)) for a, b in detect_shots(src, duration)["shots"]]
    except Exception:  # noqa: BLE001 - fall back to the plain scene score
        cuts = [s["timestamp"] for s in detect_scene_transitions(src, threshold=0.3, max_scenes=300)]
        edges = [0.0] + [c for c in cuts if 0.5 < c < duration - 0.5] + [duration]
        return [(a, b) for a, b in zip(edges, edges[1:]) if b - a >= 0.5]


def _build_multi_source_picks(
    extra_sources: list[dict],
    fallback_src: Path,
    fallback_dur: float,
    fallback_has_audio: bool,
    rs: float,
    re_: float,
    n_slots: int,
    min_piece_len: float,
    shots_fn,
) -> list[tuple[dict, float, float]]:
    """Gather shot spans across one or more source videos without pre-combining them."""
    sources = extra_sources or [{
        "media_id": None,
        "src": fallback_src,
        "duration": fallback_dur,
        "has_audio": fallback_has_audio,
    }]
    pools: list[list[tuple[dict, float, float]]] = []
    for idx, item in enumerate(sources):
        s_path = Path(item["src"])
        s_dur = float(item["duration"] or 0)
        if idx == 0 and len(sources) == 1:
            spans = _clip_range(shots_fn(s_path, s_dur), rs, re_)
        else:
            spans = shots_fn(s_path, s_dur) or [(0.0, s_dur)]
        item_pieces: list[tuple[dict, float, float]] = []
        for a, b in spans:
            parts = max(1, math.floor((b - a) / max(0.8, min_piece_len)))
            step = (b - a) / parts
            for j in range(parts):
                item_pieces.append((item, a + j * step, a + (j + 1) * step))
        if not item_pieces:
            item_pieces = [(item, 0.0, s_dur)]
        pools.append(item_pieces)

    # Interleave pieces round-robin across all selected videos so every source is featured
    interleaved: list[tuple[dict, float, float]] = []
    max_len = max(len(p) for p in pools)
    for k in range(max_len):
        for p in pools:
            if k < len(p):
                interleaved.append(p[k])
    if not interleaved:
        return [(sources[0], 0.0, fallback_dur)]
    return [interleaved[min(len(interleaved) - 1, int(i * len(interleaved) / n_slots))] for i in range(n_slots)]


def _finalize_audio_mix(
    graph: str,
    clip_audio_lbl: str,
    any_clip_audio: bool,
    music: Path | None,
    total_dur: float,
    remove_original_audio: bool,
    music_volume: float,
    fade_out_s: float = 0.8,
) -> tuple[str, list[str]]:
    """Preserve per-clip original sound by default, mix optional extracted/music audio, or remove original audio."""
    maps: list[str] = ["-map", "[vout]"]
    keep_orig = (not remove_original_audio) and any_clip_audio
    if music and keep_orig:
        mv = max(0.0, min(1.5, float(music_volume)))
        fo = min(fade_out_s, total_dur * 0.4)
        graph += (
            f";[1:a]atrim=0:{total_dur:.3f},asetpts=PTS-STARTPTS,"
            f"aformat=sample_rates=48000:channel_layouts=stereo,volume={mv:.2f},"
            f"afade=t=out:st={max(0.0, total_dur - fo):.3f}:d={fo:.2f}[bgmus]"
            f";[{clip_audio_lbl}][bgmus]amix=inputs=2:duration=first:normalize=0,"
            f"loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[aout]"
        )
        maps += ["-map", "[aout]"]
    elif music:
        mv = max(0.0, min(1.5, float(music_volume))) if remove_original_audio is False else 1.0
        fo = min(fade_out_s, total_dur * 0.4)
        graph += (
            f";[1:a]atrim=0:{total_dur:.3f},asetpts=PTS-STARTPTS,"
            f"aformat=sample_rates=48000:channel_layouts=stereo,volume={mv:.2f},"
            f"afade=t=out:st={max(0.0, total_dur - fo):.3f}:d={fo:.2f},"
            f"loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[aout]"
        )
        maps += ["-map", "[aout]"]
    elif keep_orig:
        fo = min(fade_out_s, total_dur * 0.4)
        graph += (
            f";[{clip_audio_lbl}]afade=t=out:st={max(0.0, total_dur - fo):.3f}:d={fo:.2f},"
            f"loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[aout]"
        )
        maps += ["-map", "[aout]"]
    return graph, maps


def auto_edit(
    src: Path,
    duration: float,
    has_audio: bool,
    out_path: Path,
    target_seconds: float = 30,
    fmt: str = "vertical",
    task_id: str | None = None,
    range_start: float = 0.0,
    range_end: float | None = None,
    music: Path | None = None,
    crop_x: float = 0.5,
    extra_sources: list[dict] | None = None,
    remove_original_audio: bool = False,
    music_volume: float = 0.35,
    audio_map: dict | None = None,
) -> dict:
    ffmpeg = find_binary("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("FFmpeg is not installed.")
    width, height = FORMATS.get(fmt, FORMATS["vertical"])
    sources = extra_sources or [{
        "media_id": None,
        "src": src,
        "duration": duration,
        "has_audio": has_audio,
    }]
    single_src = len(sources) == 1
    total_avail = sum(float(s["duration"] or 0) for s in sources)
    rs = range_start if single_src else 0.0
    re_ = min(range_end or duration, duration) if single_src else total_avail
    target = float(max(4.0, min(target_seconds, max(4.0, re_ - rs if single_src else total_avail))))

    set_progress(task_id, "Finding shots", 10, f"Detecting scene changes across {len(sources)} video(s)")
    shots = _clip_range(_shots(src, duration), rs, min(range_end or duration, duration))

    set_progress(task_id, "Analyzing audio highs & beats", 35, "Detecting drops, transients and tempo")
    if audio_map is None:
        audio_map = (
            analyze_audio_dynamics(ffmpeg, music, 180)
            if music
            else (analyze_audio_dynamics(ffmpeg, src, min(duration, 180), rs) if (has_audio and not remove_original_audio) else None)
        )
    period = float((audio_map or {}).get("period") or 0.5)
    first_beat = float((audio_map or {}).get("first_beat") or 0.0)
    highs = list((audio_map or {}).get("highs") or [])
    from app.services.edit_planner import GRADES, current_plan

    plan = current_plan("smooth")
    beats, synced_count, high_flags = _build_high_synced_beats(target, period, first_beat, plan["pace"], highs)
    n_clips = len(beats) - 1
    bar = target / max(1, n_clips)
    min_seg = min((beats[i + 1] - beats[i] for i in range(n_clips)), default=1.0)
    total = target
    straight = plan.get("transitions") == ["cut"]
    trans = 1 / 30 if straight else min(plan["transition_length"], max(0.25, min_seg * 0.4))

    from app.services.shot_service import make_reframer
    from app.services.shot_scoring_service import score_multi_source_shots

    from app.services.shot_service import make_reframer

    pre_cache: dict[str, str] = {}
    rf_cache: dict[str, Any] = {}
    multi_shot_cands: list[tuple[dict, float, float]] = []
    for idx_s, item in enumerate(sources):
        key = str(item["src"])
        s_path = Path(item["src"])
        s_dur = float(item["duration"] or 1)
        if key not in pre_cache:
            pre_cache[key] = _detect_crop(ffmpeg, s_path, s_dur)
            rf_cache[key] = make_reframer(s_path, s_dur, width, height, crop_x, pre_cache[key])
        item_shots = shots if (single_src and idx_s == 0) else (_shots(s_path, s_dur) or [(0.0, s_dur)])
        for a, b in item_shots:
            multi_shot_cands.append((item, a, b))

    from app.services.editing_guides import user_brief, user_refs
    picks: list[tuple[dict, float, float]]
    if (not single_src or user_brief() or user_refs()) and multi_shot_cands:
        set_progress(task_id, f"Gemini AI is studying {len(sources)} video(s)", 44, f"Scoring {len(multi_shot_cands)} shots across selected videos")
        m_scores = score_multi_source_shots(multi_shot_cands, pre_cache)
    else:
        m_scores = None

    if m_scores:
        pool = [x for x in m_scores if x["role"] != "drop"] or m_scores
        hook = max(pool, key=lambda x: (x["role"] == "hook") * 2 + x["avg"])
        rest = [x for x in pool if x is not hook] or pool
        payoff = max(rest, key=lambda x: (x["role"] == "payoff") * 2 + x["clean_ending"] + x["avg"])
        mid = [x for x in rest if x is not payoff] or rest
        good = [x for x in mid if x["tier"] in ("A", "B")] or mid
        if not single_src:
            # Spread across all selected source videos cleanly while preserving high scores
            by_vid: dict[Any, list[dict]] = {}
            for x in sorted(good, key=lambda r: -r["avg"]):
                by_vid.setdefault(x.get("media_id"), []).append(x)
            balanced: list[dict] = []
            max_b = max((len(v) for v in by_vid.values()), default=0)
            for k_b in range(max_b):
                for lst in by_vid.values():
                    if k_b < len(lst):
                        balanced.append(lst[k_b])
            good = balanced or good
        picks = [(hook["item"], hook["start"], hook["end"])]
        for j in range(max(0, n_clips - 2)):
            ch = good[min(len(good) - 1, int(j * len(good) / max(1, n_clips - 2)))]
            picks.append((ch["item"], ch["start"], ch["end"]))
        if n_clips >= 2:
            picks.append((payoff["item"], payoff["start"], payoff["end"]))
    elif single_src:
        pieces: list[tuple[dict, float, float]] = []
        for a, b in shots:
            parts = max(1, math.floor((b - a) / (bar + trans + 0.5)))
            step = (b - a) / parts
            pieces += [(sources[0], a + i * step, a + (i + 1) * step) for i in range(parts)]
        if not pieces:
            pieces = [(sources[0], 0.0, duration)]
        picks = [pieces[min(len(pieces) - 1, int(i * len(pieces) / n_clips))] for i in range(n_clips)]
    else:
        picks = _build_multi_source_picks(sources, src, duration, has_audio, rs, re_, n_clips, bar + trans + 0.5, _shots)

    set_progress(task_id, "Cutting to the beat", 55, f"{n_clips} cuts across {len(sources)} video(s)")

    set_progress(task_id, "Following the speaker", 52, "Keeping the main face in the frame")
    graph = ""
    off = 2 if music else 1  # input 0 = primary source, 1 = music (optional), then one input per clip
    shot_inputs: list[str] = []
    edl_rows: list[dict] = []
    any_clip_audio = (not remove_original_audio) and any(bool(item.get("has_audio")) for item, _, _ in picks)
    for i, (item, a, b) in enumerate(picks):
        clip_src = Path(item["src"])
        clip_dur = float(item["duration"] or 1)
        clip_has_audio = bool(item.get("has_audio"))
        c_rs = rs if (single_src and i == 0) else 0.0
        c_re = min(range_end or clip_dur, clip_dur) if single_src else clip_dur
        pre = pre_cache[str(clip_src)]
        rf = rf_cache[str(clip_src)]
        scale = (f"{pre}scale={width}:{height}:force_original_aspect_ratio=increase,"
                 f"__CROP__,setsar=1,fps=30,format=yuv420p")
        length = beats[i + 1] - beats[i] + (trans / 2 if i > 0 else 0) + (trans / 2 if i < n_clips - 1 else 0)
        start = max(c_rs, min((a + b) / 2 - length / 2, max(c_rs, c_re - length)))
        length = min(length, max(0.2, clip_dur - start))
        shot_inputs += ["-ss", f"{start:.3f}", "-t", f"{length + 0.5:.3f}", "-i", str(clip_src)]
        o_in = max(0.0, beats[i] - (trans / 2 if i > 0 else 0))
        edl_rows.append({
            "media_id": item.get("media_id"),
            "source_duration": round(clip_dur, 3),
            "source_in": round(start, 3),
            "source_out": round(start + length, 3),
            "output_in": round(o_in, 3),
            "output_out": round(o_in + length, 3),
            "sound": "music" if remove_original_audio else "own",
            "reason": "hook" if i == 0 else "payoff" if i == n_clips - 1 else "shot on the beat",
        })
        graph += f"[{off + i}:v]trim=duration={length:.3f},setpts=PTS-STARTPTS,{scale.replace('__CROP__', rf.crop(start, start + length))}[v{i}];"
        if any_clip_audio:
            if clip_has_audio:
                graph += (
                    f"[{off + i}:a]aformat=sample_rates=48000:channel_layouts=stereo,"
                    f"atrim=duration={length:.3f},asetpts=PTS-STARTPTS[a{i}];"
                )
            else:
                graph += f"anullsrc=r=48000:cl=stereo:d={length:.3f}[a{i}];"

    prev_v, prev_a = "v0", "a0"
    planned_tr = plan["transitions"] or TRANSITIONS
    punch_tr = [tr for tr in planned_tr if tr in HIGH_IMPACT_TRANSITIONS] or ["zoomin", "fadewhite", "slideleft", "fadeblack"]
    smooth_tr = [tr for tr in planned_tr if tr not in HIGH_IMPACT_TRANSITIONS] or planned_tr
    for i in range(1, n_clips):
        if straight:
            t = "fade"
        elif i < len(high_flags) and high_flags[i]:
            t = punch_tr[(i - 1) % len(punch_tr)]
        else:
            t = smooth_tr[(i - 1) % len(smooth_tr)]
        graph += f"[{prev_v}][v{i}]xfade=transition={t}:duration={trans:.3f}:offset={beats[i] - trans / 2:.3f}[xv{i}];"
        if any_clip_audio:
            graph += f"[{prev_a}][a{i}]acrossfade=d={trans:.3f}[xa{i}];"
            prev_a = f"xa{i}"
        prev_v = f"xv{i}"
    grade = GRADES[plan["grade"]]
    graph += f"[{prev_v}]{grade + ',' if grade else ''}fade=t=in:st=0:d=0.4,fade=t=out:st={max(0, total - 0.7):.3f}:d=0.7[vout]"
    graph, maps = _finalize_audio_mix(
        graph, prev_a, any_clip_audio, music, total, remove_original_audio, music_volume, fade_out_s=1.2
    )

    set_progress(task_id, "Rendering", 70, "Adding transitions, audio, and encoding")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [ffmpeg, "-hide_banner", "-v", "error", "-y", "-i", str(src), *(["-i", str(music)] if music else []), *shot_inputs, "-filter_complex", graph, *maps,
         "-c:v", "libx264", "-g", "30", "-crf", "20", "-preset", "veryfast", "-c:a", "aac", "-b:a", "192k",
         "-movflags", "+faststart", str(out_path)],
        capture_output=True, text=True, check=False,
    )
    if proc.returncode != 0 or not out_path.exists():
        raise RuntimeError((proc.stderr or "FFmpeg render failed.")[-500:])
    primary_rf = rf_cache[str(src)]
    return {"bpm": round(60 / period), "cuts": n_clips, "duration": round(total, 2),
            "format": fmt, "shots_found": len(shots), "style": "smooth",
            "audio_start": None if remove_original_audio else 0.0,
            "audio_sync": {
                "source": "music" if music else ("original_audio" if audio_map else "none"),
                "bpm": (audio_map or {}).get("bpm", round(60 / period)),
                "highs_detected": len(highs),
                "cuts_synced_to_highs": synced_count,
                "high_times": [h["t"] for h in highs[:12]],
            },
            "reframe": primary_rf.report(),
            "plan": plan,
            "edl_segments": edl_rows,
            "edl_audio": {"mode": "music" if remove_original_audio else "cut_with_picture"},
            "cues": [{"t": beats[i], "kind": "whoosh"} for i in range(1, n_clips) if i % 2 == 1]
                    + [{"t": beats[-2] if n_clips > 1 else 0.0, "kind": "hit", "gain": 0.8}]}


# ---------------------------------------------------------------------------
# Mass Reel (SKILL.md "political-mass-reel-editor", Archetype A: Event Flash Montage)
# Frame-accurate beat map at 30 fps, hard cuts only, escalating flash ladder,
# punch-ins / zoom-out settles / slow push payoff, 10 black frames at the end.
# ---------------------------------------------------------------------------
FPS = 30
# (frames, motion) - motion: None | "punch" | "settle" | "push"
MASS_BEAT_MAP: list[tuple[int, str | None]] = [
    (24, None),                                            # 0-23  hook: tightest crowd/hero shot
    (5, None), (4, None), (10, None), (6, "punch"),        # 24-48 4-cut burst + punch-in
    (36, None), (38, None),                                # 49-122 walking / greeting handheld
    (19, "settle"),                                        # 123 1-f flash -> banner, zoom-out settle
    (25, "settle"),                                        # 142 1-f flash -> second banner
    (30, "push"),                                          # 167 3-f white-out + bloom -> wide stage
    (15, None), (24, "punch"), (18, None), (30, "push"), (21, None), (12, None), (10, None),  # -> 326
    (16, "punch"),                                         # 326 2-f flash
    (45, None), (30, None), (60, "push"), (36, None), (24, "punch"), (54, None), (40, None),
    (30, None), (48, "punch"), (33, None), (45, None), (27, None), (49, None),               # -> 862
    (146, "push"),                                         # 863 4-f flash + bloom -> payoff hold
]
# Learned from the user's own reels (editing_guides/learned-from-your-edits.md): a 20.6 s map measured frame by
# frame - quick opener, entry, fast proof montage, ONE long hero hold, namaste + poster close.
LEARNED_BEAT_MAP: list[tuple[int, str | None]] = [
    (36, None), (34, "settle"),                            # blessing/authority opener
    (18, None), (43, None), (17, None), (49, None), (31, "punch"),  # entry + proof montage
    (195, "push"),                                         # hero hold (6.5 s) - never cut inside it
    (49, None), (21, None), (17, None),                    # crowd reaction burst
    (105, "settle"),                                       # namaste / poster close
]
# (start_frame, length, colour) - light leaks instead of plain white flashes.
LEARNED_LEAKS = [(70, 4, "white"), (228, 5, "0xFFD27A"), (423, 6, "0x8C7BFF"), (510, 5, "0xFFE3A0")]
MASS_BLACK_FRAMES = 10
# (start_frame, length, bloom) - escalating ladder, the longest flash on the payoff/drop.
MASS_FLASHES = [(123, 1, False), (142, 1, False), (167, 3, True), (326, 2, False), (863, 4, True)]


def _motion_filter(motion: str | None, frames: int, w: int, h: int, amt: float = 0.12) -> str:
    if motion is None or amt <= 0.005:
        return ""
    secs = frames / FPS
    if motion == "punch":     # 100 -> 100+amt % over 0.4 s, ease-out
        return smooth_zoom(w, h, 1.0, 1 + amt, 0.4)
    if motion == "settle":    # zoomed in -> 100 % over 0.5 s, ease-out, starts on the flash frame
        return smooth_zoom(w, h, 1 + amt * 1.25, 1.0, 0.5)
    return smooth_zoom(w, h, 1.0, 1 + amt * 0.83, secs, ease="inout")  # slow push across the shot


def smooth_zoom(w: int, h: int, z0: float, z1: float, dur: float, ease: str = "out") -> str:
    """Steady zoom from z0 to z1 over dur seconds (then hold). Per-frame bicubic scale + centre crop,
    so there is no zoompan pixel-rounding jitter."""
    if abs(z1 - z0) < 0.002 and z0 <= 1.002:
        return ""
    p = f"min(t/{max(dur, 0.05):.3f}\\,1)"
    e = f"(1-pow(1-{p}\\,3))" if ease == "out" else f"({p}*{p}*(3-2*{p}))"
    z = f"({z0:.4f}+{z1 - z0:.4f}*{e})"
    return (f",scale=w='2*trunc({w}*{z}/2+1)':h='2*trunc({h}*{z}/2+1)':eval=frame:flags=bicubic"
            f",crop={w}:{h}:(iw-{w})/2:(ih-{h})/2,setsar=1")


# Slot roles in MASS_BEAT_MAP order: 0 hook, 7-8 flash reveals (banner/poster),
# 9 wide stage after the 3-f white-out, last = payoff. Everything else is rhythm filler.
_REVEAL_SLOTS = (7, 8)
_WIDE_SLOT = 9


def _split(spans: list[tuple[float, float]], max_len: float = 2.2) -> list[tuple[float, float]]:
    pieces: list[tuple[float, float]] = []
    for a, b in spans:
        parts = max(1, math.floor((b - a) / max_len))
        step = (b - a) / parts
        pieces += [(a + i * step, a + (i + 1) * step) for i in range(parts)]
    return pieces


def _smooth_picks(scores: list[dict], n: int, piece_len: float) -> list[tuple[float, float]]:
    """Hook first, payoff last, the best-fitting shots between them in story order."""
    pool = [x for x in scores if x["role"] != "drop"] or scores
    hook = max(pool, key=lambda x: (x["role"] == "hook") * 2 + x["avg"])
    rest = [x for x in pool if x is not hook]
    payoff = max(rest or pool, key=lambda x: (x["role"] == "payoff") * 2 + x["clean_ending"] + x["avg"])
    mid = [x for x in rest if x is not payoff]
    good = [x for x in mid if x["tier"] in ("A", "B")]
    mid = sorted(good if len(good) >= max(2, (n - 2) // 3) else mid, key=lambda x: x["start"])
    pieces: list[tuple[float, float]] = []
    for x in mid:
        k = max(1, math.floor((x["end"] - x["start"]) / piece_len))
        step = (x["end"] - x["start"]) / k
        pieces += [(x["start"] + j * step, x["start"] + (j + 1) * step) for j in range(k)]
    pieces = pieces or [(hook["start"], hook["end"])]
    fill = [pieces[min(len(pieces) - 1, int(i * len(pieces) / (n - 2)))] for i in range(n - 2)]
    return [(hook["start"], hook["end"]), *fill, (payoff["start"], payoff["end"])]


def _assign_shots(
    shots: list[tuple[float, float]],
    scores: list[dict] | None,
    n_slots: int,
    payoff_secs: float,
    reveal_slots: tuple[int, ...] | None = None,
    wide_slot: int | None = None,
    hero_slot: int | None = None,
    hero_secs: float = 0.0,
) -> tuple[list[tuple[float, float]], list[dict]]:
    """Put A-shots in the hook / reveal / wide / payoff slots; fill the rest in story order."""
    if not scores:
        payoff = max(shots, key=lambda s: s[1] - s[0])
        pool = [s for s in shots if s is not payoff] or shots
        pieces = _split(pool)
        n = n_slots - 1
        picks = [pieces[min(len(pieces) - 1, int(i * len(pieces) / n))] for i in range(n)]
        return picks + [payoff], []

    used: set[int] = set()

    def best(key, need_len: float = 0.0) -> dict:
        cands = [s for s in scores if s["i"] not in used and s["end"] - s["start"] >= need_len]
        cands = cands or [s for s in scores if s["i"] not in used] or scores
        pick = max(cands, key=key)
        used.add(pick["i"])
        return pick

    payoff = best(lambda s: (s["role"] == "payoff") * 2 + s["clean_ending"] * 1.5 + s["hero_face"] + s["avg"],
                  need_len=min(payoff_secs, 3.0))
    rv_slots = _REVEAL_SLOTS if reveal_slots is None else reveal_slots
    wd_slot = _WIDE_SLOT if wide_slot is None else wide_slot
    # The hero hold: the strongest hero shot that is long enough to hold without crossing a cut.
    hero = (best(lambda s: s["hero_face"] * 2 + s["clean_ending"] + s["avg"], need_len=hero_secs)
            if hero_slot is not None else None)
    hook = best(lambda s: (s["role"] == "hook") * 2 + s["hero_face"] + s["crowd_energy"] + s["avg"])
    reveals = [best(lambda s: (s["role"] == "reveal") * 2 + s["banner"] * 2 + s["avg"]) for _ in rv_slots]
    wide = best(lambda s: (s["role"] == "wide") * 2 + s["crowd_energy"] * 2 + s["avg"])

    def span(s: dict) -> tuple[float, float]:
        return (s["start"], s["end"])

    # Filler: B-shots and better in story order; drop C-shots unless footage is short.
    rest = [s for s in scores if s["i"] not in used and s["role"] != "drop"]
    good = [s for s in rest if s["tier"] in ("A", "B")]
    filler_src = sorted(good if len(_split([span(s) for s in good])) >= n_slots - 3 - len(rv_slots) - (hero is not None) else rest,
                        key=lambda s: s["start"]) or [hook]
    pieces = _split([span(s) for s in filler_src])
    n_fill = n_slots - 3 - len(rv_slots) - (1 if hero is not None else 0)
    fill = [pieces[min(len(pieces) - 1, int(i * len(pieces) / n_fill))] for i in range(n_fill)]

    picks: list[tuple[float, float]] = []
    fill_iter = iter(fill)
    for slot in range(n_slots):
        if slot == 0:
            picks.append(span(hook))
        elif hero is not None and slot == hero_slot:
            picks.append(span(hero))
        elif slot in rv_slots:
            picks.append(span(reveals[rv_slots.index(slot)]))
        elif slot == wd_slot:
            picks.append(span(wide))
        elif slot == n_slots - 1:
            picks.append(span(payoff))
        else:
            picks.append(next(fill_iter))

    def tag(s: dict, slot: str) -> dict:
        return {"slot": slot, "shot": s["i"], "at": round(s["start"], 2), "avg": s["avg"],
                "tier": s["tier"], "note": s["note"]}

    triage = [tag(hook, "hook"), *[tag(r, "flash reveal") for r in reveals], tag(wide, "wide after white-out"),
              tag(payoff, "payoff")] + ([tag(hero, "hero hold")] if hero is not None else [])
    return picks, triage


def mass_reel(
    src: Path,
    duration: float,
    has_audio: bool,
    out_path: Path,
    fmt: str = "vertical",
    task_id: str | None = None,
    target_seconds: float = 34,
    range_start: float = 0.0,
    range_end: float | None = None,
    music: Path | None = None,
    crop_x: float = 0.5,
    extra_sources: list[dict] | None = None,
    remove_original_audio: bool = False,
    music_volume: float = 0.35,
    audio_map: dict | None = None,
) -> dict:
    ffmpeg = find_binary("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("FFmpeg is not installed.")
    width, height = FORMATS.get(fmt, FORMATS["vertical"])
    sources = extra_sources or [{
        "media_id": None,
        "src": src,
        "duration": duration,
        "has_audio": has_audio,
    }]
    single_src = len(sources) == 1
    total_avail = sum(float(s["duration"] or 0) for s in sources)
    rs = range_start if single_src else 0.0
    re_ = min(range_end or duration, duration) if single_src else total_avail
    target = float(max(8.0, min(target_seconds, max(8.0, re_ - rs if single_src else total_avail))))

    set_progress(task_id, "Triage: finding shots", 10, f"Scene detection across {len(sources)} video(s)")
    shots = _clip_range(_shots(src, duration), rs, min(range_end or duration, duration))

    set_progress(task_id, "Audio first: detecting highs & beats", 30, "Locking cuts and flashes to real audio peaks")
    if audio_map is None:
        audio_map = (
            analyze_audio_dynamics(ffmpeg, music, 180)
            if music
            else (analyze_audio_dynamics(ffmpeg, src, min(duration, 180), rs) if (has_audio and not remove_original_audio) else None)
        )
    period = float((audio_map or {}).get("period") or 0.5)
    first_beat = float((audio_map or {}).get("first_beat") or 0.0)
    highs = [h for h in (audio_map or {}).get("highs") or [] if 0.5 <= float(h["t"]) <= target - 0.5]

    from app.services.edit_planner import current_plan as _cp

    learned = _cp("mass").get("beat_map", "learned") == "learned"
    beat_map = LEARNED_BEAT_MAP if learned else MASS_BEAT_MAP
    ref = [f for f, _ in beat_map]
    ref_bounds = [0]
    for f in ref:
        ref_bounds.append(ref_bounds[-1] + f)
    flash_src = [(fs, ln, False) for fs, ln, _ in LEARNED_LEAKS] if learned else MASS_FLASHES
    flash_idx = [(min(range(len(ref_bounds)), key=lambda j: abs(ref_bounds[j] - fs)), ln, bl) for fs, ln, bl in flash_src]
    leak_colours = [c for _, _, c in LEARNED_LEAKS] if learned else []
    want = int(round(target * FPS)) - MASS_BLACK_FRAMES
    k = want / ref_bounds[-1]
    lengths = [max(3 if f < 12 else 6, int(round(f * k))) for f in ref]
    lengths[-1] = max(15, lengths[-1] + want - sum(lengths))
    bounds = [0]
    for f in lengths:
        bounds.append(bounds[-1] + f)
    half = period / 2
    snapped = list(bounds)
    synced_count = 0
    used_h: set[float] = set()
    for i in range(1, len(bounds) - 1):
        t = bounds[i] / FPS
        # First try locking to an actual audio high/drop near this cut
        tol_s = max(0.28, half)
        h_cands = [h for h in highs if h["t"] not in used_h and abs(float(h["t"]) - t) <= tol_s]
        if h_cands:
            best_h = max(h_cands, key=lambda h: float(h["strength"]) + (0.2 if h.get("kind") == "drop" else 0.0))
            snapped[i] = int(round(float(best_h["t"]) * FPS))
            used_h.add(best_h["t"])
            synced_count += 1
        elif lengths[i - 1] >= 12 and lengths[i] >= 12:
            grid = first_beat + round((t - first_beat) / half) * half
            if abs(grid - t) * FPS <= 4:
                snapped[i] = int(round(grid * FPS))
    snapped = [max(snapped[i - 1] + 3, s) if i else s for i, s in enumerate(snapped)]
    from app.services.edit_planner import GRADES, current_plan

    plan = current_plan("mass")
    flashes = [(snapped[i], ln, bl) for i, ln, bl in flash_idx]
    # Also place flash hits on any prominent audio drops that weren't already covered
    for h in sorted([x for x in highs if x.get("kind") == "drop" or float(x["strength"]) >= 0.78], key=lambda x: -float(x["strength"]))[:3]:
        hf = int(round(float(h["t"]) * FPS))
        if 6 <= hf <= snapped[-1] - 6 and all(abs(fs - hf) > 10 for fs, _, _ in flashes):
            flashes.append((hf, 2, True))
    flashes.sort(key=lambda x: x[0])
    if plan["flashes"] == "light":
        flashes = [f for f in flashes if f[2]] or flashes[:2]
    elif plan["flashes"] == "none":
        flashes = []
    lengths = [snapped[i + 1] - snapped[i] for i in range(len(lengths))]
    total_frames = snapped[-1]

    if not shots:
        shots = [(rs, min(range_end or duration, duration))]
    crop = _detect_crop(ffmpeg, src, duration)

    from app.services.shot_service import make_reframer

    pre_cache: dict[str, str] = {}
    rf_cache: dict[str, Any] = {}
    multi_shot_cands: list[tuple[dict, float, float]] = []
    for idx_s, item in enumerate(sources):
        key = str(item["src"])
        s_path = Path(item["src"])
        s_dur = float(item["duration"] or 1)
        c_crop = crop if key == str(src) else _detect_crop(ffmpeg, s_path, s_dur)
        pre_cache[key] = c_crop
        if key not in rf_cache:
            rf_cache[key] = make_reframer(s_path, s_dur, width, height, crop_x, c_crop)
        item_shots = shots if (single_src and idx_s == 0) else (_shots(s_path, s_dur) or [(0.0, s_dur)])
        for a, b in item_shots:
            multi_shot_cands.append((item, a, b))

    triage: list[dict] = []
    scores = None
    set_progress(task_id, f"Triage: Gemini AI is studying {len(sources)} video(s)", 40, "Scoring hook, crowd, hero, gesture, banner & payoff across all clips")
    from app.services.shot_scoring_service import score_multi_source_shots

    m_scores = score_multi_source_shots(multi_shot_cands, pre_cache)
    if m_scores:
        scores = m_scores
        # Re-use _assign_shots slot picker on synthetic global indices, then map back to each source item!
        pseudo_shots = [(s["start"], s["end"]) for s in m_scores]
        if learned:
            raw_picks, triage = _assign_shots(pseudo_shots, m_scores, len(lengths), lengths[-1] / FPS,
                                              reveal_slots=(5,), wide_slot=9, hero_slot=7, hero_secs=lengths[7] / FPS)
        else:
            raw_picks, triage = _assign_shots(pseudo_shots, m_scores, len(lengths), lengths[-1] / FPS)
        def _pick_item(a_val: float, b_val: float, slot_idx: int) -> dict:
            exact = [s["item"] for s in m_scores if abs(s["start"] - a_val) < 1e-3 and abs(s["end"] - b_val) < 1e-3]
            if exact:
                return exact[slot_idx % len(exact)]
            contained = [s["item"] for s in m_scores if s["start"] - 1e-3 <= a_val and b_val <= s["end"] + 1e-3]
            if contained:
                return contained[slot_idx % len(contained)]
            return sources[slot_idx % len(sources)]

        picks: list[tuple[dict, float, float]] = [
            (_pick_item(a, b, idx), a, b)
            for idx, (a, b) in enumerate(raw_picks)
        ]
    elif single_src:
        raw_picks, triage = _assign_shots(shots, None, len(lengths), lengths[-1] / FPS)
        picks = [(sources[0], a, b) for a, b in raw_picks]
    else:
        picks = _build_multi_source_picks(sources, src, duration, has_audio, rs, re_, len(lengths), 1.8, _shots)

    set_progress(task_id, "Building the edit", 50, f"{len(lengths)} shots across {len(sources)} video(s), {len(flashes)} flashes")

    graph = ""
    off = 2 if music else 1
    shot_inputs: list[str] = []
    edl_rows: list[dict] = []
    any_clip_audio = (not remove_original_audio) and any(bool(item.get("has_audio")) for item, _, _ in picks)
    for i, ((item, a, b), frames) in enumerate(zip(picks, lengths)):
        clip_src = Path(item["src"])
        clip_dur = float(item["duration"] or 1)
        clip_has_audio = bool(item.get("has_audio"))
        c_rs = rs if single_src else 0.0
        c_re = min(range_end or clip_dur, clip_dur) if single_src else clip_dur
        c_crop = pre_cache[str(clip_src)]
        rf = rf_cache[str(clip_src)]
        if plan.get("keep_whole"):
            base = (f"{c_crop}scale={width}:{height}:force_original_aspect_ratio=decrease,"
                    f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:black,setsar=1,fps={FPS}__CROP__")
        else:
            base = (f"{c_crop}scale={width}:{height}:force_original_aspect_ratio=increase,"
                    f"__CROP__,setsar=1,fps={FPS}")
        secs = frames / FPS
        start = max(c_rs, min((a + b) / 2 - secs / 2, max(c_rs, c_re - secs)))
        secs = min(secs, max(0.2, clip_dur - start))
        motion = beat_map[i][1]
        shot_inputs += ["-ss", f"{start:.3f}", "-t", f"{secs + 0.5:.3f}", "-i", str(clip_src)]
        o_in = sum(lengths[:i]) / FPS
        edl_rows.append({
            "media_id": item.get("media_id"),
            "source_duration": round(clip_dur, 3),
            "source_in": round(start, 3),
            "source_out": round(start + secs, 3),
            "output_in": round(o_in, 3),
            "output_out": round(o_in + secs, 3),
            "sound": "music" if remove_original_audio else "own",
            "reason": (triage[i].get("role") if i < len(triage) and isinstance(triage[i], dict) else "") or "shot on the beat map",
        })
        graph += (
            f"[{off + i}:v]trim=duration={secs:.4f},setpts=PTS-STARTPTS,"
            f"{base.replace('__CROP__', '' if plan.get('keep_whole') else rf.crop(start, start + secs))}"
            f"{_motion_filter(motion, frames, width, height, plan['zoom'])},trim=end_frame={frames},"
            f"setpts=PTS-STARTPTS,format=yuv420p[s{i}];"
        )
        if any_clip_audio:
            if clip_has_audio:
                graph += (
                    f"[{off + i}:a]aformat=sample_rates=48000:channel_layouts=stereo,"
                    f"atrim=duration={secs:.4f},asetpts=PTS-STARTPTS,"
                    f"afade=t=in:d=0.02,afade=t=out:st={max(0.0, secs - 0.03):.3f}:d=0.03[a{i}];"
                )
            else:
                graph += f"anullsrc=r=48000:cl=stereo:d={secs:.4f}[a{i}];"

    graph += "".join(f"[s{i}]" for i in range(len(lengths))) + f"concat=n={len(lengths)}:v=1:a=0[cat];"
    if any_clip_audio:
        graph += "".join(f"[a{i}]" for i in range(len(lengths))) + f"concat=n={len(lengths)}:v=0:a=1[acat];"

    fx = []
    for k, (fs, ln, bloom) in enumerate(flashes):
        col = leak_colours[k] if k < len(leak_colours) else None
        if col and col != "white":
            fx.append(f"drawbox=x=0:y=0:w=iw:h=ih:color={col}@0.35:t=fill:enable='between(n,{fs - 1},{fs + ln})'")
            fx.append(f"drawbox=x=0:y=0:w=iw:h=ih:color={col}@0.45:t=fill:enable='between(n,{fs + 1},{fs + ln - 2})'")
            continue
        fx.append(f"drawbox=x=0:y=0:w=iw:h=ih:color=white@1:t=fill:enable='between(n,{fs},{fs + ln - 1})'")
        if ln >= 2:
            fx.append(f"drawbox=x=0:y=0:w=iw:h=ih:color=white@0.5:t=fill:enable='eq(n,{fs - 1})'")
        if bloom:
            fx.append(f"drawbox=x=0:y=0:w=iw:h=ih:color=0xFF8A5C@0.35:t=fill:enable='between(n,{fs + ln},{fs + ln + 1})'")
    grade = GRADES[plan["grade"]]
    graph += (f"[cat]{''.join(x + ',' for x in fx)}{grade + ',' if grade else ''}"
              f"tpad=stop_mode=add:stop={MASS_BLACK_FRAMES}:color=black,format=yuv420p[vout]")
    end_s = (total_frames + MASS_BLACK_FRAMES) / FPS
    if any_clip_audio:
        graph += f";[acat]apad=whole_dur={end_s:.3f}[acatpad]"
    graph, maps = _finalize_audio_mix(
        graph, "acatpad", any_clip_audio, music, end_s, remove_original_audio, music_volume, fade_out_s=0.6
    )

    set_progress(task_id, "Rendering", 65, "Flashes, punch-ins, synced audio, grade and encode")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [ffmpeg, "-hide_banner", "-v", "error", "-y", "-i", str(src), *(["-i", str(music)] if music else []), *shot_inputs, "-filter_complex", graph, *maps,
         "-r", str(FPS), "-c:v", "libx264", "-g", "30", "-crf", "19", "-preset", "veryfast", "-b:a", "320k",
         "-c:a", "aac", "-movflags", "+faststart", str(out_path)],
        capture_output=True, text=True, check=False,
    )
    if proc.returncode != 0 or not out_path.exists():
        raise RuntimeError((proc.stderr or "FFmpeg render failed.")[-600:])
    avg = total_frames / FPS / len(lengths)
    primary_rf = rf_cache[str(src)]
    return {"content_end": round(total_frames / FPS, 2),
            "bpm": round(60 / period), "cuts": len(lengths), "duration": round(end_s, 2),
            "format": fmt, "shots_found": len(shots), "style": "mass",
            "avg_shot_s": round(avg, 2), "flashes": len(flashes),
            "drop_frame": flashes[-1][0] if flashes else None, "plan": plan, "scoring": "gemini" if scores else "off",
            "triage": triage, "audio_start": None if remove_original_audio else 0.0, "reframe": primary_rf.report(),
            "audio_sync": {
                "source": "music" if music else ("original_audio" if audio_map else "none"),
                "bpm": (audio_map or {}).get("bpm", round(60 / period)),
                "highs_detected": len(highs),
                "cuts_synced_to_highs": synced_count,
                "high_times": [h["t"] for h in highs[:12]],
            },
            "edl_segments": edl_rows,
            "edl_audio": {"mode": "music" if remove_original_audio else "cut_with_picture"},
            "cues": [{"t": fs / FPS, "kind": "boom" if (fs, ln, bl) == flashes[-1] else "hit",
                      "gain": 1.0 if bl else 0.7} for fs, ln, bl in flashes]
                    + ([{"t": flashes[-1][0] / FPS - 0.3, "kind": "riser", "gain": 0.6}] if flashes else [])
                    + [{"t": snapped[i] / FPS, "kind": "whoosh", "gain": 0.6}
                       for i in range(4, len(snapped) - 1, 4)
                       if all(abs(snapped[i] - fs) > 8 for fs, _, _ in flashes)]}
