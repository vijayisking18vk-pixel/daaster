"""Turn the user's free-text instructions into edit settings + a creative brief Gemini follows."""

import json

from app.core.config import settings
from app.services.editing_guides import guide_instruction

PROMPT = """The user typed these instructions for a video edit:
\"\"\"{text}\"\"\"

Current settings: {current}. Video length: {dur:.0f}s.

Return ONLY JSON. Include a setting ONLY if the instructions clearly ask to change it:
{{"style": "mass|smooth|speech", "target_seconds": number 5-180,
  "format": "vertical|landscape|square", "subtitles": true|false,
  "start_seconds": number, "end_seconds": number, "sfx": true|false,
  "brief": "the creative direction in one or two sentences, for the editor picking shots
            (what to focus on, what to open/close with, mood, what to avoid)",
  "understood": "one short plain-English line telling the user what you will do"}}
Styles: mass = fast beat cuts + white flashes (energetic, hero/rally); smooth = beat-timed transitions
(montage, travel, calm); speech = keeps one talking part with subtle zooms (speeches, interviews).
"vertical"/"reel"/"short"/"9:16" = vertical, "YouTube"/"16:9"/"wide" = landscape, "1:1"/"square" = square.
Times like "1:20" mean 80 seconds.
WHAT THE ENGINE CAN DO (never promise anything else in "understood"): cut and order shots, beat-timed cuts,
transitions, white flashes, smooth zoom-ins, colour grade, word-by-word subtitles, up to 3 animated title cards
and animated key-word pops (only words actually spoken or typed by the user), ElevenLabs music and sound effects.
It CANNOT add b-roll, stock footage, background animations, logos, generated images or new footage - if the user asks
for those, say plainly in "understood" that it isn't available yet."""

ALLOWED = {"style", "target_seconds", "format", "subtitles", "start_seconds", "end_seconds", "sfx"}


def interpret(text: str, current: dict, duration: float) -> dict:
    from google.genai import types

    from app.services.gemini_ai import _extract_json_block, _get_client, _log_usage

    client = _get_client()
    resp = client.models.generate_content(
        model=settings.GEMINI_MODEL,
        contents=PROMPT.format(text=text[:2000], current=json.dumps(current), dur=duration),
        config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0.1,
                                           system_instruction=guide_instruction() or None),
    )
    _log_usage("edit_instructions", resp)
    data = json.loads(_extract_json_block(resp.text or "{}"))
    changes = {k: v for k, v in data.items() if k in ALLOWED and v is not None and v != current.get(k)}
    low = text.lower()
    # Only change style/ratio when the user actually named one (Gemini must not guess them).
    style_words = ("mass", "smooth", "speech", "montage", "transition", "flash", "beat cut", "talking", "interview")
    ratio_words = ("vertical", "landscape", "square", "reel", "short", "youtube", "9:16", "16:9", "1:1", "wide", "portrait")
    if not any(w in low for w in style_words):
        changes.pop("style", None)
    if not any(w in low for w in ratio_words):
        changes.pop("format", None)
    if changes.get("style") not in (None, "mass", "smooth", "speech"):
        changes.pop("style")
    if changes.get("format") not in (None, "vertical", "landscape", "square"):
        changes.pop("format")
    if "target_seconds" in changes:
        changes["target_seconds"] = max(5.0, min(180.0, float(changes["target_seconds"])))
    understood = str(data.get("understood", ""))[:300]
    kept = []
    if data.get("style") and data.get("style") != current.get("style") and "style" not in changes:
        kept.append(f"{current.get('style')} style")
    if data.get("format") and data.get("format") != current.get("format") and "format" not in changes:
        kept.append(f"{current.get('format')} ratio")
    if kept:
        understood += f" (Kept your chosen {' and '.join(kept)}, since your text didn't ask to change it.)"
    return {"changes": changes, "brief": str(data.get("brief", ""))[:600], "understood": understood}
