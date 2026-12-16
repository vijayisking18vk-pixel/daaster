# Phase 1 audit: DAASTER edit engine vs. the Precision Editing Spec

Date: 2026-12-14. Scope: the Quick Create path (`backend/app/api/quick.py`), which is what the user's edits go through.

## Pipeline as it runs today

1. **Upload, Drive import or combine.** Footage is registered as media. Permission is confirmed.
2. **Instruction interpreter** (`instruction_service.py`). Gemini rewrites the typed text into "understood" settings, which are shown to the user.
3. **Transcript** (`studio_service.get_transcript`).
   - ElevenLabs Scribe v2 transcribes with word timings and speaker labels.
   - Whisper is used if ElevenLabs fails.
   - Gemini then listens to the audio and corrects each line (`fix_transcript`).
4. **Planner** (`edit_planner.plan_edit`). Gemini reads the guides and skills and returns JSON with:
   - pace, transitions and grade;
   - music and SFX;
   - titles and keywords.
5. **Render.** There is one renderer per style:
   - Speech uses `story_edit` (main speaker's lines picked by Gemini).
   - Smooth uses `auto_edit`; Mass uses `mass_reel` (fixed-length shot pieces).
6. **After the render:** subtitles (ASS through libass), then images, titles, key-word pops, music and SFX.
7. **Stored.** The finished file goes in `output/quick` and appears on the My Edits page.

## Findings by spec section

| Spec | Status | What the code does | Defect / gap |
|---|---|---|---|
| §1 Plan before render | ⚠️ Partial | The planner returns style settings, not a timeline. | There is no edit decision list (EDL). Cut points are decided inside the renderers and never validated or shown. |
| §1 Instructions saved and enforced | ⚠️ Partial | The interpreter output is shown, and the brief reaches Gemini. | Instructions are not turned into checkable constraints, and the output is never validated against them. Conflicts are not flagged (e.g. "no music" vs. Auto music is only honoured if Gemini reads it). |
| §2 Typed model output | ❌ | Planner and picks parse JSON by hand (`_extract_json_block`) and clamp values. | No Pydantic models. A bad reply silently becomes `DEFAULTS` (`edit_planner.py:126`) instead of a targeted repair or a visible failure. |
| §2 Staged window analysis | ⚠️ | The transcript covers the whole source; up to 400 lines go to Gemini at once. | There are no overlapping analysis windows. Video is not analysed visually per window. |
| §3 Word timings and speakers | ✅ | ElevenLabs gives word timestamps and diarization. | — |
| §3 No invented dialogue | ⚠️ Risk | `fix_transcript` lets Gemini rewrite lines. | Gemini could "polish" speech. The original ASR text is not kept next to the correction, and changes are not flagged. |
| §3 Confidence and review flags | ❌ | — | Word confidence is discarded, and uncertain names are never flagged. There is no transcript review UI. |
| §3.2 Caption validation | ⚠️ | Overlaps are now trimmed (`subtitles.py`); lines wrap at 28 characters in chunks of 4 words. | No reading-speed check, no check that the first and last words are present, and no natural-boundary splitting (chunks are always 4 words). |
| §3.3 Caption controls | ⚠️ | Font, size and position exist in the Editor. | No highlight colour, outline, background panel or animation controls. Every word gets a karaoke highlight by default; the spec says to highlight only keywords. |
| §4 Shot detection | ⚠️ | FFmpeg scene score at 0.3 (`scene_detection_service`) is used by Smooth and Mass. | Only one method is used. Boundaries have no confidence or type (cut, fade, dissolve), so camera moves can count as cuts. Speech edits ignore shots entirely. |
| §4 Cut placement | ❌ Smooth/Mass | `_smooth_picks` and `mass_reel` cut **fixed-length pieces** of the shots. | **This is the main cause of "random cuts":** pieces end at a timer, not at a word or pause, so speech is cut mid-word. Speech edits are OK: they cut at word boundaries with padding. |
| §5 Pose / subject tracking | ❌ | The vertical crop is a static `crop_x` (default centre). | No person detection. The "seated man" is found by voice (most talk time), not by sight. |
| §6 Duration by content | ❌ | Every style fills `target_seconds` exactly, and `story_edit` adds neighbouring lines to reach it. | The spec says length should follow the moment, not a fixed 30 s. |
| §7 Three versions | ❌ | One style per run. | — |
| §8 Motion graphics | ⚠️ | Titles and pops use spoken words only; image cards appear on the spoken phrase. | Timing isn't configurable and there are no named presets. Pops are also placed at joins rather than on keywords. |
| §9 Colour | ⚠️ | Fixed grade presets. | No exposure or white-balance correction before the grade. |
| §10 Audio | ✅ mostly | Loudness normalisation, ducking under speech, a no-music option, SFX that can be thinned out. | No denoise. SFX are sometimes added without a clear reason. |
| §13 Render | ⚠️ | 30 fps CFR, H.264. | 1080×1920 is always rendered, even when the source is lower quality: it is upscaled with no warning. No low-res preview, approve, then final step. |
| §14 Post-render QC | ❌ in Quick Create | `quality_control_service` (black frames, volume) exists, but only the older editorial/render APIs call it. | Quick Create never inspects its own output. |
| §15 Feedback learning | ❌ | — | Not stored. |
| §17 Failure handling | ⚠️ | Errors are logged. | **It silently falls back to random or default content:** see the cases below. |

### Silent fallbacks (§17)

- The planner falls back to style defaults.
- Story picks fall back to "all of the main speaker's lines in range" (`studio_service.py:429-433`).
- The speech window falls back to the heuristic `_best_speech_window`.

The user sees "done" with no warning in all three cases.

## Exact causes of the user's complaints

1. **"Cuts are random"**
   - Smooth and Mass slice fixed-length pieces with no speech alignment (`quick_edit_service._smooth_picks`, `mass_reel`).
   - Before today, Speech used one continuous window.
   - Gemini failures silently fall back to heuristic picks.
2. **"Captions wrong"**
   - Tamil words come from ASR, then a Gemini rewrite, with no confidence flags and no review step.
   - Captions overlapped (fixed today), and the karaoke highlight is on every word.
3. **"Instructions ignored"**
   - Instructions are free text passed to Gemini and never checked against the output.
   - Unsupported requests were promised by the interpreter (fixed earlier).

## Repair plan (spec phases, ordered by impact)

| Phase | Work |
|---|---|
| **2. Captions** | Keep the original ASR text and the word confidence next to Gemini's corrections. Flag low-confidence words and names. Add a transcript review panel. Make the per-word highlight off by default. Add a reading-speed check and natural line splits. |
| **4. EDL first** | Use typed Pydantic models: Segment, Cut, Transition, Caption, Graphic and EDL. Every renderer consumes an EDL instead of picking cuts internally. Validate snapping to word boundaries, frame alignment and the user's constraints. A failed Gemini call shows a clear error, never a silent fallback. Length follows the content. |
| **4b. Cut alignment for Smooth and Mass** | Snap piece ends to the nearest word gap or silence using the transcript. |
| **6. QC** | Run QC on every Quick Create output: duration, black and frozen frames, loudness and clipping, caption bounds, and a source-resolution warning. Show a PASS / WARN / FAIL report in the result card. |
| **5. Three versions** | Cinematic, High-impact and Documentary, each with its own EDL from one shared highlight. |
| **3. Shots and pose** | Combine scene score with histogram difference, and record a confidence for each boundary. Add lightweight person detection (e.g. MediaPipe, CPU) for a smoothed vertical crop. |
| **7. Feedback** | Store approve and reject decisions and preferences, and feed them to the planner. |

## Known limits

- This audit traced the code. It did not measure word error rate against a verified reference transcript, because none exists yet.
- §20 tests A–F need reference footage that has been marked up by hand.

## Step 1 done (2026-12-14)
- Correction: Smooth/Mass keep one continuous stretch of sound; the fault was that it started/ended mid-sentence. It now starts and ends on whole sentences (`edl.snap_audio_window`).
- Speech: last line no longer chopped to hit an exact length; padding only goes into silence (`edl.pad_in_gap`).
- Every edit returns a typed, validated EDL (`app/services/edl.py`) with PASS/WARN/FAIL checks, shown under the result as "Edit plan".
- Gemini failures are shown as warnings; story-pick failure stops the job instead of guessing.

## Step 2 done (2026-12-14): reviewable captions
- Scribe word confidence kept (`conf`); original recogniser wording kept (`asr_text`, `asr_words`).
- Gemini corrections are aligned word-by-word (unchanged words keep real timing); a "correction" that isn't recognisably the same sentence is refused. Root cause found: Gemini returned lines shifted by one, putting the previous line's words on screen.
- Flags: `unsure` (confidence < 0.6) and `changed by Gemini`; the Create page has "Check the captions" to fix/approve lines (`GET/PUT /api/quick/{id}/transcript`). Your edits win and clear the flags.
- Captions: whole line with short fade, natural breaks (punctuation, pauses), only key words coloured; per-word colouring is an option.
- Caption checks in the edit plan: reading speed, words to check, estimated timing. A failed Gemini check is retried on the next edit.

## Step 3 done (2026-12-14): post-render QC
- `app/services/qc_service.py` inspects every finished Quick Create file: duration, size, frame rate, real detail (enlargement), sound present and in sync, black frames (edges allowed), frozen picture, loudness, true-peak clipping, captions (count, past-the-end, Tamil font).
- Report shown on the result ("Quality check"); a FAIL also adds a warning. Verified: a planted 1 s black gap, +18 dB distortion and a landscape-source enlargement were all caught; a real Mass edit passed all 10 checks.
- Caption files (.ass) are now kept next to each edit and deleted with it.

## Step 4 done (2026-12-14): three versions
- "Make 3 versions" on the Create page (API: `versions: true`). Recipes in `edit_planner.VERSIONS`.
- Shared: Gemini picks his lines once and the graphics choices (titles, logo moment) once; all three versions use them.
- Different timelines, not just colour: Cinematic = one slow push-in per line, cinematic grade, quiet score, no effects; High-impact = pauses inside lines removed (more, shorter cuts), alternating punch-in zooms, key-word pops, light SFX, louder score; Documentary = straight cuts with natural pauses kept, no zoom, neutral colour, no music/effects/titles.
- Non-speech footage maps to Smooth (Cinematic, Documentary) and Mass (High-impact) shot edits.
- Fixed while testing: last caption running past the end; picture/sound drift over many short parts (parts now whole frames).
- Test on media 25: Cinematic 32.3 s / 7 cuts, High-impact 28.6 s / 16 cuts, Documentary 35.2 s / 7 cuts, all QC PASS, logo in all three.

## Step 5 done (2026-12-14): shots and speaker framing
- `app/services/shot_service.py`. Shots: one low-res pass of per-frame scene score + brightness; hard cut = sharp single-frame spike; sustained change = camera move (not a cut); fades through black; flashes through white; slow humps = dissolve (uncertain). Each boundary has time, frame, type, confidence, method. Smooth/Mass now use these shots. Verified: combined video 3/3 real cuts; single-take speech 0 cuts; test clip cut at 40.0 s found, slow pan not counted.
- Framing: OpenCV face finder (switched venv to `opencv-contrib-python-headless` 5.1.0.95, same version + classic detectors), 2 fps at 640 px, cached. Per part: hold, or one eased pan; the crop only changes position at a real camera cut (parts are split there and never sample across a cut); short parts with few sightings use the subject's position in the same shot; otherwise centred and reported. No face recognition: it keeps following the face it was on.
- Only active when a wide picture is cut down to vertical/square; "Keep the speaker in frame" checkbox (on by default); manual crop still possible (follow_subject=false).
- Warnings for parts with no clear face and for two people in shot.
- Verified on a landscape test clip built from IMG_8984 (him left, hard cut to right, slow drift): Speech and Smooth vertical edits keep him framed in every checked frame, including both sides of the cut.

## Step 6 done (2026-12-14): feedback learning
- `app/services/edit_feedback_service.py` (table `edit_feedback`): Keep / Not right per edit, quick tags (too long, too many cuts, music too loud, wrong part, bad framing, great opening...), a free note, and the edit's settings.
- Profile: median kept length, kept cut density, preferred version/style/grade, most-rejected version, tag counts, the user's recent notes. Added to Gemini's system instruction on every edit (planner, line picks, titles) - not retraining; the current edit's typed instructions still win.
- UI: "How was this edit?" under every result; "What DAASTER has learned about your taste" panel with "Forget everything".
- Verified: with a test profile (kept Cinematic; rejected High-impact "too many cuts / music too loud / it felt rushed") Gemini chose the cinematic grade 2/2 and cited the preference; without it, clean/warm. Test verdicts were then deleted.
- Incident: the first version overwrote the existing `feedback_service.py` used by the older render pages (server failed to start). Restored byte-for-byte from the session record; the new code lives in `edit_feedback_service.py`. Old routes `/api/clips/{id}/feedback`, `/api/feedback/*` verified back.

## Test D (2026-12-14): "Use straight cuts only, preserve original dialogue, no background music, bold Tamil captions, and keep both people visible."
- First run: parsing and plan obeyed, but (1) "both people visible" was silently ignored, (2) QC didn't check instructions at all, (3) Smooth edits fell back to default transitions when the plan had none.
- Added `app/services/constraints.py`: typed text -> fixed rules by word matching (straight_cuts, no_music, no_sfx, original_dialogue, bold_captions, tamil_captions, both_visible, no_zoom); enforced on the plan and payload before rendering (after any version recipe), verified on the finished file, shown as "Your instruction: ..." lines in the Quality check, non-PASS also as warnings.
- Faces now carry an in-face change value: real faces change (median 11.9), poster/photo faces don't (~2). Posters no longer count as people, and the speaker-following crop ignores them.
- Final run: 5 rules PASS, "Both people visible" WARN as a conflict (one person on camera, other voice off camera). Violation detection verified with a planted plan breaking 4 rules: all 4 FAIL.
- Not yet tested: a real two-person video passing "both visible"; "preserve original dialogue" is checked by construction (whole lines, no speed change) rather than measured.
