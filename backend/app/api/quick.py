"""Quick Create: one-click beat-synced auto edit of an authorised source video."""

import json
import re
import threading
import uuid
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

from app.core.config import settings
from app.core.database import get_db, log_activity
from app.core.progress import set_progress
from app.services.quick_edit_service import FORMATS, auto_edit, mass_reel

router = APIRouter(prefix="/quick", tags=["quick"])
QUICK_DIR = Path(settings.DAASTER_OUTPUT_DIR) / "quick"
_NAME_RE = re.compile(r"^[A-Za-z0-9_\-]+\.mp4$")
JOBS_DIR = QUICK_DIR / "jobs"


class _JobStore(dict):
    """Job status kept on disk, so a server restart never leaves the page waiting forever."""

    def __init__(self) -> None:
        super().__init__()
        JOBS_DIR.mkdir(parents=True, exist_ok=True)
        import json

        for f in JOBS_DIR.glob("*.json"):
            try:
                job = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if job.get("status") == "running":  # this process died mid-job
                job = {"status": "failed", "error": "The server restarted while this was being made. Press the button again."}
                f.write_text(json.dumps(job), encoding="utf-8")
            super().__setitem__(f.stem, job)

    def __setitem__(self, key: str, value: dict) -> None:
        import json

        super().__setitem__(key, value)
        try:
            (JOBS_DIR / f"{key}.json").write_text(json.dumps(value, default=str), encoding="utf-8")
        except OSError:
            pass


_JOBS: dict[str, dict] = _JobStore()


class AutoEditRequest(BaseModel):
    target_seconds: float = Field(default=30, ge=5, le=180)
    format: str = Field(default="vertical", pattern="^(vertical|landscape|square)$")
    style: str = Field(default="mass", pattern="^(mass|smooth|speech)$")
    start_seconds: float = Field(default=0, ge=0)
    end_seconds: float | None = Field(default=None, gt=0)
    subtitles: bool = False
    music_id: int | None = None
    subtitle_font: str = "Arial"
    subtitle_color: str = "#FFFFFF"
    subtitle_highlight: str = "#FACC15"
    subtitle_karaoke: bool = False  # True = colour every word as it is spoken; default colours only key words
    subtitle_size: int = Field(default=58, ge=20, le=140)
    crop_x: float = Field(default=0.5, ge=0, le=1)
    sfx: bool = False
    ai_music: bool | None = None  # None = Gemini decides only if asked
    instructions: str = Field(default="", max_length=2000)
    history: list[dict] = Field(default_factory=list, max_length=12)
    ref_ids: list[str] = Field(default_factory=list, max_length=6)
    motion_graphics: str = Field(default="off", pattern="^(auto|rich|off)$")  # strictly optional: off by default
    follow_subject: bool = True
    reference_id: str | None = None
    keep_whole: bool = False
    client_id: int | None = None  # brand: lines, fonts, colours, logo, guidelines  # landscape clips kept whole with black bars (the user's reels do this)  # an analysed reference reel whose editing style is followed  # spec §5: the vertical crop follows the speaker (off = fixed crop_x)
    versions: bool = False  # spec §7: Cinematic, High-impact and Documentary from one shared highlight
    media_ids: list[int] = Field(default_factory=list, max_length=20)
    remove_original_audio: bool = False
    music_volume: float = Field(default=0.35, ge=0.0, le=1.5)


class DriveAutoEditRequest(AutoEditRequest):
    url: str
    permission_confirmed: bool = False
    file_ids: list[str] = Field(default_factory=list, max_length=100)
    max_videos: int = Field(default=8, ge=1, le=20)


def _load_sources_meta(ordered_ids: list[int]) -> list[dict]:
    sources_meta: list[dict] = []
    with get_db() as conn:
        for mid in ordered_ids:
            row = conn.execute("SELECT * FROM source_media WHERE id = ?", (mid,)).fetchone()
            if not row:
                raise HTTPException(status_code=404, detail=f"Video {mid} not found.")
            if not row["permission_confirmed"]:
                raise HTTPException(status_code=403, detail=f"Confirm you have rights to video {mid} first.")
            p = Path(row["file_path"])
            if not p.exists():
                raise HTTPException(status_code=404, detail=f"Video file {mid} is missing on disk.")
            sources_meta.append({
                "media_id": int(row["id"]),
                "src": p,
                "duration": float(row["duration_seconds"] or 0),
                "has_audio": bool(row["has_audio"]),
                "row": dict(row),
            })
    return sources_meta


def _run_auto_edit_pipeline(
    task_id: str,
    sources_meta: list[dict],
    payload: AutoEditRequest,
    name: str,
    extra_result: dict | None = None,
) -> None:
    media = sources_meta[0]["row"]
    src = sources_meta[0]["src"]
    media_id = sources_meta[0]["media_id"]

    from app.services.editing_guides import set_user_brief

    set_user_brief("")
    from app.services import client_service as cs

    client = cs.get(payload.client_id) if payload.client_id else None
    cs.set_current(client)
    if client:  # the client's typography and colours for captions
        c = client.get("colors") or {}
        payload = payload.model_copy(update={k: v for k, v in {
            "subtitle_font": client.get("tamil_font") or client.get("font") or None,
            "subtitle_color": c.get("text"), "subtitle_highlight": c.get("highlight")}.items() if v})
    from app.services.editing_guides import set_user_refs

    refs = [(REFS_DIR / f"{r}.jpg").read_bytes() for r in payload.ref_ids
            if _REF_RE.match(r) and (REFS_DIR / f"{r}.jpg").exists()]
    set_user_refs(refs)
    understood = None
    try:
        from app.services.studio_service import burn_subtitles, get_transcript, speech_edit

        if payload.instructions.strip():
            from app.services.instruction_service import interpret

            set_progress(task_id, "Reading your instructions", 4, "Gemini is reading what you asked for")
            cur = payload.model_dump(include={"style", "target_seconds", "format", "subtitles",
                                              "start_seconds", "end_seconds", "sfx"})
            try:
                plan = interpret(payload.instructions, cur, float(media["duration_seconds"] or 0), history=payload.history)
                payload = payload.model_copy(update=plan["changes"])
                set_user_brief(f"{payload.instructions.strip()}\n(Brief: {plan['brief']})"
                               + (f"\n({len(refs)} reference photos attached: match them.)" if refs else ""))
                understood = {"text": plan["understood"], "changes": plan["changes"]}
            except Exception as exc:  # noqa: BLE001 - spec §17: never edit while ignoring the user's instructions
                busy = any(x in str(exc) for x in ("503", "UNAVAILABLE", "429", "RESOURCE_EXHAUSTED"))
                raise RuntimeError(
                    ("Gemini is overloaded right now (tried 5 times over about a minute), so it couldn't read your "
                     "instructions. Nothing was edited - please press the button again in a minute.") if busy else
                    f"Gemini couldn't read your instructions ({str(exc)[:120]}). Nothing was edited.") from exc

        ref = None
        if payload.reference_id:
            from app.services import reference_service as refsvc
            from app.services.editing_guides import user_brief

            ref = refsvc.load(payload.reference_id) if _REF_RE.match(payload.reference_id) else None
            if ref:
                set_user_brief((user_brief() + "\n\n" if user_brief() else "") + refsvc.brief(ref))
        dur = float(media["duration_seconds"] or 0)
        total_dur = sum(s["duration"] for s in sources_meta)
        audio = any(s["has_audio"] for s in sources_meta)
        from app.services.edl import AudioPlan, build as build_edl, reset_warnings, snap_audio_window, take_warnings, warn

        reset_warnings()
        rs = min(payload.start_seconds, max(0.0, dur - 5))
        re_ = min(payload.end_seconds or dur, dur)
        if len(sources_meta) == 1:
            want = payload.target_seconds * 1.6
            if re_ - rs < want:
                mid = (rs + re_) / 2
                rs = max(0.0, mid - want / 2)
                re_ = min(dur, rs + want)
                rs = max(0.0, re_ - want)
        if total_dur < payload.target_seconds:
            raise RuntimeError(f"Selected video(s) total {total_dur:.0f}s, so they can't make a {payload.target_seconds:.0f}s edit.")
        if len(sources_meta) == 1 and re_ - rs < 5:
            raise RuntimeError("The time range is shorter than 5 seconds.")
        if payload.follow_subject and abs(payload.crop_x - 0.5) < 1e-6:
            payload = payload.model_copy(update={"crop_x": -1.0})  # -1 = follow the speaker
        from app.services import constraints as cons

        rules = cons.parse(payload.instructions)
        upd: dict = {}
        cons.enforce(rules, {}, upd)
        if upd:
            payload = payload.model_copy(update=upd)
        rs0, re0 = rs, re_
        shared: dict = {}

        def el_key() -> bool:
            from app.services import elevenlabs_service as _el

            return bool(_el.key())

        def render_version(variant: str | None, name: str) -> dict:
            rs, re_ = rs0, re0
            style = payload.style
            if variant:
                style = "speech" if (bool(media["has_audio"]) and _has_speech()) else (
                    "mass" if variant == "high_impact" else "smooth")
            out = QUICK_DIR / name
            music = None
            if payload.music_id:
                with get_db() as conn:
                    mrow = conn.execute("SELECT file_path FROM music_library WHERE id = ?", (payload.music_id,)).fetchone()
                if not mrow or not Path(mrow["file_path"]).exists():
                    raise RuntimeError("That music track is missing.")
                music = Path(mrow["file_path"])
            need_text = payload.subtitles or style == "speech" or (audio and not music)
            segments = get_transcript(media, task_id) if (need_text and len(sources_meta) == 1) else []
            from app.services.edit_planner import plan_edit, set_plan
            from app.services.ffprobe import find_binary
            from app.services.quick_edit_service import analyze_audio_dynamics

            audio_for_analysis = music or (src if (audio and not payload.remove_original_audio) else None)
            audio_map = None
            if audio_for_analysis:
                ffmpeg_bin = find_binary("ffmpeg")
                if ffmpeg_bin:
                    set_progress(task_id, "Studying audio highs & beats", 4, "Detecting tempo, drops and peak energy")
                    audio_map = analyze_audio_dynamics(
                        ffmpeg_bin,
                        audio_for_analysis,
                        180 if music else min(dur, 180),
                        0.0 if music else rs,
                    )

            set_progress(task_id, "Gemini is studying audio & skills to plan the edit", 6,
                         "Syncing cuts, transitions, colour, zoom and flashes to your audio highs & guides")
            spoken = " ".join(str(x.get("text", "")) for x in segments
                              if rs <= float(x.get("start", 0)) <= re_) if segments else ""
            eplan = plan_edit(
                style,
                payload.target_seconds,
                payload.format,
                transcript=spoken,
                video_path=src,
                video_duration=dur,
                want_motion_graphics=(payload.motion_graphics != "off"),
                audio_map=audio_map,
                audio_path=audio_for_analysis,
                audio_start=(0.0 if music else rs),
            )
            if variant:
                from app.services.edit_planner import VERSIONS

                eplan = {**eplan, **{k: v for k, v in VERSIONS[variant].items() if k not in ("label", "why")}}
                if variant == "documentary" or not el_key():
                    eplan["music"] = "none"
            if ref:
                if ref.get("pace") in ("slow", "medium", "fast"):
                    eplan["pace"] = ref["pace"]
                if ref.get("grade"):
                    eplan["grade"] = ref["grade"]
                tr = [t for t in ref.get("transitions") or [] if isinstance(t, str)]
                if tr:
                    eplan["transitions"] = tr
                eplan["reference"] = ref.get("summary", "")
            if payload.motion_graphics == "off":
                eplan.update(titles_off=True, pops=False)
            elif payload.motion_graphics == "rich":
                eplan.update(titles_off=False, pops=True)
            if payload.keep_whole:
                eplan["keep_whole"] = True
            cons.enforce(rules, eplan, {})
            set_plan(eplan)
            if style == "speech" and len(sources_meta) > 1:
                from app.services.studio_service import story_edit_multi

                info = story_edit_multi(sources_meta, out, payload.target_seconds, payload.format, task_id, music,
                                        payload.crop_x, remove_original_audio=payload.remove_original_audio,
                                        music_volume=payload.music_volume)
            elif style == "speech" and segments and len(sources_meta) == 1:
                from app.services.studio_service import story_edit

                info = story_edit(src, media, out, payload.target_seconds, payload.format, rs, re_, segments, task_id, music,
                                  payload.crop_x, variant=variant, shared=shared,
                                  remove_original_audio=payload.remove_original_audio,
                                  music_volume=payload.music_volume)
            elif style == "speech" and len(sources_meta) == 1:
                info = speech_edit(src, media, out, payload.target_seconds, payload.format, rs, re_, segments, task_id, music, payload.crop_x,
                                   remove_original_audio=payload.remove_original_audio,
                                   music_volume=payload.music_volume)
            else:
                tgt = payload.target_seconds
                win = None
                if len(sources_meta) == 1 and segments and audio and not music and not payload.remove_original_audio and payload.instructions.strip():
                    from app.services.studio_service import pick_window

                    if "window" not in shared:
                        set_progress(task_id, "Gemini is choosing the part you asked for", 30, "Whole sentences only")
                        shared["window"] = pick_window(segments, rs, re_, tgt)
                    win = shared["window"]
                win = win or (snap_audio_window(segments, rs, re_, tgt) if (len(sources_meta) == 1 and segments and audio and not music and not payload.remove_original_audio) else None)
                if win:
                    rs, tgt = win[0], win[1] - win[0] + (0.3 if style == "mass" else 0.0)
                elif len(sources_meta) == 1 and audio and not music and not payload.remove_original_audio:
                    warn("No run of whole sentences fits the requested length here, so the sound may start or end mid-sentence.")
                extra_src = [{"media_id": s["media_id"], "src": s["src"], "duration": s["duration"], "has_audio": s["has_audio"]} for s in sources_meta]
                if style == "mass":
                    info = mass_reel(src, dur, audio, out, payload.format, task_id, tgt, rs, re_, music, payload.crop_x,
                                     extra_sources=extra_src,
                                     remove_original_audio=payload.remove_original_audio,
                                     music_volume=payload.music_volume,
                                     audio_map=audio_map)
                else:
                    info = auto_edit(src, dur, audio, out, tgt, payload.format, task_id, rs, re_, music, payload.crop_x,
                                     extra_sources=extra_src,
                                     remove_original_audio=payload.remove_original_audio,
                                     music_volume=payload.music_volume,
                                     audio_map=audio_map)
            rep = info.get("reframe") or {}
            if rep.get("mode") == "follow speaker":
                if rep.get("low_confidence"):
                    warn(f"Couldn't see his face clearly in {rep['low_confidence']} of {len(rep['parts'])} parts, so those are centred - check the framing.")
                if rep.get("two_people"):
                    warn(f"Two people are in the shot in {rep['two_people']} parts; the crop follows the one it was already on - check nobody important is cut out.")
            try:
                edl = build_edl(style, dur, float(info["duration"]),
                                AudioPlan(**info.pop("edl_audio", {"mode": "cut_with_picture"})),
                                info.pop("edl_segments", []), segments)
                info["edl"] = edl.model_dump()
                if not edl.ok:
                    warn("The edit plan failed a check: " + "; ".join(c.detail for c in edl.checks if c.status == "FAIL"))
            except Exception as exc:  # noqa: BLE001
                warn(f"The edit plan couldn't be validated: {str(exc)[:160]}")
            info["subtitles"] = False
            segs = info.pop("edit_segments", None) or segments
            if payload.subtitles and info.get("audio_start") is None:
                info["subtitle_note"] = "Subtitles skipped: the music track replaces the speech in this style."
            elif payload.subtitles:
                set_progress(task_id, "Adding subtitles", 88, "Word-by-word captions")
                info["subtitles"] = burn_subtitles(
                    out, segs, info["audio_start"], float(info["duration"]), payload.format,
                    font=payload.subtitle_font, color=payload.subtitle_color,
                    highlight=payload.subtitle_highlight, size=payload.subtitle_size,
                    karaoke=payload.subtitle_karaoke,
                    keywords=(eplan.get("keywords") or []) if eplan.get("highlight_keywords", True) else [],
                )
                if info.get("edl"):
                    from app.services.edl import caption_checks

                    info["edl"]["checks"] += caption_checks(segs, float(info["audio_start"]), float(info["duration"]))
            a0 = info.get("audio_start")
            heard = " ".join(str(x.get("text", "")) for x in segs
                             if a0 is not None and a0 - 0.5 <= float(x.get("start", 0)) <= a0 + float(info["duration"]))
            typed = payload.instructions or ""

            def _norm(t: str) -> str:
                return "".join(ch for ch in t.lower() if ch.isalnum())

            mg = [t for t in (eplan.get("titles") or [])
                  if _norm(t["text"]) and (_norm(t["text"]) in _norm(heard) or _norm(t["text"]) in _norm(typed))]
            kws = list(eplan.get("keywords") or [])
            ref_paths = [REFS_DIR / f"{r}.jpg" for r in payload.ref_ids
                         if _REF_RE.match(r) and (REFS_DIR / f"{r}.jpg").exists()]
            img_cues: list = []
            if (payload.motion_graphics != "off" and heard.strip() and (not mg or payload.motion_graphics == "rich")) or (heard.strip() and ref_paths):
                from app.services.edit_planner import titles_for

                picked = shared.get("picked") or titles_for(heard, style, typed, len(ref_paths))
                if ref_paths and not picked.get("images") and "picked" not in shared:
                    again = titles_for(heard, style, typed, len(ref_paths))
                    if again.get("images"):
                        picked = {**picked, "images": again["images"]}
                shared["picked"] = picked
                if payload.motion_graphics != "off":
                    if not mg:
                        mg, kws = picked["titles"], picked["keywords"] or kws
                    elif payload.motion_graphics == "rich":
                        kws = list(dict.fromkeys([*kws, *(picked.get("keywords") or [])]))
                img_cues = picked.get("images", [])
                if ref_paths and not img_cues:
                    info["images_note"] = "Gemini didn't name a moment for your photo, so it wasn't added."
            eplan["keywords"] = kws
            vis_end = float(info.pop("content_end", None) or info["duration"])
            if eplan.get("keywords") and segs and a0 is not None and eplan.get("pops", True):
                from app.services.studio_service import find_phrase_times

                mg += find_phrase_times(segs, eplan["keywords"], float(a0), vis_end)
            if img_cues and segs and a0 is not None:
                from app.services.studio_service import burn_images, find_phrase_times

                placed = []
                for c in img_cues:
                    hit = find_phrase_times(segs, [c["phrase"]], float(a0), float(info["duration"]))
                    if hit and 0 <= c["ref"] < len(ref_paths):
                        placed.append({"path": ref_paths[c["ref"]], "at": hit[0]["at"], "phrase": c["phrase"]})
                if placed:
                    set_progress(task_id, "Motion graphics", 83, "Your photos on the moments you asked for")
                    info["images"] = burn_images(out, placed, float(info["duration"]), payload.format)
                    mg = [t for t in mg if all(abs(t.get("at", -9) - p["at"]) > 3.2 for p in placed)]
                    mg = [t for t in mg if t.get("kind") == "pop" or all(
                        not (0 <= p["at"] - {"start": 0.25, "middle": float(info["duration"]) * 0.5 - 1.2,
                                              "end": float(info["duration"]) - 3.4}[t.get("when", "start")] <= 3.0) for p in placed)]
                else:
                    info["images_note"] = "Couldn't find the moment for your photo in the speech that was used."
            if eplan.get("titles_off"):
                mg = []
            if mg:
                from app.services.studio_service import burn_titles

                set_progress(task_id, "Motion graphics", 84, "Animated titles and key-word pops")
                mg = [t for t in mg if t.get("kind") != "pop" or float(t.get("at", 0)) + 1.0 <= vis_end]
                info["titles"] = burn_titles(out, mg, vis_end, payload.format,
                                             payload.subtitle_font)
            if client and not eplan.get("titles_off"):
                from app.services.studio_service import burn_end_card

                set_progress(task_id, "Motion graphics", 85, f"{client['name']}'s closing card")
                info["end_card"] = burn_end_card(out, vis_end, payload.format)
                info["client"] = client["name"]
            from app.services import elevenlabs_service as el

            want_music = payload.ai_music if payload.ai_music is not None else (eplan.get("music") == "compose" and not music)
            if want_music and el.key():
                set_progress(task_id, "ElevenLabs is composing music for your edit", 85, "Original score that follows the cuts")
                bed = el.safe(el.video_to_music, out, out.with_suffix(".music.mp3"),
                              (eplan.get("music_prompt") or f"Music for a {style} edit.")
                              + (f" User asked: {payload.instructions}" if payload.instructions else ""),
                              eplan.get("music_tags") or None)
                if bed:
                    _mix_music(out, bed, eplan.get("music_level") or (0.12 if style == "speech" else 0.6))
                    info["ai_music"] = True
                else:
                    info["ai_music_note"] = "ElevenLabs music failed, so the edit keeps its own sound."
            cues = info.pop("cues", [])
            if eplan.get("sfx") == "light":
                cues = [c for c in cues if c.get("kind") in ("hit", "boom", "riser")] or cues[:3]
            if payload.sfx and cues and eplan.get("sfx") != "none":
                from app.services.sfx_service import add_sfx

                set_progress(task_id, "Sound effects", 92, "Hits on flashes, whooshes on cuts, ducked under voice")
                info["sfx"] = add_sfx(out, cues, float(info["duration"]), voice_safe=style == "speech")
            if understood:
                info["understood"] = understood
            info["requested"] = {"seconds": payload.target_seconds, "from": rs, "to": re_}
            info["instructions"] = payload.instructions
            set_progress(task_id, "Checking the finished video", 97, "Length, size, black frames, sound, captions")
            from app.services.qc_service import inspect

            mk = media.keys()
            info["qc"] = inspect(out, fmt=payload.format, planned=float(info["duration"]), requested=payload.target_seconds,
                                 source_w=int(media["width"] or 0) if "width" in mk else 0,
                                 source_h=int(media["height"] or 0) if "height" in mk else 0,
                                 subtitles_wanted=payload.subtitles, subtitles_burned=bool(info.get("subtitles")),
                                 has_speech_audio=audio)
            coh = info.get("coherence") or {}
            if coh:
                from app.services.edl import Check

                sc = coh.get("score")
                st = "PASS" if coh.get("ok") else "WARN"
                det = (f"Gemini read the finished words as one story: {sc:.0f}/10" if sc is not None else coh.get("problem", ""))
                if coh.get("problem") and not coh.get("ok"):
                    det += f" - {coh['problem']}"
                if coh.get("context_lines_added"):
                    det += f"; {coh['context_lines_added']} earlier line(s) added so 'this/that/so' make sense"
                if coh.get("retried"):
                    det += "; lines were re-picked once to fix the flow"
                info["qc"]["checks"].append(Check(name="Makes sense on its own", status=st, detail=det).model_dump())
                if st == "WARN":
                    if info["qc"]["status"] == "PASS":
                        info["qc"]["status"] = "WARN"
                    warn("The story may be hard to follow: " + (coh.get("problem") or "check it"))
            if rules:
                from app.services.shot_service import track_faces

                src_track = (track_faces(src, dur, int(media["width"] or 0), int(media["height"] or 0))
                             if "both_visible" in rules else None)
                rc = cons.verify(rules, info, out, music_used=bool(info.get("ai_music") or music),
                                 segments=segs, source_track=src_track)
                info["qc"]["checks"] += rc
                info["constraints"] = [cons.RULES[r][0] for r in rules]
                for c in rc:
                    if c["status"] == "FAIL":
                        info["qc"]["status"] = "FAIL"
                    elif c["status"] == "WARN" and info["qc"]["status"] == "PASS":
                        info["qc"]["status"] = "WARN"
                    if c["status"] != "PASS":
                        warn(f"{c['name']}: {c['detail']}")
            if info["qc"]["status"] == "FAIL":
                warn("The finished video failed a quality check - see the report below before using it.")
            info["warnings"] = take_warnings()
            return info

        def _has_speech() -> bool:
            return bool(get_transcript(media, task_id))

        variants = ["cinematic", "high_impact", "documentary"] if payload.versions else [None]
        results = []
        for k, v in enumerate(variants):
            vname = name if v is None else name.replace(".mp4", f"_{v}.mp4")
            if v:
                from app.services.edit_planner import VERSIONS

                set_progress(task_id, f"Version {k + 1} of 3: {VERSIONS[v]['label']}", 5 + k * 30, VERSIONS[v]["why"])
                reset_warnings()
            one = render_version(v, vname)
            if v:
                one = {**one, "variant": v, "label": VERSIONS[v]["label"], "why": VERSIONS[v]["why"]}
            results.append({"file": vname, **one})
        info = dict(results[0])
        if payload.versions:
            info["versions"] = results
        from app.services.export_dir import move_in

        for r in results:
            for f in (QUICK_DIR / r["file"], (QUICK_DIR / r["file"]).with_suffix(".ass")):
                if f.exists():
                    move_in(f)
        final_name = info.pop("file")
        if extra_result:
            info.update(extra_result)
        info["media_ids"] = [s["media_id"] for s in sources_meta]
        _JOBS[task_id] = {"status": "done", "file": final_name, **info}
        set_progress(task_id, "Done", 100, "Your clip is ready", status="completed")
        log_activity("quick", f"Quick Create made {final_name} from media {[s['media_id'] for s in sources_meta]}"
                     + (" (3 versions)." if payload.versions else "."))
    except Exception as exc:  # noqa: BLE001
        _JOBS[task_id] = {"status": "failed", "error": str(exc)}
        set_progress(task_id, "Failed", 100, str(exc)[:200], status="failed")


@router.post("/drive/auto-edit")
def start_drive_auto_edit(payload: DriveAutoEditRequest):
    """Analyze an entire shared Google Drive folder (or single Drive file), download needed videos, and edit them with Gemini AI."""
    from app.services.drive_import_service import import_drive, is_drive_url, list_drive, rank_thumbnails

    if not is_drive_url(payload.url):
        raise HTTPException(status_code=400, detail="That doesn't look like a Google Drive folder or file link.")
    if not payload.permission_confirmed:
        raise HTTPException(status_code=403, detail="Confirm these Drive videos are yours (or you have rights to edit them).")

    task_id = f"driveedit-{uuid.uuid4().hex[:10]}"
    name = f"quick_drive_{datetime.now().strftime('%Y%m%d_%H%M%S')}.mp4"
    _JOBS[task_id] = {"status": "running", "file": name}
    set_progress(task_id, "Analyzing Drive folder", 3, "Listing videos in Drive link")

    def work() -> None:
        try:
            files = list_drive(payload.url)
            if not files:
                raise RuntimeError("No video files found in that Drive link (set Share -> General access -> 'Anyone with the link').")

            if payload.file_ids:
                want_set = set(payload.file_ids)
                chosen = [f for f in files if f["id"] in want_set]
                if not chosen:
                    chosen = files[:payload.max_videos]
            elif len(files) > 1:
                set_progress(task_id, f"Gemini is analyzing {len(files)} Drive videos", 8, "Ranking every clip in folder against your edit brief")
                try:
                    ranked = rank_thumbnails(files, payload.instructions.strip())
                    chosen = ranked[:payload.max_videos]
                except Exception as exc:  # noqa: BLE001
                    log_activity("quick", f"Drive folder Gemini rank fallback: {exc}", level="warning")
                    chosen = files[:payload.max_videos]
            else:
                chosen = files

            resolved_ids: list[int] = []
            to_download_ids: list[str] = []
            for f in chosen:
                if f.get("already_downloaded") and f.get("media_id"):
                    resolved_ids.append(int(f["media_id"]))
                else:
                    to_download_ids.append(f["id"])

            if to_download_ids:
                dl_ids = import_drive(
                    payload.url,
                    progress=lambda n, t, msg: set_progress(
                        task_id,
                        "Downloading analyzed Drive clips",
                        15 + int(20 * (n / max(1, t))),
                        f"{min(int(n) + 1, t)}/{t} - {msg}",
                    ),
                    only_ids=to_download_ids,
                )
                for mid in dl_ids:
                    if mid not in resolved_ids:
                        resolved_ids.append(mid)

            if not resolved_ids:
                raise RuntimeError("No Drive videos could be loaded into the library for editing.")

            sources_meta = _load_sources_meta(resolved_ids)
            edit_req = AutoEditRequest(**payload.model_dump(include=set(AutoEditRequest.model_fields.keys())))
            extra = {
                "drive_analyzed_count": len(files),
                "drive_selected_files": [f["name"] for f in chosen],
            }
            _run_auto_edit_pipeline(task_id, sources_meta, edit_req, name, extra_result=extra)
        except Exception as exc:  # noqa: BLE001
            _JOBS[task_id] = {"status": "failed", "error": str(exc)}
            set_progress(task_id, "Failed", 100, str(exc)[:200], status="failed")

    threading.Thread(target=work, daemon=True).start()
    return {"task_id": task_id, "formats": list(FORMATS)}


@router.post("/{media_id}/auto-edit")
def start_auto_edit(media_id: int, payload: AutoEditRequest):
    ordered_ids = [int(x) for x in payload.media_ids if int(x) > 0]
    if media_id not in ordered_ids:
        ordered_ids = [media_id, *ordered_ids]
    sources_meta = _load_sources_meta(ordered_ids)

    task_id = f"quick-{uuid.uuid4().hex[:10]}"
    name = f"quick_{media_id}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.mp4"
    _JOBS[task_id] = {"status": "running", "file": name}
    set_progress(task_id, "Starting", 2, "Preparing your video")

    threading.Thread(
        target=_run_auto_edit_pipeline,
        args=(task_id, sources_meta, payload, name),
        daemon=True,
    ).start()
    return {"task_id": task_id, "formats": list(FORMATS)}


@router.get("/jobs/{task_id}")
def job_status(task_id: str):
    job = _JOBS.get(task_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    return job


class TranscriptEdit(BaseModel):
    i: int
    text: str


class TranscriptEdits(BaseModel):
    edits: list[TranscriptEdit] = []
    approve: list[int] = []  # lines that are right as they are


@router.get("/{media_id}/transcript")
def read_transcript(media_id: int) -> dict:
    """The saved captions with the words a person should check (spec §3.1)."""
    import json

    from app.services.studio_service import flag_words

    with get_db() as conn:
        row = conn.execute("SELECT id, language, model_used, segments_json FROM transcripts WHERE source_media_id = ? "
                           "ORDER BY id DESC LIMIT 1", (media_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="No captions yet - make an edit with subtitles or Speech style first.")
    segs = flag_words(json.loads(row["segments_json"]))
    return {"language": row["language"], "model": row["model_used"], "segments": segs,
            "needs_review": sum(1 for x in segs if x.get("needs_review")),
            "words_flagged": sum(int(x.get("needs_review") or 0) for x in segs)}


@router.put("/{media_id}/transcript")
def save_transcript(media_id: int, body: TranscriptEdits) -> dict:
    """Save the person's corrections. Their words win over the recogniser and Gemini."""
    import json

    from app.services.studio_service import flag_words, retext

    with get_db() as conn:
        row = conn.execute("SELECT id, segments_json FROM transcripts WHERE source_media_id = ? ORDER BY id DESC LIMIT 1",
                           (media_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="No captions to edit.")
        segs = json.loads(row["segments_json"])
        for e in body.edits:
            if 0 <= e.i < len(segs) and e.text.strip():
                if e.text.strip() != segs[e.i]["text"]:
                    segs[e.i] = retext(segs[e.i], e.text.strip(), by="you")
                segs[e.i]["reviewed"] = True
        for i in body.approve:
            if 0 <= i < len(segs):
                segs[i]["reviewed"] = True
        segs = flag_words(segs)
        conn.execute("UPDATE transcripts SET segments_json = ?, full_text = ? WHERE id = ?",
                     (json.dumps(segs, ensure_ascii=False), " ".join(x["text"] for x in segs), row["id"]))
    return {"saved": len(body.edits) + len(body.approve), "needs_review": sum(1 for x in segs if x.get("needs_review"))}


class Feedback(BaseModel):
    file: str
    verdict: str = Field(pattern="^(keep|reject)$")
    tags: list[str] = []
    note: str = Field(default="", max_length=500)
    settings: dict = {}


@router.post("/feedback")
def give_feedback(body: Feedback) -> dict:
    """Spec §15: remember what the user thought of an edit."""
    from app.services import edit_feedback_service as fb

    if not re.fullmatch(r"quick_[\w-]+\.mp4", body.file):
        raise HTTPException(status_code=400, detail="Bad file name.")
    fb.save(body.file, body.verdict, body.tags, body.note, body.settings)
    return {"saved": True, "profile": fb.profile()}


@router.get("/preferences")
def preferences() -> dict:
    from app.services import edit_feedback_service as fb

    return {**fb.profile(), "tag_labels": fb.TAGS, "brief": fb.preference_brief(), "recent": fb.rows()[:20]}


@router.delete("/preferences")
def forget_preferences() -> dict:
    from app.services import edit_feedback_service as fb

    return {"forgotten": fb.forget()}


def _edit_path(name: str) -> Path:
    """A finished edit lives in the export folder; older ones may still be in the work folder."""
    from app.services.export_dir import folder

    p = folder() / name
    return p if p.exists() else QUICK_DIR / name


@router.get("/edits")
def list_edits():
    """Every finished edit on disk, newest first, with what the job recorded about it."""
    import json as _json

    info: dict[str, dict] = {}
    jobs = QUICK_DIR / "jobs"
    if jobs.exists():
        for jf in jobs.glob("quick-*.json"):
            try:
                j = _json.loads(jf.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if j.get("file"):
                info[j["file"]] = j
    out = []
    from app.services.export_dir import folder

    found = {p.name: p for p in QUICK_DIR.glob("quick_*.mp4")}
    found.update({p.name: p for p in folder().glob("quick_*.mp4")})
    for f in sorted(found.values(), key=lambda p: p.stat().st_mtime, reverse=True):
        if f.name.endswith(("_sub.mp4", "_t.mp4", ".mix.mp4")):
            continue
        j = info.get(f.name, {})
        plan = j.get("plan") or {}
        out.append({"file": f.name, "created": f.stat().st_mtime, "size_mb": round(f.stat().st_size / 1e6, 1),
                    "media_id": int(f.name.split("_")[1]) if f.name.split("_")[1].isdigit() else None,
                    "style": j.get("style"), "format": j.get("format"), "duration": j.get("duration"),
                    "subtitles": j.get("subtitles"), "ai_music": j.get("ai_music"),
                    "titles": [t.get("text") for t in j.get("titles") or []],
                    "grade": plan.get("grade"), "understood": (j.get("understood") or {}).get("text")})
    return {"edits": out}


@router.delete("/edits/{name}")
def delete_edit(name: str):
    if not re.fullmatch(r"quick_[\w-]+\.mp4", name):
        raise HTTPException(status_code=400, detail="Bad file name.")
    path = _edit_path(name)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Edit not found.")
    path.unlink()
    for side in [*QUICK_DIR.glob(path.stem + ".*"), *path.parent.glob(path.stem + ".*")]:  # its captions, music and sound-effect files
        side.unlink(missing_ok=True)
    return {"deleted": name}


@router.get("/files/{name}")
def get_file(name: str, download: bool = False):
    if not _NAME_RE.match(name):
        raise HTTPException(status_code=400, detail="Bad file name.")
    path = _edit_path(name)
    if not path.exists():
        raise HTTPException(status_code=404, detail="File not found.")
    if download:
        return FileResponse(str(path), media_type="video/mp4", filename=name)
    return FileResponse(str(path), media_type="video/mp4", content_disposition_type="inline")


class LinksRequest(BaseModel):
    google_doc_url: str | None = None
    text: str | None = None


_GDOC_RE = re.compile(r"docs\.google\.com/document/d/([A-Za-z0-9_\-]{20,})")


@router.post("/links")
def import_links(payload: LinksRequest):
    """Collect video links from a shared Google Doc and/or pasted YouTube links (reference only)."""
    import httpx

    from app.services.document_import_service import parse_document_links

    chunks: list[str] = []
    if payload.google_doc_url:
        m = _GDOC_RE.search(payload.google_doc_url)
        if not m:
            raise HTTPException(status_code=400, detail="That doesn't look like a Google Docs link.")
        try:
            r = httpx.get(f"https://docs.google.com/document/d/{m.group(1)}/export?format=txt",
                          follow_redirects=True, timeout=20)
        except httpx.HTTPError as exc:
            raise HTTPException(status_code=502, detail=f"Could not reach Google Docs: {exc}") from exc
        if r.status_code != 200 or "text/plain" not in r.headers.get("content-type", ""):
            raise HTTPException(
                status_code=400,
                detail="Can't read this doc. In Google Docs, Share → General access → 'Anyone with the link'.",
            )
        chunks.append(r.text)
    if payload.text:
        chunks.append(payload.text)
    if not chunks:
        raise HTTPException(status_code=400, detail="Paste a Google Doc link or some video links.")

    name = "google_doc.txt" if payload.google_doc_url else "pasted_links.txt"
    res = parse_document_links(name, "\n".join(chunks).encode("utf-8"))
    items = [it for it in res.get("items", []) if it.get("status") != "invalid"]
    return {"doc_id": res.get("id"), "items": items, "total": len(items)}


class DriveRequest(BaseModel):
    url: str
    permission_confirmed: bool = False
    file_ids: list[str] = Field(default_factory=list, max_length=100)


class DriveBrowseRequest(BaseModel):
    url: str
    rank: bool = True
    brief: str = Field(default="", max_length=500)


@router.post("/drive/browse")
def browse_drive(payload: DriveBrowseRequest):
    """List a shared Drive folder with thumbnails (nothing downloaded); Gemini scores them from the thumbnails."""
    from app.services.drive_import_service import is_drive_url, list_drive, rank_thumbnails

    if not is_drive_url(payload.url):
        raise HTTPException(status_code=400, detail="That doesn't look like a Google Drive folder or file link.")
    task_id = f"browse-{uuid.uuid4().hex[:10]}"

    def work():
        set_progress(task_id, "Reading the folder", 10, "Listing files - nothing is downloaded")
        files = list_drive(payload.url)
        if not files:
            raise RuntimeError("No videos in that folder (or it isn't shared as 'Anyone with the link').")
        if payload.rank:
            set_progress(task_id, "Gemini is looking at the thumbnails", 40, f"{len(files)} videos")
            try:
                files = rank_thumbnails(files, payload.brief)
            except Exception as exc:  # noqa: BLE001 - still show the list
                log_activity("quick", f"Thumbnail ranking skipped: {exc}", level="warning")
        return {"files": files}

    return _bg(task_id, work)


def _mix_music(video: Path, music: Path, vol: float) -> None:
    """Lay the composed music under the edit's own sound (ducked under speech) and re-normalise."""
    import subprocess

    from app.services.ffprobe import find_binary

    tmp = video.with_suffix(".mix.mp4")
    graph = (f"[1:a]volume={vol}[m];[0:a]asplit[a][sc];[m][sc]sidechaincompress=threshold=0.03:ratio=6:release=300[md];"
             "[a][md]amix=inputs=2:duration=first:normalize=0,loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[aout]")
    proc = subprocess.run([find_binary("ffmpeg"), "-v", "error", "-y", "-i", str(video), "-i", str(music),
                           "-filter_complex", graph, "-map", "0:v", "-map", "[aout]", "-c:v", "copy",
                           "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(tmp)],
                          capture_output=True, text=True, check=False)
    if proc.returncode == 0 and tmp.exists():
        tmp.replace(video)


def _bg(task_id: str, fn):
    def run():
        try:
            _JOBS[task_id] = {"status": "done", **fn()}
            set_progress(task_id, "Done", 100, "Finished", status="completed")
        except Exception as exc:  # noqa: BLE001
            _JOBS[task_id] = {"status": "failed", "error": str(exc)}
            set_progress(task_id, "Failed", 100, str(exc)[:200], status="failed")

    _JOBS[task_id] = {"status": "running"}
    set_progress(task_id, "Starting", 2, "Getting ready")
    threading.Thread(target=run, daemon=True).start()
    return {"task_id": task_id}


@router.get("/drive/preview/{file_id}")
def stream_drive_preview(file_id: str, request: Request):
    """Stream a shared public Google Drive video directly for pre-download browser preview with Range seeking."""
    if not re.fullmatch(r"[A-Za-z0-9_-]{10,80}", file_id):
        raise HTTPException(status_code=400, detail="Invalid Drive file ID.")
    import httpx

    target = f"https://drive.usercontent.google.com/download?id={file_id}&export=download&confirm=t"
    req_headers: dict[str, str] = {"User-Agent": "Mozilla/5.0"}
    rng = request.headers.get("range")
    if rng:
        req_headers["Range"] = rng

    client = httpx.Client(follow_redirects=True, timeout=30.0)
    upstream = client.send(client.build_request("GET", target, headers=req_headers), stream=True)
    ct = upstream.headers.get("content-type", "")
    if upstream.status_code >= 400 or "text/html" in ct:
        upstream.close()
        client.close()
        raise HTTPException(status_code=404, detail="Drive file unavailable for direct stream preview; check 'Anyone with the link'.")

    out_headers: dict[str, str] = {
        "Accept-Ranges": upstream.headers.get("accept-ranges", "bytes"),
        "Cache-Control": "no-store",
    }
    for h_key in ("content-length", "content-range"):
        if h_key in upstream.headers:
            out_headers[h_key.title()] = upstream.headers[h_key]

    def iter_bytes():
        try:
            for chunk in upstream.iter_bytes(chunk_size=128 * 1024):
                yield chunk
        finally:
            upstream.close()
            client.close()

    media_type = ct if ct.startswith("video/") else "video/mp4"
    return StreamingResponse(iter_bytes(), status_code=upstream.status_code, media_type=media_type, headers=out_headers)


@router.post("/drive")
def import_drive_link(payload: DriveRequest):
    """Import the user's own videos from a Google Drive folder/file link, then rank them for editing."""
    from app.services.drive_import_service import MAX_FILES, import_drive, is_drive_url
    from app.services.video_ranking_service import rank_videos

    if not is_drive_url(payload.url):
        raise HTTPException(status_code=400, detail="That doesn't look like a Google Drive folder or file link.")
    if not payload.permission_confirmed:
        raise HTTPException(status_code=403, detail="Confirm these are your videos (or you have rights to edit them).")
    task_id = f"drive-{uuid.uuid4().hex[:10]}"

    def work():
        ids = import_drive(payload.url, lambda n, t, f: set_progress(
            task_id, "Downloading from Drive", 5 + int(45 * n / t), f"file {min(int(n) + 1, t)}/{t} - {f}"),
            only_ids=payload.file_ids or None)
        ranked = rank_videos(ids, lambda n, t, f: set_progress(
            task_id, "Gemini is studying the videos", 50 + int(48 * n / t), f"{n}/{t} {f}"))
        return {"imported": len(ids), "limit": MAX_FILES, "rankings": ranked}

    return _bg(task_id, work)


class CombineRequest(BaseModel):
    media_ids: list[int] = Field(min_length=2, max_length=20)
    format: str = "vertical"
    permission_confirmed: bool = False


@router.post("/combine")
def combine_videos(payload: CombineRequest):
    """Join several of the user's videos (in the order given) into one source, so a single edit can use
    shots from all of them. Each clip is cropped to fill the chosen shape, black bars removed, 30 fps, 48 kHz."""
    import shutil
    import subprocess
    import tempfile

    from app.api.media import _compute_sha256, _register_original_file
    from app.services.ffprobe import find_binary
    from app.services.quick_edit_service import _detect_crop

    if not payload.permission_confirmed:
        raise HTTPException(status_code=403, detail="Confirm these are your videos.")
    with get_db() as conn:
        rows = {r["id"]: r for r in conn.execute(
            f"SELECT * FROM source_media WHERE id IN ({','.join('?' * len(payload.media_ids))}) AND permission_confirmed = 1",
            payload.media_ids).fetchall()}
    missing = [i for i in payload.media_ids if i not in rows]
    if missing:
        raise HTTPException(status_code=404, detail=f"Videos not found: {missing}")
    task_id = f"combine-{uuid.uuid4().hex[:10]}"
    w, h = FORMATS.get(payload.format, FORMATS["vertical"])

    def work():
        ffmpeg = find_binary("ffmpeg")
        with tempfile.TemporaryDirectory() as tmp:
            parts = []
            n = len(payload.media_ids)
            for k, mid in enumerate(payload.media_ids):
                m = rows[mid]
                set_progress(task_id, "Combining videos", 5 + int(85 * k / n), f"{k + 1}/{n} {m['file_name']}")
                src, dur = Path(m["file_path"]), float(m["duration_seconds"] or 0)
                crop = _detect_crop(ffmpeg, src, dur)
                vf = (f"{crop}scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1,fps=30,format=yuv420p")
                part = Path(tmp) / f"p{k}.mp4"
                audio = ["-map", "0:a:0"] if m["has_audio"] else ["-map", "1:a"]
                extra = [] if m["has_audio"] else ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
                proc = subprocess.run([ffmpeg, "-v", "error", "-y", "-i", str(src), *extra, "-map", "0:v:0", *audio,
                                       "-vf", vf, "-af", "aresample=48000", "-ac", "2", "-shortest",
                                       "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-g", "30",
                                       "-c:a", "aac", "-b:a", "192k", str(part)], capture_output=True, text=True, check=False)
                if proc.returncode != 0:
                    raise RuntimeError(f"Couldn't prepare {m['file_name']}: {proc.stderr[-200:]}")
                parts.append(part)
            lst = Path(tmp) / "list.txt"
            lst.write_text("".join(f"file '{p.name}'\n" for p in parts), encoding="utf-8")
            joined = Path(tmp) / "combined.mp4"
            set_progress(task_id, "Combining videos", 92, "Joining")
            proc = subprocess.run([ffmpeg, "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst.name, "-c", "copy",
                                   "-movflags", "+faststart", joined.name], cwd=tmp, capture_output=True, text=True, check=False)
            if proc.returncode != 0:
                raise RuntimeError("Join failed: " + proc.stderr[-200:])
            h_ = _compute_sha256(joined)
            dest = Path(settings.DAASTER_MEDIA_DIR) / "original" / f"{h_[:12]}_combined.mp4"
            shutil.move(str(joined), dest)
        names = " + ".join(Path(rows[i]["file_name"]).stem[:20] for i in payload.media_ids)
        rec = _register_original_file(dest, f"Combined ({len(payload.media_ids)}): {names}"[:180] + ".mp4", h_, None,
                                      "combined", f"Combined from media {payload.media_ids}", True)
        return {"media_id": rec["id"]}

    return _bg(task_id, work)


@router.post("/rank")
def rank_library():
    """Gemini studies every video in the library and ranks which are best to edit."""
    from app.services.video_ranking_service import rank_videos

    with get_db() as conn:
        ids = [r["id"] for r in conn.execute("SELECT id FROM source_media WHERE permission_confirmed = 1").fetchall()]
    task_id = f"rank-{uuid.uuid4().hex[:10]}"
    return _bg(task_id, lambda: {"rankings": rank_videos(ids, lambda n, t, f: set_progress(
        task_id, "Gemini is studying the videos", int(98 * n / t), f"{n}/{t} {f}"))})


@router.get("/rankings")
def rankings():
    from app.services.video_ranking_service import get_rankings

    return {"rankings": get_rankings()}


_CROPS: dict[int, dict] = {}


@router.get("/{media_id}/frame")
def picture_area(media_id: int):
    """Where the real picture is inside the video (without baked-in black bars), for the preview."""
    if media_id in _CROPS:
        return _CROPS[media_id]
    from app.services.ffprobe import find_binary
    from app.services.quick_edit_service import _detect_crop

    with get_db() as conn:
        m = conn.execute("SELECT * FROM source_media WHERE id = ?", (media_id,)).fetchone()
    if not m:
        raise HTTPException(status_code=404, detail="Video not found.")
    w, h = int(m["width"] or 0), int(m["height"] or 0)
    found = re.findall(r"\d+", _detect_crop(find_binary("ffmpeg"), Path(m["file_path"]), float(m["duration_seconds"] or 0)))
    cw, ch = (int(found[0]), int(found[1])) if len(found) >= 2 else (w, h)
    _CROPS[media_id] = {"width": w, "height": h, "picture_width": cw, "picture_height": ch}
    return _CROPS[media_id]


REFS_DIR = QUICK_DIR / "refs"
_REF_RE = re.compile(r"^[a-f0-9]{12}$")


@router.post("/refs")
async def upload_reference(file: UploadFile = File(...)):
    """A reference photo for the instructions (a face, a place, a look). Stored as a small JPEG."""
    import subprocess
    import tempfile

    from app.services.ffprobe import find_binary

    data = await file.read()
    if len(data) > 15_000_000:
        raise HTTPException(status_code=400, detail="Photo is too large (max 15 MB).")
    REFS_DIR.mkdir(parents=True, exist_ok=True)
    rid = uuid.uuid4().hex[:12]
    with tempfile.TemporaryDirectory() as tmp:
        raw = Path(tmp) / "in"
        raw.write_bytes(data)
        out = REFS_DIR / f"{rid}.jpg"
        subprocess.run([find_binary("ffmpeg"), "-v", "error", "-y", "-i", str(raw), "-frames:v", "1",
                        "-vf", "scale='min(1280,iw)':-2", "-q:v", "4", str(out)], capture_output=True, check=False)
    if not out.exists():
        raise HTTPException(status_code=400, detail="That file isn't a readable photo.")
    return {"ref_id": rid}


@router.post("/reference-reel")
async def upload_reference_reel(file: UploadFile = File(...)):
    """A reel whose EDITING STYLE to copy. Only analysed - its footage never goes into the edit."""
    from app.services import reference_service as refsvc

    data = await file.read()
    if len(data) > 300_000_000:
        raise HTTPException(status_code=400, detail="Reference reel is too large (max 300 MB).")
    refsvc.REF_DIR.mkdir(parents=True, exist_ok=True)
    rid = uuid.uuid4().hex[:12]
    ext = (Path(file.filename or "").suffix or ".mp4").lower()[:6]
    path = refsvc.REF_DIR / f"{rid}{ext}"
    path.write_bytes(data)
    task_id = f"refreel-{rid}"

    def work() -> dict:
        set_progress(task_id, "Measuring the cuts", 20, "Finding every cut and shot length")
        res = refsvc.analyse(path, rid)
        res["name"] = file.filename
        (refsvc.REF_DIR / f"{rid}.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
        return {"reference": res}

    return _bg(task_id, work)


@router.get("/reference-reels")
def list_reference_reels():
    from app.services import reference_service as refsvc

    out = []
    for p in sorted(refsvc.REF_DIR.glob("*.json"), key=lambda x: x.stat().st_mtime, reverse=True) if refsvc.REF_DIR.exists() else []:
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            out.append({"id": d.get("id"), "name": d.get("name"), "summary": d.get("summary"), "pace": d.get("pace"),
                        "measured": d.get("measured"), "instructions": d.get("instructions")})
        except Exception:  # noqa: BLE001
            continue
    return {"reels": out}


@router.get("/refs/{rid}")
def get_reference(rid: str):
    if not _REF_RE.match(rid) or not (REFS_DIR / f"{rid}.jpg").exists():
        raise HTTPException(status_code=404, detail="Not found.")
    return FileResponse(str(REFS_DIR / f"{rid}.jpg"), media_type="image/jpeg")


@router.get("/guides")
def get_guides():
    """Editing guides (Markdown) that steer every Gemini editing prompt."""
    from app.services.editing_guides import list_guides

    return {"guides": list_guides()}


@router.post("/guides")
async def upload_guide(file: UploadFile = File(...)):
    from app.services.editing_guides import GUIDES_DIR

    name = Path(file.filename or "guide.md").name
    if name.lower().endswith(".zip"):
        import tempfile
        from app.services.editing_guides import import_zip

        with tempfile.TemporaryDirectory() as tmp:
            zp = Path(tmp) / "kit.zip"
            size = 0
            with zp.open("wb") as fh:
                while chunk := await file.read(1 << 20):
                    size += len(chunk)
                    if size > 500_000_000:
                        raise HTTPException(status_code=400, detail="Zip is too large (max 500 MB).")
                    fh.write(chunk)
            try:
                res = import_zip(zp, Path(name).stem)
            except Exception as exc:
                raise HTTPException(status_code=400, detail=f"Could not read that zip: {exc}")
        if not res["files"]:
            raise HTTPException(status_code=400, detail="No .md guides found in that zip.")
        log_activity("quick", f"Editing kit '{name}' added: {res['files']} guide files.")
        return {"saved": name, **res}
    if not name.lower().endswith(".md") or not re.match(r"^[\w\-. ()]+$", name):
        raise HTTPException(status_code=400, detail="Upload a .md or .zip file.")
    data = await file.read()
    if len(data) > 200_000:
        raise HTTPException(status_code=400, detail="Guide is too large (max 200 KB).")
    GUIDES_DIR.mkdir(parents=True, exist_ok=True)
    (GUIDES_DIR / name).write_bytes(data)
    log_activity("quick", f"Editing guide '{name}' added.")
    return {"saved": name}


@router.get("/status")
def studio_status():
    """What is working right now - shown in the sidebar."""
    from app.services.editing_guides import list_guides
    from app.services.ffprobe import find_binary

    try:
        import faster_whisper  # noqa: F401
        whisper = True
    except Exception:  # noqa: BLE001
        whisper = False
    guides = list_guides()
    return {
        "items": [
            {"key": "backend", "label": "Backend", "ok": True, "detail": "Running"},
            {"key": "ffmpeg", "label": "Video engine (FFmpeg)", "ok": bool(find_binary("ffmpeg")), "detail": "Cuts, transitions, render"},
            {"key": "gemini", "label": "Gemini AI", "ok": bool(settings.GEMINI_API_KEY.strip()), "detail": settings.GEMINI_MODEL},
            {"key": "guide", "label": "Editing guide (.md)", "ok": bool(guides), "detail": ", ".join(g["name"] for g in guides) or "none"},
            {"key": "elevenlabs", "label": "ElevenLabs (captions, music, SFX)", "ok": bool(settings.ELEVENLABS_API_KEY.strip()),
             "detail": "API key" if settings.ELEVENLABS_API_KEY.strip() else "add ELEVENLABS_API_KEY"},
            {"key": "whisper", "label": "Subtitles backup (Whisper)", "ok": whisper, "detail": settings.TRANSCRIPTION_MODEL},
            {"key": "youtube", "label": "YouTube search", "ok": bool(settings.YOUTUBE_API_KEY.strip()), "detail": "API key"},
            {"key": "apify", "label": "Apify", "ok": bool(settings.APIFY_API_TOKEN.strip()), "detail": "API token"},
        ]
    }
