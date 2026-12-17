"""Footage triage from SKILL.md section 1: score every shot 1-5 with Gemini vision.

Criteria: hero face visible, crowd energy, hand-gesture/pointing, banner/cut-out value,
camera motion, clean ending. A-shots (avg >= 4) go to the hook, flash reveals and payoff;
B-shots (>= 3) are filler; the rest are dropped when there is enough footage.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

from google.genai import types

from app.core.config import settings
from app.core.database import log_activity
from app.services.editing_guides import guide_instruction
from app.services.ffprobe import find_binary

CRITERIA = ["hero_face", "crowd_energy", "gesture", "banner", "camera_motion", "clean_ending"]
MAX_SHOTS = 40

PROMPT = """You are the chief editor triaging raw footage for a Tamil/Indian political "mass" reel.
Each image below is one shot (shot index and duration are given before it; for each shot you see
the first and middle frame side by side). Score EVERY shot 1-5 on:
- hero_face: the hero/leader's face clearly visible
- crowd_energy: crowd size, excitement, people around the hero
- gesture: hand gesture, pointing, waving, salute, strong pose
- banner: banner, poster, cut-out, flag, signboard value
- camera_motion: energetic or purposeful camera movement
- clean_ending: the shot settles/ends cleanly so it can be held long
Also give "role": the best use of the shot, one of "hook", "reveal", "wide", "payoff", "filler", "drop".
Return JSON only: {"shots":[{"i":0,"hero_face":4,"crowd_energy":3,"gesture":2,"banner":1,
"camera_motion":3,"clean_ending":4,"role":"hook","note":"max 8 words"}, ...]}"""


def _frame_jpeg(ffmpeg: str, src: Path, a: float, b: float, crop: str) -> bytes:
    """First + middle frame of a shot side by side, small JPEG."""
    mid = (a + b) / 2
    first = min(a + 0.15, mid)
    out = subprocess.run(
        [ffmpeg, "-v", "error", "-ss", f"{first:.2f}", "-t", "0.4", "-i", str(src),
         "-ss", f"{mid:.2f}", "-t", "0.4", "-i", str(src),
         "-filter_complex",
         f"[0:v]{crop}scale=-2:240,select=eq(n\\,0)[a];[1:v]{crop}scale=-2:240,select=eq(n\\,0)[b];[a][b]hstack",
         "-frames:v", "1", "-f", "image2pipe", "-vcodec", "mjpeg", "-q:v", "6", "-"],
        capture_output=True, check=False,
    ).stdout
    return out


def score_shots(src: Path, shots: list[tuple[float, float]], crop: str = "") -> list[dict[str, Any]] | None:
    """Return one score dict per shot (same order), or None if Gemini is unavailable."""
    if not settings.GEMINI_API_KEY.strip() or not shots:
        return None
    ffmpeg = find_binary("ffmpeg")
    if not ffmpeg:
        return None
    from app.services.gemini_ai import _extract_json_block, _get_client, _log_usage

    import hashlib
    from concurrent.futures import ThreadPoolExecutor

    from app.services.editing_guides import user_brief, user_refs

    shots = shots[:MAX_SHOTS]
    refs = user_refs()
    key = hashlib.sha1(json.dumps([str(src), src.stat().st_mtime, shots, crop, user_brief(),
                                   [hashlib.sha1(r).hexdigest() for r in refs]]).encode()).hexdigest()[:20]
    cache = Path(settings.DAASTER_OUTPUT_DIR) / "quick" / "cache" / f"scores_{key}.json"
    if cache.exists():  # same video + same instructions: reuse Gemini's scores instantly
        try:
            return json.loads(cache.read_text(encoding="utf-8"))
        except ValueError:
            pass
    with ThreadPoolExecutor(max_workers=4) as pool:  # frames 4 at a time
        jpgs = list(pool.map(lambda ab: _frame_jpeg(ffmpeg, src, ab[0], ab[1], crop), shots))
    parts: list[Any] = [PROMPT]
    if refs:
        parts.append("REFERENCE PHOTOS from the user: prefer shots that match these people, places, looks or moments.")
        parts += [types.Part.from_bytes(data=r, mime_type="image/jpeg") for r in refs]
    for i, ((a, b), jpg) in enumerate(zip(shots, jpgs)):
        if not jpg:
            continue
        parts.append(f"Shot {i} ({b - a:.1f}s):")
        parts.append(types.Part.from_bytes(data=jpg, mime_type="image/jpeg"))
    try:
        client = _get_client()
        resp = client.models.generate_content(
            model=settings.GEMINI_MODEL,
            contents=parts,
            config=types.GenerateContentConfig(
                response_mime_type="application/json", temperature=0.2,
                system_instruction=guide_instruction() or None,
            ),
        )
        _log_usage("shot_triage", resp)
        data = json.loads(_extract_json_block(resp.text or ""))
    except Exception as exc:  # noqa: BLE001 - scoring is optional; fall back to even spread
        log_activity("quick", f"Shot scoring skipped: {exc}", level="warning")
        return None

    by_index = {int(s.get("i", -1)): s for s in data.get("shots", []) if isinstance(s, dict)}
    scored: list[dict[str, Any]] = []
    for i, (a, b) in enumerate(shots):
        s = by_index.get(i, {})
        vals = {c: max(1, min(5, int(s.get(c, 2) or 2))) for c in CRITERIA}
        avg = sum(vals.values()) / len(CRITERIA)
        scored.append({
            "i": i, "start": a, "end": b, **vals, "avg": round(avg, 2),
            "tier": "A" if avg >= 4 else "B" if avg >= 3 else "C",
            "role": str(s.get("role", "filler")), "note": str(s.get("note", ""))[:60],
        })
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(scored), encoding="utf-8")
    return scored


def score_multi_source_shots(
    candidates: list[tuple[dict[str, Any], float, float]],
    crops: dict[str, str] | None = None,
) -> list[dict[str, Any]] | None:
    """Score shots across ONE or MULTIPLE source videos together with Gemini Vision."""
    if not settings.GEMINI_API_KEY.strip() or not candidates:
        return None
    ffmpeg = find_binary("ffmpeg")
    if not ffmpeg:
        return None
    from concurrent.futures import ThreadPoolExecutor
    import hashlib
    from app.services.editing_guides import user_brief, user_refs
    from app.services.gemini_ai import _extract_json_block, _get_client, _log_usage

    crops = crops or {}
    # Evenly sample across all candidates if > MAX_SHOTS so every video stays represented
    if len(candidates) > MAX_SHOTS:
        step = len(candidates) / MAX_SHOTS
        candidates = [candidates[int(i * step)] for i in range(MAX_SHOTS)]

    refs = user_refs()
    sig_items = [[str(it["src"]), round(a, 2), round(b, 2)] for it, a, b in candidates]
    key = hashlib.sha1(
        json.dumps([sig_items, user_brief(), [hashlib.sha1(r).hexdigest() for r in refs]]).encode()
    ).hexdigest()[:20]
    cache = Path(settings.DAASTER_OUTPUT_DIR) / "quick" / "cache" / f"mscores_{key}.json"
    if cache.exists():
        try:
            cached = json.loads(cache.read_text(encoding="utf-8"))
            if len(cached) == len(candidates):
                return [{**row, "item": candidates[idx][0]} for idx, row in enumerate(cached)]
        except (ValueError, IndexError):
            pass

    def grab(entry: tuple[dict[str, Any], float, float]) -> bytes:
        it, a, b = entry
        s_path = Path(it["src"])
        return _frame_jpeg(ffmpeg, s_path, a, b, crops.get(str(s_path), ""))

    with ThreadPoolExecutor(max_workers=4) as pool:
        jpgs = list(pool.map(grab, candidates))

    parts: list[Any] = [
        PROMPT
        + "\nShots may come from MULTIPLE source videos. Pick the strongest hook, reveals, wide crowd, hero holds, and payoff across ALL videos."
    ]
    if user_brief():
        parts.append(f"USER EDITING BRIEF (follow strictly): {user_brief()}")
    if refs:
        parts.append("REFERENCE PHOTOS from the user: prefer shots that match these people, places, looks or moments.")
        parts += [types.Part.from_bytes(data=r, mime_type="image/jpeg") for r in refs]

    for i, ((it, a, b), jpg) in enumerate(zip(candidates, jpgs)):
        if not jpg:
            continue
        vid_lbl = f"Video #{it.get('media_id') or '?'} ({Path(it['src']).name})"
        parts.append(f"Shot {i} from {vid_lbl} ({b - a:.1f}s, at {a:.1f}s):")
        parts.append(types.Part.from_bytes(data=jpg, mime_type="image/jpeg"))

    try:
        client = _get_client()
        resp = client.models.generate_content(
            model=settings.GEMINI_MODEL,
            contents=parts,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                temperature=0.2,
                system_instruction=guide_instruction() or None,
            ),
        )
        _log_usage("multi_shot_triage", resp)
        data = json.loads(_extract_json_block(resp.text or ""))
    except Exception as exc:  # noqa: BLE001
        log_activity("quick", f"Multi-video Gemini scoring skipped: {exc}", level="warning")
        return None

    by_index = {int(s.get("i", -1)): s for s in data.get("shots", []) if isinstance(s, dict)}
    scored: list[dict[str, Any]] = []
    cache_rows: list[dict[str, Any]] = []
    for i, (it, a, b) in enumerate(candidates):
        s = by_index.get(i, {})
        vals = {c: max(1, min(5, int(s.get(c, 2) or 2))) for c in CRITERIA}
        avg = sum(vals.values()) / len(CRITERIA)
        base_row = {
            "i": i,
            "media_id": it.get("media_id"),
            "start": a,
            "end": b,
            **vals,
            "avg": round(avg, 2),
            "tier": "A" if avg >= 4 else "B" if avg >= 3 else "C",
            "role": str(s.get("role", "filler")),
            "note": str(s.get("note", ""))[:60],
        }
        cache_rows.append(base_row)
        scored.append({**base_row, "item": it})

    try:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(cache_rows), encoding="utf-8")
    except OSError:
        pass
    return scored
