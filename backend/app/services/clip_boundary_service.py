"""Natural clip boundary snapping using word timestamps, sentence punctuation, and scene cuts."""

from typing import Any

DURATION_RANGES: dict[str, tuple[float, float]] = {
    "variable_ai": (8.0, 60.0),
    "exact_30": (28.0, 32.0),
    "preferred_30": (27.0, 33.0),
    "20_30": (20.0, 30.0),
    "30_45": (30.0, 45.0),
    "custom": (8.0, 60.0),
}


def snap_clip_boundaries(
    raw_start: float,
    raw_end: float,
    segments: list[dict[str, Any]],
    scenes: list[dict[str, Any]],
    video_duration: float,
    duration_mode: str = "preferred_30",
) -> tuple[float, float]:
    """Snap clip start/end to natural sentence/word boundaries without cutting mid-word."""
    min_dur, max_dur = DURATION_RANGES.get(duration_mode, (27.0, 33.0))
    if video_duration > 0 and video_duration < min_dur:
        min_dur = max(3.0, video_duration * 0.5)

    # Flatten words if available
    all_words: list[dict[str, Any]] = []
    for seg in segments:
        words = seg.get("words") or []
        if words:
            all_words.extend(words)
        else:
            all_words.append(
                {
                    "word": seg.get("text", ""),
                    "start": float(seg.get("start", 0)),
                    "end": float(seg.get("end", 0)),
                }
            )

    if not all_words:
        st = max(0.0, raw_start)
        en = min(video_duration, raw_end) if video_duration > 0 else raw_end
        return round(st, 2), round(max(st + 1.0, en), 2)

    # Snap start to nearest sentence/segment/word start within +-3s
    snapped_start = raw_start
    best_dist = 999.0
    for seg in segments:
        s_t = float(seg.get("start", 0))
        d = abs(s_t - raw_start)
        if d <= 3.0 and d < best_dist:
            best_dist = d
            snapped_start = s_t

    # Snap end to nearest sentence-ending punctuation or segment end within [min_dur, max_dur]
    target_end = raw_end
    if target_end - snapped_start < min_dur:
        target_end = snapped_start + min_dur
    if target_end - snapped_start > max_dur:
        target_end = snapped_start + max_dur

    snapped_end = target_end
    best_end_dist = 999.0
    for w in all_words:
        w_end = float(w.get("end", 0))
        dur = w_end - snapped_start
        if min_dur <= dur <= max_dur:
            tok = str(w.get("word", "")).strip()
            is_sentence_end = tok.endswith((".", "!", "?", "।"))
            dist = abs(w_end - target_end) - (1.5 if is_sentence_end else 0.0)
            if dist < best_end_dist:
                best_end_dist = dist
                snapped_end = w_end

    # Snap within 0.6s to nearby scene cut if it avoids abrupt mid-cut
    for sc in scenes:
        ts = float(sc.get("timestamp", 0))
        if abs(ts - snapped_start) <= 0.6 and ts <= snapped_start:
            snapped_start = ts
        if abs(ts - snapped_end) <= 0.6 and (ts - snapped_start) >= min_dur:
            snapped_end = ts

    snapped_start = max(0.0, snapped_start)
    if video_duration > 0:
        snapped_end = min(video_duration, snapped_end)
    if snapped_end <= snapped_start:
        snapped_end = min(video_duration, snapped_start + min_dur) if video_duration > 0 else snapped_start + min_dur

    return round(snapped_start, 2), round(snapped_end, 2)
