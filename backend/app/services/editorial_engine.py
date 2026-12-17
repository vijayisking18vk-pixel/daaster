"""DAASTER 3.0 Editorial Decision Engine & Three-Version Plan Generator."""

import json
import uuid
from typing import Any, Literal
from google.genai import types
from pydantic import BaseModel, Field

from app.core.config import settings
from app.core.database import get_db, log_activity
from app.services.gemini_ai import _extract_json_block, _get_client, _get_learned_editorial_context, _log_usage


class EditCut(BaseModel):
    source_in: float = Field(ge=0)
    source_out: float = Field(gt=0)
    timeline_start: float = Field(default=0.0, ge=0)
    timeline_end: float = Field(default=0.0, ge=0)
    cut_type: str = Field(default="dialogue_cut")
    zoom_instruction: str = Field(default="none")
    framing_mode: str = Field(default="fill")
    speed: float = Field(default=1.0, ge=0.5, le=1.5)
    reason: str = Field(default="Preserve complete spoken statement")


class EditTransition(BaseModel):
    at_cut_index: int = Field(ge=0)
    transition_type: str = Field(default="straight_cut")
    duration_sec: float = Field(default=0.0, ge=0.0, le=1.5)
    reason: str = Field(default="Clean editorial cut")


class SubtitlePlan(BaseModel):
    style_preset: str = Field(default="Classic White")
    font: str = Field(default="Arial")
    font_size: int = Field(default=58, ge=32, le=96)
    primary_color: str = Field(default="#FFFFFF")
    highlight_color: str = Field(default="#FACC15")
    animation: str = Field(default="word_highlight")
    margin_v: int = Field(default=280, ge=150, le=600)
    background_box: bool = Field(default=False)
    burn_subtitles: bool = Field(default=True)


class AudioPlan(BaseModel):
    use_music: bool = Field(default=True)
    music_style: str = Field(default="cinematic_orchestral")
    energy_level: str = Field(default="medium")
    tempo_range: str = Field(default="75-95 BPM")
    volume: float = Field(default=0.12, ge=0.0, le=0.35)
    ducking: bool = Field(default=True)
    fade_in_sec: float = Field(default=0.8, ge=0.0, le=3.0)
    fade_out_sec: float = Field(default=1.0, ge=0.0, le=3.0)
    original_audio_only: bool = Field(default=False)
    sound_design_note: str = Field(default="Preserve natural dialogue clarity")


class ColourPlan(BaseModel):
    preset: str = Field(default="cinematic_neutral")
    contrast: float = Field(default=1.06, ge=0.8, le=1.4)
    saturation: float = Field(default=1.04, ge=0.5, le=1.5)
    brightness: float = Field(default=0.0, ge=-0.2, le=0.2)
    gamma: float = Field(default=1.0, ge=0.7, le=1.3)
    vignette: bool = Field(default=True)
    film_grain: bool = Field(default=False)


class ReframingPlan(BaseModel):
    aspect_ratio: str = Field(default="9:16")
    crop_mode: str = Field(default="smart_subject")
    crop_x_ratio: float = Field(default=0.5, ge=0.0, le=1.0)


class VersionEditPlan(BaseModel):
    version: Literal["cinematic", "mass", "documentary"]
    duration: float = Field(gt=0)
    opening_strategy: str
    closing_strategy: str
    segments: list[dict[str, Any]] = Field(default_factory=list)
    cuts: list[EditCut] = Field(min_length=1)
    transitions: list[EditTransition] = Field(default_factory=list)
    subtitle_plan: SubtitlePlan
    audio_plan: AudioPlan
    colour_plan: ColourPlan
    reframing_plan: ReframingPlan
    editorial_explanation: str


class HighlightEditorialPlan(BaseModel):
    highlight_id: str
    source_start: float = Field(ge=0)
    source_end: float = Field(gt=0)
    recommended_duration: float = Field(gt=0)
    highlight_reason: str
    editorial_score: float = Field(ge=0, le=100)
    context_summary: str
    versions: list[VersionEditPlan] = Field(min_length=3, max_length=3)


def _compute_timeline(cuts: list[EditCut], transitions: list[EditTransition]) -> float:
    """Compute deterministic timeline_start / timeline_end for each cut."""
    trans_map = {t.at_cut_index: t for t in transitions}
    t_cursor = 0.0
    for idx, c in enumerate(cuts):
        dur = max(0.5, round(c.source_out - c.source_in, 2))
        overlap = 0.0
        if idx > 0 and idx in trans_map and trans_map[idx].transition_type in {"cross_dissolve", "dip_to_black"}:
            overlap = min(dur * 0.3, trans_map[idx].duration_sec)
        c.timeline_start = round(max(0.0, t_cursor - overlap), 2)
        c.timeline_end = round(c.timeline_start + dur, 2)
        t_cursor = c.timeline_end
    return round(t_cursor, 2)


def _build_deterministic_versions(
    source_start: float,
    source_end: float,
    segments: list[dict[str, Any]],
    scenes: list[dict[str, Any]],
    prefs: dict[str, Any],
    burn_subtitles: bool = False,
) -> list[VersionEditPlan]:
    """Build 3 genuinely distinct, source-derived edit plans (Cinematic, Mass, Documentary)."""
    in_range = [
        {"start": max(source_start, float(s["start"])), "end": min(source_end, float(s["end"])), "text": s.get("text", "")}
        for s in segments
        if float(s.get("end", 0)) > source_start and float(s.get("start", 0)) < source_end
    ]
    total_dur = max(1.0, round(source_end - source_start, 2))

    # Split points from actual segments or midpoints
    if len(in_range) >= 2:
        mid_idx = len(in_range) // 2
        split_t = round(in_range[mid_idx]["start"], 2)
        if split_t <= source_start + 1.0 or split_t >= source_end - 1.0:
            split_t = round(source_start + total_dur * 0.48, 2)
    else:
        split_t = round(source_start + total_dur * 0.48, 2)

    # Find an establishing/reaction scene outside [source_start, source_end] if available
    ext_scenes = [
        float(sc["timestamp"])
        for sc in scenes
        if (float(sc["timestamp"]) < source_start - 3.0 or float(sc["timestamp"]) > source_end + 3.0)
    ]

    # VERSION A: CINEMATIC (wide fit_blur establishing shot -> dip_to_black -> smart fill + 1.12x push-in)
    cin_cuts: list[EditCut] = []
    if ext_scenes:
        b_in = round(max(0.0, ext_scenes[0]), 2)
        cin_cuts.append(
            EditCut(source_in=b_in, source_out=round(b_in + 2.2, 2), cut_type="scene_cut", zoom_instruction="none", framing_mode="fit_blur", reason="Wide widescreen establishing shot before zooming into subject")
        )
    if total_dur >= 5.0:
        cin_cuts.append(EditCut(source_in=source_start, source_out=split_t, cut_type="opening_hook", zoom_instruction="none", framing_mode="fill", reason="Establish strong opening context"))
        cin_cuts.append(EditCut(source_in=split_t, source_out=source_end, cut_type="dialogue_cut", zoom_instruction="subtle_1.12", framing_mode="fill", reason="Cinematic push-in on emotional payoff"))
    else:
        cin_cuts.append(EditCut(source_in=source_start, source_out=source_end, cut_type="dialogue_cut", zoom_instruction="subtle_1.12", framing_mode="fill", reason="Preserve complete short moment"))

    cin_trans: list[EditTransition] = []
    for idx in range(1, len(cin_cuts)):
        t_type = "dip_to_black" if (idx == 1 and ext_scenes) else "cross_dissolve"
        cin_trans.append(
            EditTransition(at_cut_index=idx, transition_type=t_type, duration_sec=0.4, reason="Smooth cinematic narrative transition")
        )
    cin_dur = _compute_timeline(cin_cuts, cin_trans)
    ver_cinematic = VersionEditPlan(
        version="cinematic",
        duration=cin_dur,
        opening_strategy="Atmospheric establishing shot + dip-to-black into opening line",
        closing_strategy="Hold final spoken thought with smooth fade-out",
        segments=in_range,
        cuts=cin_cuts,
        transitions=cin_trans,
        subtitle_plan=SubtitlePlan(style_preset="Cinematic White", font="DM Sans", font_size=54, primary_color="#F5F3EF", highlight_color="#FF86BE", animation="word_highlight", burn_subtitles=burn_subtitles),
        audio_plan=AudioPlan(use_music=True, music_style="cinematic_orchestral", energy_level="medium", tempo_range="70-90 BPM", volume=0.14, ducking=True, original_audio_only=False, sound_design_note="Ducked cinematic underscore beneath dialogue"),
        colour_plan=ColourPlan(preset="warm_cinematic", contrast=1.10, saturation=1.10, brightness=0.01, gamma=1.02, vignette=True, film_grain=False),
        reframing_plan=ReframingPlan(aspect_ratio="9:16", crop_mode=prefs.get("preferred_crop_mode", "smart_subject"), crop_x_ratio=0.5),
        editorial_explanation="Cinematic storytelling with establishing cut, dip-to-black / cross-dissolve, 1.12x push-in, warm grade, and fade in/out.",
    )

    # VERSION B: MASS / HIGH-IMPACT (cold-open hook reorder from climax + zoomin/slideleft + 1.22x punch-in + 1.06x pace)
    mass_cuts: list[EditCut] = []
    valid_segs = [s for s in in_range if (s["end"] - s["start"]) >= 1.2]
    if len(valid_segs) >= 3:
        hook_seg = valid_segs[-1]
        mass_cuts.append(
            EditCut(
                source_in=round(hook_seg["start"], 2),
                source_out=round(hook_seg["end"], 2),
                cut_type="opening_hook",
                zoom_instruction="punch_1.22",
                framing_mode="fill",
                speed=1.0,
                reason="Cold-open with climax punchline to hook viewers immediately",
            )
        )
        for idx, s in enumerate(valid_segs[:-1][:3]):
            mass_cuts.append(
                EditCut(
                    source_in=round(s["start"], 2),
                    source_out=round(s["end"], 2),
                    cut_type="pause_removal",
                    zoom_instruction="punch_1.22" if idx % 2 == 1 else "none",
                    framing_mode="fill",
                    speed=1.06,
                    reason="Snappy 1.06x pacing with alternating 1.22x punch-in framing",
                )
            )
    elif len(valid_segs) == 2:
        mass_cuts = [
            EditCut(source_in=round(valid_segs[1]["start"], 2), source_out=round(valid_segs[1]["end"], 2), cut_type="opening_hook", zoom_instruction="punch_1.22", framing_mode="fill", speed=1.0, reason="Lead with punchline"),
            EditCut(source_in=round(valid_segs[0]["start"], 2), source_out=round(valid_segs[0]["end"], 2), cut_type="reaction_cut", zoom_instruction="none", framing_mode="fill", speed=1.06, reason="Jump cut to setup"),
        ]
    else:
        mass_cuts = [
            EditCut(source_in=split_t, source_out=source_end, cut_type="opening_hook", zoom_instruction="punch_1.22", framing_mode="fill", speed=1.0, reason="Lead with payoff"),
            EditCut(source_in=source_start, source_out=split_t, cut_type="reaction_cut", zoom_instruction="none", framing_mode="fill", speed=1.06, reason="Cut back to buildup"),
        ] if total_dur >= 5.0 else [EditCut(source_in=source_start, source_out=source_end, cut_type="opening_hook", zoom_instruction="punch_1.22", framing_mode="fill", speed=1.0, reason="Direct punch-in")]

    mass_trans = [
        EditTransition(
            at_cut_index=i,
            transition_type="zoomin" if i == 1 else ("slideleft" if i == 2 else "straight_cut"),
            duration_sec=0.25 if i in (1, 2) else 0.0,
            reason="Dynamic FrameFlow-style transition for high-impact pacing",
        )
        for i in range(1, len(mass_cuts))
    ]
    mass_dur = _compute_timeline(mass_cuts, mass_trans)
    ver_mass = VersionEditPlan(
        version="mass",
        duration=mass_dur,
        opening_strategy="Cold-open climax hook reordered to 0.0s with 1.22x punch-in",
        closing_strategy="High-impact hard cut ending",
        segments=in_range,
        cuts=mass_cuts,
        transitions=mass_trans,
        subtitle_plan=SubtitlePlan(style_preset="Bold Yellow", font="Montserrat", font_size=64, primary_color="#FFFFFF", highlight_color="#FACC15", animation="word_highlight", burn_subtitles=burn_subtitles),
        audio_plan=AudioPlan(use_music=True, music_style="high_energy_percussion", energy_level="high", tempo_range="110-130 BPM", volume=0.16, ducking=True, original_audio_only=False, sound_design_note="Punchy rhythmic bed ducked cleanly under speech"),
        colour_plan=ColourPlan(preset="dark_contrast", contrast=1.20, saturation=1.08, brightness=-0.02, gamma=0.95, vignette=False, film_grain=False),
        reframing_plan=ReframingPlan(aspect_ratio="9:16", crop_mode=prefs.get("preferred_crop_mode", "smart_subject"), crop_x_ratio=0.5),
        editorial_explanation="Reorders the climax line first as a cold-open hook, applies hard jump cuts, alternates 1.22x punch-in zooms, and uses high-contrast colour.",
    )

    # VERSION C: NATURAL / DOCUMENTARY (untrimmed widescreen fit_blur atmosphere, original audio only)
    doc_cuts = [
        EditCut(source_in=source_start, source_out=source_end, cut_type="scene_cut", zoom_instruction="none", framing_mode="fit_blur", reason="Preserve full archival widescreen framing and natural pauses without cropping")
    ]
    doc_dur = _compute_timeline(doc_cuts, [])
    ver_doc = VersionEditPlan(
        version="documentary",
        duration=doc_dur,
        opening_strategy="Natural archival entry preserving ambient room tone",
        closing_strategy="Uninterrupted natural conclusion",
        segments=in_range,
        cuts=doc_cuts,
        transitions=[],
        subtitle_plan=SubtitlePlan(style_preset="Documentary", font="Roboto Condensed", font_size=50, primary_color="#FFFFFF", highlight_color="#93C5FD", animation="sentence", background_box=True, burn_subtitles=burn_subtitles),
        audio_plan=AudioPlan(use_music=False, music_style="minimal", energy_level="low", tempo_range="none", volume=0.0, ducking=False, original_audio_only=True, sound_design_note="Original archival audio only"),
        colour_plan=ColourPlan(preset="natural_documentary", contrast=1.02, saturation=1.0, brightness=0.0, gamma=1.0, vignette=False, film_grain=True),
        reframing_plan=ReframingPlan(aspect_ratio="9:16", crop_mode=prefs.get("preferred_crop_mode", "smart_subject"), crop_x_ratio=0.5),
        editorial_explanation="Preserves complete spoken rhythm, original audio without music, and restrained documentary colour.",
    )

    return [ver_cinematic, ver_mass, ver_doc]


def generate_three_version_plan(
    source_media_id: int,
    source_start: float,
    source_end: float,
    segments: list[dict[str, Any]],
    scenes: list[dict[str, Any]],
    video_duration: float,
    highlight_reason: str = "",
    editorial_score: float = 80.0,
    clip_candidate_id: int | None = None,
    video_path: str | None = None,
    burn_subtitles: bool = False,
    user_instructions: str = "",
) -> dict[str, Any]:
    """Generate and persist a 3-version HighlightEditorialPlan (cinematic, mass, documentary)."""
    with get_db() as conn:
        prefs = dict(conn.execute("SELECT * FROM user_preferences WHERE id = 1").fetchone())

    highlight_id = f"hl_{source_media_id}_{uuid.uuid4().hex[:8]}"
    in_range = [
        s for s in segments
        if float(s.get("end", 0)) > source_start and float(s.get("start", 0)) < source_end
    ]
    transcript_block = "\n".join(
        f"[{s['start']:.2f}s - {s['end']:.2f}s] {s['text']}" for s in in_range
    )
    learned_ctx = _get_learned_editorial_context()

    # Build deterministic baseline first, then ask Gemini to refine editorial strategies & cuts
    versions = _build_deterministic_versions(
        source_start, source_end, segments, scenes, prefs, burn_subtitles=burn_subtitles
    )

    if settings.GEMINI_API_KEY.strip() and (transcript_block.strip() or video_path):
        from app.services.editing_guides import guide_instruction, skill_bodies

        scene_summary = ", ".join(f"{float(sc['timestamp']):.1f}s" for sc in scenes[:12]) or "none"
        instr_line = f"\nSTRICT USER INSTRUCTIONS (obey first, add NOTHING unrequested): {user_instructions.strip()}\n" if user_instructions.strip() else ""
        editorial_kit, _ = skill_bodies("speech" if transcript_block.strip() else "smooth", user_instructions, include_motion=False)
        prompt = (
            f"You are an expert AI video editorial director planning 3 distinct short-form edits "
            f"for a Joseph Vijay highlight ({source_start:.2f}s to {source_end:.2f}s, total video {video_duration:.2f}s).\n"
            f"Detected scene changes across full video: {scene_summary}\n"
            f"{instr_line}"
            f"{learned_ctx}\n"
            + (f"Core editorial rules from installed skills:\n{editorial_kit[:6000]}\n\n" if editorial_kit else "")
            + f"Transcript:\n{transcript_block or '(No spoken transcript — inspect visual frames carefully)'}\n\n"
            "Return JSON with keys: highlight_reason, context_summary, "
            "cinematic_explanation, mass_explanation, documentary_explanation, "
            "cinematic_opening, mass_opening, documentary_opening, "
            "cinematic_cuts (array of {source_in, source_out, cut_type, zoom_instruction, reason}), "
            "mass_cuts (array of {source_in, source_out, cut_type, zoom_instruction, reason} — reorder hook first or jump-cut weak parts!). "
            "All source_in/source_out must be within [0, video_duration] and at least 1.5s long."
        )
        req_contents: list[Any] = [prompt]
        if video_path and video_duration > 0:
            try:
                from pathlib import Path as _P
                from app.services.video_ranking_service import _contact_sheet

                jpg = _contact_sheet(_P(video_path), float(video_duration))
                if jpg:
                    req_contents.append("Visual frames across the video (study subjects, action, camera framing):")
                    req_contents.append(types.Part.from_bytes(data=jpg, mime_type="image/jpeg"))
            except Exception:
                pass
        try:
            client = _get_client()
            resp = client.models.generate_content(
                model=settings.GEMINI_MODEL,
                contents=req_contents,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    temperature=0.25,
                ),
            )
            _log_usage("editorial_plan", resp)

            g_data = json.loads(_extract_json_block(resp.text or ""))
            highlight_reason = g_data.get("highlight_reason") or highlight_reason or "Meaningful complete moment"
            context_summary = g_data.get("context_summary") or f"Source segment {source_start:.1f}s–{source_end:.1f}s"
            for v in versions:
                exp_key = f"{v.version}_explanation"
                op_key = f"{v.version}_opening"
                if g_data.get(exp_key):
                    v.editorial_explanation = str(g_data[exp_key])
                if g_data.get(op_key):
                    v.opening_strategy = str(g_data[op_key])
                cuts_key = f"{v.version}_cuts"
                if isinstance(g_data.get(cuts_key), list) and len(g_data[cuts_key]) >= 2:
                    parsed_cuts: list[EditCut] = []
                    for item in g_data[cuts_key][:5]:
                        try:
                            s_i = max(0.0, float(item["source_in"]))
                            s_o = min(video_duration, float(item["source_out"]))
                            if s_o - s_i >= 1.5:
                                parsed_cuts.append(
                                    EditCut(
                                        source_in=round(s_i, 2),
                                        source_out=round(s_o, 2),
                                        cut_type=str(item.get("cut_type", "dialogue_cut")),
                                        zoom_instruction=str(item.get("zoom_instruction", "none")),
                                        reason=str(item.get("reason", "AI editorial cut")),
                                    )
                                )
                        except Exception:
                            continue
                    if len(parsed_cuts) >= 2:
                        for c_idx, pc in enumerate(parsed_cuts):
                            if v.version == "documentary":
                                pc.framing_mode = "fit_blur"
                            elif v.version == "cinematic":
                                pc.framing_mode = "fit_blur" if c_idx == 0 else "fill"
                            elif v.version == "mass":
                                pc.framing_mode = "fill"
                                pc.speed = 1.0 if c_idx == 0 else 1.06
                        v.cuts = parsed_cuts
                        v.transitions = [
                            EditTransition(
                                at_cut_index=idx,
                                transition_type=(
                                    ("dip_to_black" if idx == 1 else "cross_dissolve")
                                    if v.version == "cinematic"
                                    else ("zoomin" if idx == 1 else ("slideleft" if idx == 2 else "straight_cut"))
                                    if v.version == "mass"
                                    else "straight_cut"
                                ),
                                duration_sec=0.4 if v.version == "cinematic" else (0.25 if v.version == "mass" and idx in (1, 2) else 0.0),
                                reason="AI editorial transition",
                            )
                            for idx in range(1, len(parsed_cuts))
                        ]
                        v.duration = _compute_timeline(v.cuts, v.transitions)
        except Exception as exc:
            context_summary = f"Source segment {source_start:.1f}s–{source_end:.1f}s"
            log_activity("editorial", f"Gemini plan enrichment fallback used: {exc}", level="warning")
    else:
        context_summary = f"Source segment {source_start:.1f}s–{source_end:.1f}s"

    plan = HighlightEditorialPlan(
        highlight_id=highlight_id,
        source_start=round(source_start, 2),
        source_end=round(source_end, 2),
        recommended_duration=round(source_end - source_start, 2),
        highlight_reason=highlight_reason or "Complete spoken moment with clear narrative arc",
        editorial_score=round(editorial_score, 1),
        context_summary=context_summary,
        versions=versions,
    )

    with get_db() as conn:
        cur = conn.execute(
            """
            INSERT INTO editorial_plans (
                highlight_id, source_media_id, clip_candidate_id, source_start, source_end,
                recommended_duration, highlight_reason, editorial_score, context_summary, plan_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                plan.highlight_id,
                source_media_id,
                clip_candidate_id,
                plan.source_start,
                plan.source_end,
                plan.recommended_duration,
                plan.highlight_reason,
                plan.editorial_score,
                plan.context_summary,
                plan.model_dump_json(),
            ),
        )
        plan_id = cur.lastrowid
        saved_versions = []
        for v in plan.versions:
            v_cur = conn.execute(
                """
                INSERT INTO clip_versions (
                    editorial_plan_id, version_key, duration_seconds, opening_strategy, closing_strategy, version_plan_json, status
                ) VALUES (?, ?, ?, ?, ?, ?, 'planned')
                """,
                (
                    plan_id,
                    v.version,
                    v.duration,
                    v.opening_strategy,
                    v.closing_strategy,
                    v.model_dump_json(),
                ),
            )
            saved_versions.append({"id": v_cur.lastrowid, **v.model_dump(), "status": "planned", "generated_clip_id": None})

    log_activity("editorial", f"Created 3-version editorial plan {plan.highlight_id} for media {source_media_id}.")
    return {"id": plan_id, **plan.model_dump(), "clip_versions": saved_versions}
