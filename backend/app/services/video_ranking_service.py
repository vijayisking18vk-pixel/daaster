"""Rank many videos by how good they are to EDIT (Gemini + the editing guides).

Each video: 8 frames spread across it -> one contact sheet -> Gemini scores it 0-100 against the
house guides (hero/face presence, energy, crowd, motion, variety, image quality, usable speech),
names the best style and the best moments. Results are stored in video_rankings, so the engine
keeps what it learned about every video.
"""

import json
import subprocess
from pathlib import Path
from typing import Any

from app.core.config import settings
from app.core.database import get_db, log_activity
from app.services.editing_guides import guide_instruction
from app.services.ffprobe import find_binary

PROMPT = """You are the lead editor. Judge how good THIS video is as raw material for a short edit
(reel/short, 15-60 s), following the editing guides. The image is a contact sheet of 8 frames in
time order; each label shows the second it was taken at. Metadata: {meta}

Return ONLY JSON:
{{"score": 0-100, "best_style": "mass|smooth|speech",
  "hero": 1-5, "energy": 1-5, "crowd": 1-5, "motion": 1-5, "variety": 1-5, "quality": 1-5,
  "best_moments": [seconds, ...up to 4], "summary": "one line, what the edit could be",
  "issues": "one line: watermarks, low light, static, no subject, etc."}}
Be strict: an average video is 50. Static, blurry, repetitive or logo-covered footage scores low."""


def _ensure_table() -> None:
    with get_db() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS video_rankings (
            media_id INTEGER PRIMARY KEY, score REAL, best_style TEXT, details TEXT,
            ranked_at TEXT DEFAULT CURRENT_TIMESTAMP)""")


def _contact_sheet(src: Path, duration: float) -> bytes:
    ffmpeg = find_binary("ffmpeg")
    times = [duration * (i + 0.5) / 8 for i in range(8)]
    inputs, chains = [], []
    for i, t in enumerate(times):
        inputs += ["-ss", f"{t:.2f}", "-t", "0.4", "-i", str(src)]
        chains.append(f"[{i}:v]scale=-2:200,select=eq(n\\,0),"
                      f"drawtext=text='{t:.0f}s':x=6:y=6:fontsize=22:fontcolor=yellow:box=1:boxcolor=black@0.6[f{i}]")
    graph = ";".join(chains) + ";" + "".join(f"[f{i}]" for i in range(8)) + "xstack=inputs=8:layout=" + \
        "|".join(f"{['0','w0','w0+w1','w0+w1+w2'][i % 4]}_{'0' if i < 4 else 'h0'}" for i in range(8))
    return subprocess.run([ffmpeg, "-v", "error", *inputs, "-filter_complex", graph, "-frames:v", "1",
                           "-f", "image2pipe", "-vcodec", "mjpeg", "-q:v", "5", "-"],
                          capture_output=True, check=False).stdout


def _local_score(m) -> float:
    s = 40.0
    s += 10 if (m["height"] or 0) >= 1080 else 5 if (m["height"] or 0) >= 720 else 0
    s += 5 if m["has_audio"] else 0
    d = float(m["duration_seconds"] or 0)
    s += 5 if 15 <= d <= 900 else 0
    return s


def rank_one(m) -> dict[str, Any]:
    from google.genai import types

    from app.services.gemini_ai import _extract_json_block, _get_client, _log_usage

    src = Path(m["file_path"])
    dur = float(m["duration_seconds"] or 0)
    meta = f"{m['file_name']}, {dur:.0f}s, {m['width']}x{m['height']}, audio={'yes' if m['has_audio'] else 'no'}"
    res: dict[str, Any]
    jpg = _contact_sheet(src, dur) if src.exists() and dur > 0 else b""
    try:
        if not jpg:
            raise RuntimeError("could not read frames")
        client = _get_client()  # keep a reference, or it is closed mid-request
        resp = client.models.generate_content(
            model=settings.GEMINI_MODEL,
            contents=[PROMPT.format(meta=meta), types.Part.from_bytes(data=jpg, mime_type="image/jpeg")],
            config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0.2,
                                               system_instruction=guide_instruction() or None),
        )
        _log_usage("video_ranking", resp)
        res = json.loads(_extract_json_block(resp.text or ""))
        res["score"] = max(0.0, min(100.0, float(res.get("score", 0))))
        res["by"] = "gemini"
    except Exception as exc:  # noqa: BLE001 - fall back to a technical score
        res = {"score": _local_score(m), "best_style": "smooth", "by": "technical",
               "summary": "Scored on resolution/audio/length only", "issues": str(exc)[:120]}
    with get_db() as conn:
        conn.execute("INSERT OR REPLACE INTO video_rankings (media_id, score, best_style, details) VALUES (?,?,?,?)",
                     (m["id"], res["score"], res.get("best_style", "smooth"), json.dumps(res)))
    return res


def rank_videos(media_ids: list[int], progress=None) -> list[dict]:
    _ensure_table()
    with get_db() as conn:
        rows = [conn.execute("SELECT * FROM source_media WHERE id = ?", (i,)).fetchone() for i in media_ids]
    rows = [r for r in rows if r]
    for n, m in enumerate(rows, 1):
        if progress:
            progress(n, len(rows), m["file_name"])
        rank_one(m)
    log_activity("quick", f"Ranked {len(rows)} videos for editing.")
    return get_rankings(media_ids)


def get_rankings(media_ids: list[int] | None = None) -> list[dict]:
    _ensure_table()
    with get_db() as conn:
        rows = conn.execute("""SELECT r.*, m.file_name, m.duration_seconds FROM video_rankings r
                               JOIN source_media m ON m.id = r.media_id ORDER BY r.score DESC""").fetchall()
    out = []
    for r in rows:
        if media_ids is not None and r["media_id"] not in media_ids:
            continue
        d = json.loads(r["details"] or "{}")
        out.append({"media_id": r["media_id"], "file_name": r["file_name"], "duration": r["duration_seconds"],
                    "score": r["score"], "best_style": r["best_style"], **{k: v for k, v in d.items()
                    if k not in ("score", "best_style")}})
    return out
