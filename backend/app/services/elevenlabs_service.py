"""ElevenLabs for the edit engine (key: ELEVENLABS_API_KEY in backend/.env).

- transcribe(): Scribe speech-to-text with word timestamps -> captions and Speech edits.
- video_to_music(): an original music bed composed to fit the finished edit (no licence questions).
- Sound effects live in sfx_service.ensure_elevenlabs_sfx().
Every call falls back to the local engine when the key is missing or the call fails.
"""

from __future__ import annotations

import math
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import httpx

from app.core.config import settings
from app.core.database import log_activity
from app.services.ffprobe import find_binary

API = "https://api.elevenlabs.io"


def key() -> str:
    return (settings.ELEVENLABS_API_KEY or "").strip()


def _audio_copy(src: Path, out: Path) -> Path:
    ffmpeg = find_binary("ffmpeg")
    subprocess.run([ffmpeg, "-v", "error", "-y", "-i", str(src), "-vn", "-ac", "1", "-ar", "16000",
                    "-b:a", "64k", str(out)], check=True, capture_output=True)
    return out


def transcribe(video: str | Path) -> dict[str, Any]:
    """Word-level transcript in the same shape as the local Faster-Whisper output."""
    with tempfile.TemporaryDirectory() as tmp:
        mp3 = _audio_copy(Path(video), Path(tmp) / "a.mp3")
        with mp3.open("rb") as fh:
            r = httpx.post(f"{API}/v1/speech-to-text", headers={"xi-api-key": key()},
                           data={"model_id": "scribe_v2", "timestamps_granularity": "word",
                                 "tag_audio_events": "false", "diarize": "true"},
                           files={"file": ("a.mp3", fh, "audio/mpeg")}, timeout=600)
    r.raise_for_status()
    d = r.json()
    words = [w for w in d.get("words", []) if w.get("type", "word") == "word" and str(w.get("text", "")).strip()]
    segments: list[dict[str, Any]] = []
    cur: list[dict] = []

    def flush() -> None:
        if cur:
            spk = [w.get("speaker") for w in cur if w.get("speaker")]
            segments.append({"start": round(cur[0]["start"], 2), "end": round(cur[-1]["end"], 2),
                             "text": " ".join(w["word"] for w in cur), "words": list(cur),
                             "speaker": max(set(spk), key=spk.count) if spk else None})
            cur.clear()

    for w in words:
        item = {"word": str(w["text"]).strip(), "start": round(float(w["start"]), 2), "end": round(float(w["end"]), 2),
                "speaker": w.get("speaker_id"),
                # Spec §3.1: keep how sure the recogniser was (logprob -> 0..1).
                "conf": round(math.exp(float(w["logprob"])), 3) if w.get("logprob") is not None else None}
        if cur and (item["start"] - cur[-1]["end"] > 0.7 or len(cur) >= 12 or item["speaker"] != cur[-1].get("speaker")):
            flush()
        cur.append(item)
        if item["word"][-1:] in ".?!।":
            flush()
    flush()
    return {"language": d.get("language_code", "unknown"), "model_used": "elevenlabs-scribe_v2",
            "full_text": d.get("text", ""), "segments": segments}


def video_to_music(video: Path, out_mp3: Path, description: str = "", tags: list[str] | None = None) -> Path:
    """Compose original music that follows the cuts and mood of the finished edit."""
    with video.open("rb") as fh:
        data: dict[str, Any] = {"description": description[:4000]} if description else {}
        files = [("videos", (video.name, fh, "video/mp4"))]
        for t in (tags or [])[:10]:
            files.append(("tags", (None, t)))  # type: ignore[arg-type]
        r = httpx.post(f"{API}/v1/music/video-to-music", headers={"xi-api-key": key()},
                       data=data, files=files, timeout=600)
    r.raise_for_status()
    out_mp3.write_bytes(r.content)
    return out_mp3


def text_to_speech(
    text: str,
    out_mp3: Path,
    voice_id: str = "21m00Tcm4TlvDq8ikWAM",
    model_id: str = "eleven_multilingual_v2",
) -> Path:
    """Generate multilingual voiceover audio (Tamil/English) using ELEVENLABS_API_KEY."""
    r = httpx.post(
        f"{API}/v1/text-to-speech/{voice_id}",
        headers={"xi-api-key": key(), "Content-Type": "application/json"},
        json={"text": text[:4000], "model_id": model_id},
        timeout=120,
    )
    r.raise_for_status()
    out_mp3.parent.mkdir(parents=True, exist_ok=True)
    out_mp3.write_bytes(r.content)
    return out_mp3


def safe(fn, *a, **k):
    """Run an ElevenLabs call; return None (and log) instead of failing the edit."""
    if not key():
        return None
    try:
        return fn(*a, **k)
    except Exception as exc:  # noqa: BLE001
        msg = str(exc)
        if isinstance(exc, httpx.HTTPStatusError):
            msg = f"{exc.response.status_code} {exc.response.text[:200]}"
        log_activity("quick", f"ElevenLabs {fn.__name__} skipped: {msg[:240]}", level="warning")
        return None
