"""Post-render quality control (spec §14): inspect the actual output file, not the plan."""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from app.services.edl import Check
from app.services.ffprobe import find_binary

FORMATS = {"vertical": (1080, 1920), "landscape": (1920, 1080), "square": (1080, 1080)}


def _c(name: str, status: str, detail: str) -> dict:
    return Check(name=name, status=status, detail=detail).model_dump()


def _probe(path: Path) -> dict:
    out = subprocess.run([find_binary("ffprobe") or "ffprobe", "-v", "error", "-show_entries",
                          "stream=codec_type,width,height,r_frame_rate,duration:format=duration", "-of", "json", str(path)],
                         capture_output=True, text=True, check=False)
    return json.loads(out.stdout or "{}")


def inspect(video: Path, *, fmt: str, planned: float, requested: float | None = None,
            source_w: int = 0, source_h: int = 0, subtitles_wanted: bool = False,
            subtitles_burned: bool = False, has_speech_audio: bool = True) -> dict:
    """Return {"status": PASS|WARN|FAIL, "checks": [...]}. Never raises: a QC failure is itself reported."""
    checks: list[dict] = []
    try:
        info = _probe(video)
        streams = info.get("streams", [])
        v = next((s for s in streams if s.get("codec_type") == "video"), None)
        a = next((s for s in streams if s.get("codec_type") == "audio"), None)
        dur = float(info.get("format", {}).get("duration") or 0)
        if not v:
            return {"status": "FAIL", "checks": [_c("Picture", "FAIL", "the file has no video stream")]}

        # Duration
        off = abs(dur - planned)
        checks.append(_c("Duration", "PASS" if off < 0.5 else "WARN" if off < 2 else "FAIL",
                         f"{dur:.2f}s (plan {planned:.2f}s" + (f", asked {requested:.0f}s)" if requested else ")")))

        # Resolution and frame rate
        w, h = int(v.get("width") or 0), int(v.get("height") or 0)
        want = FORMATS.get(fmt, FORMATS["vertical"])
        checks.append(_c("Size", "PASS" if (w, h) == want else "FAIL", f"{w}x{h}, expected {want[0]}x{want[1]}"))
        num, _, den = str(v.get("r_frame_rate", "0/1")).partition("/")
        fps = float(num) / float(den or 1) if float(den or 1) else 0
        checks.append(_c("Frame rate", "PASS" if abs(fps - 30) < 0.1 else "WARN", f"{fps:.2f} fps"))

        # Real detail: is the picture enlarged beyond the source? (spec §13: don't claim 1080p detail)
        if source_w and source_h:
            ar = want[0] / want[1]
            crop_w, crop_h = (source_h * ar, source_h) if source_w / source_h > ar else (source_w, source_w / ar)
            zoom = want[1] / crop_h
            checks.append(_c("Real detail", "PASS" if zoom <= 1.15 else "WARN",
                             f"source picture shown at {zoom:.2f}x" + ("" if zoom <= 1.15 else
                             f" - enlarged from {int(crop_w)}x{int(crop_h)}, so it's softer than true {want[0]}x{want[1]}")))

        # Sound present and in sync
        if not a:
            checks.append(_c("Sound", "FAIL" if has_speech_audio else "WARN", "the file has no sound"))
        else:
            ad = float(a.get("duration") or dur)
            vd = float(v.get("duration") or dur)
            gap = abs(ad - vd)
            checks.append(_c("Sound and picture length", "PASS" if gap < 0.25 else "WARN" if gap < 0.6 else "FAIL",
                             f"differ by {gap:.2f}s"))

        # One decode pass: black frames, frozen picture, loudness and peaks.
        proc = subprocess.run(
            [find_binary("ffmpeg") or "ffmpeg", "-hide_banner", "-nostats", "-i", str(video),
             "-vf", "blackdetect=d=0.3:pix_th=0.10,freezedetect=n=0.003:d=2", *(["-af", "ebur128=peak=true"] if a else []),
             "-f", "null", "-"], capture_output=True, text=True, encoding="utf-8", errors="ignore", check=False)
        log = proc.stderr
        blacks = [(float(x), float(y)) for x, y in re.findall(r"black_start:([\d.]+) black_end:([\d.]+)", log)]
        # Fades at the very start and the end card / fade-out at the very end are intended.
        bad_black = [(x, y) for x, y in blacks if x > 0.6 and y < dur - 1.2]
        checks.append(_c("Black frames", "PASS" if not bad_black else "FAIL",
                         "none in the middle" if not bad_black else
                         "black at " + ", ".join(f"{x:.1f}-{y:.1f}s" for x, y in bad_black[:4])))
        freezes = re.findall(r"freeze_start: ([\d.]+)", log)
        fdur = [float(x) for x in re.findall(r"freeze_duration: ([\d.]+)", log)]
        checks.append(_c("Frozen picture", "PASS" if not freezes else "WARN",
                         "picture keeps moving" if not freezes else
                         "still for " + ", ".join(f"{d:.1f}s at {float(s):.1f}s" for s, d in zip(freezes[:3], fdur[:3]))))
        if a:
            mi = re.search(r"Integrated loudness:\s+I:\s+(-?[\d.]+) LUFS", log)
            mp = re.search(r"True peak:\s+Peak:\s+(-?[\d.]+) dBFS", log)
            if mi:
                lufs = float(mi.group(1))
                checks.append(_c("Loudness", "PASS" if -17 <= lufs <= -11 else "WARN",
                                 f"{lufs:.1f} LUFS (social media target about -14)"))
            if mp:
                pk = float(mp.group(1))
                checks.append(_c("Clipping", "PASS" if pk <= -0.5 else "WARN" if pk <= 0 else "FAIL",
                                 f"loudest peak {pk:.1f} dB" + (" - distorts" if pk > 0 else "")))

        # Captions
        if subtitles_wanted:
            ass = video.with_suffix(".ass")
            if not subtitles_burned:
                checks.append(_c("Captions", "WARN", "asked for, but none were added (no speech in this part?)"))
            elif ass.exists():
                text = ass.read_text(encoding="utf-8", errors="ignore")
                ends = [_secs(m) for m in re.findall(r"Dialogue: \d+,[^,]+,([^,]+),", text)]
                late = [e for e in ends if e > dur + 0.1]
                tamil = any("\u0b80" <= ch <= "\u0bff" for ch in text)
                font_ok = not tamil or any(Path("data/fonts").glob("TAU*")) or any(Path("../data/fonts").glob("TAU*"))
                checks.append(_c("Captions", "PASS" if ends and not late and font_ok else "WARN",
                                 f"{len(ends)} caption lines" + (f", {len(late)} run past the end" if late else "")
                                 + ("" if font_ok else ", Tamil font file missing") + (", Tamil font" if tamil and font_ok else "")))
    except Exception as exc:  # noqa: BLE001
        checks.append(_c("Quality check", "WARN", f"couldn't finish: {str(exc)[:120]}"))
    worst = "FAIL" if any(c["status"] == "FAIL" for c in checks) else "WARN" if any(c["status"] == "WARN" for c in checks) else "PASS"
    return {"status": worst, "checks": checks}


def _secs(ts: str) -> float:
    h, m, s = ts.strip().split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)
