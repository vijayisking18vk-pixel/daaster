"""Audio extraction (FFmpeg) and CPU INT8 speech transcription (Faster-Whisper)."""

import subprocess
import uuid
import wave
from pathlib import Path
from typing import Any
import numpy as np

from app.core.config import settings
from app.services.ffprobe import find_binary


def extract_audio_wav(video_path: str | Path, temp_dir: str | Path) -> Path:
    """Extract 16kHz mono PCM WAV from video using FFmpeg."""
    ffmpeg_bin = find_binary("ffmpeg")
    if not ffmpeg_bin:
        raise RuntimeError("FFmpeg is not installed or not found on PATH.")

    temp_root = Path(temp_dir)
    temp_root.mkdir(parents=True, exist_ok=True)
    wav_path = temp_root / f"audio_{uuid.uuid4().hex[:10]}.wav"

    cmd = [
        ffmpeg_bin,
        "-y",
        "-i",
        str(video_path),
        "-vn",
        "-acodec",
        "pcm_s16le",
        "-ar",
        "16000",
        "-ac",
        "1",
        str(wav_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0 or not wav_path.exists():
        wav_path.unlink(missing_ok=True)
        raise RuntimeError(
            f"FFmpeg audio extraction failed: {proc.stderr.strip()[:400]}"
        )
    return wav_path


def transcribe_video(video_path: str | Path, model_size: str | None = None) -> dict[str, Any]:
    """Extract audio and transcribe with Faster-Whisper (CPU, INT8)."""
    from faster_whisper import WhisperModel

    chosen_model = model_size or settings.TRANSCRIPTION_MODEL or "base"
    if chosen_model not in {"base", "small"}:
        chosen_model = "base"

    temp_dir = Path(settings.DAASTER_DATA_DIR).parent / "temp"
    wav_path = extract_audio_wav(video_path, temp_dir)

    try:
        with wave.open(str(wav_path), "rb") as wf:
            raw_frames = wf.readframes(wf.getnframes())
        audio_np = np.frombuffer(raw_frames, dtype=np.int16).astype(np.float32) / 32768.0

        model = WhisperModel(
            chosen_model,
            device=settings.TRANSCRIPTION_DEVICE,
            compute_type=settings.TRANSCRIPTION_COMPUTE_TYPE,
        )
        segments_iter, info = model.transcribe(
            audio_np,
            beam_size=5,
            word_timestamps=True,
            vad_filter=True,
        )

        segments: list[dict[str, Any]] = []
        full_parts: list[str] = []
        for seg in segments_iter:
            text = (seg.text or "").strip()
            if not text:
                continue
            words = []
            if getattr(seg, "words", None):
                for w in seg.words:
                    words.append(
                        {
                            "word": (w.word or "").strip(),
                            "start": round(float(w.start), 2),
                            "end": round(float(w.end), 2),
                        }
                    )
            segments.append(
                {
                    "start": round(float(seg.start), 2),
                    "end": round(float(seg.end), 2),
                    "text": text,
                    "words": words,
                }
            )
            full_parts.append(text)

        return {
            "language": getattr(info, "language", "unknown"),
            "model_used": chosen_model,
            "full_text": " ".join(full_parts),
            "segments": segments,
        }
    finally:
        wav_path.unlink(missing_ok=True)
