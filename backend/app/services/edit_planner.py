"""Gemini edit planner: reads every editing guide / skill the user uploaded and turns them into
concrete render settings (pace, transitions, grade, zoom, flashes) that the FFmpeg engine follows.

Without this step the guides only influenced shot scoring; now they decide how the edit looks.
"""

from __future__ import annotations

import json
import threading
from typing import Any

from google.genai import types

from app.core.config import settings
from app.core.database import log_activity

XFADES = ["fade", "fadeblack", "fadewhite", "dissolve", "smoothleft", "smoothright", "smoothup",
          "smoothdown", "circleopen", "circleclose", "slideleft", "slideright", "wipeleft", "wiperight",
          "zoomin", "radial", "hblur", "pixelize", "distance"]
# Spec §7: three versions from one shared highlight. Each is its own edit recipe, not just a colour.
VERSIONS: dict[str, dict] = {
    "cinematic": {"label": "Cinematic", "grade": "cinematic", "zoom": 0.06, "pace": "slow",
                  "transitions": ["fade", "dissolve"], "transition_length": 0.5, "flashes": "none",
                  "music": "compose", "music_level": 0.10, "sfx": "none", "pops": False,
                  "highlight_keywords": True, "titles_off": False,
                  "why": "Deliberate pace, one slow push-in per line, restrained grade, quiet score, no effects."},
    "high_impact": {"label": "High-impact", "grade": "punchy", "zoom": 0.10, "pace": "fast",
                    "transitions": ["zoomin", "fadewhite", "smoothup"], "transition_length": 0.25, "flashes": "light",
                    "music": "compose", "music_level": 0.20, "sfx": "light", "pops": True,
                    "highlight_keywords": True, "titles_off": False,
                    "why": "Pauses inside his lines removed, punch-in zooms that alternate, key-word pops, louder score."},
    "documentary": {"label": "Documentary", "grade": "clean", "zoom": 0.0, "pace": "slow",
                    "transitions": ["fade"], "transition_length": 0.15, "flashes": "none",
                    "music": "none", "music_level": 0.0, "sfx": "none", "pops": False,
                    "highlight_keywords": False, "titles_off": True,
                    "why": "Straight cuts, natural pauses and room tone kept, no zoom, neutral colour, no music or effects."},
}

GRADES = {
    "none": "",
    "clean": "eq=contrast=1.05:saturation=1.08",
    "warm": "eq=contrast=1.12:saturation=1.3:brightness=-0.02:gamma_r=1.03,vignette=PI/5",
    "punchy": "eq=contrast=1.2:saturation=1.4:brightness=-0.01",
    "cinematic": "eq=contrast=1.1:saturation=0.92,colorbalance=rs=-0.05:bs=0.07:rh=0.05:bh=-0.05,vignette=PI/6",
    "teal_orange": "colorbalance=rs=-0.08:gs=-0.02:bs=0.1:rh=0.1:gh=0.02:bh=-0.08,eq=contrast=1.1:saturation=1.15",
    "bw": "hue=s=0,eq=contrast=1.22",
}
DEFAULTS: dict[str, dict[str, Any]] = {
    "smooth": {"pace": "medium", "transitions": ["fade", "smoothleft", "dissolve", "circleopen"],
               "transition_length": 0.4, "grade": "clean", "zoom": 0.0, "flashes": "none",
               "music": "own", "music_prompt": "", "music_tags": ["cinematic"], "sfx": "none"},
    "mass": {"pace": "medium", "transitions": [], "transition_length": 0.0, "grade": "warm",
             "zoom": 0.12, "flashes": "light",
             "music": "own", "music_prompt": "", "music_tags": ["epic", "energetic"], "sfx": "none"},
    "speech": {"pace": "medium", "transitions": [], "transition_length": 0.0, "grade": "clean",
               "zoom": 0.08, "flashes": "none",
               "music": "own", "music_prompt": "", "music_tags": [], "sfx": "none"},
}

PROMPT = """Plan a {style} edit: {seconds:.0f}s, {fmt} ({ratio}).
{shots}
Use the editing guides and skills in your instructions (structure, pacing, transitions, colour,
motion, flash and sound rules) plus the user's own instructions if any. Choose render settings:
- pace: "slow" | "medium" | "fast"  (how often to cut relative to the music bar)
- transitions: 1-4 names from {xf} (smooth style only; [] for hard cuts)
- transition_length: seconds 0.15-0.8
- grade: one of {grades}
- zoom: punch-in / push strength 0.0-0.2
- flashes: "none" | "light" | "full"  (white flash frames on reveals / the drop)
- music: "compose" (ElevenLabs writes original music for the edit) | "own" (keep the video's sound)
- music_prompt: 1-2 sentences of mood/genre/instruments/energy curve (no real artists or songs)
- music_tags: up to 5 short tags
- sfx: "full" | "light" | "none"  (ElevenLabs sound effects on cuts, flashes and the drop)
- audio_sync_strategy: short phrase explaining how cuts, transitions, zooms and flashes align with the detected audio highs/drops
- titles: 0-3 animated motion-graphic titles [{{"text":"max 5 words","when":"start|middle|end"}}]. Use ONLY
  words actually spoken in the transcript or given by the user, in the same language/script; [] if none fit.
- keywords: 3-6 punchy phrases (1-3 words) copied EXACTLY from the transcript, to pop on screen when spoken; [] if no transcript
- skills_applied: 2-5 short lines naming the guide/skill and the rule you applied
- reason: one sentence
Return JSON only with exactly these keys."""

_local = threading.local()


def set_plan(plan: dict | None) -> None:
    _local.plan = plan


def current_plan(style: str) -> dict[str, Any]:
    p = getattr(_local, "plan", None)
    return p if p and p.get("style") == style else {**DEFAULTS[style], "style": style}


def _clean(style: str, raw: dict) -> dict[str, Any]:
    d = DEFAULTS[style]
    pace = raw.get("pace") if raw.get("pace") in ("slow", "medium", "fast") else d["pace"]
    trans = [t for t in raw.get("transitions") or [] if t in XFADES][:4] or d["transitions"]
    try:
        tl = max(0.15, min(0.8, float(raw.get("transition_length", d["transition_length"]))))
    except (TypeError, ValueError):
        tl = d["transition_length"]
    grade = raw.get("grade") if raw.get("grade") in GRADES else d["grade"]
    try:
        zoom = max(0.0, min(0.2, float(raw.get("zoom", d["zoom"]))))
    except (TypeError, ValueError):
        zoom = d["zoom"]
    flashes = raw.get("flashes") if raw.get("flashes") in ("none", "light", "full") else d["flashes"]
    music = raw.get("music") if raw.get("music") in ("compose", "own") else ("own" if style == "speech" else "compose")
    sfx = raw.get("sfx") if raw.get("sfx") in ("full", "light", "none") else ("light" if style != "mass" else "full")
    skills = [str(s)[:140] for s in (raw.get("skills_applied") or [])][:5]
    return {"style": style, "pace": pace, "transitions": trans, "transition_length": tl, "grade": grade,
            "zoom": zoom, "flashes": flashes, "skills_applied": skills,
            "reason": str(raw.get("reason", ""))[:240], "source": "gemini",
            "audio_sync_strategy": str(raw.get("audio_sync_strategy", ""))[:220],
            "music": music, "music_prompt": str(raw.get("music_prompt", ""))[:600],
            "music_tags": [str(t)[:30] for t in (raw.get("music_tags") or [])][:5], "sfx": sfx,
            "keywords": [str(k).strip()[:40] for k in (raw.get("keywords") or []) if str(k).strip()][:6],
            "titles": [{"text": str(t.get("text", ""))[:60], "when": t.get("when") if t.get("when") in ("start", "middle", "end") else "start"}
                       for t in (raw.get("titles") or []) if isinstance(t, dict) and str(t.get("text", "")).strip()][:3]}


def _extract_gemini_audio(audio_path: Any, start: float = 0.0, max_sec: float = 45.0) -> bytes | None:
    """Encode up to max_sec of audio into compact 32kbps mono MP3 (~180KB) so Gemini can directly hear beats & highs."""
    import subprocess
    from pathlib import Path as _P
    from app.services.ffprobe import find_binary

    ffmpeg = find_binary("ffmpeg")
    if not ffmpeg or not audio_path:
        return None
    p = _P(audio_path)
    if not p.exists():
        return None
    proc = subprocess.run(
        [ffmpeg, "-hide_banner", "-v", "error", "-ss", f"{max(0.0, start):.2f}", "-t", f"{max(5.0, min(60.0, max_sec)):.2f}",
         "-i", str(p), "-vn", "-ac", "1", "-ar", "16000", "-b:a", "32k", "-f", "mp3", "-"],
        capture_output=True, check=False,
    )
    return proc.stdout if (proc.returncode == 0 and proc.stdout and len(proc.stdout) <= 6_000_000) else None


def plan_edit(style: str, seconds: float, fmt: str, shot_notes: list[str] | None = None,
              transcript: str = "", video_path: Any = None, video_duration: float = 0.0,
              want_motion_graphics: bool = False, audio_map: dict[str, Any] | None = None,
              audio_path: Any = None, audio_start: float = 0.0) -> dict[str, Any]:
    """Ask Gemini (with visual frames + real audio + guides) for the render settings. Never raises."""
    from app.services.editing_guides import guide_instruction, skill_bodies, user_brief, user_refs
    from app.services.gemini_ai import _extract_json_block, _get_client, _log_usage

    ratio = {"vertical": "9:16", "landscape": "16:9", "square": "1:1"}.get(fmt, fmt)
    shots = ("Footage notes: " + "; ".join(shot_notes[:20])) if shot_notes else ""
    mg_rule = (
        "" if want_motion_graphics else
        "\nIMPORTANT: The user did NOT enable motion graphics. Return titles: [] and keywords: []. Do NOT add extra effects the user didn't ask for."
    )
    parts: list[Any] = [PROMPT.format(style=style, seconds=seconds, fmt=fmt, ratio=ratio, shots=shots,
                                      xf=", ".join(XFADES), grades=", ".join(GRADES)) + mg_rule]
    if video_path and video_duration > 0:
        try:
            from pathlib import Path as _P
            from app.services.video_ranking_service import _contact_sheet

            jpg = _contact_sheet(_P(video_path), float(video_duration))
            if jpg:
                parts += [
                    f"Visual contact sheet of the actual video ({video_duration:.0f}s total, 8 frames in time order):",
                    types.Part.from_bytes(data=jpg, mime_type="image/jpeg"),
                ]
        except Exception:
            pass
    if transcript:
        parts.append("TRANSCRIPT (spoken words, full context):\n" + transcript[:6000])
    if audio_map:
        hs = audio_map.get("highs") or []
        valleys = audio_map.get("valleys") or []
        top_hs = ", ".join(f"{h['t']}s ({h.get('kind', 'high')} {h.get('strength', 0):.2f})" for h in hs[:14]) or "none detected"
        v_txt = ", ".join(f"{v}s" for v in valleys[:8]) or "none"
        parts.append(
            f"AUDIO BEAT & HIGHS ANALYSIS (~{audio_map.get('bpm', 120)} BPM, {len(hs)} detected peaks): "
            f"High-energy drops/peaks at [{top_hs}]; quiet valleys at [{v_txt}]. "
            "Lock punchy transitions (zoomin, fadewhite, slideleft, fadeblack), flashes, and fast cut energy onto those audio highs, and let calmer moments breathe on valleys."
        )
    audio_bytes = _extract_gemini_audio(audio_path, start=audio_start, max_sec=min(45.0, max(12.0, seconds))) if audio_path else None
    if audio_bytes:
        parts += [
            "Actual audio track (listen to the beat, rises, drops, and vocal energy when deciding pace, transitions, and flashes):",
            types.Part.from_bytes(data=audio_bytes, mime_type="audio/mp3"),
        ]
    kit, used = skill_bodies(style, user_brief(), include_motion=want_motion_graphics)
    if kit:
        parts.append("INSTALLED EDITING SKILLS (ffmpeg-skill, claude-shorts, ghost-editor & library rules):\n" + kit)
    for img in user_refs()[:3]:
        parts += ["Reference photo from the user (match this look/subject):",
                  types.Part.from_bytes(data=img, mime_type="image/jpeg")]
    for attempt in range(2):
        try:
            res = _ask(style, parts, used)
            res["gemini_heard_audio"] = bool(audio_bytes)
            if not want_motion_graphics:
                res["titles"] = []
                res["keywords"] = []
                res["titles_off"] = True
                res["pops"] = False
            return res
        except Exception as exc:  # noqa: BLE001 - fall back to the built-in house style
            err = exc
    if user_brief().strip():  # the user gave instructions: a house-style guess would ignore them
        raise RuntimeError(f"Gemini couldn't plan the edit from your instructions ({str(err)[:100]}). "
                           "Nothing was edited - please press the button again in a minute.")
    log_activity("quick", f"Edit planner skipped: {err}", level="warning")
    from app.services.edl import warn

    warn(f"Gemini's edit plan failed ({str(err)[:100]}), so pace, transitions and colour use the {style} house style.")
    return {**DEFAULTS[style], "style": style, "skills_applied": [], "skills_loaded": used, "reason": "", "source": "default"}


def _ask(style: str, parts: list, used: list[str]) -> dict[str, Any]:
    from app.services.editing_guides import guide_instruction
    from app.services.gemini_ai import _extract_json_block, _get_client, _log_usage

    if True:
        client = _get_client()
        resp = client.models.generate_content(
            model=settings.GEMINI_MODEL, contents=parts,
            config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0.3,
                                               system_instruction=guide_instruction() or None))
        _log_usage("edit_plan", resp)
        out = _clean(style, json.loads(_extract_json_block(resp.text or "")))
        out["skills_loaded"] = used
        return out


def titles_for(heard: str, style: str, instructions: str = "", n_images: int = 0) -> dict[str, list]:
    """Pick titles + key-word pops from exactly what is spoken in the finished edit."""
    from app.services.editing_guides import guide_instruction
    from app.services.gemini_ai import _extract_json_block, _get_client, _log_usage

    if not heard.strip():
        return {"titles": [], "keywords": []}
    prompt = (f"This is everything spoken in a finished {style} edit:\n\"\"\"{heard[:3000]}\"\"\"\n"
              "Pick motion-graphic text copied EXACTLY from it (same language and script):\n"
              '- titles: 1-3 strong lines, max 5 words each, with "when": start|middle|end\n'
              "- keywords: 2-5 punchy 1-3 word phrases to pop when spoken\n"
              + (f"- images: the user attached {n_images} photo(s) (index 0..{n_images - 1}). Following the user's "
                 "instructions, say when each photo should appear: the phrase (copied EXACTLY from the speech, in its "
                 "script) at which it pops in, e.g. when the speaker mentions the name/topic the user tied to it.\n"
                 if n_images else "")
              + (f"User's instructions: {instructions[:1500]}\n" if instructions else "")
              + 'Return JSON only: {"titles":[{"text":"...","when":"start"}],"keywords":["..."],"images":[{"ref":0,"phrase":"..."}]}')
    try:
        client = _get_client()
        resp = client.models.generate_content(
            model=settings.GEMINI_MODEL, contents=[prompt],
            config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0.3,
                                               system_instruction=guide_instruction() or None))
        _log_usage("edit_titles", resp)
        raw = json.loads(_extract_json_block(resp.text or ""))
    except Exception as exc:  # noqa: BLE001
        log_activity("quick", f"Titles skipped: {exc}", level="warning")
        return {"titles": [], "keywords": []}
    titles = [{"text": str(t.get("text", ""))[:60], "when": t.get("when") if t.get("when") in ("start", "middle", "end") else "start"}
              for t in raw.get("titles") or [] if isinstance(t, dict) and str(t.get("text", "")).strip()][:3]
    images = [{"ref": int(x.get("ref", 0)), "phrase": str(x.get("phrase", "")).strip()[:60]}
              for x in raw.get("images") or [] if isinstance(x, dict) and str(x.get("phrase", "")).strip()][:4]
    return {"titles": titles, "keywords": [str(k).strip()[:40] for k in raw.get("keywords") or [] if str(k).strip()][:5],
            "images": images}
