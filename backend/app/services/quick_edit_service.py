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


def _detect_beats(ffmpeg: str, src: Path, max_seconds: float, start: float = 0.0) -> tuple[float, float]:
    """Return (beat_period_seconds, first_beat_seconds) using spectral-flux + autocorrelation."""
    sr, hop, nfft = 22050, 512, 2048
    raw = subprocess.run(
        [ffmpeg, "-v", "error", "-ss", f"{start:.3f}", "-t", str(max_seconds), "-i", str(src), "-ac", "1",
         "-ar", str(sr), "-f", "f32le", "-"],
        capture_output=True, check=False,
    ).stdout
    y = np.frombuffer(raw, dtype=np.float32)
    if len(y) < sr * 4:
        return 0.5, 0.0
    n = 1 + (len(y) - nfft) // hop
    frames = np.lib.stride_tricks.as_strided(y, (n, nfft), (y.strides[0] * hop, y.strides[0]))
    spec = np.log1p(10 * np.abs(np.fft.rfft(frames * np.hanning(nfft), axis=1)))
    flux = np.concatenate([[0.0], np.maximum(0, np.diff(spec, axis=0)).sum(axis=1)])
    flux -= np.convolve(flux, np.ones(16) / 16, mode="same")
    flux = np.maximum(flux, 0)
    if flux.max() <= 0:
        return 0.5, 0.0
    flux /= flux.max()
    fps = sr / hop
    ac = np.correlate(flux, flux, mode="full")[len(flux) - 1:]
    lags = np.arange(int(fps * 60 / 180), int(fps * 60 / 70))
    period = lags[int(np.argmax(ac[lags]))] / fps
    best = (-1.0, period, 0.0)
    for p in np.linspace(period * 0.98, period * 1.02, 41):
        for ph in np.linspace(0, p, 40, endpoint=False):
            idx = (np.arange(ph, len(flux) / fps, p) * fps).astype(int)
            score = float(flux[idx[idx < len(flux)]].sum())
            if score > best[0]:
                best = (score, p, ph)
    return float(best[1]), float(best[2])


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
) -> dict:
    ffmpeg = find_binary("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("FFmpeg is not installed.")
    width, height = FORMATS.get(fmt, FORMATS["vertical"])
    rs, re_ = range_start, min(range_end or duration, duration)
    target = float(max(4.0, min(target_seconds, re_ - rs)))

    set_progress(task_id, "Finding shots", 10, "Detecting scene changes")
    shots = _clip_range(_shots(src, duration), rs, re_)

    set_progress(task_id, "Finding the beat", 35, "Measuring the music tempo")
    period, first_beat = (_detect_beats(ffmpeg, music, 180) if music else
                          _detect_beats(ffmpeg, src, min(re_ - rs, 180), rs) if has_audio else (0.5, 0.0))
    from app.services.edit_planner import GRADES, current_plan

    plan = current_plan("smooth")
    bar = period * 4
    while bar < 1.5:
        bar *= 2
    bar *= {"slow": 1.5, "medium": 1.0, "fast": 0.5}[plan["pace"]]
    bar = max(0.8, bar)
    # Cuts on bar lines; the last clip ends exactly at the requested length.
    n_clips = max(2, min(40, round(target / bar)))
    beats = [0.0] + [first_beat + bar * i for i in range(1, n_clips)] + [target]
    while len(beats) > 3 and beats[-1] - beats[-2] < bar * 0.5:
        beats.pop(-2)
    n_clips = len(beats) - 1
    total = target
    straight = plan.get("transitions") == ["cut"]  # user asked for straight cuts: a 1-frame join is a cut
    trans = 1 / 30 if straight else min(plan["transition_length"], bar * 0.4)

    # Split long shots so there are enough pieces, then spread picks across the video.
    pieces: list[tuple[float, float]] = []
    for a, b in shots:
        parts = max(1, math.floor((b - a) / (bar + trans + 0.5)))
        step = (b - a) / parts
        pieces += [(a + i * step, a + (i + 1) * step) for i in range(parts)]
    if not pieces:
        pieces = [(0.0, duration)]
    picks = [pieces[min(len(pieces) - 1, int(i * len(pieces) / n_clips))] for i in range(n_clips)]
    from app.services.editing_guides import user_brief, user_refs

    if (user_brief() or user_refs()) and shots and n_clips >= 3:
        set_progress(task_id, "Gemini is picking shots for your instructions", 45, "Scoring every shot")
        from app.services.shot_scoring_service import score_shots

        scores = score_shots(src, shots, _detect_crop(ffmpeg, src, duration))
        if scores:
            picks = _smooth_picks(scores, n_clips, bar + trans + 0.5)

    set_progress(task_id, "Cutting to the beat", 55, f"{n_clips} cuts at {60 / period:.0f} BPM")
    pre = _detect_crop(ffmpeg, src, duration)
    from app.services.shot_service import make_reframer

    set_progress(task_id, "Following the speaker", 52, "Keeping the main face in the frame")
    rf = make_reframer(src, duration, width, height, crop_x, pre)
    scale = (f"{pre}scale={width}:{height}:force_original_aspect_ratio=increase,"
             f"__CROP__,setsar=1,fps=30,format=yuv420p")
    graph = ""
    off = 2 if music else 1  # input 0 = source (audio), 1 = music, then one fast-seeked input per shot
    shot_inputs: list[str] = []
    edl_rows: list[dict] = []
    for i, (a, b) in enumerate(picks):
        length = beats[i + 1] - beats[i] + (trans / 2 if i > 0 else 0) + (trans / 2 if i < n_clips - 1 else 0)
        start = max(rs, min((a + b) / 2 - length / 2, re_ - length))
        shot_inputs += ["-ss", f"{start:.3f}", "-t", f"{length + 0.5:.3f}", "-i", str(src)]
        o_in = max(0.0, beats[i] - (trans / 2 if i > 0 else 0))
        edl_rows.append({"source_in": round(start, 3), "source_out": round(start + length, 3), "output_in": round(o_in, 3),
                         "output_out": round(o_in + length, 3), "sound": "music" if music else "continuous",
                         "reason": "hook" if i == 0 else "payoff" if i == n_clips - 1 else "shot on the beat"})
        graph += f"[{off + i}:v]trim=duration={length:.3f},setpts=PTS-STARTPTS,{scale.replace('__CROP__', rf.crop(start, start + length))}[v{i}];"
    prev = "v0"
    for i in range(1, n_clips):
        t = "fade" if straight else (plan["transitions"] or TRANSITIONS)[(i - 1) % len(plan["transitions"] or TRANSITIONS)]
        graph += f"[{prev}][v{i}]xfade=transition={t}:duration={trans:.3f}:offset={beats[i] - trans / 2:.3f}[x{i}];"
        prev = f"x{i}"
    grade = GRADES[plan["grade"]]
    graph += f"[{prev}]{grade + ',' if grade else ''}fade=t=in:st=0:d=0.4,fade=t=out:st={max(0, total - 0.7):.3f}:d=0.7[vout]"
    maps = ["-map", "[vout]"]
    a_in, a0 = ("[1:a]", 0.0) if music else ("[0:a]", rs)
    if has_audio or music:
        graph += f";{a_in}atrim={a0:.3f}:{a0 + total:.3f},asetpts=PTS-STARTPTS,afade=t=out:st={max(0, total - 1.5):.3f}:d=1.5,loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[aout]"
        maps += ["-map", "[aout]"]

    set_progress(task_id, "Rendering", 70, "Adding transitions and encoding")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [ffmpeg, "-hide_banner", "-v", "error", "-y", "-i", str(src), *(["-i", str(music)] if music else []), *shot_inputs, "-filter_complex", graph, *maps,
         "-c:v", "libx264", "-g", "30", "-crf", "20", "-preset", "veryfast", "-c:a", "aac", "-b:a", "192k",
         "-movflags", "+faststart", str(out_path)],
        capture_output=True, text=True, check=False,
    )
    if proc.returncode != 0 or not out_path.exists():
        raise RuntimeError((proc.stderr or "FFmpeg render failed.")[-500:])
    return {"bpm": round(60 / period), "cuts": n_clips, "duration": round(total, 2),
            "format": fmt, "shots_found": len(shots), "style": "smooth", "audio_start": None if music else rs,
            "reframe": rf.report(),
            "plan": plan,
            "edl_segments": edl_rows,
            "edl_audio": {"mode": "music"} if music else {"mode": "continuous", "source_in": rs, "source_out": rs + total},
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
) -> dict:
    ffmpeg = find_binary("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("FFmpeg is not installed.")
    width, height = FORMATS.get(fmt, FORMATS["vertical"])
    rs, re_ = range_start, min(range_end or duration, duration)
    target = float(max(8.0, min(target_seconds, re_ - rs)))

    set_progress(task_id, "Triage: finding shots", 10, "Scene detection on every shot")
    shots = _clip_range(_shots(src, duration), rs, re_)

    set_progress(task_id, "Audio first: finding the beat", 30, "Locking cuts to the music")
    period, first_beat = (_detect_beats(ffmpeg, music, 180) if music else
                          _detect_beats(ffmpeg, src, min(re_ - rs, 180), rs) if has_audio else (0.5, 0.0))

    # Cut frames from the beat map, then snap calm cuts (both sides >= 12 f) to the nearest
    # half-beat when within 4 frames - flashes and the payoff land on the music grid.
    # Scale the 34 s reference beat map to the requested length (exact to the frame).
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
    flash_starts = {fs for fs, _, _ in MASS_FLASHES}
    snapped = list(bounds)
    for i in range(1, len(bounds) - 1):
        if lengths[i - 1] >= 12 and lengths[i] >= 12:
            t = bounds[i] / FPS
            grid = first_beat + round((t - first_beat) / half) * half
            if abs(grid - t) * FPS <= 4:
                snapped[i] = int(round(grid * FPS))
    snapped = [max(snapped[i - 1] + 3, s) if i else s for i, s in enumerate(snapped)]
    from app.services.edit_planner import GRADES, current_plan

    plan = current_plan("mass")
    flashes = [(snapped[i], ln, bl) for i, ln, bl in flash_idx]
    if plan["flashes"] == "light":
        flashes = [f for f in flashes if f[2]]
    elif plan["flashes"] == "none":
        flashes = []
    lengths = [snapped[i + 1] - snapped[i] for i in range(len(lengths))]
    total_frames = snapped[-1]

    if not shots:
        shots = [(rs, re_)]
    crop = _detect_crop(ffmpeg, src, duration)

    set_progress(task_id, "Triage: scoring shots with Gemini", 40, "Hero face, crowd, gesture, banner, motion, ending")
    from app.services.shot_scoring_service import score_shots
    scores = score_shots(src, shots, crop)
    if learned:
        picks, triage = _assign_shots(shots, scores, len(lengths), lengths[-1] / FPS,
                                      reveal_slots=(5,), wide_slot=9, hero_slot=7, hero_secs=lengths[7] / FPS)
    else:
        picks, triage = _assign_shots(shots, scores, len(lengths), lengths[-1] / FPS)

    set_progress(task_id, "Building the edit", 50, f"{len(lengths)} shots, {len(flashes)} flashes")
    from app.services.shot_service import make_reframer

    rf = make_reframer(src, duration, width, height, crop_x, crop)
    if plan.get("keep_whole"):  # the user's reels keep landscape clips whole with black bars
        base = (f"{crop}scale={width}:{height}:force_original_aspect_ratio=decrease,"
                f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:black,setsar=1,fps={FPS}__CROP__")
    else:
        base = (f"{crop}scale={width}:{height}:force_original_aspect_ratio=increase,"
                f"__CROP__,setsar=1,fps={FPS}")
    graph = ""
    off = 2 if music else 1  # input 0 = source (audio), 1 = music, then one fast-seeked input per shot
    shot_inputs: list[str] = []
    edl_rows: list[dict] = []
    for i, ((a, b), frames) in enumerate(zip(picks, lengths)):
        secs = frames / FPS
        start = max(rs, min((a + b) / 2 - secs / 2, re_ - secs))
        motion = beat_map[i][1]
        shot_inputs += ["-ss", f"{start:.3f}", "-t", f"{secs + 0.5:.3f}", "-i", str(src)]
        o_in = sum(lengths[:i]) / FPS
        edl_rows.append({"source_in": round(start, 3), "source_out": round(start + secs, 3), "output_in": round(o_in, 3),
                         "output_out": round(o_in + secs, 3), "sound": "music" if music else "continuous",
                         "reason": (triage[i].get("role") if i < len(triage) and isinstance(triage[i], dict) else "") or "shot on the beat map"})
        graph += (f"[{off + i}:v]trim=duration={secs:.4f},setpts=PTS-STARTPTS,{base.replace('__CROP__', '' if plan.get('keep_whole') else rf.crop(start, start + secs))}"
                  f"{_motion_filter(motion, frames, width, height, plan['zoom'])},trim=end_frame={frames},"
                  f"setpts=PTS-STARTPTS,format=yuv420p[s{i}];")
    graph += "".join(f"[s{i}]" for i in range(len(lengths))) + f"concat=n={len(lengths)}:v=1:a=0[cat];"

    # Flash ladder (white, 50 % edges on multi-frame flashes, pink/orange bloom tail on big ones)
    fx = []
    for k, (fs, ln, bloom) in enumerate(flashes):
        col = leak_colours[k] if k < len(leak_colours) else None
        if col and col != "white":  # light leak: coloured wash that rises and falls
            fx.append(f"drawbox=x=0:y=0:w=iw:h=ih:color={col}@0.35:t=fill:enable='between(n,{fs - 1},{fs + ln})'")
            fx.append(f"drawbox=x=0:y=0:w=iw:h=ih:color={col}@0.45:t=fill:enable='between(n,{fs + 1},{fs + ln - 2})'")
            continue
        fx.append(f"drawbox=x=0:y=0:w=iw:h=ih:color=white@1:t=fill:enable='between(n,{fs},{fs + ln - 1})'")
        if ln >= 2:
            fx.append(f"drawbox=x=0:y=0:w=iw:h=ih:color=white@0.5:t=fill:enable='eq(n,{fs - 1})'")
        if bloom:
            fx.append(f"drawbox=x=0:y=0:w=iw:h=ih:color=0xFF8A5C@0.35:t=fill:enable='between(n,{fs + ln},{fs + ln + 1})'")
    # Warm, saturated, deep blacks + mild vignette; hard cut to 10 black frames.
    grade = GRADES[plan["grade"]]
    graph += (f"[cat]{''.join(x + ',' for x in fx)}{grade + ',' if grade else ''}"
              f"tpad=stop_mode=add:stop={MASS_BLACK_FRAMES}:color=black,format=yuv420p[vout]")
    maps = ["-map", "[vout]"]
    end_s = (total_frames + MASS_BLACK_FRAMES) / FPS
    a_in, a0 = ("[1:a]", 0.0) if music else ("[0:a]", rs)
    if has_audio or music:
        graph += (f";{a_in}atrim={a0:.3f}:{a0 + total_frames / FPS:.3f},asetpts=PTS-STARTPTS,"
                  f"apad=whole_dur={end_s:.3f},volume=-1.5dB,loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[aout]")
        maps += ["-map", "[aout]"]

    set_progress(task_id, "Rendering", 65, "Flashes, punch-ins, grade and encode")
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
    return {"content_end": round(total_frames / FPS, 2),  # picture ends here; black frames follow
            "bpm": round(60 / period), "cuts": len(lengths), "duration": round(end_s, 2),
            "format": fmt, "shots_found": len(shots), "style": "mass",
            "avg_shot_s": round(avg, 2), "flashes": len(flashes),
            "drop_frame": flashes[-1][0] if flashes else None, "plan": plan, "scoring": "gemini" if scores else "off",
            "triage": triage, "audio_start": None if music else rs, "reframe": rf.report(),
            "edl_segments": edl_rows,
            "edl_audio": {"mode": "music"} if music else {"mode": "continuous", "source_in": rs, "source_out": rs + total_frames / FPS},
            "cues": [{"t": fs / FPS, "kind": "boom" if (fs, ln, bl) == flashes[-1] else "hit",
                      "gain": 1.0 if bl else 0.7} for fs, ln, bl in flashes]
                    + ([{"t": flashes[-1][0] / FPS - 0.3, "kind": "riser", "gain": 0.6}] if flashes else [])
                    + [{"t": snapped[i] / FPS, "kind": "whoosh", "gain": 0.6}
                       for i in range(4, len(snapped) - 1, 4)
                       if all(abs(snapped[i] - fs) > 8 for fs, _, _ in flashes)]}
