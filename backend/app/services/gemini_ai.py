"""Google Gemini AI service using official google-genai SDK (Pydantic-validated, with retries & logging)."""

import json
import re
import time
from typing import Any
from fastapi import HTTPException
from google import genai
from google.genai import types
from pydantic import BaseModel, Field, ValidationError

from app.core.config import settings
from app.core.database import get_db, log_activity


def _get_learned_editorial_context() -> str:
    """Build editorial guidance from user_preferences and recent clip_feedback."""
    try:
        with get_db() as conn:
            prefs = conn.execute("SELECT * FROM user_preferences WHERE id = 1").fetchone()
            recent_fb = conn.execute(
                "SELECT rating_label, reason_category FROM clip_feedback ORDER BY id DESC LIMIT 8"
            ).fetchall()
        parts = []
        if prefs:
            parts.append(
                f"Learned user preferences: target duration ~{prefs['preferred_duration']}s, "
                f"preferred preset={prefs['preferred_preset']}, crop={prefs['preferred_crop_mode']}."
            )
        negatives = [
            f"{r['rating_label']} ({r['reason_category']})" if r["reason_category"] else r["rating_label"]
            for r in recent_fb
            if r["rating_label"] not in {"Excellent", "Good"}
        ]
        if negatives:
            parts.append("Avoid past issues flagged by user: " + ", ".join(negatives[:5]) + ".")
        from app.services.editing_guides import guide_instruction
        guide = guide_instruction()
        if guide:
            parts.append(guide)
        return "\n".join(parts)
    except Exception:
        return ""


class ClipSelectionItem(BaseModel):
    start_time: float = Field(ge=0)
    end_time: float = Field(gt=0)
    title: str = Field(min_length=1, max_length=200)
    topic: str = Field(min_length=1, max_length=120)
    opening_hook: str = Field(min_length=1, max_length=200)
    suggested_ending: str = Field(default="")
    context_before: str = Field(default="")
    context_after: str = Field(default="")
    emotional_tone: str = Field(default="inspiring")
    transcript_excerpt: str = Field(min_length=1)
    reason_for_selection: str = Field(min_length=1)
    editing_instructions: str = Field(default="Cinematic neutral grade, safe-zone animated subtitles.")
    quality_score: float = Field(ge=1, le=10)
    confidence: float = Field(ge=0, le=1)


class SocialMetadata(BaseModel):
    short_title: str
    factual_description: str
    engaging_caption: str
    hashtags: list[str]
    suggested_thumbnail_text: str


class GeminiDiscoveryAssessment(BaseModel):
    is_joseph_vijay: bool
    identity_confidence: float = Field(ge=0, le=1)
    classification: str
    duplicate_risk: str = Field(default="unknown")
    reasoning: str


def _get_client() -> genai.Client:
    api_key = settings.GEMINI_API_KEY.strip()
    if not api_key:
        raise HTTPException(
            status_code=400,
            detail="GEMINI_API_KEY is not configured in backend/.env.",
        )
    client = genai.Client(api_key=api_key)
    raw = client.models.generate_content

    def patient(*args, **kwargs):
        """Cascade across active Gemini models on 503/404/429 without stalling for a full minute."""
        import time

        _ = client  # keep the client alive while this call runs (it closes its connection when collected)
        req_model = kwargs.get("model") or settings.GEMINI_MODEL
        chain = [req_model]
        for fb in ("gemini-3.8-flash", "gemini-3.7-flash", "gemini-3.6-flash", "gemini-3.5-flash", "gemini-2.5-flash"):
            if fb not in chain:
                chain.append(fb)

        last_exc: Exception | None = None
        for m_idx, m_name in enumerate(chain):
            kw = {**kwargs, "model": m_name}
            for attempt in range(2):
                if attempt > 0:
                    time.sleep(1.5)
                try:
                    return raw(*args, **kw)
                except Exception as exc:  # noqa: BLE001
                    last_exc = exc
                    msg = str(exc)
                    transient = any(x in msg for x in ("503", "UNAVAILABLE", "429", "RESOURCE_EXHAUSTED", "overloaded", "500 INTERNAL"))
                    not_found = "404" in msg or "NOT_FOUND" in msg
                    if not_found:
                        log_activity("gemini", f"{m_name} unavailable (404), trying next model...", level="warning")
                        break
                    if not transient:
                        raise
                    if attempt == 1:
                        log_activity("gemini", f"{m_name} busy (503/429), failing over to next model...", level="warning")
        if last_exc is not None:
            raise last_exc
        raise RuntimeError("unreachable")

    client.models.generate_content = patient
    return client


def _extract_json_block(raw_text: str) -> str:
    text = (raw_text or "").strip()
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    if fence:
        return fence.group(1).strip()
    return text


def _log_usage(operation: str, response: Any) -> dict[str, int]:
    meta = getattr(response, "usage_metadata", None)
    prompt_tok = int(getattr(meta, "prompt_token_count", 0) or 0)
    out_tok = int(getattr(meta, "candidates_token_count", 0) or 0)
    total_tok = int(getattr(meta, "total_token_count", 0) or (prompt_tok + out_tok))
    log_activity(
        "gemini",
        f"{operation} ({settings.GEMINI_MODEL}): prompt={prompt_tok}, output={out_tok}, total={total_tok} tokens.",
    )
    return {"prompt_tokens": prompt_tok, "output_tokens": out_tok, "total_tokens": total_tok}


def test_gemini_connection() -> dict[str, Any]:
    """Verify GEMINI_API_KEY and GEMINI_MODEL connectivity."""
    client = _get_client()
    try:
        resp = client.models.generate_content(
            model=settings.GEMINI_MODEL,
            contents='Reply with valid JSON: {"status": "connected", "service": "DAASTER"}',
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                temperature=0.0,
            ),
        )
        usage = _log_usage("connection_test", resp)
        return {
            "ok": True,
            "model": settings.GEMINI_MODEL,
            "response": (resp.text or "").strip(),
            "usage": usage,
        }
    except Exception as exc:
        log_activity("gemini", f"Connection test failed: {exc}", level="error")
        raise HTTPException(
            status_code=502,
            detail=f"Gemini API connection failed: {exc}",
        ) from exc


def select_clips_with_gemini(
    segments: list[dict[str, Any]],
    video_duration: float,
    max_retries: int = 2,
) -> list[ClipSelectionItem]:
    """Analyse timestamped transcript with Gemini Flash and return Pydantic-validated clips."""
    if not segments:
        raise HTTPException(
            status_code=400,
            detail="Transcript has no spoken segments to analyse.",
        )

    client = _get_client()
    formatted_lines = [
        f"[{s['start']:.2f}s - {s['end']:.2f}s] {s['text']}" for s in segments
    ]
    transcript_block = "\n".join(formatted_lines)

    system_instruction = (
        "You are an expert cinematic short-form video editor selecting the strongest moments "
        "from actor Joseph Vijay (Thalapathy Vijay) interviews, speeches, and appearances.\n"
        "STRICT RULES:\n"
        "- NEVER invent dialogue or alter spoken words.\n"
        "- NEVER combine unrelated segments into a misleading narrative.\n"
        "- Every start_time and end_time MUST fall within [0, video_duration].\n"
        "- NEVER force every clip to 30 seconds! Choose duration according to the moment:\n"
        "  * Quick impact: 8-15s | Short highlight: 15-25s | Standard: 25-35s | Extended: 35-50s | Narrative: 50-60s.\n"
        "  * If the video is short, select the most complete natural thought within it.\n"
        "- Avoid incomplete sentences, mid-sentence cuts, or clips missing essential setup.\n"
        "- Return ONLY a valid JSON array of objects with keys: "
        "start_time, end_time, title, topic, opening_hook, suggested_ending, context_before, context_after, "
        "emotional_tone, transcript_excerpt, reason_for_selection, editing_instructions, quality_score (1-10), confidence (0-1)."
    )

    learned_ctx = _get_learned_editorial_context()
    user_prompt = (
        f"Video total duration: {video_duration:.2f} seconds.\n"
        f"{learned_ctx}\n\n"
        f"Transcript:\n{transcript_block}\n\n"
        "Select up to 3 strongest moments, ranked from highest quality_score to lowest."
    )

    last_error: Exception | None = None
    candidate_models = [settings.GEMINI_MODEL]
    for fb in ("gemini-3.8-flash", "gemini-3.7-flash", "gemini-3.6-flash", "gemini-3.5-flash", "gemini-2.5-flash"):
        if fb not in candidate_models:
            candidate_models.append(fb)

    for model_name in candidate_models:
        for attempt in range(max_retries + 1):
            try:
                prompt_text = user_prompt
                if attempt > 0 and last_error is not None:
                    prompt_text += f"\n\nPrevious response was invalid ({last_error}). Return strictly valid JSON array."

                resp = client.models.generate_content(
                    model=model_name,
                    contents=prompt_text,
                    config=types.GenerateContentConfig(
                        system_instruction=system_instruction,
                        response_mime_type="application/json",
                        temperature=0.2,
                    ),
                )
                _log_usage(f"select_clips[{model_name}]", resp)
                parsed = json.loads(_extract_json_block(resp.text or ""))
                if not isinstance(parsed, list):
                    raise ValueError("Expected JSON array from Gemini.")

                validated: list[ClipSelectionItem] = []
                for item in parsed:
                    clip = ClipSelectionItem.model_validate(item)
                    if clip.end_time <= clip.start_time:
                        continue
                    if clip.start_time < 0:
                        clip.start_time = 0.0
                    if video_duration > 0 and clip.end_time > video_duration:
                        clip.end_time = round(video_duration, 2)
                    if clip.end_time > clip.start_time:
                        validated.append(clip)

                validated.sort(key=lambda c: c.quality_score, reverse=True)
                return validated
            except (json.JSONDecodeError, ValidationError, ValueError) as exc:
                last_error = exc
                log_activity("gemini", f"select_clips malformed JSON (attempt {attempt + 1}): {exc}", level="warning")
            except Exception as exc:
                last_error = exc
                err_str = str(exc)
                if ("503" in err_str or "UNAVAILABLE" in err_str or "429" in err_str) and attempt < max_retries:
                    wait_s = 1.5 * (attempt + 1)
                    log_activity("gemini", f"{model_name} transient 503/429, retrying in {wait_s}s...", level="warning")
                    time.sleep(wait_s)
                    continue
                if "503" in err_str or "UNAVAILABLE" in err_str or "404" in err_str:
                    log_activity("gemini", f"{model_name} unavailable ({err_str[:120]}), trying next fallback model...", level="warning")
                    break
                log_activity("gemini", f"Gemini select_clips API error: {exc}", level="error")
                raise HTTPException(status_code=502, detail=f"Gemini API error: {exc}") from exc

    raise HTTPException(
        status_code=502,
        detail=f"Gemini API temporarily unavailable across models: {last_error}",
    )


def generate_social_metadata(
    title: str,
    transcript_excerpt: str,
    topic: str = "Cinema & Life",
) -> SocialMetadata:
    """Generate factual clip titles, descriptions, captions, and hashtags using Gemini."""
    api_key = settings.GEMINI_API_KEY.strip()
    if not api_key:
        return SocialMetadata(
            short_title=title[:80],
            factual_description=f"Archival clip: {title}.",
            engaging_caption=f"{title}\n\n\"{transcript_excerpt[:180]}\"",
            hashtags=["#ThalapathyVijay", "#JosephVijay", "#TamilCinema", "#DAASTER"],
            suggested_thumbnail_text=title[:40],
        )

    prompt = (
        "Generate factual social media metadata for a 30-second vertical clip of actor Joseph Vijay.\n"
        "Rules: Do not invent historical claims. Do not present commentary as a direct quote.\n"
        f"Title: {title}\nTopic: {topic}\nExact Spoken Excerpt: {transcript_excerpt}\n\n"
        "Return JSON with keys: short_title, factual_description, engaging_caption, "
        "hashtags (array of strings), suggested_thumbnail_text."
    )
    try:
        client = _get_client()
        resp = client.models.generate_content(
            model=settings.GEMINI_MODEL,
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                temperature=0.3,
            ),
        )
        _log_usage("social_metadata", resp)
        data = json.loads(_extract_json_block(resp.text or ""))
        return SocialMetadata.model_validate(data)
    except Exception as exc:
        log_activity("gemini", f"social_metadata fallback used: {exc}", level="warning")
        return SocialMetadata(
            short_title=title[:80],
            factual_description=f"Archival clip: {title}.",
            engaging_caption=f"{title}\n\n\"{transcript_excerpt[:180]}\"",
            hashtags=["#ThalapathyVijay", "#JosephVijay", "#TamilCinema", "#DAASTER"],
            suggested_thumbnail_text=title[:40],
        )


def assess_candidate_with_gemini(
    title: str,
    description: str,
    uploader: str,
    upload_date: str,
    allowed_classifications: list[str],
    fingerprint_summary: str = "",
) -> GeminiDiscoveryAssessment | None:
    """Use Gemini to classify ambiguous candidates and assess Joseph Vijay relevance & duplicate risk."""
    if not settings.GEMINI_API_KEY.strip():
        return None
    prompt = (
        "Assess whether this video metadata refers to Tamil film actor Joseph Vijay (Thalapathy Vijay), "
        "not Vijay Sethupathi, Vijay Deverakonda, Vijayraj, or unrelated Vijay TV shows.\n"
        f"Title: {title}\nUploader: {uploader}\nUpload Date: {upload_date}\n"
        f"Description: {description[:500]}\n"
        f"Fingerprint/Archive Context: {fingerprint_summary or 'Metadata only'}\n"
        f"Allowed classifications: {', '.join(allowed_classifications)}\n"
        "Return JSON with keys: is_joseph_vijay (bool), identity_confidence (0-1), "
        "classification (string), duplicate_risk (string), reasoning (string)."
    )
    try:
        client = _get_client()
        resp = client.models.generate_content(
            model=settings.GEMINI_MODEL,
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                temperature=0.1,
            ),
        )
        _log_usage("discovery_assessment", resp)
        data = json.loads(_extract_json_block(resp.text or ""))
        res = GeminiDiscoveryAssessment.model_validate(data)
        if res.classification not in allowed_classifications:
            res.classification = "Unclassified"
        return res
    except Exception as exc:
        log_activity("gemini", f"discovery_assessment skipped: {exc}", level="warning")
        return None
