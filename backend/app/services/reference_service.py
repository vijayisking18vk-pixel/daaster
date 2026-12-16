"""Reference reel: measure it, have Gemini watch it (using the reel-editor skill as its method),
and turn that into instructions the edit follows. The reference's footage is never used in the output."""
from __future__ import annotations

import json
import statistics
import time
from pathlib import Path

from app.core.config import PROJECT_ROOT

REF_DIR = PROJECT_ROOT / "output" / "quick" / "reference_reels"

PROMPT = """You are the chief editor from the political-mass-reel-editor guide. Watch this REFERENCE reel closely
and describe HOW it is edited so a junior editor can make a new reel from different footage in the same style.
Measured facts (trust these numbers over your impression): {facts}

Return JSON only:
{{"summary": "2 lines: what the reel is and why it works",
  "structure": [{{"part": "hook|build|drop|message|close", "from": s, "to": s, "what_happens": "..."}}],
  "story_logic": "how the meaning flows - why each section follows the previous one",
  "cutting": "where cuts land (on sentence ends / beats / action), how long shots hold, any jump cuts",
  "speech": "is speech used, are sentences kept whole, pauses kept or removed",
  "transitions": ["cut","fade","zoomin", ...],
  "motion_graphics": "titles, key-word pops, logos, lower thirds: what, when, how they animate",
  "text_style": "font weight, colour, position, language",
  "colour": "grade in plain words",
  "music_sound": "music feel, where it rises/drops, sound effects",
  "pace": "slow|medium|fast",
  "grade": "one of: clean, warm, cinematic, punchy, mono",
  "instructions": "8-12 numbered imperative lines telling the editor exactly how to edit the NEW footage this way. Always include: keep every spoken sentence whole, never cut mid-word or mid-thought, each part must make sense on its own and lead into the next."}}"""


def _probe(path: Path) -> dict:
    from app.services.ffprobe import probe_media

    try:
        return probe_media(path)
    except Exception:  # noqa: BLE001
        return {}


def analyse(path: Path, ref_id: str) -> dict:
    from google.genai import types

    from app.core.config import settings
    from app.services.editing_guides import guide_instruction
    from app.services.gemini_ai import _extract_json_block, _get_client, _log_usage
    from app.services.shot_service import detect_shots

    REF_DIR.mkdir(parents=True, exist_ok=True)
    out = REF_DIR / f"{ref_id}.json"
    meta = _probe(path)
    dur = float(meta.get("duration_seconds") or meta.get("duration") or 0)
    shots = detect_shots(path, dur)
    lens = [b - a for a, b in shots.get("shots", []) if b > a] or [dur]
    cuts = [round(b["t"], 2) for b in shots.get("boundaries", [])]
    facts = {
        "length_s": round(dur, 1), "shots": len(lens), "cuts_at": cuts[:60],
        "median_shot_s": round(statistics.median(lens), 2), "shortest_shot_s": round(min(lens), 2),
        "longest_shot_s": round(max(lens), 2), "cut_types": sorted({b["type"] for b in shots.get("boundaries", [])}),
        "size": f"{meta.get('width')}x{meta.get('height')}", "has_audio": bool(meta.get("has_audio")),
    }
    client = _get_client()
    up = client.files.upload(file=str(path))
    for _ in range(60):
        if getattr(up.state, "name", str(up.state)) != "PROCESSING":
            break
        time.sleep(3)
        up = client.files.get(name=up.name)
    resp = client.models.generate_content(
        model=settings.GEMINI_MODEL,
        contents=[up, PROMPT.format(facts=json.dumps(facts))],
        config=types.GenerateContentConfig(system_instruction=guide_instruction(),
                                           response_mime_type="application/json", temperature=0.2))
    _log_usage("reference_reel", resp)
    try:
        client.files.delete(name=up.name)
    except Exception:  # noqa: BLE001
        pass
    data = json.loads(_extract_json_block(resp.text or "{}"))
    if isinstance(data, list):
        data = data[0] if data else {}
    data["measured"] = facts
    data["id"] = ref_id
    out.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return data


def load(ref_id: str) -> dict | None:
    p = REF_DIR / f"{ref_id}.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def brief(ref: dict) -> str:
    """The analysis as plain instructions for every Gemini call of this edit."""
    m = ref.get("measured", {})
    ins = ref.get("instructions")
    ins = "\n".join(ins) if isinstance(ins, list) else str(ins or "")
    return (f"MATCH THIS REFERENCE REEL'S EDITING (its footage is not used, only its style):\n"
            f"{ref.get('summary', '')}\n"
            f"Measured: {m.get('shots')} shots in {m.get('length_s')} s, median shot {m.get('median_shot_s')} s.\n"
            f"Story logic: {ref.get('story_logic', '')}\nCutting: {ref.get('cutting', '')}\n"
            f"Speech: {ref.get('speech', '')}\nMotion graphics: {ref.get('motion_graphics', '')}\n"
            f"Text: {ref.get('text_style', '')}\nColour: {ref.get('colour', '')}\nSound: {ref.get('music_sound', '')}\n"
            f"Instructions:\n{ins}\n"
            "Non-negotiable: keep spoken sentences whole and in an order that makes sense; no abrupt cuts.")
