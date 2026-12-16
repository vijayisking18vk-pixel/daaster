# DAASTER --- Precision AI Video Editing Specification

## Master implementation prompt for Antigravity

**Objective:** Upgrade the existing DAASTER application into a precise,
instruction-following AI video-editing system. It must analyse footage
correctly, produce accurate captions, detect real shot boundaries and
meaningful poses, plan edits before rendering, and create professional
motion graphics. It must not randomly trim footage or apply generic
effects.

Inspect the existing repository first, preserve working functionality,
and implement in verified phases. Do not claim a feature works until it
passes the tests in this document.

------------------------------------------------------------------------

# 1. Core editing philosophy

DAASTER must behave like a professional editor and assistant editor, not
an automatic trimmer.

Required pipeline:

1.  Ingest authorised source video and the user's editing instructions.
2.  Inspect the complete video technically.
3.  Transcribe speech and align words to source timestamps.
4.  Analyse scenes, shots, people, poses, movement, audio events and
    narrative context.
5.  Select a meaningful moment using evidence from the whole source.
6.  Plan the edit as a frame-accurate timeline.
7.  Validate captions, cuts, transitions, crop and graphics.
8.  Render the approved plan.
9.  Inspect the actual rendered output and report defects.
10. Learn from explicit user feedback.

Never jump directly from upload to a random FFmpeg trim.

The user's written instructions take priority over default presets. Save
them with the project, parse them into constraints, pass them to every
relevant analysis stage, and validate the final edit against them. Do
not silently ignore instructions.

# 2. Gemini's role and limits

Use the configured Gemini model for semantic understanding and editorial
reasoning. A larger model alone does not guarantee accurate word
timings, frame boundaries, pose coordinates or shot detection.

Gemini should: - Understand the subject and context. - Identify
meaningful moments and narrative structure. - Recommend opening,
progression and ending. - Suggest where a cut improves pacing. - Explain
why a cut or transition is appropriate. - Recommend motion graphics and
typography. - Produce structured, timestamped edit decisions. - Follow
the user's creative brief. - Express uncertainty instead of inventing
details.

Do not use Gemini as the sole source of exact word timings, frame
boundaries or pose coordinates. Use specialised processing and provide
its measured evidence to Gemini.

Use the existing official Google Gen AI SDK and configured model. Keep
model name configurable and API keys backend-only. Do not hardcode an
obsolete model name.

## Staged analysis method

Do not send a long video in one unstructured prompt and expect reliable
timestamps.

1.  Read metadata using FFprobe.
2.  Create a low-resolution analysis proxy if needed.
3.  Split the source into overlapping analysis windows.
4.  Preserve each window's absolute source start time.
5.  Analyse each window for content, scene changes, people, action,
    dialogue and candidate moments.
6.  Merge overlapping findings and remove duplicates.
7.  Rank candidates using full surrounding context.
8.  Generate a frame-aware edit decision list (EDL).
9.  Validate the EDL against source duration and frame boundaries.
10. Render only after validation.

Parse every model response into typed Pydantic models. Reject malformed
output, missing timestamps, invalid ranges, unsupported transition names
and references outside source duration. Retry with a targeted repair
prompt; never silently substitute random values.

# 3. Accurate captions and transcription

Caption accuracy is a release-blocking requirement.

## 3.1 Separate transcription from caption styling

Use a dedicated speech-recognition pipeline. Gemini may correct or
contextualise uncertain words, but must not invent dialogue.

For each word or phrase retain: - Exact recognised text. - Start and end
timestamps. - Speaker ID, if reliably distinguishable. - Language. -
Confidence. - Uncertainty / human-review flag.

Use word-level alignment where supported. If only phrase-level timing
exists, do not claim word-level accuracy.

For English and Tamil footage: - Detect spoken language. - Support
Tamil-English code-switching. - Preserve names, place names and
colloquial expressions. - Do not translate Tamil into English unless
requested. - Do not rewrite verbatim speech into polished grammar. -
Preserve Tamil Unicode and use a font with correct Tamil glyph
shaping. - Provide review controls for uncertain words and names.

## 3.2 Caption validation

Before rendering: - Compare caption text with transcript. - Check every
caption's start and end against source time. - Ensure start precedes
end. - Detect incorrect overlaps. - Check reading speed. - Split long
captions at natural linguistic boundaries. - Do not split names or short
phrases unnaturally. - Keep captions within vertical-video safe areas. -
Detect missing first/final words. - Check punctuation and meaning. -
Flag low-confidence words for review.

Never fill gaps with guessed dialogue.

## 3.3 Caption controls

Provide editable controls for font family, weight, size, text colour,
highlight colour, outline, shadow, background panel, line spacing,
maximum characters per line, maximum lines, position,
word/phrase/sentence display, keyword emphasis, and entry/exit
animation.

Provide a clean default. Do not animate every word by default. Emphasise
only selected keywords or phrases.

## 3.4 Caption tests

Use a manually verified reference transcript. Measure word error rate
and caption timing error. Detect missing and duplicated words. Visually
inspect Tamil and mixed Tamil-English rendering. Verify the first and
final audible words. Show confidence and review warnings; never claim
100% accuracy.

# 4. Shot and cut detection

Distinguish a real camera cut from movement within a shot.

Combine: - FFmpeg scene-change metrics. - Frame-difference analysis. -
Histogram differences. - Structural similarity / visual discontinuity
where useful. - A shot-boundary model if available. - Manual
confirmation in the timeline.

For each detected boundary record source timestamp, frame number,
confidence, detection method and classification: hard cut, fade,
dissolve, flash or uncertain.

A person moving, camera panning, zooming or lighting changing is not
automatically a new shot.

## Cut placement rules

Cuts must: - Preserve complete words and meaningful phrases. - Avoid
cutting consonants, syllables or speech onset. - Respect natural pauses
where appropriate. - Avoid cutting important gestures unless
intentionally used as a match cut. - Avoid cutting away before a
reaction or conclusion that gives meaning. - Use actual shot boundaries
when they improve continuity. - Prefer clean straight cuts when no
transition is justified.

Use transcript and waveform to locate silence and phrase boundaries.
Never remove pauses blindly; some pauses are expressive.

# 5. Pose, subject and action detection

Use lightweight local computer vision for person detection, pose
estimation and tracking. Select components based on measured performance
and licensing.

Detect or estimate: - Person bounding boxes. - Head and torso
location. - Shoulder and hip landmarks where reliable. - Body
orientation. - Hand and arm movement where visible. - Movement
direction. - Subject entering or leaving frame. - Occlusion. - Multiple
people in the shot. - Broad activity such as standing, seated, walking
or speaking at a lectern only when reliably inferred.

Do not use biometric face recognition or claim identity from a face
match. Pose estimation is for framing and movement analysis. Confirm
identity from user input or reliable source context.

## Pose-aware editorial decisions

A meaningful gesture may be the visual climax of a statement. A reaction
shot may be useful after a statement. Speaker movement may require a
wider crop. Static talking-head footage may need restrained reframing
rather than constant zoom.

Do not add artificial movement just because pose data exists.

## Pose-aware reframing

For 16:9 to 9:16: - Track the primary subject. - Keep face and upper
body comfortably composed. - Smooth crop movement over time. - Avoid
sudden left-right jumps. - Anticipate movement only when tracking
confidence permits. - Keep a second person visible when the interaction
requires both. - Use wider or split composition when a single-person
crop removes context. - Allow manual keyframes and crop overrides. -
Warn when tracking confidence is low.

Never rely on static centre crop alone.

# 6. Editorial structure and accurate cut plan

Every highlight needs a beginning, development and ending.

**Opening:** Start at the beginning of a complete compelling statement,
a visually strong understandable action, or a short truthful hook. Do
not move dialogue out of context.

**Development:** Preserve logical sequence. Remove only genuinely
unnecessary dead time. Keep important reactions and pauses. Use reaction
shots only when they belong to the same context.

**Ending:** End after the complete thought, action or reaction. Preserve
the final word. Avoid abrupt audio cut-offs. Do not append unrelated
footage just to lengthen the clip.

Do not force every clip to 30 seconds. Choose duration according to the
strength and completeness of the moment. A short statement may need
10--15 seconds; a complete answer or exchange may need 35--60 seconds.
These are examples, not fixed limits.

# 7. Three distinct edit versions

For each approved highlight, generate three genuinely different versions
from a shared verified source moment.

## A. Cinematic

-   Strong but truthful opening.
-   Deliberate pacing.
-   Restrained cinematic grade.
-   Motivated push-in or pull-back.
-   Smooth transitions only when justified.
-   Elegant typography.
-   Subtle sound design.
-   Dialogue remains clear.
-   Controlled ending.

## B. High-impact / mass

-   Immediate hook.
-   Tighter pacing while preserving intelligibility.
-   Emphasise meaningful gestures and audience reactions.
-   Strong but readable typography.
-   Punchy cuts and occasional motivated zooms.
-   Beat-synchronised edits only when justified.
-   Avoid excessive flashes, shakes, glitches and sound effects.
-   End on the strongest complete thought or reaction.

## C. Natural / documentary

-   Preserve original atmosphere.
-   Minimal effects.
-   Natural pauses and room tone.
-   Straight cuts where possible.
-   Neutral colour correction.
-   Clear restrained captions.
-   No unnecessary music or zooms.

Each version needs its own edit plan, not just a different colour
filter. Durations may differ if the editorial structure requires it.
Keep all versions based on the same approved highlight unless clearly
marked as alternative highlights.

# 8. Motion graphics direction

Motion graphics support the story; they must not distract.

## Graphic hierarchy

1.  Main spoken caption.
2.  Important keyword emphasis.
3.  Optional contextual label.
4.  Optional name or event/date identifier, only when verified.
5.  Optional end card, only if requested.

Never invent event names, dates, locations, titles or facts.

## Motion behaviour

Use purposeful animation: - Short opacity fade for captions. - Small
position or scale movement for title entry. - Keyword highlight timed to
the spoken word. - Controlled underline or tracking reveal for selected
phrases. - Consistent easing and duration. - Graphic transitions only
between meaningful sections.

Avoid random flying text, constant bouncing, unnecessary spinning,
excessive zoom transitions, competing animations, flashing that harms
readability, and graphics that obscure faces or gestures.

## Starting timing ranges

-   Caption entrance: 120--250 ms.
-   Keyword emphasis: 100--200 ms.
-   Title reveal: 250--500 ms.
-   Section transition: 200--450 ms.

Make timing configurable and test readability at normal speed.

## Editable presets

-   Minimal Editorial.
-   Cinematic Title.
-   Bold Impact.
-   Documentary Lower Third.
-   Vintage Archive Label.
-   Tamil Typography.
-   Clean Subtitle.
-   Keyword Emphasis.

Every preset must expose text, font, colour, position, scale, animation
and timing. Test Tamil glyph shaping with a suitable Tamil font; do not
assume Latin display fonts support Tamil.

# 9. Colour and finishing

Correct exposure and white balance first. Preserve skin tones and
archival authenticity. Avoid crushed shadows and clipped highlights.
Apply a style grade only after correction. Do not fake detail or claim
that upscaling restores missing information.

Each version should have a colour plan: correction, contrast,
saturation, temperature/tint, highlights, shadows and optional
grain/vignette. Heavy LUTs must not be applied to every source.

# 10. Audio editing

Dialogue clarity has priority over music. - Preserve original speech. -
Reduce noise conservatively. - Avoid aggressive denoising artefacts. -
Normalise loudness carefully. - Prevent clipping. - Use music only when
it improves the edit. - Duck music under dialogue. - Preserve meaningful
applause, laughter and crowd reactions. - Use sound effects only when
justified. - Provide a no-music option. - Respect music licensing and
platform rights.

# 11. User instruction system

Create a project-level **Editing Instructions** field.

Example user instructions: - Keep original dialogue exactly. - Use
cinematic style. - Do not use flashy transitions. - Use bold Tamil
captions. - Keep speaker's face centred. - Use only straight cuts. -
Preserve audience reaction. - Do not add background music. - Make the
opening stronger. - Do not crop out the second person.

The system must: 1. Save the exact instruction text. 2. Parse it into
structured constraints. 3. Show the interpreted constraints to the user.
4. Pass constraints to Gemini during analysis and edit planning. 5.
Validate the EDL against the constraints. 6. Flag conflicts instead of
silently ignoring them. 7. Apply instructions to all versions unless
assigned to one version.

An explicit user instruction overrides a generic preset.

# 12. Frame-aware Edit Decision List (EDL)

Before rendering, produce a machine-readable edit plan.

Each timeline segment must include segment ID, source in/out, output
timeline in/out, source frame rate/timebase, shot reference, audio
treatment, caption references, crop/pose reference, transitions, reason
for inclusion, confidence and validation status.

Each cut must include exact source frame or timestamp, cut type, reason,
speech-boundary validation, shot-boundary validation and whether
user-requested or AI-suggested.

Each transition must include type, start/end, duration, shots involved,
reason and compatibility validation.

Use frame-aware timestamps and source frame rate. Do not rely on rounded
whole-second timestamps for final cuts.

## Conceptual JSON schema

``` json
{
  "project_id": "project-id",
  "source_duration_seconds": 0,
  "source_fps": "25/1",
  "user_instructions": [],
  "highlight": {
    "source_in": 0.0,
    "source_out": 0.0,
    "reason": "",
    "confidence": 0.0
  },
  "versions": [
    {
      "name": "cinematic",
      "segments": [],
      "cuts": [],
      "transitions": [],
      "captions": [],
      "motion_graphics": [],
      "reframing": [],
      "audio": {},
      "colour": {},
      "expected_duration": 0.0
    },
    {
      "name": "high_impact",
      "segments": [],
      "cuts": [],
      "transitions": [],
      "captions": [],
      "motion_graphics": [],
      "reframing": [],
      "audio": {},
      "colour": {},
      "expected_duration": 0.0
    },
    {
      "name": "documentary",
      "segments": [],
      "cuts": [],
      "transitions": [],
      "captions": [],
      "motion_graphics": [],
      "reframing": [],
      "audio": {},
      "colour": {},
      "expected_duration": 0.0
    }
  ]
}
```

This is conceptual. Implement complete typed models and validation.
Empty arrays are valid only when no such edit is appropriate; never
fabricate effects just to populate fields.

# 13. Render engine

Use FFmpeg to execute the validated EDL: - Exact source in/out points. -
Preserve audio/video synchronisation. - Handle variable frame rate
deliberately. - Use consistent output frame rate when requested. -
High-quality scaling. - Correct pixel format and colour metadata. -
Appropriate H.264 quality settings. - Render 1080x1920 only when source
quality and crop support it. - Do not upscale low-resolution footage and
claim it has genuine 1080p detail. - No watermark. - No accidental
black/frozen frames. - No broken fonts or missing Tamil glyphs. - No
audio clipping. - No subtitle overflow.

Render a low-resolution preview first. Render full quality after plan
validation and user approval unless automatic rendering is explicitly
enabled.

# 14. Post-render quality control

Inspect the actual output file, not just the edit plan.

Check actual duration, resolution, aspect ratio, frame rate, black
frames, frozen frames, audio presence, clipping/loudness, A/V sync,
caption timing/visibility, safe areas, text/Tamil glyphs, cut positions,
transition durations, crop stability, subject visibility and ending
integrity.

Generate a QC report with PASS, WARNING or FAIL for each check. If a
check fails, identify the responsible segment and make a targeted
correction. Do not regenerate the whole video when one segment needs
repair.

# 15. Feedback learning

Store explicit feedback: approved/rejected version, preferred duration,
cut density, transition preference, caption style, font/colour, motion
intensity, music, reframing and specific corrections.

Use this data to build a persistent editorial preference profile and
pass relevant preferences to Gemini on future projects. Do not claim
Gemini has been retrained unless actual fine-tuning occurred.

# 16. Interface requirements

Provide source preview, transcript with timestamps, scene/shot list,
pose/subject overlay, highlight shortlist, editable timeline, cut and
transition markers, caption track, motion graphics track, music/SFX
tracks, user instruction panel, three-version comparison, QC report and
export controls.

Allow regeneration of only captions, one transition, one graphic, one
segment, one version or the complete edit plan. A minor styling change
must not force full re-analysis.

# 17. Hardware and reliability

Target machine has 8 GB RAM and unknown GPU capability: - Process one
source at a time. - Use proxy media for analysis and preview. - Use
lightweight CPU-capable models. - Avoid loading full-resolution frames
into memory unnecessarily. - Batch frame analysis. - Render
sequentially. - Show progress and actionable errors. - Keep model
selection configurable. - Bound temporary storage. - Never silently fall
back to random clipping if an AI call fails.

If Gemini or transcription fails, show the failed stage and preserve the
source and previous work.

# 18. Rights and source integrity

Only process local footage the user owns, has permission to edit, or is
otherwise authorised to use. A video URL or search result is not proof
of editing rights. Do not bypass platform restrictions, download
protections or access controls. Do not use unlicensed commercial film
music. Preserve context and do not create misleading edits.

# 19. Implementation phases

## Phase 1 --- Audit

Trace the complete path from ingestion to transcription, highlight
selection, EDL, FFmpeg and QC. Identify exact causes of inaccurate
captions and random cuts. Deliver a report with file paths, functions,
defects and repair plan. Do not rewrite everything before this audit.

## Phase 2 --- Caption reliability

Implement transcript alignment, language handling, confidence warnings
and caption validation. Test against a manually verified transcript.

## Phase 3 --- Scene, cut and pose analysis

Implement shot-boundary detection, person/pose tracking, confidence
scores and visual overlays.

## Phase 4 --- Editorial plan

Implement candidate selection, frame-aware EDL, user instruction parsing
and validation.

## Phase 5 --- Motion graphics and rendering

Implement three distinct styles, typography, transitions, sound design
and deterministic rendering.

## Phase 6 --- Post-render QC

Inspect actual rendered files and produce a QC report.

## Phase 7 --- Feedback

Persist user preferences and apply them to future plans.

At the end of every phase report what was wrong, what changed, exact
files changed, what works, what remains incomplete, how to test it and
known limitations.

# 20. Acceptance tests --- mandatory

Use authorised test footage with a known transcript and manually
reviewed shot boundaries.

### Test A: Clear interview

-   Captions match spoken words.
-   Captions align with audio.
-   No mid-word cuts.
-   Answer retains context.
-   Three distinct versions render.

### Test B: Multi-shot stage footage

-   Real camera cuts detected.
-   Camera movement is not misclassified as a cut.
-   Audience reactions are not arbitrarily removed.
-   Pose tracking does not jump between people.
-   Crop keeps intended speaker visible.

### Test C: Tamil or Tamil-English footage

-   Tamil script renders correctly.
-   Mixed-language phrases are preserved.
-   Uncertain names are flagged.
-   Captions do not silently translate or rewrite speech.

### Test D: User instruction compliance

Use: "Use straight cuts only, preserve original dialogue, no background
music, bold Tamil captions, and keep both people visible."

Verify parsing, edit-plan compliance, renderer compliance and QC
detection of violations.

### Test E: Three-version distinction

Verify that cinematic, high-impact and documentary versions differ in
actual timeline decisions, not only colour filters.

### Test F: Failure handling

Simulate Gemini failure, transcription failure and low-confidence
tracking. The app must show a clear warning and must not generate a
random clip as fallback.

Do not declare completion until these tests pass and sample rendered
outputs are available for review.

------------------------------------------------------------------------

# FINAL INSTRUCTION TO ANTIGRAVITY

Start with **Phase 1: Audit**.

Do not immediately create more UI or decorative effects. Trace why
captions are wrong and cuts are random. Fix the underlying data and
decision pipeline.

The required result is an editor that understands the footage, produces
accurate reviewable captions, detects real shot boundaries, uses subject
movement and poses for framing, makes frame-aware editorial cuts,
creates purposeful motion graphics, follows written instructions,
produces three genuinely different versions, and checks the rendered
video before calling it complete.

Never claim accuracy without testing against reference footage. Never
invent dialogue, timestamps, poses or event details. When uncertain,
expose uncertainty and request review.
