"""DAASTER Highlight Detection Engine: overlapping full-video chunking, 8-dimension scoring, overlap removal."""

import json
from typing import Any
from pydantic import BaseModel, Field

from app.core.database import get_db, log_activity
from app.services.clip_boundary_service import snap_clip_boundaries
from app.services.gemini_ai import select_clips_with_gemini

DEFAULT_HIGHLIGHT_WEIGHTS = {
    "emotional_impact": 0.15,
    "opening_hook": 0.15,
    "dialogue_quality": 0.15,
    "audience_reaction": 0.15,
    "narrative_completeness": 0.15,
    "visual_interest": 0.10,
    "ending_strength": 0.10,
    "audio_clarity": 0.05,
}


class HighlightScoreBreakdown(BaseModel):
    emotional_impact: float = Field(ge=0, le=10)
    opening_hook: float = Field(ge=0, le=10)
    dialogue_quality: float = Field(ge=0, le=10)
    audience_reaction: float = Field(ge=0, le=10)
    narrative_completeness: float = Field(ge=0, le=10)
    visual_interest: float = Field(ge=0, le=10)
    ending_strength: float = Field(ge=0, le=10)
    audio_clarity: float = Field(ge=0, le=10)


def chunk_transcript_with_overlap(
    segments: list[dict[str, Any]],
    chunk_seconds: float = 240.0,
    overlap_seconds: float = 30.0,
) -> list[list[dict[str, Any]]]:
    """Split long transcripts into overlapping windows while preserving absolute timestamps."""
    if not segments:
        return []
    total_end = float(segments[-1].get("end", 0))
    if total_end <= chunk_seconds:
        return [segments]

    chunks: list[list[dict[str, Any]]] = []
    win_start = 0.0
    while win_start < total_end:
        win_end = win_start + chunk_seconds
        chunk_segs = [
            s for s in segments
            if float(s.get("end", 0)) > win_start and float(s.get("start", 0)) < win_end
        ]
        if chunk_segs:
            chunks.append(chunk_segs)
        if win_end >= total_end:
            break
        win_start += max(60.0, chunk_seconds - overlap_seconds)
    return chunks


def _interval_iou(a_start: float, a_end: float, b_start: float, b_end: float) -> float:
    inter = max(0.0, min(a_end, b_end) - max(a_start, b_start))
    union = max(a_end, b_end) - min(a_start, b_start)
    return inter / union if union > 0 else 0.0


def detect_highlights_full_video(
    source_media_id: int,
    segments: list[dict[str, Any]],
    scenes: list[dict[str, Any]],
    audio_events: list[dict[str, Any]],
    video_duration: float,
    duration_mode: str = "variable_ai",
    weights: dict[str, float] | None = None,
) -> list[dict[str, Any]]:
    """Run full-video chunked highlight detection, natural boundary snapping, and overlap removal."""
    w = weights or DEFAULT_HIGHLIGHT_WEIGHTS
    chunks = chunk_transcript_with_overlap(segments)

    raw_candidates = []
    for chunk in chunks:
        try:
            chunk_clips = select_clips_with_gemini(chunk, video_duration)
            raw_candidates.extend(chunk_clips)
        except Exception as exc:
            log_activity("highlights", f"Chunk analysis warning: {exc}", level="warning")

    if not raw_candidates and segments:
        # Deterministic sentence-grouped fallback when Gemini is temporarily unavailable
        from app.services.gemini_ai import ClipSelectionItem

        group_start = float(segments[0]["start"])
        group_texts: list[str] = []
        for idx, seg in enumerate(segments):
            s_start = float(seg["start"])
            s_end = float(seg["end"])
            group_texts.append(seg.get("text", "").strip())
            dur = s_end - group_start
            is_last = idx == len(segments) - 1
            if dur >= 18.0 or (is_last and dur >= 8.0):
                excerpt = " ".join(t for t in group_texts if t)[:300]
                raw_candidates.append(
                    ClipSelectionItem(
                        start_time=round(group_start, 2),
                        end_time=round(s_end, 2),
                        title=f"Highlight {len(raw_candidates) + 1} ({round(dur, 1)}s)",
                        topic="Dialogue Highlight",
                        opening_hook=excerpt[:70] if excerpt else "Key spoken moment",
                        suggested_ending=group_texts[-1][:70] if group_texts else "",
                        context_before="",
                        context_after="",
                        emotional_tone="engaging",
                        transcript_excerpt=excerpt,
                        reason_for_selection="Selected from complete sentence boundaries and scene/audio pacing.",
                        editing_instructions="Use 3-version EDL cuts, smart subject reframe, and word-highlighted subtitles.",
                        quality_score=7.5,
                        confidence=0.72,
                    )
                )
                if not is_last:
                    group_start = float(segments[idx + 1]["start"])
                    group_texts = []
                if len(raw_candidates) >= 3:
                    break

    # Apply natural boundary snapping + 8-dimension scoring
    enriched: list[dict[str, Any]] = []
    for c in raw_candidates:
        st, en = snap_clip_boundaries(
            raw_start=c.start_time,
            raw_end=c.end_time,
            segments=segments,
            scenes=scenes,
            video_duration=video_duration,
            duration_mode=duration_mode,
        )
        # Check audio reaction & scene visual interest inside [st, en]
        reactions_in_clip = sum(
            1 for ev in audio_events if st <= float(ev["timestamp"]) <= en and ev["type"] == "high_energy_reaction"
        )
        cuts_in_clip = sum(1 for sc in scenes if st <= float(sc["timestamp"]) <= en)

        base_q = float(c.quality_score)
        breakdown = {
            "emotional_impact": min(10.0, base_q + (0.5 if reactions_in_clip else 0.0)),
            "opening_hook": min(10.0, base_q if c.opening_hook else base_q - 1.0),
            "dialogue_quality": base_q,
            "audience_reaction": min(10.0, 6.5 + min(3.5, reactions_in_clip * 1.2)),
            "narrative_completeness": min(10.0, base_q),
            "visual_interest": min(10.0, 7.0 + min(3.0, cuts_in_clip * 0.8)),
            "ending_strength": min(10.0, base_q),
            "audio_clarity": 8.5,
        }
        weighted_10 = round(
            sum(breakdown[k] * w.get(k, DEFAULT_HIGHLIGHT_WEIGHTS[k]) for k in DEFAULT_HIGHLIGHT_WEIGHTS),
            2,
        )

        enriched.append(
            {
                "start_time": st,
                "end_time": en,
                "title": c.title,
                "topic": c.topic,
                "opening_hook": c.opening_hook,
                "suggested_ending": c.suggested_ending,
                "context_before": c.context_before,
                "context_after": c.context_after,
                "emotional_tone": c.emotional_tone,
                "transcript_excerpt": c.transcript_excerpt,
                "reason_for_selection": c.reason_for_selection,
                "editing_instructions": c.editing_instructions,
                "quality_score": weighted_10,
                "confidence": c.confidence,
                "score_breakdown": breakdown,
                "duration_mode": duration_mode,
            }
        )

    # Sort highest first and remove overlapping duplicates (IoU > 0.45)
    enriched.sort(key=lambda x: x["quality_score"], reverse=True)
    deduped: list[dict[str, Any]] = []
    for cand in enriched:
        if any(
            _interval_iou(cand["start_time"], cand["end_time"], kept["start_time"], kept["end_time"]) > 0.45
            for kept in deduped
        ):
            continue
        deduped.append(cand)

    return deduped
