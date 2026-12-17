"""Edit Decision List: the typed, validated plan every Quick Create edit is cut from.

Spec §12: every segment has source in/out, output in/out, a reason and a validation status.
Spec §17: a failed AI step is reported (warn) - never silently replaced by random cuts.
"""
from __future__ import annotations

import threading
from typing import Literal

from pydantic import BaseModel, Field, model_validator

FPS = 30
_local = threading.local()


# ---------------------------------------------------------------------------- warnings
def reset_warnings() -> None:
    _local.warnings = []


def warn(msg: str) -> None:
    if not hasattr(_local, "warnings"):
        _local.warnings = []
    if msg not in _local.warnings:
        _local.warnings.append(msg)


def take_warnings() -> list[str]:
    out = list(getattr(_local, "warnings", []))
    _local.warnings = []
    return out


# ---------------------------------------------------------------------------- models
class Segment(BaseModel):
    id: int
    media_id: int | None = None
    source_duration: float | None = None
    source_in: float = Field(ge=0)
    source_out: float
    output_in: float = Field(ge=0)
    output_out: float
    sound: Literal["own", "continuous", "music"] = "own"
    reason: str = ""

    @model_validator(mode="after")
    def _order(self) -> "Segment":
        if self.source_out <= self.source_in:
            raise ValueError(f"segment {self.id}: source out {self.source_out} is not after in {self.source_in}")
        if self.output_out <= self.output_in:
            raise ValueError(f"segment {self.id}: output out is not after in")
        return self


class AudioPlan(BaseModel):
    mode: Literal["cut_with_picture", "continuous", "music"]
    source_in: float | None = None
    source_out: float | None = None


class Check(BaseModel):
    name: str
    status: Literal["PASS", "WARN", "FAIL"]
    detail: str = ""


class EDL(BaseModel):
    style: str
    source_duration: float
    fps: int = FPS
    duration: float
    audio: AudioPlan
    segments: list[Segment]
    checks: list[Check] = []

    @property
    def ok(self) -> bool:
        return all(c.status != "FAIL" for c in self.checks)


# ---------------------------------------------------------------------------- speech boundaries
def _words(segments: list[dict]) -> list[tuple[float, float]]:
    out: list[tuple[float, float]] = []
    for s in segments or []:
        ws = s.get("words") or []
        if ws:
            out += [(float(w["start"]), float(w["end"])) for w in ws if "start" in w and "end" in w]
        else:
            out.append((float(s["start"]), float(s["end"])))
    return sorted(out)


def inside_word(t: float, words: list[tuple[float, float]], margin: float = 0.03) -> bool:
    """True when time t falls inside a spoken word (a cut there would clip it)."""
    return any(a + margin < t < b - margin for a, b in words)


def pad_in_gap(a: float, b: float, words: list[tuple[float, float]], pre: float = 0.12, post: float = 0.25) -> tuple[float, float]:
    """Add breathing room before a and after b, but only into silence: never into a neighbouring word."""
    prev_end = max((e for s, e in words if e <= a + 0.03), default=a - pre)
    next_start = min((s for s, e in words if s >= b - 0.03), default=b + post)
    na = max(a - pre, (prev_end + a) / 2 if prev_end > a - pre else a - pre)
    nb = min(b + post, (b + next_start) / 2 if next_start < b + post else b + post)
    return max(0.0, min(na, a)), max(nb, b)


def snap_audio_window(segments: list[dict], rs: float, re_: float, target: float) -> tuple[float, float] | None:
    """A continuous sound window that starts on a sentence start and ends on a sentence end,
    as close to the requested length as possible (within ±25%). None when there's no speech."""
    sents = sorted(((float(s["start"]), float(s["end"])) for s in segments or []
                    if rs <= float(s["start"]) and float(s["end"]) <= re_), key=lambda x: x[0])
    if not sents:
        return None
    best: tuple[float, float, float] | None = None
    for i, (a, _) in enumerate(sents):
        for _, b in sents[i:]:
            ln = b - a
            if ln < target * 0.75:
                continue
            if ln > target * 1.25:
                break
            score = abs(ln - target)
            if best is None or score < best[0]:
                best = (score, a, b)
    if not best:
        return None
    a, b = pad_in_gap(best[1], best[2], _words(segments))
    return max(rs, a), min(re_, b)


# ---------------------------------------------------------------------------- build + validate
def build(style: str, source_duration: float, duration: float, audio: AudioPlan,
          segs: list[dict], transcript: list[dict] | None) -> EDL:
    """Turn a renderer's segment list into a validated EDL. Raises on malformed plans."""
    segments = [Segment(id=i, **s) for i, s in enumerate(segs)]
    edl = EDL(style=style, source_duration=source_duration, duration=duration, audio=audio, segments=segments)
    words = _words(transcript or [])
    checks: list[Check] = []

    bad = [s.id for s in segments if s.source_out > (s.source_duration or source_duration) + 0.05]
    checks.append(Check(name="Inside the source", status="FAIL" if bad else "PASS",
                        detail=f"segments {bad} run past the end" if bad else f"{len(segments)} segments"))

    total = max((s.output_out for s in segments), default=0.0)
    off = abs(total - duration)
    checks.append(Check(name="Length", status="PASS" if off < 0.6 else "WARN",
                        detail=f"timeline {total:.2f}s, file {duration:.2f}s"))

    if not words:
        checks.append(Check(name="Cuts on word boundaries", status="WARN", detail="no transcript, so cuts weren't checked against speech"))
    elif audio.mode == "cut_with_picture":
        clipped = [s.id for s in segments if inside_word(s.source_in, words) or inside_word(s.source_out, words)]
        checks.append(Check(name="Cuts on word boundaries", status="WARN" if clipped else "PASS",
                            detail=f"segments {clipped} cut inside a word" if clipped else "every cut is between words"))
    elif audio.mode == "continuous" and audio.source_in is not None:
        edges = [t for t in (audio.source_in, audio.source_out) if t is not None and inside_word(t, words)]
        checks.append(Check(name="Sound starts and ends between words", status="WARN" if edges else "PASS",
                            detail="the sound starts or ends mid-word" if edges else
                            f"speech {audio.source_in:.1f}s-{audio.source_out:.1f}s, whole sentences"))
    edl.checks = checks
    return edl


def caption_checks(segments: list[dict], a0: float, length: float) -> list[dict]:
    """Spec §3.2 checks on the captions that are in this edit."""
    inside = [s for s in segments or [] if float(s["end"]) > a0 and float(s["start"]) < a0 + length]
    out: list[dict] = []
    if not inside:
        return [Check(name="Captions", status="WARN", detail="no speech in this part").model_dump()]
    fast = [s for s in inside if len(s["text"]) / max(0.3, float(s["end"]) - float(s["start"])) > 22]
    out.append(Check(name="Reading speed", status="WARN" if fast else "PASS",
                     detail=f"{len(fast)} lines go by faster than 22 characters a second" if fast
                     else f"{len(inside)} lines, all readable").model_dump())
    words = [w for s in inside for w in s.get("words") or [] if a0 <= float(w["start"]) < a0 + length]
    flagged = [w["word"] for w in words if w.get("review")]
    out.append(Check(name="Words to check", status="WARN" if flagged else "PASS",
                     detail=("check: " + ", ".join(flagged[:8]) + (" ..." if len(flagged) > 8 else "")) if flagged
                     else "no unsure or changed words").model_dump())
    est = sum(1 for w in words if w.get("timing") == "estimated")
    if est:
        out.append(Check(name="Word timing", status="WARN",
                         detail=f"{est} words have estimated timing (their line was re-worded)").model_dump())
    return out
