"""Editorial feedback and the preference profile (spec §15).

The user's Keep / Not right verdicts, quick tags and notes are stored, summarised into a short profile,
and given to Gemini with every edit. This is NOT retraining: Gemini reads the profile each time.
"""
from __future__ import annotations

import json
from collections import Counter
from statistics import median
from typing import Any

from app.core.database import get_db

TAGS = {
    "too_long": "make edits shorter",
    "too_short": "make edits longer",
    "too_many_cuts": "fewer, longer cuts",
    "too_few_cuts": "more cuts, faster pace",
    "too_much_zoom": "less zoom / movement",
    "no_music": "no background music",
    "music_too_loud": "keep music quieter under speech",
    "too_many_effects": "fewer sound effects and pops",
    "captions_wrong": "captions had wrong words",
    "captions_small": "bigger captions",
    "wrong_part": "picked the wrong part of the video",
    "bad_framing": "speaker badly framed",
    "great_opening": "the opening worked well",
    "great_ending": "the ending worked well",
}


def _ensure() -> None:
    with get_db() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS edit_feedback (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            file TEXT NOT NULL,
            media_id INTEGER,
            style TEXT, variant TEXT,
            verdict TEXT NOT NULL,
            tags TEXT DEFAULT '[]',
            note TEXT DEFAULT '',
            settings TEXT DEFAULT '{}',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP)""")


def save(file: str, verdict: str, tags: list[str], note: str, settings: dict[str, Any]) -> int:
    _ensure()
    tags = [t for t in tags if t in TAGS]
    media_id = None
    parts = file.split("_")
    if len(parts) > 1 and parts[1].isdigit():
        media_id = int(parts[1])
    with get_db() as conn:
        conn.execute("DELETE FROM edit_feedback WHERE file = ?", (file,))  # latest verdict per edit wins
        cur = conn.execute(
            "INSERT INTO edit_feedback (file, media_id, style, variant, verdict, tags, note, settings) VALUES (?,?,?,?,?,?,?,?)",
            (file, media_id, settings.get("style"), settings.get("variant"), verdict, json.dumps(tags),
             note.strip()[:500], json.dumps(settings, default=str)))
        return int(cur.lastrowid or 0)


def rows() -> list[dict]:
    _ensure()
    with get_db() as conn:
        rs = conn.execute("SELECT * FROM edit_feedback ORDER BY id DESC LIMIT 200").fetchall()
    out = []
    for r in rs:
        d = dict(r)
        d["tags"] = json.loads(d.get("tags") or "[]")
        d["settings"] = json.loads(d.get("settings") or "{}")
        out.append(d)
    return out


def forget() -> int:
    _ensure()
    with get_db() as conn:
        return conn.execute("DELETE FROM edit_feedback").rowcount


def profile() -> dict:
    """What the feedback says, as numbers and as plain sentences for Gemini."""
    fb = rows()
    kept = [r for r in fb if r["verdict"] == "keep"]
    bad = [r for r in fb if r["verdict"] == "reject"]
    tags = Counter(t for r in fb for t in r["tags"])
    lines: list[str] = []
    stats: dict[str, Any] = {"kept": len(kept), "rejected": len(bad)}
    if kept:
        durs = [float(r["settings"].get("duration") or 0) for r in kept if r["settings"].get("duration")]
        if durs:
            stats["kept_length"] = round(median(durs), 1)
            lines.append(f"Edits the user kept were about {stats['kept_length']:.0f} s long.")
        cps = [float(r["settings"]["cuts"]) / float(r["settings"]["duration"]) * 10 for r in kept
               if r["settings"].get("cuts") and r["settings"].get("duration")]
        if cps:
            stats["kept_cuts_per_10s"] = round(median(cps), 1)
            lines.append(f"Kept edits had about {stats['kept_cuts_per_10s']} cuts per 10 seconds.")
        for key, label in (("variant", "version"), ("style", "style"), ("grade", "colour grade")):
            c = Counter(r["settings"].get(key) for r in kept if r["settings"].get(key))
            if c:
                v, n = c.most_common(1)[0]
                stats[f"liked_{key}"] = v
                lines.append(f"Preferred {label}: {v} (kept {n} time{'s' if n > 1 else ''}).")
        m = Counter(bool(r["settings"].get("music")) for r in kept)
        if m:
            stats["music_in_kept"] = m[True] >= m[False]
    if bad:
        c = Counter(r["settings"].get("variant") or r["settings"].get("style") for r in bad)
        v, n = c.most_common(1)[0]
        if v:
            lines.append(f"Rejected most often: {v} ({n}x).")
    for t, n in tags.most_common():
        if n >= 1:
            lines.append(f"User feedback ({n}x): {TAGS[t]}.")
    notes = [r["note"] for r in fb if r["note"]][:8]
    if notes:
        lines.append("The user's own words about past edits: " + " | ".join(f'"{x}"' for x in notes))
    return {"stats": stats, "tags": dict(tags), "lines": lines, "count": len(fb)}


def preference_brief() -> str:
    """Text added to Gemini's instructions. Explicit instructions for the current edit still win."""
    try:
        p = profile()
    except Exception:  # noqa: BLE001 - never block an edit on this
        return ""
    if not p["lines"]:
        return ""
    return ("### THIS USER'S EDITORIAL PREFERENCES (learned from their feedback on past edits)\n"
            "Apply these unless the instructions for this edit say otherwise:\n- " + "\n- ".join(p["lines"]))
