"""Sound effects pass (rules: editing_guides/sfx-sound-design.md).

- Only moments that matter get a sound: drops, big flashes, some cuts. Quiet gaps are kept.
- Each sound's LOUDEST point lands on the exact impact frame (whooshes start early by design).
- Voice-safe: effects duck under speech; the voice/music track itself is untouched.
- Sounds come from sfx_library/<kind>/ (your CC0 files) when present, otherwise they are
  synthesised in code, so there are no licence questions.
"""

import subprocess
import wave
from pathlib import Path

import numpy as np

from app.core.config import PROJECT_ROOT
from app.services.ffprobe import find_binary

SR = 48000
LIBRARY = PROJECT_ROOT / "sfx_library"
KINDS = ("whoosh", "hit", "boom", "riser", "pop")
MIN_GAP = 0.25  # never more than one sound per 0.25 s
SFX_PEAK_DB = -17.0


def _env(n: int, attack: int, decay: float) -> np.ndarray:
    e = np.exp(-np.arange(n) / (decay * SR))
    if attack:
        e[:attack] *= np.linspace(0, 1, attack)
    return e


def _noise(n: int, rng) -> np.ndarray:
    return rng.standard_normal(n)


def _lowpass(x: np.ndarray, cutoff: float) -> np.ndarray:
    a = np.exp(-2 * np.pi * cutoff / SR)
    y = np.empty_like(x)
    acc = 0.0
    for i, v in enumerate(x):
        acc = (1 - a) * v + a * acc
        y[i] = acc
    return y


def _synth(kind: str, seed: int) -> tuple[np.ndarray, int]:
    """Return (mono samples, index of the peak)."""
    rng = np.random.default_rng(seed)
    if kind == "whoosh":  # airy swell that peaks at 70 % then dies quickly
        n = int(0.55 * SR)
        t = np.linspace(0, 1, n)
        env = np.where(t < 0.7, (t / 0.7) ** 2.5, np.exp(-(t - 0.7) * 18))
        x = _lowpass(_noise(n, rng), 1800 + 2500 * float(rng.random())) * env
        peak = int(0.7 * n)
    elif kind == "riser":
        n = int(1.2 * SR)
        t = np.linspace(0, 1, n)
        f = 200 + 1600 * t ** 2
        x = (np.sin(2 * np.pi * np.cumsum(f) / SR) * 0.3 + _lowpass(_noise(n, rng), 3000) * 0.7) * t ** 3
        x[int(0.97 * n):] *= np.linspace(1, 0, n - int(0.97 * n))
        peak = int(0.96 * n)
    elif kind == "boom":  # sub drop + noise crack
        n = int(1.4 * SR)
        t = np.arange(n) / SR
        f = 70 * np.exp(-t * 2.5) + 32
        x = np.sin(2 * np.pi * np.cumsum(f) / SR) * _env(n, 60, 0.45)
        x += _lowpass(_noise(n, rng), 2500) * _env(n, 10, 0.05) * 0.6
        peak = 200
    elif kind == "pop":
        n = int(0.12 * SR)
        t = np.arange(n) / SR
        x = np.sin(2 * np.pi * (900 - 4000 * t) * t) * _env(n, 30, 0.025)
        peak = 60
    else:  # hit: punchy transient with body
        n = int(0.6 * SR)
        t = np.arange(n) / SR
        x = np.sin(2 * np.pi * (110 * np.exp(-t * 6) + 50) * t) * _env(n, 20, 0.16)
        x += _lowpass(_noise(n, rng), 5000) * _env(n, 5, 0.03) * 0.8
        peak = int(np.argmax(np.abs(x[: int(0.05 * SR)])))
    x = x / (np.max(np.abs(x)) or 1.0)
    peak = int(np.argmax(np.abs(x)))  # the loudest sample is what lands on the frame
    return x.astype(np.float32), peak


def _from_library(kind: str, idx: int) -> tuple[np.ndarray, int] | None:
    folder = LIBRARY / kind
    files = sorted(p for p in folder.glob("*") if p.suffix.lower() in (".wav", ".mp3", ".ogg", ".flac")) if folder.exists() else []
    if not files:
        return None
    ffmpeg = find_binary("ffmpeg")
    raw = subprocess.run([ffmpeg, "-v", "error", "-i", str(files[idx % len(files)]), "-t", "3", "-ac", "1",
                          "-ar", str(SR), "-f", "f32le", "-"], capture_output=True, check=False).stdout
    x = np.frombuffer(raw, dtype=np.float32).copy()
    if not x.size:
        return None
    x /= np.max(np.abs(x)) or 1.0
    return x, int(np.argmax(np.abs(x)))  # its loudest moment is what lands on the frame


EL_PROMPTS = {
    "whoosh": ("fast cinematic whoosh swish transition, clean, no music", 1.0),
    "hit": ("punchy cinematic impact hit, tight low thump with crisp transient, no music", 1.0),
    "boom": ("huge cinematic trailer boom with deep sub bass tail, no music", 2.5),
    "riser": ("short tense cinematic riser building up, ends abruptly, no music", 2.0),
    "pop": ("soft subtle UI pop click for captions, clean, no music", 0.5),
}
EL_VARIANTS = 2


def ensure_elevenlabs_sfx() -> int:
    """With an ElevenLabs key, generate each sound once (2 variants per kind) into sfx_library/<kind>/.
    They are reused for every edit after that, so credits are spent only the first time."""
    import json
    import urllib.request

    from app.core.config import settings

    key = (settings.ELEVENLABS_API_KEY or "").strip()
    if not key:
        return 0
    made = 0
    for kind, (prompt, secs) in EL_PROMPTS.items():
        folder = LIBRARY / kind
        folder.mkdir(parents=True, exist_ok=True)
        for v in range(EL_VARIANTS):
            out = folder / f"elevenlabs_{v + 1}.mp3"
            if out.exists():
                continue
            req = urllib.request.Request(
                "https://api.elevenlabs.io/v1/sound-generation",
                data=json.dumps({"text": prompt, "duration_seconds": secs, "prompt_influence": 0.6}).encode(),
                headers={"xi-api-key": key, "Content-Type": "application/json"}, method="POST")
            try:
                with urllib.request.urlopen(req, timeout=60) as r:  # noqa: S310 - fixed ElevenLabs host
                    out.write_bytes(r.read())
                made += 1
            except Exception as exc:  # noqa: BLE001 - keep the built-in sounds
                from app.core.database import log_activity

                log_activity("quick", f"ElevenLabs SFX skipped ({kind}): {str(exc)[:120]}", level="warning")
                return made
    return made


def build_track(cues: list[dict], length: float, out_wav: Path) -> list[dict]:
    """Render all cues into one mono WAV. Returns the cue sheet actually used."""
    ensure_elevenlabs_sfx()
    track = np.zeros(int(length * SR) + SR, dtype=np.float32)
    gain = 10 ** (SFX_PEAK_DB / 20)
    used, last_t, counts = [], -9.0, {}
    for cue in sorted(cues, key=lambda c: c["t"]):
        t, kind = float(cue["t"]), cue["kind"]
        if t - last_t < MIN_GAP or not 0 <= t <= length:
            continue
        i = counts.get(kind, 0)
        counts[kind] = i + 1
        snd = _from_library(kind, i)
        source = ("elevenlabs/library" if snd else "synth")
        x, peak = snd or _synth(kind, seed=i * 7 + 3)  # 3 seeds rotate so repeats differ
        start = int(t * SR) - peak
        a, b = max(0, start), min(len(track), start + len(x))
        if b > a:
            track[a:b] += x[a - start: b - start] * gain * float(cue.get("gain", 1.0))
        used.append({"t": round(t, 3), "kind": kind, "source": source})
        last_t = t
    track = np.clip(track[: int(length * SR)], -1, 1)
    with wave.open(str(out_wav), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((track * 32767).astype(np.int16).tobytes())
    return used


def add_sfx(video: Path, cues: list[dict], length: float, voice_safe: bool = True) -> list[dict]:
    """Mix SFX under the existing audio (ducked while someone speaks). Video is copied untouched."""
    ffmpeg = find_binary("ffmpeg")
    wav = video.with_suffix(".sfx.wav")
    used = build_track(cues, length, wav)
    if not used:
        wav.unlink(missing_ok=True)
        return []
    tmp = video.with_suffix(".sfxmix.mp4")
    has_a = subprocess.run([find_binary("ffprobe") or "ffprobe", "-v", "error", "-select_streams", "a",
                            "-show_entries", "stream=index", "-of", "csv=p=0", str(video)],
                           capture_output=True, text=True, check=False).stdout.strip()
    if has_a:
        duck = ("[0:a]asplit=2[main][key];[1:a]aformat=channel_layouts=stereo[fx];"
                "[fx][key]sidechaincompress=threshold=0.03:ratio=6:attack=15:release=250[fxd];"
                if voice_safe else "[0:a]anull[main];[1:a]aformat=channel_layouts=stereo[fxd];")
        graph = duck + "[main][fxd]amix=inputs=2:duration=first:normalize=0,loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[a]"
    else:
        graph = "[1:a]aformat=channel_layouts=stereo,aresample=48000[a]"
    proc = subprocess.run([ffmpeg, "-v", "error", "-y", "-i", str(video), "-i", str(wav), "-filter_complex", graph,
                           "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "256k",
                           "-movflags", "+faststart", str(tmp)], capture_output=True, text=True, check=False)
    if proc.returncode != 0 or not tmp.exists():
        raise RuntimeError("Sound effects mix failed: " + (proc.stderr or "")[-300:])
    tmp.replace(video)
    return used  # the .sfx.wav stem is kept next to the video for editors
