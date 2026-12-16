"""Originality, duplicate detection (SHA-256, frame dHash, audio fingerprint, transcript similarity), and famous-clip matching."""

import hashlib
import json
import re
import subprocess
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any
import numpy as np

from app.core.database import get_db
from app.services.ffprobe import find_binary


def compute_sha256(file_path: str | Path) -> str:
    h = hashlib.sha256()
    with Path(file_path).open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def compute_frame_phashes(file_path: str | Path, num_frames: int = 6) -> list[str]:
    """Sample frames via FFmpeg (9x8 grayscale) and compute 64-bit dHash hex strings."""
    ffmpeg = find_binary("ffmpeg")
    if not ffmpeg:
        return []
    cmd = [
        ffmpeg,
        "-v",
        "error",
        "-i",
        str(file_path),
        "-vf",
        f"fps=0.5,scale=9:8,format=gray",
        "-vframes",
        str(num_frames),
        "-f",
        "rawvideo",
        "pipe:1",
    ]
    proc = subprocess.run(cmd, capture_output=True, check=False)
    if proc.returncode != 0 or not proc.stdout:
        return []

    frame_size = 9 * 8
    raw = proc.stdout
    hashes: list[str] = []
    for offset in range(0, len(raw) - frame_size + 1, frame_size):
        arr = np.frombuffer(raw[offset : offset + frame_size], dtype=np.uint8).reshape((8, 9))
        diff = arr[:, 1:] > arr[:, :-1]
        bits = "".join("1" if b else "0" for b in diff.flatten())
        hashes.append(f"{int(bits, 2):016x}")
    return hashes


def hamming_distance_hex(h1: str, h2: str) -> int:
    try:
        return bin(int(h1, 16) ^ int(h2, 16)).count("1")
    except ValueError:
        return 64


def compute_audio_fingerprint(file_path: str | Path) -> str:
    """Compute a lightweight spectral energy-band signature from 8kHz mono audio."""
    ffmpeg = find_binary("ffmpeg")
    if not ffmpeg:
        return ""
    cmd = [
        ffmpeg,
        "-v",
        "error",
        "-i",
        str(file_path),
        "-vn",
        "-acodec",
        "pcm_s16le",
        "-ar",
        "8000",
        "-ac",
        "1",
        "-t",
        "45",
        "-f",
        "s16le",
        "pipe:1",
    ]
    proc = subprocess.run(cmd, capture_output=True, check=False)
    if proc.returncode != 0 or len(proc.stdout) < 4000:
        return ""

    samples = np.frombuffer(proc.stdout, dtype=np.int16).astype(np.float32)
    win_size = 2048
    step = 2048
    bands = 6
    bits: list[str] = []
    prev_energies: np.ndarray | None = None

    for start in range(0, len(samples) - win_size + 1, step):
        seg = samples[start : start + win_size]
        spectrum = np.abs(np.fft.rfft(seg))
        splits = np.array_split(spectrum[:512], bands)
        energies = np.array([float(np.mean(s)) for s in splits])
        if prev_energies is not None:
            for i in range(bands):
                bits.append("1" if energies[i] > prev_energies[i] else "0")
        prev_energies = energies

    if not bits:
        return ""
    # Pack bits into hex
    bit_str = "".join(bits[:256]).ljust(256, "0")
    return f"{int(bit_str, 2):064x}"


def normalize_transcript_text(text: str) -> str:
    cleaned = re.sub(r"[^\w\s]", " ", (text or "").lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def transcript_similarity(t1: str, t2: str) -> float:
    n1 = normalize_transcript_text(t1)
    n2 = normalize_transcript_text(t2)
    if not n1 or not n2:
        return 0.0
    seq_ratio = SequenceMatcher(None, n1[:1500], n2[:1500]).ratio()
    w1 = set(n1.split())
    w2 = set(n2.split())
    jaccard = len(w1 & w2) / max(1, len(w1 | w2))
    return round(max(seq_ratio, jaccard), 3)


def check_known_famous_clips(
    title: str,
    url: str = "",
    transcript_text: str = "",
    audio_fp: str = "",
    frame_phashes: list[str] | None = None,
) -> tuple[bool, dict[str, Any] | None]:
    """Compare a candidate or source against the Known Famous Clips registry."""
    with get_db() as conn:
        rows = conn.execute("SELECT * FROM known_famous_clips").fetchall()

    norm_title = normalize_transcript_text(title)
    for row in rows:
        r = dict(row)
        if url and r["source_url"] and url.strip().rstrip("/") == r["source_url"].strip().rstrip("/"):
            return True, r
        if norm_title and r["title"] and SequenceMatcher(None, norm_title, normalize_transcript_text(r["title"])).ratio() >= 0.85:
            return True, r
        if transcript_text and r["transcript_fingerprint"]:
            if transcript_similarity(transcript_text, r["transcript_fingerprint"]) >= 0.72:
                return True, r
        if audio_fp and r["audio_fingerprint"]:
            if hamming_distance_hex(audio_fp, r["audio_fingerprint"]) <= 35:
                return True, r
        if frame_phashes and r["frame_phashes"]:
            try:
                ref_hashes = json.loads(r["frame_phashes"])
                matches = sum(
                    1
                    for fh in frame_phashes
                    if any(hamming_distance_hex(fh, rh) <= 10 for rh in ref_hashes)
                )
                if matches >= 2:
                    return True, r
            except Exception:
                pass
    return False, None


def evaluate_source_originality(
    file_path: str | Path,
    source_media_id: int | None = None,
    transcript_text: str = "",
    duration: float | None = None,
    resolution: str = "",
) -> dict[str, Any]:
    """Compute SHA-256, dHash, audio fingerprint, and compare against local archive."""
    sha256 = compute_sha256(file_path)
    phashes = compute_frame_phashes(file_path)
    audio_fp = compute_audio_fingerprint(file_path)
    norm_tr = normalize_transcript_text(transcript_text)

    with get_db() as conn:
        existing_fps = conn.execute(
            "SELECT * FROM video_fingerprints WHERE source_media_id != ?",
            (source_media_id or -1,),
        ).fetchall()

    status = "Previously unseen in local archive"
    originality_score = 80.0
    matched_source_id = None

    for row in existing_fps:
        if row["sha256"] == sha256:
            status = "Exact duplicate"
            originality_score = 0.0
            matched_source_id = row["source_media_id"]
            break

        visual_match = False
        if phashes and row["frame_phashes"]:
            try:
                other_phashes = json.loads(row["frame_phashes"])
                hits = sum(
                    1
                    for fh in phashes
                    if any(hamming_distance_hex(fh, oh) <= 10 for oh in other_phashes)
                )
                if hits >= 2:
                    visual_match = True
            except Exception:
                pass

        audio_match = False
        if audio_fp and row["audio_fingerprint"]:
            if hamming_distance_hex(audio_fp, row["audio_fingerprint"]) <= 40:
                audio_match = True

        text_sim = (
            transcript_similarity(norm_tr, row["transcript_fingerprint"])
            if norm_tr and row["transcript_fingerprint"]
            else 0.0
        )

        if (visual_match and audio_match) or text_sim >= 0.80:
            status = "Likely edited duplicate"
            originality_score = 15.0
            matched_source_id = row["source_media_id"]
            break
        elif visual_match or audio_match or text_sim >= 0.55:
            status = "Possible duplicate"
            originality_score = 35.0
            matched_source_id = row["source_media_id"]

    if not phashes and not audio_fp:
        status = "Insufficient evidence"
        originality_score = 50.0

    # Store fingerprint if source_media_id is provided
    if source_media_id is not None:
        with get_db() as conn:
            conn.execute(
                """
                INSERT INTO video_fingerprints (
                    source_media_id, sha256, frame_phashes, audio_fingerprint,
                    transcript_fingerprint, duration, resolution
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    source_media_id,
                    sha256,
                    json.dumps(phashes),
                    audio_fp,
                    norm_tr[:4000],
                    duration,
                    resolution,
                ),
            )

    return {
        "sha256": sha256,
        "frame_phashes": phashes,
        "audio_fingerprint": audio_fp,
        "originality_status": status,
        "originality_score": originality_score,
        "matched_source_media_id": matched_source_id,
        "note": "Local archive comparison only; does not guarantee global originality.",
    }
