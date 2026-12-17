"""Turn the user's free-text instructions into edit settings + a creative brief Gemini follows."""

import json

from app.core.config import settings
from app.services.editing_guides import guide_instruction

PROMPT = """You are editing a video strictly according to the user's conversation and instructions.
{history_block}
Latest user message:
\"\"\"{text}\"\"\"

Current settings: {current}. Video length: {dur:.0f}s.

STRICT ADHERENCE RULES:
1. Do ONLY what the user asked for. NEVER turn on subtitles, motion_graphics, sfx, or ai_music unless the user explicitly asks for them.
2. Respect every negative rule ("no captions", "no motion graphics", "no music", "no zoom", "straight cuts", "don't combine").
3. Preserve earlier conversation constraints unless the user overrides them in this message.

Return ONLY JSON. Include a setting ONLY if the instructions clearly ask to change it:
{{"style": "mass|smooth|speech", "target_seconds": number 5-180,
  "format": "vertical|landscape|square", "subtitles": true|false,
  "motion_graphics": "off|auto|rich", "ai_music": true|false,
  "follow_subject": true|false,
  "start_seconds": number, "end_seconds": number, "sfx": true|false,
  "brief": "the creative direction in one or two sentences, strictly following what the user asked and what to avoid",
  "understood": "one short plain-English line telling the user what you will do"}}
Styles: mass = fast beat cuts + flashes; smooth = beat-timed transitions; speech = spoken dialogue highlight.
"vertical"/"reel"/"short"/"9:16" = vertical, "YouTube"/"16:9"/"wide" = landscape, "1:1"/"square" = square.
Times like "1:20" mean 80 seconds.
WHAT THE ENGINE CAN DO (never promise anything else in "understood"): cut and order shots, beat-timed cuts,
transitions, smooth zoom-ins, colour grade, optional word-by-word subtitles, optional animated titles/pops,
extracted audio or music overlay, and sound effects (only when requested).
It CANNOT generate new video/stock footage that isn't in the user's uploaded media/photos."""

ALLOWED = {
    "style", "target_seconds", "format", "subtitles", "start_seconds",
    "end_seconds", "sfx", "motion_graphics", "ai_music", "follow_subject",
}


def interpret(text: str, current: dict, duration: float, history: list[dict] | None = None) -> dict:
    from google.genai import types

    from app.services.gemini_ai import _extract_json_block, _get_client, _log_usage

    hist_lines = []
    for item in (history or [])[-8:]:
        role = str(item.get("role", "user")).upper()
        content = str(item.get("content", "")).strip()[:400]
        if content:
            hist_lines.append(f"{role}: {content}")
    history_block = ("Conversation history so far:\n" + "\n".join(hist_lines) + "\n") if hist_lines else ""

    client = _get_client()
    resp = client.models.generate_content(
        model=settings.GEMINI_MODEL,
        contents=PROMPT.format(
            history_block=history_block,
            text=text[:2000],
            current=json.dumps(current),
            dur=duration,
        ),
        config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0.1,
                                           system_instruction=guide_instruction() or None),
    )
    _log_usage("edit_instructions", resp)
    data = json.loads(_extract_json_block(resp.text or "{}"))
    changes = {k: v for k, v in data.items() if k in ALLOWED and v is not None and v != current.get(k)}
    low = text.lower()
    # Only change style/ratio/overlays when the user actually named or requested them (never invent extras).
    style_words = ("mass", "smooth", "speech", "montage", "transition", "flash", "beat cut", "talking", "interview", "cinematic", "documentary")
    ratio_words = ("vertical", "landscape", "square", "reel", "short", "youtube", "9:16", "16:9", "1:1", "wide", "portrait")
    if not any(w in low for w in style_words):
        changes.pop("style", None)
    if not any(w in low for w in ratio_words):
        changes.pop("format", None)
    if changes.get("subtitles") is True and not any(w in low for w in ("subtitle", "caption", "lyrics")):
        changes.pop("subtitles", None)
    if changes.get("motion_graphics") in ("auto", "rich") and not any(w in low for w in ("motion", "title", "graphic", "overlay", "pop", "text")):
        changes.pop("motion_graphics", None)
    if changes.get("sfx") is True and not any(w in low for w in ("sfx", "sound effect", "whoosh", "hit", "boom")):
        changes.pop("sfx", None)
    if changes.get("style") not in (None, "mass", "smooth", "speech"):
        changes.pop("style")
    if changes.get("format") not in (None, "vertical", "landscape", "square"):
        changes.pop("format")
    if changes.get("motion_graphics") not in (None, "off", "auto", "rich"):
        changes.pop("motion_graphics")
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
