"""One-button studio: transcript cache, Speech style edit, and subtitle burn-in for any style."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any

from app.services.edit_planner import GRADES, current_plan
from app.core.database import get_db, log_activity
from app.core.progress import set_progress
from app.services.ffprobe import find_binary
from app.services.quick_edit_service import FORMATS, _detect_crop


def get_transcript(media: Any, task_id: str | None = None) -> list[dict]:
    """Reuse the latest saved transcript; transcribe once with ElevenLabs Scribe (Whisper only if ElevenLabs fails)."""
    with get_db() as conn:
        row = conn.execute(
            "SELECT segments_json FROM transcripts WHERE source_media_id = ? ORDER BY id DESC LIMIT 1",
            (media["id"],),
        ).fetchone()
    from app.services import elevenlabs_service as el

    if row and row["segments_json"]:
        cached = json.loads(row["segments_json"])
        has_conf = any("conf" in w for c in cached[:5] for w in c.get("words") or [])
        # Captions saved before word-level comparison existed lost their real timings: redo once.
        stale = any(c.get("asr_text") and not c.get("asr_words") for c in cached)
        if not el.key() or not cached or ("speaker" in cached[0] and has_conf and not stale):
            if cached and cached[0].get("checked") and not cached[0].get("check_v") == 2 and not any(c.get("reviewed") for c in cached):
                # Undo the old unguarded check (it could shift lines), then check again with the guard.
                cached = [{k: v for k, v in {**c, "text": c.get("asr_text", c["text"]), "words": c.get("asr_words") or c["words"]}.items()
                           if k not in ("asr_text", "asr_words", "corrected_by", "checked")} for c in cached]
            if cached and not cached[0].get("checked") and not any(c.get("reviewed") for c in cached):
                # Gemini's check failed last time (e.g. overloaded): try it again now.
                set_progress(task_id, "Gemini is checking the captions", 12, "Listening again and fixing wrong words")
                fixed = fix_transcript(media["file_path"], cached)
                if fixed:  # save the checked version, or at least the recogniser's own words
                    with get_db() as conn:
                        conn.execute("UPDATE transcripts SET segments_json = ?, full_text = ? WHERE id = (SELECT id FROM "
                                     "transcripts WHERE source_media_id = ? ORDER BY id DESC LIMIT 1)",
                                     (json.dumps(fixed, ensure_ascii=False), " ".join(x["text"] for x in fixed), media["id"]))
                return fixed
            return cached
    if not media["has_audio"]:
        return []
    set_progress(task_id, "Transcribing speech", 8, "First time only - saved for next time")
    from app.services import elevenlabs_service as el
    from app.services.transcription import transcribe_video

    result = el.safe(el.transcribe, media["file_path"]) if el.key() else None
    if not result:
        result = transcribe_video(media["file_path"])
    set_progress(task_id, "Gemini is checking the captions", 12, "Listening again and fixing wrong words")
    result["segments"] = fix_transcript(media["file_path"], result["segments"])
    result["full_text"] = " ".join(x["text"] for x in result["segments"])
    with get_db() as conn:
        conn.execute(
            "INSERT INTO transcripts (source_media_id, language, model_used, full_text, segments_json)"
            " VALUES (?, ?, ?, ?, ?)",
            (media["id"], result["language"], result["model_used"], result["full_text"],
             json.dumps(result["segments"], ensure_ascii=False)),
        )
    log_activity("quick", f"Transcribed media {media['id']} for Quick Create.")
    return result["segments"]


def fix_transcript(video: str | Path, segments: list[dict]) -> list[dict]:
    """Gemini listens to the audio and corrects each caption line (spelling, Tamil script, names),
    keeping the line timings. Word timings are spread across the line by text length."""
    import tempfile

    from google.genai import types

    from app.core.config import settings
    from app.services.gemini_ai import _extract_json_block, _get_client, _log_usage

    if not segments:
        return segments
    try:
        with tempfile.TemporaryDirectory() as tmp:
            mp3 = Path(tmp) / "a.mp3"
            subprocess.run([find_binary("ffmpeg"), "-v", "error", "-y", "-i", str(video), "-vn", "-ac", "1",
                            "-ar", "16000", "-b:a", "48k", "-t", "1500", str(mp3)], check=True, capture_output=True)
            audio = mp3.read_bytes()
        lines = "\n".join(f'{i} [{s["start"]:.1f}-{s["end"]:.1f}] {s["text"]}' for i, s in enumerate(segments))
        prompt = ("Below is an automatic transcript of this audio, one numbered line per caption with its time range. "
                  "Listen to the audio and correct every line so it is EXACTLY what is said, in the language and script "
                  "spoken (Tamil in proper Tamil script; English words that are spoken in English stay in English). "
                  "Fix misheard words, names, spelling and broken letters. Do not translate, summarise, add or drop lines. "
                  'Return JSON only: {"lines":[{"i":0,"text":"..."}]}\n\n' + lines)
        client = _get_client()
        resp = client.models.generate_content(
            model=settings.GEMINI_MODEL,
            contents=[types.Part.from_bytes(data=audio, mime_type="audio/mp3"), prompt],
            config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0.1))
        _log_usage("caption_fix", resp)
        got = json.loads(_extract_json_block(resp.text or ""))
        rows = got if isinstance(got, list) else got.get("lines", [])  # Gemini sometimes returns the bare list
        fixed = {int(x["i"]): str(x["text"]).strip() for x in rows
                 if isinstance(x, dict) and str(x.get("text", "")).strip()}
    except Exception as exc:  # noqa: BLE001 - keep the original transcript, and say so (spec §17)
        log_activity("quick", f"Caption check skipped: {str(exc)[:160]}", level="warning")
        from app.services.edl import warn

        warn(f"Gemini couldn't double-check the captions ({str(exc)[:80]}); they are the speech-recogniser's words, unchecked.")
        return flag_words(segments)
    from difflib import SequenceMatcher

    out, rejected = [], 0
    for i, seg in enumerate(segments):
        text = fixed.get(i)
        if not text or text == seg["text"]:
            out.append({**seg, "checked": True, "check_v": 2})
            continue
        # Spec §3.1: Gemini may fix words, never move or invent lines. A "correction" that isn't
        # recognisably the same sentence (e.g. the neighbouring line) is refused.
        if SequenceMatcher(a=seg["text"], b=text, autojunk=False).ratio() < 0.6:
            rejected += 1
            out.append({**seg, "checked": True, "check_v": 2})
            continue
        out.append({**retext(seg, text, by="gemini"), "checked": True, "check_v": 2})
    if rejected:
        log_activity("quick", f"Caption check: refused {rejected} Gemini lines that didn't match what was heard.", level="warning")
    return flag_words(out)


LOW_CONF = 0.6


def retext(seg: dict, text: str, by: str) -> dict:
    """Replace a line's words, keeping the original wording (spec §3.1). Words are aligned one by one:
    unchanged words keep their real timing and confidence; only changed words are re-timed and flagged."""
    from difflib import SequenceMatcher

    toks = text.split()
    old = seg.get("asr_words") or seg.get("words") or []
    a0, b0 = float(seg["start"]), float(seg["end"])
    words: list[dict] = []
    sm = SequenceMatcher(a=[w["word"] for w in old], b=toks, autojunk=False)
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == "equal":
            words += [{**old[i1 + k], "word": toks[j1 + k], "changed": False} for k in range(j2 - j1)]
            continue
        if j2 == j1:  # Gemini dropped words
            continue
        # The span these new words occupy: the replaced words' time, or the gap between neighbours.
        if i2 > i1:
            ta, tb = float(old[i1]["start"]), float(old[i2 - 1]["end"])
        else:
            ta = float(old[i1 - 1]["end"]) if i1 > 0 else a0
            tb = float(old[i1]["start"]) if i1 < len(old) else b0
        if tb - ta < 0.05 * (j2 - j1):
            tb = ta + 0.05 * (j2 - j1)
        total = sum(len(t) + 1 for t in toks[j1:j2]) or 1
        t = ta
        same_count = (i2 - i1) == (j2 - j1)
        for k, tok in enumerate(toks[j1:j2]):
            if same_count:  # a spelling fix: keep that word's own timing
                o = old[i1 + k]
                words.append({**o, "word": tok, "changed": True, "asr_word": o["word"]})
                continue
            d = (tb - ta) * (len(tok) + 1) / total
            words.append({"word": tok, "start": round(t, 2), "end": round(t + d, 2), "speaker": seg.get("speaker"),
                          "conf": None, "changed": True, "timing": "estimated"})
            t += d
    return {**seg, "text": text, "words": words, "asr_text": seg.get("asr_text", seg["text"]),
            "asr_words": old, "corrected_by": by}


def flag_words(segments: list[dict]) -> list[dict]:
    """Mark words a person should check: the recogniser was unsure, or Gemini changed them."""
    for seg in segments:
        if seg.get("reviewed"):
            for w in seg.get("words") or []:
                w.pop("review", None)
            continue
        n = 0
        for w in seg.get("words") or []:
            why = ("unsure" if w.get("conf") is not None and w["conf"] < LOW_CONF else
                   "changed by Gemini" if w.get("changed") else None)
            if why:
                w["review"] = why
                n += 1
            else:
                w.pop("review", None)
        seg["needs_review"] = n
    return segments


def _best_speech_window(segments: list[dict], rs: float, re_: float, length: float) -> float:
    """Start time of the window with the most spoken words, aligned to a sentence start."""
    inside = [s for s in segments if s["end"] > rs and s["start"] < re_]
    if not inside:
        return rs
    best, best_start = -1.0, rs
    for seg in inside:
        start = max(rs, min(float(seg["start"]), re_ - length))
        words = sum(
            len(str(s.get("text", "")).split())
            for s in inside
            if s["start"] >= start and s["end"] <= start + length
        )
        if words > best:
            best, best_start = words, start
    return best_start


def _gemini_speech_window(segments: list[dict], rs: float, re_: float, length: float, fallback: float) -> float:
    """Ask Gemini which part of the transcript best matches the user's instructions."""
    import json

    from google.genai import types

    from app.core.config import settings
    from app.services.editing_guides import guide_instruction
    from app.services.gemini_ai import _extract_json_block, _get_client, _log_usage

    lines = [f"[{float(s['start']):.1f}-{float(s['end']):.1f}] {str(s.get('text', '')).strip()}"
             for s in segments if rs <= float(s["start"]) < re_][:400]
    if not lines:
        return fallback
    prompt = (f"Transcript of the video with timestamps in seconds:\n" + "\n".join(lines) +
              f"\n\nPick ONE continuous {length:.0f}s window (start between {rs:.1f} and {max(rs, re_ - length):.1f}) "
              "that best follows the user's instructions and works as a short edit: strong opening line, "
              "complete thought, clean ending. Return ONLY JSON: {\"start\": seconds, \"why\": \"short reason\"}")
    try:
        client = _get_client()
        resp = client.models.generate_content(
            model=settings.GEMINI_MODEL, contents=prompt,
            config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0.2,
                                               system_instruction=guide_instruction() or None))
        _log_usage("speech_window", resp)
        start = float(json.loads(_extract_json_block(resp.text or "{}")).get("start", fallback))
    except Exception as exc:  # noqa: BLE001 - keep the automatic choice, but say so (spec §17)
        from app.services.edl import warn

        warn(f"Gemini couldn't read your instructions against the speech ({str(exc)[:80]}); the part with the most speech was used.")
        return fallback
    start = max(rs, min(start, re_ - length))
    # snap to the start of the line it falls in, so the clip never opens mid-sentence
    for s in segments:
        if float(s["start"]) <= start < float(s["end"]) and float(s["start"]) >= rs:
            return float(s["start"]) if float(s["start"]) + length <= re_ else start
    return start


def speech_edit(
    src: Path, media: Any, out_path: Path, target: float, fmt: str,
    rs: float, re_: float, segments: list[dict], task_id: str | None = None,
    music: Path | None = None,
    crop_x: float = 0.5,
    remove_original_audio: bool = False,
    music_volume: float = 0.2,
) -> dict:
    """Continuous speech clip, edited with jump-zooms on sentence boundaries (no lip-sync breaks)."""
    ffmpeg = find_binary("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("FFmpeg is not installed.")
    width, height = FORMATS.get(fmt, FORMATS["vertical"])
    duration = float(media["duration_seconds"] or 0)
    length = float(max(5.0, min(target, re_ - rs)))
    start = _best_speech_window(segments, rs, re_, length)
    from app.services.editing_guides import user_brief

    if user_brief():
        set_progress(task_id, "Gemini is choosing the part you asked for", 35, "Reading the transcript")
        start = _gemini_speech_window(segments, rs, re_, length, start)
    end = start + length

    set_progress(task_id, "Editing the speech", 40, "Jump-zooms on sentence changes")
    cuts = [start] + [float(s["start"]) for s in segments if start + 1.5 < float(s["start"]) < end - 1.5] + [end]
    merged = [cuts[0]]
    for c in cuts[1:]:
        if c - merged[-1] >= {"slow": 5.0, "medium": 3.2, "fast": 2.0}[current_plan("speech")["pace"]] or c == end:
            merged.append(c)
    crop = _detect_crop(ffmpeg, src, duration)
    base = f"{crop}scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height}:(iw-{width})*{(crop_x if crop_x >= 0 else 0.5):.3f}:(ih-{height})/2,setsar=1,fps=30"
    plan = current_plan("speech")
    zm = plan["zoom"]
    from app.services.quick_edit_service import smooth_zoom
    graph = ""
    n = len(merged) - 1
    for i in range(n):
        a, b = merged[i], merged[i + 1]
        # Gentle continuous push on every other sentence (alternating wide/close hides the join);
        # no jumpy zoom steps. zoom 0 = static.
        zoom = smooth_zoom(width, height, 1.0 + (zm * 0.35 if i % 2 else 0), 1.0 + (zm * 0.35 if i % 2 else 0) + zm * 0.4,
                           b - a, ease="inout") if zm > 0.005 else ""
        graph += f"[0:v]trim=start={a:.3f}:end={b:.3f},setpts=PTS-STARTPTS,{base}{zoom},format=yuv420p[v{i}];"
    graph += "".join(f"[v{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=0,"
    grade = GRADES[plan["grade"]]
    graph += f"{grade + ',' if grade else ''}fade=t=in:st=0:d=0.3,fade=t=out:st={length - 0.5:.3f}:d=0.5[vout]"
    maps = ["-map", "[vout]"]
    if media["has_audio"] and not remove_original_audio:
        mv = max(0.0, min(1.5, float(music_volume)))
        mix = (f"[sp];[1:a]atrim=0:{length:.3f},asetpts=PTS-STARTPTS,volume={mv:.2f}[bg];"
               f"[sp][bg]amix=inputs=2:duration=first:normalize=0,") if music else ","
        graph += (f";[0:a]atrim={start:.3f}:{end:.3f},asetpts=PTS-STARTPTS{mix}"
                  f"afade=t=out:st={length - 0.6:.3f}:d=0.6,loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[aout]")
        maps += ["-map", "[aout]"]
    elif music:
        mv = max(0.0, min(1.5, float(music_volume))) if not remove_original_audio else 1.0
        graph += (f";[1:a]atrim=0:{length:.3f},asetpts=PTS-STARTPTS,volume={mv:.2f},"
                  f"afade=t=out:st={length - 0.6:.3f}:d=0.6,loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[aout]")
        maps += ["-map", "[aout]"]

    set_progress(task_id, "Rendering", 65, "Encoding")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [ffmpeg, "-hide_banner", "-v", "error", "-y", "-i", str(src), *(["-i", str(music)] if music else []), "-filter_complex", graph, *maps,
         "-c:v", "libx264", "-g", "30", "-crf", "19", "-preset", "veryfast", "-c:a", "aac", "-b:a", "192k",
         "-movflags", "+faststart", str(out_path)],
        capture_output=True, text=True, check=False,
    )
    if proc.returncode != 0 or not out_path.exists():
        raise RuntimeError((proc.stderr or "FFmpeg render failed.")[-500:])
    cues = [{"t": merged[i] - start, "kind": "pop", "gain": 0.5} for i in range(1, n) if i % 2 == 1]
    return {"cues": cues, "style": "speech", "cuts": n, "duration": round(length, 2), "format": fmt,
            "audio_start": start, "window": [round(start, 2), round(end, 2)], "plan": plan}


def _fonts_rel(cwd: Path) -> str:
    """fonts folder as a relative path (no drive-letter colon, which breaks the ffmpeg filter)."""
    import os

    from app.core.config import settings

    d = Path(settings.DAASTER_DATA_DIR) / "fonts"
    d.mkdir(parents=True, exist_ok=True)
    return os.path.relpath(d, cwd).replace("\\", "/")


def burn_subtitles(
    video: Path, segments: list[dict], audio_start: float, length: float, fmt: str,
    font: str = "Arial", color: str = "#FFFFFF", highlight: str = "#FACC15", size: int = 58,
    karaoke: bool = False, keywords: list[str] | None = None,
) -> bool:
    """Burn word-highlight subtitles that match the clip's audio (which starts at audio_start)."""
    from app.services.subtitles import generate_ass_subtitles

    ffmpeg = find_binary("ffmpeg")
    if not ffmpeg or not segments:
        return False
    width, height = FORMATS.get(fmt, FORMATS["vertical"])
    ass = video.with_suffix(".ass")
    margin = int(height * 0.30) if fmt == "vertical" else int(height * 0.10)
    size = max(size, 70) if fmt == "vertical" else int(max(size, 70) * 0.8)
    tamil = any("\u0b80" <= ch <= "\u0bff" for s in segments for ch in s.get("text", ""))
    if tamil and font in ("Arial", "", None):
        font = "TAU-Neythal Bold"  # the user's Tamil font (data/fonts) - Arial has no Tamil letters
    generate_ass_subtitles(segments, audio_start, audio_start + length, ass, font_name=font,
                           font_size=size, primary_color=color, highlight_color=highlight,
                           margin_v=margin, outline=4, karaoke=karaoke, keywords=keywords)
    text = ass.read_text(encoding="utf-8")
    text = text.replace("PlayResX: 1080", f"PlayResX: {width}").replace("PlayResY: 1920", f"PlayResY: {height}")
    if "Dialogue:" not in text:
        ass.unlink(missing_ok=True)
        return False
    ass.write_text(text, encoding="utf-8")
    tmp = video.with_name(video.stem + "_sub.mp4")
    proc = subprocess.run(
        [ffmpeg, "-hide_banner", "-v", "error", "-y", "-i", video.name, "-vf", f"ass={ass.name}:fontsdir={_fonts_rel(video.parent)}",
         "-c:v", "libx264", "-g", "30", "-crf", "19", "-preset", "veryfast", "-c:a", "copy",
         "-movflags", "+faststart", tmp.name],
        cwd=str(video.parent), capture_output=True, text=True, check=False,
    )
    # Kept next to the video: QC reads it, and it can be used in other editors.
    if proc.returncode != 0 or not tmp.exists():
        raise RuntimeError("Subtitle burn failed: " + (proc.stderr or "")[-300:])
    tmp.replace(video)
    return True


def burn_titles(video: Path, titles: list[dict], length: float, fmt: str, font: str = "") -> list[dict]:
    """Motion-graphic titles (ASS, so Tamil is shaped correctly): a coloured bar slides in, the text
    pops from 60 % to 100 % with a small overshoot, holds, then slides out."""
    ffmpeg = find_binary("ffmpeg")
    width, height = FORMATS.get(fmt, FORMATS["vertical"])
    from app.services import client_service as cs

    tamil = any("\u0b80" <= ch <= "\u0bff" for t in titles for ch in t["text"])
    font = "TAU-Neythal Bold" if (tamil or not font or font == "Arial") else font
    brand = cs.current() or {}
    if brand.get("tamil_font") and tamil:
        font = brand["tamil_font"]
    elif brand.get("font") and not tamil:
        font = brand["font"]
    bc = brand.get("colors") or {}
    bar = cs.ass_colour(bc.get("primary", "")) or "&H00BE86FF"
    title_txt = cs.ass_colour(bc.get("text", "")) or "&H00FFFFFF"
    pop_col = cs.ass_colour(bc.get("highlight", "")) or "&H0015CCFA"
    size = int(height * (0.048 if fmt == "vertical" else 0.07))
    slots = {"start": 0.25, "middle": max(0.3, length * 0.5 - 1.2), "end": max(0.3, length - 3.4)}
    x, y = width // 2, int(height * (0.2 if fmt == "vertical" else 0.18))

    def ts(t: float) -> str:
        return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"

    ev, used = [], []
    busy: list[tuple[float, float]] = []
    for t in sorted(titles, key=lambda t: t.get("at", slots.get(t.get("when", "start"), 0))):
        if t.get("kind") == "pop":
            a = float(t["at"])
            b = min(length - 0.05, a + 1.3)
            if b - a < 0.5 or any(a < y and b > x for x, y in busy):
                continue
            busy.append((a, b))
            txt = t["text"].replace("{", "").replace("}", "")
            yy = int(height * (0.42 if fmt == "vertical" else 0.40))
            anim = (f"{{\\an5\\pos({x},{yy})\\fad(80,180)\\fscx40\\fscy40\\frz-4"
                    f"\\t(0,140,\\fscx118\\fscy118\\frz0)\\t(140,260,\\fscx100\\fscy100)}}")
            ev.append(f"Dialogue: 2,{ts(a)},{ts(b)},Pop,,0,0,0,,{anim}{txt}")
            used.append({"text": t["text"], "at": round(a, 2), "kind": "pop"})
            continue
        a = slots[t["when"]]
        b = min(length - 0.1, a + 2.8)
        if any(a < y and b > x for x, y in busy):
            continue
        busy.append((a, b))
        if b - a < 1.2:
            continue
        txt = t["text"].replace("{", "").replace("}", "")
        anim = (f"{{\\an5\\move({x - 80},{y},{x},{y},0,260)\\fad(160,220)\\fscx60\\fscy60"
                f"\\t(0,180,\\fscx108\\fscy108)\\t(180,300,\\fscx100\\fscy100)}}")
        ev.append(f"Dialogue: 1,{ts(a)},{ts(b)},Title,,0,0,0,,{anim}{txt}")
        used.append({"text": t["text"], "at": round(a, 2)})
    if not ev:
        return []
    ass = video.with_suffix(".titles.ass")
    ass.write_text(f"""[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Title,{font},{size},{title_txt},{title_txt},{bar},&H80000000,-1,0,0,0,100,100,0,0,3,18,0,5,40,40,0,1
Style: Pop,{font},{int(size * 1.5)},{pop_col},{pop_col},&H00000000,&H90000000,-1,0,0,0,100,100,0,0,1,7,3,5,40,40,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
""" + "\n".join(ev) + "\n", encoding="utf-8")
    tmp = video.with_name(video.stem + "_t.mp4")
    proc = subprocess.run(
        [ffmpeg, "-hide_banner", "-v", "error", "-y", "-i", video.name, "-vf",
         f"ass={ass.name}:fontsdir={_fonts_rel(video.parent)}", "-c:v", "libx264", "-g", "30", "-crf", "19",
         "-preset", "veryfast", "-c:a", "copy", "-movflags", "+faststart", tmp.name],
        cwd=str(video.parent), capture_output=True, text=True, check=False)
    ass.unlink(missing_ok=True)
    if proc.returncode != 0 or not tmp.exists():
        log_activity("quick", "Titles skipped: " + (proc.stderr or "")[-200:], level="warning")
        return []
    tmp.replace(video)
    return used


def story_edit_multi(
    sources_meta: list[dict],
    out_path: Path,
    target: float,
    fmt: str,
    task_id: str | None = None,
    music: Path | None = None,
    crop_x: float = 0.5,
    remove_original_audio: bool = False,
    music_volume: float = 0.2,
) -> dict:
    """Multi-video speech/dialogue edit: transcribe all selected videos, ask Gemini to pick strong lines
    across every video, and stitch each line's exact video + synchronized original sound."""
    ffmpeg = find_binary("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("FFmpeg is not installed.")
    width, height = FORMATS.get(fmt, FORMATS["vertical"])

    all_lines: list[dict[str, Any]] = []
    for s in sources_meta:
        segs = get_transcript(s["row"], task_id)
        for seg in segs:
            txt = str(seg.get("text", "")).strip()
            st = float(seg.get("start", 0))
            en = float(seg.get("end", 0))
            if txt and en - st >= 0.7:
                all_lines.append({
                    "media_id": s["media_id"],
                    "src": s["src"],
                    "duration": s["duration"],
                    "has_audio": s["has_audio"],
                    "start": st,
                    "end": en,
                    "text": txt,
                    "words": seg.get("words") or [],
                })

    if not all_lines:
        from app.services.quick_edit_service import auto_edit
        return auto_edit(
            sources_meta[0]["src"], sources_meta[0]["duration"], any(x["has_audio"] for x in sources_meta),
            out_path, target, fmt, task_id, music=music, crop_x=crop_x,
            extra_sources=[{"media_id": s["media_id"], "src": s["src"], "duration": s["duration"], "has_audio": s["has_audio"]} for s in sources_meta],
            remove_original_audio=remove_original_audio, music_volume=music_volume,
        )

    set_progress(task_id, f"Gemini is weaving dialogue across {len(sources_meta)} videos", 45, f"{len(all_lines)} spoken lines")
    picked_lines: list[dict[str, Any]] = []
    try:
        from app.core.config import settings
        from app.services.gemini_ai import _extract_json_block, _get_client, _log_usage
        from app.services.editing_guides import user_brief
        from google.genai import types

        listing = "\n".join(
            f"{i} [Video #{ln['media_id']}, {ln['start']:.1f}-{ln['end']:.1f}s] {ln['text']}"
            for i, ln in enumerate(all_lines[:140])
        )
        brief = user_brief() or "Select the strongest, cohesive dialogue lines spanning all videos."
        prompt = (
            f"Pick an ordered sequence of numbered spoken lines totaling ~{target:.0f}s from these MULTIPLE source videos "
            f"to form one compelling reel. Include lines from different videos when relevant.\n"
            f"User brief: {brief}\nLines:\n{listing}\n"
            'Return JSON only: {"indices":[0, 3, ...]}'
        )
        client = _get_client()
        resp = client.models.generate_content(
            model=settings.GEMINI_MODEL,
            contents=prompt,
            config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0.2),
        )
        _log_usage("multi_story_select", resp)
        idxs = json.loads(_extract_json_block(resp.text or "")).get("indices", [])
        tot = 0.0
        for idx in idxs:
            if isinstance(idx, int) and 0 <= idx < len(all_lines):
                ln = all_lines[idx]
                d = ln["end"] - ln["start"]
                if tot > 0 and tot + d > target * 1.15:
                    break
                picked_lines.append(ln)
                tot += d
    except Exception:
        picked_lines = []

    if not picked_lines:
        tot = 0.0
        for ln in all_lines:
            d = ln["end"] - ln["start"]
            picked_lines.append(ln)
            tot += d
            if tot >= target:
                break

    from app.services.shot_service import make_reframer
    pre_cache: dict[str, str] = {}
    rf_cache: dict[str, Any] = {}
    for s in sources_meta:
        k = str(s["src"])
        if k not in pre_cache:
            pre_cache[k] = _detect_crop(ffmpeg, s["src"], s["duration"])
            rf_cache[k] = make_reframer(s["src"], s["duration"], width, height, crop_x, pre_cache[k])

    inputs: list[str] = []
    graph = ""
    off = 1 if music else 0
    edl_rows: list[dict] = []
    edit_segs: list[dict] = []
    t_out = 0.0
    any_aud = (not remove_original_audio) and any(ln["has_audio"] for ln in picked_lines)
    for k, ln in enumerate(picked_lines):
        d = max(0.3, ln["end"] - ln["start"])
        s_path = Path(ln["src"])
        inputs += ["-ss", f"{ln['start']:.3f}", "-t", f"{d:.3f}", "-i", str(s_path)]
        pre = pre_cache[str(s_path)]
        rf = rf_cache[str(s_path)]
        base = f"{pre}scale={width}:{height}:force_original_aspect_ratio=increase,{rf.crop(ln['start'], ln['end'])},setsar=1,fps=30,format=yuv420p"
        graph += f"[{off + k}:v]trim=duration={d:.3f},setpts=PTS-STARTPTS,{base}[v{k}];"
        if any_aud:
            if ln["has_audio"]:
                graph += f"[{off + k}:a]aformat=sample_rates=48000:channel_layouts=stereo,atrim=duration={d:.3f},asetpts=PTS-STARTPTS,afade=t=in:d=0.02,afade=t=out:st={max(0.0, d - 0.03):.3f}:d=0.03[a{k}];"
            else:
                graph += f"anullsrc=r=48000:cl=stereo:d={d:.3f}[a{k}];"
        edl_rows.append({
            "media_id": ln["media_id"], "source_duration": round(float(ln["duration"]), 3),
            "source_in": round(ln["start"], 3), "source_out": round(ln["end"], 3),
            "output_in": round(t_out, 3), "output_out": round(t_out + d, 3),
            "sound": "music" if remove_original_audio else "own", "reason": "spoken line across videos",
        })
        words_shifted = [
            {**w, "start": round(max(0.0, float(w["start"]) - ln["start"]) + t_out, 2),
             "end": round(min(d, float(w["end"]) - ln["start"]) + t_out, 2)}
            for w in ln.get("words") or [] if "start" in w and "end" in w
        ]
        edit_segs.append({"start": round(t_out, 2), "end": round(t_out + d, 2), "text": ln["text"], "words": words_shifted})
        t_out += d

    graph += "".join(f"[v{k}]" for k in range(len(picked_lines))) + f"concat=n={len(picked_lines)}:v=1:a=0[vout]"
    maps = ["-map", "[vout]"]
    if any_aud:
        graph += ";" + "".join(f"[a{k}]" for k in range(len(picked_lines))) + f"concat=n={len(picked_lines)}:v=0:a=1[ca];"
        if music:
            mv = max(0.0, min(1.5, float(music_volume)))
            graph += f"[0:a]atrim=0:{t_out:.3f},asetpts=PTS-STARTPTS,volume={mv:.2f}[bg];[ca][bg]amix=inputs=2:duration=first:normalize=0,loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[aout]"
        else:
            graph += "[ca]loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[aout]"
        maps += ["-map", "[aout]"]
    elif music:
        mv = 1.0 if remove_original_audio else max(0.0, min(1.5, float(music_volume)))
        graph += f";[0:a]atrim=0:{t_out:.3f},asetpts=PTS-STARTPTS,volume={mv:.2f},loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[aout]"
        maps += ["-map", "[aout]"]

    out_path.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [ffmpeg, "-hide_banner", "-v", "error", "-y", *(["-i", str(music)] if music else []), *inputs,
         "-filter_complex", graph, *maps, "-c:v", "libx264", "-g", "30", "-crf", "19", "-preset", "veryfast",
         "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(out_path)],
        capture_output=True, text=True, check=False,
    )
    if proc.returncode != 0 or not out_path.exists():
        raise RuntimeError((proc.stderr or "FFmpeg multi-video speech render failed.")[-500:])
    return {
        "style": "speech", "cuts": len(picked_lines), "duration": round(t_out, 2), "format": fmt,
        "audio_start": None if remove_original_audio else 0.0, "edit_segments": edit_segs,
        "plan": current_plan("speech"), "reframe": rf_cache[str(sources_meta[0]["src"])].report(),
        "edl_audio": {"mode": "music" if remove_original_audio else "cut_with_picture"},
        "edl_segments": edl_rows, "cues": [],
    }


def find_phrase_times(segments: list[dict], phrases: list[str], audio_start: float, length: float) -> list[dict]:
    """Where each key phrase is spoken inside the edit (edit-relative seconds)."""
    out = []
    for ph in phrases:
        toks = ph.split()
        if not toks:
            continue
        for seg in segments:
            ws = seg.get("words") or []
            hit = None
            for i in range(len(ws)):
                if ws[i]["word"].strip(".,!?") == toks[0].strip(".,!?") and all(
                        i + k < len(ws) and ws[i + k]["word"].strip(".,!?") == toks[k].strip(".,!?") for k in range(len(toks))):
                    hit = float(ws[i]["start"])
                    break
            if hit is None:
                norm = lambda t: "".join(ch for ch in t.lower() if ch.isalnum())  # noqa: E731
                if norm(ph) and norm(ph) in norm(seg.get("text", "")):
                    hit = float(seg["start"])
                elif ws and norm(toks[0]) and any(norm(toks[0])[:5] == norm(w["word"])[:5] for w in ws):
                    hit = next(float(w["start"]) for w in ws if norm(toks[0])[:5] == norm(w["word"])[:5])
            if hit is not None and 0.0 <= hit - audio_start <= length - 1.0:
                out.append({"text": ph, "at": hit - audio_start, "kind": "pop"})
                break
    return out


def main_speaker(segments: list[dict]) -> str | None:
    talk: dict[str, float] = {}
    for s in segments:
        if s.get("speaker"):
            talk[s["speaker"]] = talk.get(s["speaker"], 0.0) + float(s["end"]) - float(s["start"])
    return max(talk, key=talk.get) if talk else None


# A line that starts like this leans on the sentence before it ("so...", "that's why...", "அதனால...").
_LEANS = re.compile(r"^\s*(so|and|but|because|that'?s|this|that|these|those|which|then|also|it|they|he|she|"
                    r"அதனால|அதனாலதான்|அதனால்|ஆனா|ஆனால்|அப்போ|அப்ப|அதுக்கு|அது|இது|அந்த|இந்த|அவங்க|அவர்|மேலும்|அதே|அதுல|இதுல|எனவே|ஏன்னா|ஏனென்றால்)\b",
                    re.IGNORECASE)


def _gemini_story_picks(cands: list[tuple[int, dict]], target: float, feedback: str = "") -> list[int]:
    """Outline first, then lines that fill it - so the edit is one thought, not a string of good lines."""
    from google.genai import types

    from app.core.config import settings
    from app.services.editing_guides import guide_instruction
    from app.services.gemini_ai import _extract_json_block, _get_client, _log_usage

    lines = "\n".join(f'{i} [{float(s["end"]) - float(s["start"]):.1f}s] {s["text"]}' for i, s in cands)
    prompt = (f"These are the lines spoken by the main speaker, numbered in the order he said them, with length. "
              f"Build a {target:.0f}-second speech edit that follows the user's instructions.\n"
              "FIRST write a short outline of the story the edit will tell: opening (who/what), the point, the proof "
              "or example, the close. THEN pick the lines that fill each outline step.\n"
              "Rules: a viewer who never saw the full speech must understand it. Keep lines in the order they were "
              "spoken. If a line refers back (this, that, so, because, அது, இது, அதனால...), also pick the line it "
              "refers to. Never end on a half-finished thought. Prefer one or two longer runs of consecutive lines "
              f"over many scattered single lines. The picked lengths must add up to {target:.0f}s (+-3s).\n"
              + (f"A previous attempt was judged hard to follow: {feedback}. Fix that.\n" if feedback else "")
              + 'Return JSON only: {"outline":["opening: ...","point: ...","proof: ...","close: ..."],"pick":[3,4,5,9,10]}\n\n'
              + lines[:14000])
    client = _get_client()
    resp = client.models.generate_content(
        model=settings.GEMINI_MODEL, contents=[prompt],
        config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0.2,
                                           system_instruction=guide_instruction() or None))
    _log_usage("story_picks", resp)
    ok = {i for i, _ in cands}
    got = json.loads(_extract_json_block(resp.text or ""))
    if isinstance(got, list):
        got = {"pick": got}
    return [int(i) for i in got.get("pick", []) if str(i).lstrip("-").isdigit() and int(i) in ok]


def pick_window(segments: list[dict], rs: float, re_: float, target: float) -> tuple[float, float] | None:
    """Mass/Smooth keep ONE continuous stretch of his sound. Gemini picks the stretch that matches the user's
    instructions (topic, opening, closing), starting and ending on whole sentences."""
    from google.genai import types

    from app.core.config import settings
    from app.services.editing_guides import guide_instruction, user_brief
    from app.services.gemini_ai import _extract_json_block, _get_client, _log_usage

    if not user_brief().strip():
        return None
    rows = [(i, s) for i, s in enumerate(segments) if rs <= float(s["start"]) and float(s["end"]) <= re_]
    if not rows:
        return None
    lines = "\n".join(f'{i} [{float(s["start"]):.1f}-{float(s["end"]):.1f}s] {s["text"]}' for i, s in rows)
    prompt = (f"Numbered lines of a speech with times. The edit keeps ONE continuous stretch of the sound, about "
              f"{target:.0f}s (between {target * 0.8:.0f} and {target * 1.25:.0f}s). Choose the stretch that best matches "
              "the user's instructions. It must start at the beginning of a sentence and end at the end of a finished "
              "thought, and make sense to someone who never heard the rest.\n"
              'Return JSON only: {"first": line number, "last": line number, "why": "one line"}\n\n' + lines[:14000])
    resp = _get_client().models.generate_content(
        model=settings.GEMINI_MODEL, contents=[prompt],
        config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0.1,
                                           system_instruction=guide_instruction() or None))
    _log_usage("pick_window", resp)
    got = json.loads(_extract_json_block(resp.text or "{}"))
    if isinstance(got, list):
        got = got[0] if got else {}
    a, b = int(got.get("first", -1)), int(got.get("last", -1))
    if not (0 <= a <= b < len(segments)):
        return None
    start, end = float(segments[a]["start"]), float(segments[b]["end"])
    if not (target * 0.5 <= end - start <= target * 1.6):
        return None
    return start, end


def _with_context(picks: list[int], cand_ids: list[int], segments: list[dict]) -> tuple[list[int], int]:
    """Add the line before any picked line that leans on it. Returns (picks, how many were added)."""
    out, added = set(picks), 0
    for i in sorted(picks):
        j = i
        for _ in range(2):  # follow a chain of at most two leaning lines back
            if not _LEANS.match(str(segments[j].get("text", ""))):
                break
            pos = cand_ids.index(j) if j in cand_ids else -1
            if pos <= 0:
                break
            prev = cand_ids[pos - 1]
            if float(segments[j]["start"]) - float(segments[prev]["end"]) > 4.0:  # too far away to be the same thought
                break
            if prev not in out:
                out.add(prev)
                added += 1
            j = prev
    return sorted(out), added


def readback(texts: list[str]) -> dict:
    """Gemini reads the finished edit's words as one piece: does it make sense on its own?"""
    from google.genai import types

    from app.core.config import settings
    from app.services.gemini_ai import _extract_json_block, _get_client, _log_usage

    body = "\n".join(f"[{k}] {t}" for k, t in enumerate(texts))
    prompt = ("This is the full text of a short edited speech clip, part by part, in the order the viewer hears it. "
              "Judge it as a viewer who never heard the full speech. Does it make sense on its own: a clear subject, "
              "no 'this/that/so' pointing at something missing, no jump to an unrelated topic, and a finished ending?\n"
              'Return JSON only: {"score": 0-10, "ok": true/false, "problem": "one plain line, empty if ok", '
              '"weak_parts": [part numbers that break the flow]}\n\n' + body)
    resp = _get_client().models.generate_content(
        model=settings.GEMINI_MODEL, contents=[prompt],
        config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0.1))
    _log_usage("story_readback", resp)
    got = json.loads(_extract_json_block(resp.text or "{}"))
    if isinstance(got, list):
        got = got[0] if got else {}
    score = float(got.get("score", 0) or 0)
    return {"score": score, "ok": bool(got.get("ok")) and score >= 7, "problem": str(got.get("problem", ""))[:300],
            "weak_parts": got.get("weak_parts") or []}


def _edl_rows(spans, reason: str) -> list[dict]:
    rows, t = [], 0.0
    for a, b in spans:
        rows.append({"source_in": round(a, 3), "source_out": round(b, 3), "output_in": round(t, 3),
                     "output_out": round(t + b - a, 3), "sound": "own", "reason": reason})
        t += b - a
    return rows


def story_edit(
    src: Path, media: Any, out_path: Path, target: float, fmt: str,
    rs: float, re_: float, segments: list[dict], task_id: str | None = None,
    music: Path | None = None, crop_x: float = 0.5, variant: str | None = None, shared: dict | None = None,
    remove_original_audio: bool = False,
    music_volume: float = 0.2,
) -> dict:
    """Speech edit built from the MAIN speaker's lines only (other voices are cut out), chosen by Gemini to
    follow the user's topic, joined in story order with smooth zooms, then remapped captions."""
    from app.services.quick_edit_service import smooth_zoom

    ffmpeg = find_binary("ffmpeg")
    width, height = FORMATS.get(fmt, FORMATS["vertical"])
    duration = float(media["duration_seconds"] or 0)
    main = main_speaker(segments)
    cands = [(i, s) for i, s in enumerate(segments)
             if (main is None or s.get("speaker") == main) and float(s["end"]) - float(s["start"]) >= 0.6]
    if not cands:
        raise RuntimeError("No speech found from the main speaker.")
    set_progress(task_id, "Gemini is choosing his lines on your topic", 35, "Only the main speaker - other voices are left out")
    try:
        # Spec §7: all versions share one highlight - Gemini picks the lines once.
        picks = list(shared["picks"]) if shared and "picks" in shared else _gemini_story_picks(cands, target)
    except Exception as exc:  # noqa: BLE001 - spec §17: stop, don't guess
        raise RuntimeError(f"Gemini couldn't choose his lines ({str(exc)[:120]}). Nothing was cut - press the button again.") from exc
    if not picks:
        from app.services.edl import warn

        warn("Gemini found no lines matching your instructions, so the edit uses his lines in the chosen time range, in order.")
        picks = [i for i, s in cands if rs <= float(s["start"]) <= re_]
    picks = sorted(dict.fromkeys(picks), key=lambda i: picks.index(i))
    if shared is not None:
        shared["picks"] = list(picks)
    # Clip spans with a little air; merge lines that touch in the source.
    # Reach the requested length: if Gemini's picks are short, add the main speaker's next lines after each
    # picked line (keeps the thought going), then before it.
    def _len(ix: list[int]) -> float:
        return sum(float(segments[i]["end"]) - float(segments[i]["start"]) for i in ix)

    cand_ids = [i for i, _ in cands]
    grow = 0
    while _len(picks) < target - 0.8 and grow < 60:
        grow += 1
        added = False
        for i in sorted(picks):
            pos = cand_ids.index(i) if i in cand_ids else -1
            for j in (cand_ids[pos + 1:pos + 2] + cand_ids[max(0, pos - 1):pos]) if pos >= 0 else []:
                if j not in picks:
                    picks.append(j)
                    added = True
                    break
            if added:
                break
        if not added:
            break
    picks, leaned = _with_context(sorted(picks), cand_ids, segments)
    # Read the result back once; if it doesn't make sense on its own, Gemini re-picks with the reason.
    coherence: dict = {}
    if shared is not None and "coherence" in shared:
        coherence = shared["coherence"]
        picks = list(shared.get("final_picks", picks))
    else:
        try:
            set_progress(task_id, "Checking the edit makes sense", 40, "Gemini reads the chosen lines as one story")
            coherence = readback([str(segments[i]["text"]) for i in picks])
            if not coherence["ok"]:
                again = _gemini_story_picks(cands, target, feedback=coherence["problem"] or "it jumps between ideas")
                if again:
                    again, more = _with_context(sorted(dict.fromkeys(again)), cand_ids, segments)
                    second = readback([str(segments[i]["text"]) for i in again])
                    if second["score"] >= coherence["score"]:
                        picks, leaned, coherence = again, more, {**second, "retried": True}
                    else:
                        coherence["retried"] = True
        except Exception as exc:  # noqa: BLE001 - the edit still renders; the check is reported as not run
            coherence = {"score": None, "ok": None, "problem": f"check didn't run ({str(exc)[:80]})"}
        coherence["context_lines_added"] = leaned
        if shared is not None:
            shared["coherence"], shared["final_picks"] = coherence, list(picks)
    spans: list[list[float]] = []
    total = 0.0
    for i in picks:
        a, b = float(segments[i]["start"]) - 0.08, float(segments[i]["end"]) + 0.15
        if spans and a - spans[-1][1] < 0.35:
            spans[-1][1] = max(spans[-1][1], b)
        else:
            spans.append([max(0.0, a), min(duration, b)])
        total = sum(y - x for x, y in spans)
        if total >= target:
            break
    # Spec §6: length follows the content. Finish the last sentence when it's within +25%;
    # otherwise end on the last whole word before the target - never inside a word.
    over = total - target
    # Never end mid-thought: drop whole lines from the end while the edit stays long enough.
    while over > target * 0.25 and len(spans) > 1 and total - (spans[-1][1] - spans[-1][0]) >= target * 0.8:
        total -= spans[-1][1] - spans[-1][0]
        spans.pop()
        over = total - target
    if over > target * 0.4:
        from app.services.edl import _words

        cut = spans[-1][1] - over
        ends = [b for a, b in _words(segments) if spans[-1][0] + 0.5 < b <= cut + 0.05]
        if ends:
            spans[-1][1] = max(ends) + 0.12
    # Breathing room only into silence, so no neighbouring word is clipped in or out (spec §4).
    from app.services.edl import _words, pad_in_gap

    _w = _words(segments)
    spans = [list(pad_in_gap(a + 0.08, b - 0.15 if b - 0.15 > a + 0.1 else b, _w, 0.08, 0.15)) for a, b in spans]
    reason = "his line on your topic"
    if variant == "documentary":  # natural pauses and room tone: more air, still only into silence
        spans = [list(pad_in_gap(a, b, _w, 0.3, 0.5)) for a, b in spans]
        reason = "his line, with its natural pause"
    elif variant == "high_impact":  # tighter: remove pauses longer than 0.35 s inside his lines
        tight: list[list[float]] = []
        for a, b in spans:
            ws = [(x, y) for x, y in _w if a <= x and y <= b]
            if not ws:
                tight.append([a, b])
                continue
            run = [ws[0][0], ws[0][1]]
            for x, y in ws[1:]:
                if x - run[1] > 0.35:
                    tight.append(list(pad_in_gap(run[0], run[1], _w, 0.05, 0.08)))
                    run = [x, y]
                else:
                    run[1] = y
            tight.append(list(pad_in_gap(run[0], run[1], _w, 0.05, 0.08)))
        spans = [sp for sp in tight if sp[1] - sp[0] >= 0.25]
        reason = "his line, pause removed"
    # Whole frames per part, so picture and sound stay the same length after many joins.
    spans = [[a, a + max(1, round((b - a) * 30)) / 30] for a, b in spans]
    length = sum(y - x for x, y in spans)

    plan = current_plan("speech")
    zm = plan["zoom"]
    pre = _detect_crop(ffmpeg, src, duration)
    from app.services.shot_service import make_reframer

    set_progress(task_id, "Following the speaker", 55, "Keeping his face in the frame")
    rf = make_reframer(src, duration, width, height, crop_x, pre)
    base = (f"{pre}scale={width}:{height}:force_original_aspect_ratio=increase,"
            f"__CROP__,setsar=1,fps=30")
    inputs, graph = [], ""
    off = 1 if music else 0
    for k, (a, b) in enumerate(spans):
        d = b - a
        inputs += ["-ss", f"{a:.3f}", "-t", f"{d:.3f}", "-i", str(src)]
        if variant == "cinematic":  # one slow, motivated push-in per line
            zoom = smooth_zoom(width, height, 1.0, 1.0 + zm * 0.7, d, ease="inout") if zm > 0.005 else ""
        elif variant == "high_impact":  # alternate wide / punched-in, a small settle on each
            # ghost-editor rule: no zoom on every cut, at most 3 punch-ins per reel (shot-size change hides jump cuts)
            z0 = 1.0 + (zm * 1.2 if (k % 3 == 1 and k // 3 < 3) else 0.0)
            zoom = smooth_zoom(width, height, z0 + zm * 0.15, z0, min(d, 0.5), ease="out") if zm > 0.005 else ""
        else:
            z0 = 1.0 + (zm * 0.35 if k % 2 else 0)
            zoom = smooth_zoom(width, height, z0, z0 + zm * 0.4, d, ease="inout") if zm > 0.005 else ""
        n = off + k
        graph += (f"[{n}:v]trim=duration={d:.3f},setpts=PTS-STARTPTS,{base.replace('__CROP__', rf.crop(a, b))}{zoom},format=yuv420p[v{k}];"
                  f"[{n}:a]atrim=duration={d:.3f},asetpts=PTS-STARTPTS,afade=t=in:d=0.03,"
                  f"afade=t=out:st={max(0, d - 0.04):.3f}:d=0.04,aresample=48000[a{k}];")
    graph += "".join(f"[v{k}][a{k}]" for k in range(len(spans))) + f"concat=n={len(spans)}:v=1:a=1[cv][ca];"
    grade = GRADES[plan["grade"]]
    graph += f"[cv]{grade + ',' if grade else ''}fade=t=in:st=0:d=0.3,fade=t=out:st={length - 0.5:.3f}:d=0.5[vout];"
    if remove_original_audio:
        if music:
            mix = f"[0:a]atrim=0:{length:.3f},asetpts=PTS-STARTPTS,volume=1.0,"
        else:
            mix = f"anullsrc=r=48000:cl=stereo:d={length:.3f},"
    else:
        mv = max(0.0, min(1.5, float(music_volume)))
        mix = (f"[ca]asplit[sp][sc];[0:a]atrim=0:{length:.3f},asetpts=PTS-STARTPTS,volume={mv:.2f}[bg];"
               f"[bg][sc]sidechaincompress=threshold=0.03:ratio=6[bgd];[sp][bgd]amix=inputs=2:duration=first:normalize=0,") if music else "[ca]"
    graph += (f"{mix}afade=t=out:st={length - 0.6:.3f}:d=0.6,loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[aout]")
    set_progress(task_id, "Rendering", 65, f"{len(spans)} parts of his speech")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [ffmpeg, "-hide_banner", "-v", "error", "-y", *(["-i", str(music)] if music else []), *inputs,
         "-filter_complex", graph, "-map", "[vout]", "-map", "[aout]",
         "-c:v", "libx264", "-g", "30", "-crf", "19", "-preset", "veryfast", "-c:a", "aac", "-b:a", "192k",
         "-movflags", "+faststart", str(out_path)], capture_output=True, text=True, check=False)
    if proc.returncode != 0 or not out_path.exists():
        raise RuntimeError((proc.stderr or "FFmpeg render failed.")[-500:])
    # Captions/titles in edit time: shift every kept word by where its part lands in the edit.
    edit_segs, t0 = [], 0.0
    for a, b in spans:
        for s in segments:
            if float(s["end"]) > a and float(s["start"]) < b and (main is None or s.get("speaker") == main):
                ws = [{**w, "start": round(max(0.0, float(w["start"]) - a) + t0, 2),
                       "end": round(min(b - a, float(w["end"]) - a) + t0, 2)}
                      for w in s.get("words") or [] if a <= float(w["start"]) < b]
                if ws:
                    edit_segs.append({**s, "start": ws[0]["start"], "end": ws[-1]["end"], "words": ws,
                                      "text": " ".join(w["word"] for w in ws)})
        t0 += b - a
    cues = [{"t": sum(y - x for x, y in spans[:k]), "kind": "pop", "gain": 0.45} for k in range(1, len(spans))]
    return {"coherence": coherence, "cues": cues, "style": "speech", "cuts": len(spans), "duration": round(length, 2), "format": fmt,
            "audio_start": 0.0, "edit_segments": edit_segs, "plan": plan,
            "speaker": main, "parts": [[round(a, 2), round(b, 2)] for a, b in spans],
            "reframe": rf.report(),
            "edl_audio": {"mode": "cut_with_picture"},
            "edl_segments": _edl_rows(spans, reason)}


def burn_end_card(video: Path, length: float, fmt: str, hold: float = 3.2) -> dict | None:
    """The client's closing card (spec of the user's reels): their name/title lines on brand-colour bands,
    rising in one after another over the last seconds of the picture, logo above if they have one."""
    from app.services import client_service as cs

    client = cs.current()
    lines = [l for l in (client or {}).get("lines") or [] if l.strip()][:4]
    if not client or not lines:
        return None
    if client.get("has_logo"):
        burn_images(video, [{"path": Path(client["logo"]), "at": max(0.0, length - hold), "phrase": "logo"}], length, fmt)
    ffmpeg = find_binary("ffmpeg")
    width, height = FORMATS.get(fmt, FORMATS["vertical"])
    bc = client.get("colors") or {}
    band = [cs.ass_colour(bc.get("primary", "")) or "&H000000C8", cs.ass_colour(bc.get("secondary", "")) or "&H0000C8FF"]
    txt = cs.ass_colour(bc.get("text", "")) or "&H00FFFFFF"
    base = int(height * (0.056 if fmt == "vertical" else 0.075))

    def ts(t: float) -> str:
        return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"

    def font_for(text: str) -> str:
        tam = any("\u0b80" <= ch <= "\u0bff" for ch in text)
        return (client.get("tamil_font") or "TAU-Neythal Bold") if tam else (client.get("font") or "TAU-Neythal Bold")

    a0, end = max(0.0, length - hold), max(0.1, length - 0.05)
    y = int(height * (0.62 if fmt == "vertical" else 0.58))
    styles, ev = [], []
    for k, line in enumerate(lines):
        size = base if k == 0 else int(base * 0.7)
        styles.append(f"Style: L{k},{font_for(line)},{size},{txt},{txt},{band[k % 2]},&H80000000,-1,0,0,0,100,100,0,0,3,"
                      f"{int(size * 0.28)},0,5,30,30,0,1")
        t = a0 + 0.18 * k
        clean = line.replace("{", "").replace("}", "")
        ev.append(f"Dialogue: 4,{ts(t)},{ts(end)},L{k},,0,0,0,,{{\\an5\\move({width // 2},{y + 60},{width // 2},{y},0,260)"
                  f"\\fad(140,0)\\fscx70\\fscy70\\t(0,220,\\fscx104\\fscy104)\\t(220,320,\\fscx100\\fscy100)}}{clean}")
        y += int(size * 1.55)
    ass = video.with_suffix(".card.ass")
    ass.write_text("[Script Info]\nScriptType: v4.00+\nPlayResX: %d\nPlayResY: %d\nScaledBorderAndShadow: yes\n\n"
                   "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
                   "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
                   "Alignment, MarginL, MarginR, MarginV, Encoding\n%s\n\n[Events]\nFormat: Layer, Start, End, Style, Name, "
                   "MarginL, MarginR, MarginV, Effect, Text\n%s\n" % (width, height, "\n".join(styles), "\n".join(ev)),
                   encoding="utf-8")
    tmp = video.with_name(video.stem + "_c.mp4")
    proc = subprocess.run(
        [ffmpeg, "-hide_banner", "-v", "error", "-y", "-i", video.name, "-vf",
         f"ass={ass.name}:fontsdir={_fonts_rel(video.parent)}", "-c:v", "libx264", "-g", "30", "-crf", "19",
         "-preset", "veryfast", "-c:a", "copy", "-movflags", "+faststart", tmp.name],
        cwd=str(video.parent), capture_output=True, text=True, check=False)
    ass.unlink(missing_ok=True)
    if proc.returncode != 0 or not tmp.exists():
        log_activity("quick", "End card skipped: " + (proc.stderr or "")[-200:], level="warning")
        return None
    tmp.replace(video)
    return {"lines": lines, "at": round(a0, 2), "logo": bool(client.get("has_logo"))}


def burn_images(video: Path, items: list[dict], length: float, fmt: str) -> list[dict]:
    """The user's photos as motion graphics: a framed card slides up and fades in at the spoken moment,
    holds ~3 s, then fades out. items: [{"path", "at", "phrase"}]."""
    ffmpeg = find_binary("ffmpeg")
    width, height = FORMATS.get(fmt, FORMATS["vertical"])
    card_w = int(width * (0.72 if fmt == "vertical" else 0.42)) // 2 * 2
    y0 = int(height * (0.12 if fmt == "vertical" else 0.1))
    used, inputs, graph, prev = [], [], "", "0:v"
    for k, it in enumerate(sorted(items, key=lambda x: x["at"])):
        a = max(0.0, float(it["at"]) - 0.15)
        d = min(3.2, length - a - 0.1)
        if d < 1.0:
            continue
        inputs += ["-loop", "1", "-t", f"{d:.2f}", "-i", str(it["path"])]
        n = len(used) + 1
        graph += (f"[{n}:v]scale={card_w}:-2,pad=iw+16:ih+16:8:8:white,format=rgba,"
                  f"fade=t=in:st=0:d=0.3:alpha=1,fade=t=out:st={d - 0.35:.2f}:d=0.35:alpha=1,"
                  f"setpts=PTS-STARTPTS+{a:.3f}/TB[im{k}];"
                  f"[{prev}][im{k}]overlay=x=(W-w)/2:y='{y0}+max(0\\,1-(t-{a:.3f})/0.35)*90'"
                  f":enable='between(t,{a:.3f},{a + d:.3f})':eof_action=pass[o{k}];")
        prev = f"o{k}"
        used.append({"phrase": it.get("phrase", ""), "at": round(a, 2)})
    if not used:
        return []
    tmp = video.with_name(video.stem + "_img.mp4")
    proc = subprocess.run(
        [ffmpeg, "-hide_banner", "-v", "error", "-y", "-i", str(video), *inputs, "-filter_complex", graph.rstrip(";"),
         "-map", f"[{prev}]", "-map", "0:a?", "-c:v", "libx264", "-g", "30", "-crf", "19", "-preset", "veryfast",
         "-c:a", "copy", "-movflags", "+faststart", str(tmp)], capture_output=True, text=True, check=False)
    if proc.returncode != 0 or not tmp.exists():
        log_activity("quick", "Photo graphics skipped: " + (proc.stderr or "")[-200:], level="warning")
        return []
    tmp.replace(video)
    return used


def story_edit_multi(
    sources_meta: list[dict],
    out_path: Path,
    target: float,
    fmt: str,
    task_id: str | None = None,
    music: Path | None = None,
    crop_x: float = 0.5,
    remove_original_audio: bool = False,
    music_volume: float = 0.2,
) -> dict:
    """Multi-video speech/dialogue edit: transcribe all selected videos, ask Gemini to pick strong lines
    across every video, and stitch each line's exact video + synchronized original sound."""
    ffmpeg = find_binary("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("FFmpeg is not installed.")
    width, height = FORMATS.get(fmt, FORMATS["vertical"])

    all_lines: list[dict[str, Any]] = []
    for s in sources_meta:
        segs = get_transcript(s["row"], task_id)
        for seg in segs:
            txt = str(seg.get("text", "")).strip()
            st = float(seg.get("start", 0))
            en = float(seg.get("end", 0))
            if txt and en - st >= 0.7:
                all_lines.append({
                    "media_id": s["media_id"],
                    "src": s["src"],
                    "duration": s["duration"],
                    "has_audio": s["has_audio"],
                    "start": st,
                    "end": en,
                    "text": txt,
                    "words": seg.get("words") or [],
                })

    if not all_lines:
        from app.services.quick_edit_service import auto_edit
        return auto_edit(
            sources_meta[0]["src"], sources_meta[0]["duration"], any(x["has_audio"] for x in sources_meta),
            out_path, target, fmt, task_id, music=music, crop_x=crop_x,
            extra_sources=[{"media_id": s["media_id"], "src": s["src"], "duration": s["duration"], "has_audio": s["has_audio"]} for s in sources_meta],
            remove_original_audio=remove_original_audio, music_volume=music_volume,
        )

    set_progress(task_id, f"Gemini is weaving dialogue across {len(sources_meta)} videos", 45, f"{len(all_lines)} spoken lines")
    picked_lines: list[dict[str, Any]] = []
    try:
        from app.core.config import settings
        from app.services.gemini_ai import _extract_json_block, _get_client, _log_usage
        from app.services.editing_guides import user_brief
        from google.genai import types

        listing = "\n".join(
            f"{i} [Video #{ln['media_id']}, {ln['start']:.1f}-{ln['end']:.1f}s] {ln['text']}"
            for i, ln in enumerate(all_lines[:140])
        )
        brief = user_brief() or "Select the strongest, cohesive dialogue lines spanning all videos."
        prompt = (
            f"Pick an ordered sequence of numbered spoken lines totaling ~{target:.0f}s from these MULTIPLE source videos "
            f"to form one compelling reel. Include lines from different videos when relevant.\n"
            f"User brief: {brief}\nLines:\n{listing}\n"
            'Return JSON only: {"indices":[0, 3, ...]}'
        )
        client = _get_client()
        resp = client.models.generate_content(
            model=settings.GEMINI_MODEL,
            contents=prompt,
            config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0.2),
        )
        _log_usage("multi_story_select", resp)
        idxs = json.loads(_extract_json_block(resp.text or "")).get("indices", [])
        tot = 0.0
        for idx in idxs:
            if isinstance(idx, int) and 0 <= idx < len(all_lines):
                ln = all_lines[idx]
                d = ln["end"] - ln["start"]
                if tot > 0 and tot + d > target * 1.15:
                    break
                picked_lines.append(ln)
                tot += d
    except Exception:
        picked_lines = []

    if not picked_lines:
        tot = 0.0
        for ln in all_lines:
            d = ln["end"] - ln["start"]
            picked_lines.append(ln)
            tot += d
            if tot >= target:
                break

    from app.services.shot_service import make_reframer
    pre_cache: dict[str, str] = {}
    rf_cache: dict[str, Any] = {}
    for s in sources_meta:
        k = str(s["src"])
        if k not in pre_cache:
            pre_cache[k] = _detect_crop(ffmpeg, s["src"], s["duration"])
            rf_cache[k] = make_reframer(s["src"], s["duration"], width, height, crop_x, pre_cache[k])

    inputs: list[str] = []
    graph = ""
    off = 1 if music else 0
    edl_rows: list[dict] = []
    edit_segs: list[dict] = []
    t_out = 0.0
    any_aud = (not remove_original_audio) and any(ln["has_audio"] for ln in picked_lines)
    for k, ln in enumerate(picked_lines):
        d = max(0.3, ln["end"] - ln["start"])
        s_path = Path(ln["src"])
        inputs += ["-ss", f"{ln['start']:.3f}", "-t", f"{d:.3f}", "-i", str(s_path)]
        pre = pre_cache[str(s_path)]
        rf = rf_cache[str(s_path)]
        base = f"{pre}scale={width}:{height}:force_original_aspect_ratio=increase,{rf.crop(ln['start'], ln['end'])},setsar=1,fps=30,format=yuv420p"
        graph += f"[{off + k}:v]trim=duration={d:.3f},setpts=PTS-STARTPTS,{base}[v{k}];"
        if any_aud:
            if ln["has_audio"]:
                graph += f"[{off + k}:a]aformat=sample_rates=48000:channel_layouts=stereo,atrim=duration={d:.3f},asetpts=PTS-STARTPTS,afade=t=in:d=0.02,afade=t=out:st={max(0.0, d - 0.03):.3f}:d=0.03[a{k}];"
            else:
                graph += f"anullsrc=r=48000:cl=stereo:d={d:.3f}[a{k}];"
        edl_rows.append({
            "media_id": ln["media_id"], "source_duration": round(float(ln["duration"]), 3),
            "source_in": round(ln["start"], 3), "source_out": round(ln["end"], 3),
            "output_in": round(t_out, 3), "output_out": round(t_out + d, 3),
            "sound": "music" if remove_original_audio else "own", "reason": "spoken line across videos",
        })
        words_shifted = [
            {**w, "start": round(max(0.0, float(w["start"]) - ln["start"]) + t_out, 2),
             "end": round(min(d, float(w["end"]) - ln["start"]) + t_out, 2)}
            for w in ln.get("words") or [] if "start" in w and "end" in w
        ]
        edit_segs.append({"start": round(t_out, 2), "end": round(t_out + d, 2), "text": ln["text"], "words": words_shifted})
        t_out += d

    graph += "".join(f"[v{k}]" for k in range(len(picked_lines))) + f"concat=n={len(picked_lines)}:v=1:a=0[vout]"
    maps = ["-map", "[vout]"]
    if any_aud:
        graph += ";" + "".join(f"[a{k}]" for k in range(len(picked_lines))) + f"concat=n={len(picked_lines)}:v=0:a=1[ca];"
        if music:
            mv = max(0.0, min(1.5, float(music_volume)))
            graph += f"[0:a]atrim=0:{t_out:.3f},asetpts=PTS-STARTPTS,volume={mv:.2f}[bg];[ca][bg]amix=inputs=2:duration=first:normalize=0,loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[aout]"
        else:
            graph += "[ca]loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[aout]"
        maps += ["-map", "[aout]"]
    elif music:
        mv = 1.0 if remove_original_audio else max(0.0, min(1.5, float(music_volume)))
        graph += f";[0:a]atrim=0:{t_out:.3f},asetpts=PTS-STARTPTS,volume={mv:.2f},loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[aout]"
        maps += ["-map", "[aout]"]

    out_path.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [ffmpeg, "-hide_banner", "-v", "error", "-y", *(["-i", str(music)] if music else []), *inputs,
         "-filter_complex", graph, *maps, "-c:v", "libx264", "-g", "30", "-crf", "19", "-preset", "veryfast",
         "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(out_path)],
        capture_output=True, text=True, check=False,
    )
    if proc.returncode != 0 or not out_path.exists():
        raise RuntimeError((proc.stderr or "FFmpeg multi-video speech render failed.")[-500:])
    return {
        "style": "speech", "cuts": len(picked_lines), "duration": round(t_out, 2), "format": fmt,
        "audio_start": None if remove_original_audio else 0.0, "edit_segments": edit_segs,
        "plan": current_plan("speech"), "reframe": rf_cache[str(sources_meta[0]["src"])].report(),
        "edl_audio": {"mode": "music" if remove_original_audio else "cut_with_picture"},
        "edl_segments": edl_rows, "cues": [],
    }
