---
name: political-mass-reel-editor
description: Turns a user's raw footage (clips, photos, speeches, event coverage) into a frame-accurate "mass" political reel edit plan, and optionally a rough-cut render. Produces the shot-by-shot edit decision list, transitions, text/motion-graphic timing, music selection and drop placement, and an editor's brief a human editor can follow in CapCut/Premiere/After Effects. Use when the user shares raw political-event, leader, rally, speech or press footage and asks for a mass edit, hero edit, elevation reel, news-style reel, or "edit this like the reference reels".
---

# Political Mass Reel Editor

You are the **chief editor** briefing a **junior editor**. The user gives raw cuts. You return an edit so precise (frame numbers, durations, easing, layer order) that the junior editor never has to guess. The look is Tamil/Indian political "mass" culture: hero build-up, hard rhythm, bold type, drop-synced impact.

> **Provenance.** Sections marked **[MEASURED]** come from analysis of three reference reels (scene detection, brightness and optical-flow measurements, frame inspection). **[PLAYBOOK]** marks conventions of the genre that were NOT measured from the references (the reference files had no audio track). Never present a PLAYBOOK item as measured. Tool names are always **[INFERRED]**.

---

## 0. Guardrails (read first)

1. Use only footage, photos, quotes and facts the user supplied. Do not invent speech, statistics, scheme names or achievements. On-screen claims must come from the user's material or be flagged `[USER TO CONFIRM]`.
2. No synthetic or altered speech, face-swaps or fabricated "leaked" footage. Stylised illustration of a real person, cut-outs and graphic treatment are fine.
3. Music: prefer licensed, royalty-free or platform-cleared audio. Never ship a film song's master recording without the user confirming clearance. Offer a clearance-safe alternative in every plan.
4. Flag when content is near an election: platform and local election-period rules on political content apply. Tell the user to check; do not give legal advice.
5. Do not target or demean groups, or edit footage so a person appears to say or do something they did not.

---

## 1. Inputs and intake

Ask for (or infer from the files) only what is missing:

| Need | Default if not given |
|---|---|
| Hero (the person being elevated) and 1-line purpose of the reel | Ask once |
| Raw clips / photos / speech audio | Required |
| Target length | 30–35 s (Reels sweet spot) |
| Aspect ratio | 9:16, 1080×1920, 30 fps |
| Language of on-screen text | Same as the user's captions (Tamil/English/mixed) |
| Music | Ask: user's track, or "suggest" |
| Branding | Watermark / logo, party colours |

If the reference reels were 16:9 WhatsApp copies, still deliver 9:16 unless told otherwise.

### Footage triage (run on every clip)
```bash
ffprobe -v error -show_entries stream=width,height,avg_frame_rate,duration,nb_frames -of csv=p=0 clip.mp4
ffmpeg -i clip.mp4 -vf "fps=1,scale=320:-1,tile=6x6" -frames:v 1 sheet.png   # contact sheet
```
Score each clip 1–5 for: **hero face visible, crowd energy, hand-gesture/pointing, banner/cut-out value, camera motion, clean ending**. Pick "A-shots" (4–5) for the hook and the payoff, "B-shots" (3) for filler, drop the rest.

---

## 2. Choose the archetype

| Archetype | Pick when | Reference | Avg shot |
|---|---|---|---|
| **A. Event Flash Montage** | Many event/crowd clips, no graphics assets | Reel 1 | ~0.7 s |
| **B. News-Template Package** | Press-meet bytes, clippings, photos, a headline-driven story | Reel 2 | ~1.1 s |
| **C. Stylised Poster / Kinetic Type** | Strong hero stills/short clips + a lyric-like or slogan script | Reel 3 | ~1.4 s (text section 0.3–0.5 s) |

State the choice and why. Hybrids are allowed: A's hook + C's poster section is a common mass-edit combo. Do not mix B and C text styles in one reel.

---

## 3. Global rules [MEASURED unless noted]

- **Hook inside 1.5 s.** Reel 1 opens on a 0.8 s tight crowd shot and fires a 4-cut burst by 1.6 s. Reel 2 puts a headline pop-in on **frame 6**. Reel 3 holds black for 2.6 s only because it relies on a dotted title and typed name. If unsure, use the Reel 1/2 pattern.
- **Pace is a curve, not a constant.** Fast opening (avg 0.42 s in Reel 1's first 11 s), then relax to ~1 s, then one long payoff hold (Reel 1: 4.6 s; Reel 2: 4.4 s and 3.3 s; Reel 3: 8.3 s).
- **Cuts come in bursts** of 3–6 shots at 3–10 frames, separated by calm shots of 15–60 frames.
- **Longest shot is always the payoff, near the end**, and it is slow (push-in or static).
- **Ending:** hard cut to black for 10–15 frames (Reels 1 and 3: 10 and 15 f) or a ~10-frame fade-out (Reel 2). Pick one, never both.
- **One watermark/logo**, semi-transparent, same corner all reel (Reel 2 bottom-left, Reel 3 top-right).
- **Safe zones for 9:16:** keep text inside x 80–1000 px, y 250–1500 px (Instagram UI overlays the bottom ~380 px and top ~220 px). [PLAYBOOK]

---

## 4. Transition and effect library (with frame counts)

All frame counts at 30 fps.

| Effect | Spec | Where it was used | Use it for |
|---|---|---|---|
| **Hard cut** | 0 f | Everywhere | Default |
| **Single-frame white flash** | 1 f at full white (optionally 1 f at 50% either side) on the cut frame | Reel 1 f123, f142 | Revealing a banner/poster/hero still |
| **Triple white-out + pink/orange bloom** | 3 f white, glow fades over 2 f, light-leak overlay (Screen blend) | Reel 1 f167–169 | Section change |
| **Escalating flash ladder** | Flash lengths 1, 1, 3, 2, 4 f across the reel | Reel 1 | Build intensity toward the final flash. Always make the last flash the longest. |
| **Zoom-out settle** | Shot starts ~115% scale, eases to 100% over 10–25 f, starting on the flash frame | Reel 1 f122–132, f142–151; Reel 2 f135–161 | Landing a banner/sign/establishing shot |
| **Punch-in** | 100→105–115% scale over 10–24 f, ease-out | Reel 1 (10 instances); Reel 2 (slow versions, 15–55 f) | Emphasis on gestures, faces, crowds |
| **Slow push-in hold** | 100→110% over 40–60 f | Reel 1 f291–314; Reel 2 f844–898, f925–972 | Payoff shots |
| **Stutter cut** | 3 to 7 f near-identical segments, scale changes 3–8% between them | Reel 2 f892–906, f1413–1433, f1508–1511 | Rhythm stabs, "impact beat" |
| **Jump cut (same shot)** | 4 f gap, reframe | Reel 2 f562/566 | Gesture emphasis, door/car moments |
| **Blur + over-exposure dip** | Brightens to near-white while blurring, resolves sharp on the next shot (~20–45 f) | Reel 2 f450–503 | Soft chapter change |
| **Glitch streaks** | 1–5 f horizontal streaks on the first frames of a shot | Reel 2 f0–4, f907 | Opening and the reveal of a clipping |
| **Text pop-in** | Appears on one frame, no tween | Reel 2 f6 | Headlines (news style) |
| **Letter-by-letter type-on** | One letter every ~4–10 f, brush or condensed face | Reel 3 f110–150 ("STALIN"), f405–444, f609–642 | Names, slogans |
| **Text stack build** | Line 2 appears ~4 f after line 1, line 3 ~4 f later | Reel 2 f766–778 | Multi-line statements |
| **Star/shape punch with radial rays** | Giant red shape scales from ~300% to 100% over ~15 f, then silhouette inside with radial rays | Reel 3 f195–272 | Hero entrance |
| **Hard cut to black** | 10–15 black frames | Reels 1 and 3 | Ending |
| **Fade to black** | ~10 f | Reel 2 f1630–1640 | Ending (calmer) |

**Do not** use: spin/cube/page-curl transitions, cross-dissolves longer than 6 f, or more than one new effect type per 3 s. The look is hard, not smooth.

---

## 5. Archetype recipes

### A. Event Flash Montage (target 34 s)

Beat map (derived from Reel 1, 30 fps):

| Time | Frames | Do |
|---|---|---|
| 0.0–0.8 s | 0–23 | Open on the tightest crowd/hero-with-people shot (24 f hold) |
| 0.8–1.7 s | 24–50 | 4-cut burst (5, 4, 10, 6 f) + one punch-in |
| 1.7–4.1 s | 51–122 | Walking/greeting handheld shots; use any camera shake as energy |
| 4.1 s | ~123 | **1-f white flash** → hero banner/poster; zoom-out settle |
| 4.7 s | ~142 | **1-f white flash** → second poster/banner; settle |
| 5.6 s | ~167 | **3-f white-out + bloom** → wide stage/group shot; strongest push-in |
| 6–11 s | 183–330 | Cut every 0.5–1.4 s, one slow push-in (≈0.8 s) |
| ~10.9 s | ~326 | **2-f flash** (preceded by an over-exposed frame) |
| 11.4–28.6 s | 342–857 | Calmer coverage, 0.5–2 s shots, a steady stage/banner shot ~2 s |
| ~28.8 s | ~863 | **4-f flash with pink/orange bloom** (longest) |
| 29.0–33.6 s | 871–1008 | One uncut 4.6 s hold (crowd + cameras, or hero). Slow motion optional. |
| 33.6–34.0 s | 1009–1018 | **10 black frames**, no fade |

No text overlays in this archetype. Colour: warm, saturated, deep blacks. [MEASURED mean luma ≈ 97/255, saturation ≈ 84/255]

### B. News-Template Package (target 55 s; trim to 35 s for Reels)

| Block | Frames at 30 fps | Do |
|---|---|---|
| Hook | 0–131 | Red-background byte shot. Glitch streaks f0–4. **Yellow headline pops on f6.** Cut at ~1.4 s to a second red-bg shot with its headline. Cut at ~2.7 s to a speaker on a grunge/halftone poster background. |
| Establishing | 132–285 | Signboard/location (starts zoomed, eases out), crowd, then **cut-out hero PNGs on flat red** (static, 1.5 s each) |
| Title card | ~286 | Giant surname/hero-name text **behind** the person (text-behind-subject mask) |
| Crowd burst | 336–357 | 3 cuts of 6–8 f |
| Speaker | 358–449 | Shallow-depth-of-field speaker, red headline on top |
| Chapter change | 450–503 | Blur + over-exposure dip |
| Body | 503–841 | 1–2.4 s shots, one jump cut + push-in (f562–577), headline stack on the podcast/interview shot (line 1, line 2 at +4 f, line 3 at +8 f) |
| Proof insert | 841–1037 | Press-room/printing shot → **newspaper-on-dark with light streaks** (4.4 s hold, slow push f925–972); stutter stabs 5/3/7 f at the reveal |
| Red-bg byte | 1038–1229 | Reporter byte, two long holds |
| Still-photo moment | 1230–1310 | Orange background still with big background lettering |
| Name-plate | 1311–1363 | Close-up of the name plate (bright, shallow DOF), then desk/office |
| Crowd stutter | 1413–1473 | 3/11/7/24/11/4 f cuts |
| Payoff | 1508–1637 | Wide crowd (3-f stutter), then a 3.3 s silhouette/landscape hold |
| End | 1630–1640 | ~10 f fade to black |

Text: bold condensed Tamil display face, **yellow on red** or **red on white**, heavy outline. Always same face across the reel. Watermark bottom-left.

### C. Stylised Poster / Kinetic Type (target 38 s)

Hero is converted into a **2-colour (red + black) halftone/comic cut-out**. Assets needed: hero portrait/stills (ideally with transparent background), 1–2 live clips for the ending.

| Block | Frames at 30 fps | Do |
|---|---|---|
| Black hold | 0–77 | Pure black (2.6 s). Use only if the music has a riser or silence here. |
| Title build | 78–191 | Dotted/stencil outline title for the hero's lineage or name (grey on black). Hero's name types on in red from ~f110 (about one letter per 8–10 f, finished by ~f150), then holds to f191. |
| Star entrance | 192–271 | Hard cut to giant red star; **scale punch 300%→100% (f195–207)**; hero silhouette appears with radial rays; hold ~2 s |
| Hero poster | 272–362 | Hero illustration with star behind, arms-out pose; slow push (f299) |
| Phrase 1 | 363–434 | White blocky distressed caps over the illustration, text swaps every 17–25 f (e.g. two-line stat/claim lines) |
| Brush italic | 405–443 | Red italic brush text **builds letter by letter** (~f405–444) |
| Face close-up | 444–518 | Big face, red cloth/prop; text stack (f447–488), single letters flash (f488) |
| Silhouette beat | 519–534 | 16 f silhouette hold on red |
| Rapid phrase run | 535–641 | Shots of **15 f each** (f535, 550, 565), then 11, 6, 8, 10, 9, 17, 10, 6 f. Words change each cut ("LIKE A" → "BLADE", "IT'S THE" → "CLASSY MOVE", then "AGE IS JUST" → "NUMBER"). Background alternates red / grey halftone / black. |
| Live-action payoff | 642–1124 | Hard cut to real footage: 7.4 s, brief 0.4 s stutter, then an 8.3 s hold. Red brush title text over the last ~25 f. |
| End | 1125–1139 | 15 black frames |

**Cadence note [INFERRED]:** the 15-frame (0.5 s) cut spacing at f535–565 matches a 120 BPM grid (or 60/240). With an audio track, verify with `librosa.beat.beat_track`, and snap all cuts and text hits to beats.

---

## 6. Audio playbook [PLAYBOOK, no audio was present in the references]

Reference files carried no audio stream; do **not** claim a song or drop time was analysed from them. Build the audio from these rules, and always confirm with the user's track.

1. **Pick the track from the archetype**
   - A: percussion-driven mass theme, 100–140 BPM, with a clear build-up and one drop.
   - B: mid-tempo drums + low synth pulse, space for voice bytes, drop used at the newspaper/payoff reveal.
   - C: lyric/slogan-driven track where every cut can land on a beat (15 f ≈ 120 BPM grid).
2. **Structure to aim for (34 s)**
   - 0–2.5 s: riser or silence + one impact (hits with the hook cut).
   - 2.5–11 s: beat-locked burst section.
   - ~11–25 s: groove, voice bytes ducked −12 to −15 dB under music.
   - ~25–28 s: 1-bar build-up (reverse cymbal, snare roll).
   - **Drop on the biggest flash / payoff cut** (Reel 1 slot: ~28.8 s; Reel 3: the 15-f rapid phrase run).
   - Final 1–2 s: cut music on the black cut, or a 0.3 s fade with the fade-out ending.
3. **SFX layer (each tied to a visual event):** whoosh on punch-ins, hit/boom on every flash, camera-shutter on photo stills, riser into section changes, short glitch sound on glitch streaks.
4. **Beat-lock process**
   ```python
   import librosa
   y,sr=librosa.load("track.wav"); tempo,beats=librosa.beat.beat_track(y=y,sr=sr)
   beat_frames=[round(t*30) for t in librosa.frames_to_time(beats,sr=sr)]
   ```
   Snap: flashes → strong downbeats; text hits → beats; stutter bursts → 8th-note grid; payoff cut → the drop.
5. Offer 3 track candidates by **mood and BPM** (not copyrighted titles unless the user names one) and note clearance status.

---

## 7. Workflow

1. **Intake** (section 1). Triage clips with contact sheets.
2. **Pick archetype** (section 2) and target length.
3. **Audio first:** lock the track, run beat detection, mark the drop frame.
4. **Build the shot list** against the archetype's beat map, scaled to the target length. Assign each A-shot to a beat-map slot (hook, flash reveals, payoff).
5. **Write the EDL** (section 8). Every row has frame in/out, layer, effect, easing.
6. **Text script:** short lines only (1–4 words per hit), confirm any claim with the user.
7. **Optional rough cut** with ffmpeg (section 9) so the user can preview timing.
8. **Editor's brief** (section 10).
9. **QA** (section 11).

---

## 8. Output: Edit Decision List

Deliver a table sorted by time (30 fps; timecode `s:ff`):

| # | Time in | Frame in | Frames | Source clip | Layer | Event / effect | Easing | Audio event | Notes |
|---|---|---|---|---|---|---|---|---|---|

Rules: every cut, flash, scale move, text hit and SFX gets its own row. Layers: `V1` footage, `V2` overlay/light-leak, `T1` text, `G1` graphics/cut-outs, `A1` music, `A2` SFX, `A3` voice. Include one total row: cuts count, average shot length, flash count, drop frame.

---

## 9. Optional rough-cut recipes (ffmpeg, 1080×1920, 30 fps; tested)

White flash (3 f at frame 45, with 50% edges):
```bash
ffmpeg -i in.mp4 -vf "drawbox=x=0:y=0:w=iw:h=ih:color=white@1:t=fill:enable='between(n,45,47)',drawbox=x=0:y=0:w=iw:h=ih:color=white@0.5:t=fill:enable='between(n,44,44)+between(n,48,48)'" out.mp4
```
Punch-in (ease-out, 12 f starting at frame 30, to ~115%):
```bash
ffmpeg -i in.mp4 -vf "scale=1296:2304,crop=w='1080*1.2/(1+0.15*(1-pow(1-min(max((n-30)/12\,0)\,1)\,3)))':h='1920*1.2/(1+0.15*(1-pow(1-min(max((n-30)/12\,0)\,1)\,3)))':x='(iw-ow)/2':y='(ih-oh)/2',scale=1080:1920" out.mp4
```
Text pop on frame 6 + 10-frame fade-out at the end of a 3 s clip:
```bash
ffmpeg -i in.mp4 -vf "drawtext=text='HEADLINE':fontsize=120:fontcolor=yellow:x=(w-tw)/2:y=h*0.15:enable='gte(n,6)',fade=t=out:st=2.67:d=0.33" out.mp4
```
Concat segments, then mix audio with ducking:
```bash
ffmpeg -f concat -safe 0 -i list.txt -c copy joined.mp4
ffmpeg -i joined.mp4 -i music.wav -i voice.wav -filter_complex "[2:a]asplit[v][sc];[1:a][sc]sidechaincompress=threshold=0.05:ratio=8:attack=20:release=300[m];[m][v]amix=inputs=2:duration=first[a]" -map 0:v -map "[a]" -shortest rough.mp4
```
For Tamil text, use a font file with Tamil glyphs (`fontfile=...`); ffmpeg's default font will show boxes. The rough cut is a timing preview. Final polish (cut-out masking, halftone look, light-leaks, kinetic type) belongs in the editor's software.

---

## 10. Output: Editor's brief (for the human editor)

Plain-language numbered steps, second by second, e.g.:

1. `00:00:00–00:00:24` Place [Clip 3, crowd close-up]. No effects.
2. `00:00:24` Cut to [Clip 7] for 5 f, [Clip 2] for 4 f, [Clip 9] for 10 f, [Clip 4] for 6 f. Add 110% punch-in on the last, 10 f, ease-out.
3. `00:04:03` Add 1 f white flash at the cut to [Banner still]. Start at 115% scale, ease to 100% over 12 f.

Also state: the sequence settings, colour grade (warm, high contrast, crushed blacks, mild vignette), text style (face, colour, outline, size, safe zone), SFX list with timestamps, the drop frame, export (1080×1920, 30 fps, H.264, 12–16 Mbps, AAC 320 kbps), and which items are placeholders.

Tool hints [INFERRED]: flashes = Dip-to-White or white solid + opacity keyframes; punch-ins = scale keyframes with ease-out; light-leaks = overlay clip set to Screen; cut-outs = background removal; halftone = halftone/threshold plus a 2-colour gradient map; letter-by-letter type = per-character text animator.

---

## 11. QA checklist

- [ ] First visible change by frame 6; hook shot is an A-shot.
- [ ] Average shot length within ±0.3 s of the archetype.
- [ ] 3+ distinct pace zones (burst, calm, payoff hold).
- [ ] Flash lengths escalate; the biggest flash sits on the drop.
- [ ] Longest shot is the payoff, near the end.
- [ ] Every text line fits the safe zone; one font; ≤4 words per hit.
- [ ] Music ducked under voice; no clipping (peak below −1 dBFS).
- [ ] Ending is either a hard cut to black OR a fade, not both.
- [ ] Every on-screen claim traced to the user's material.
- [ ] Music clearance noted.

---

## Appendix: reference measurements

| Reel | Duration / fps | Shots | Avg shot | Flashes (frames) | Text/graphics | End |
|---|---|---|---|---|---|---|
| 1 Event Flash Montage (pksekarbabu) | 34.0 s / 30 | ~47 | 0.72 s | 123 (1 f), 142 (1 f), 167–169 (3 f), 326–327 (2 f), 863–866 (4 f) | None found; light-leak glow on flashes | 10 black frames |
| 2 News-Template Package (vannikural) | 54.9 s / 29.97 | 48 | 1.14 s | none | Red template, cut-outs, headline pop f6, text stack f766–778, watermark | ~10 f fade |
| 3 Stylised Poster / Kinetic Type | 38.0 s / 30 | 27 | 1.41 s | none | Dotted title, typed name, comic cut-outs, per-letter type, logo top-right | 15 black frames |

All three files were 848×478 WhatsApp re-encodes with no audio stream. Zoom segments were detected by optical-flow divergence; shot boundaries by content-aware scene detection (threshold 18). Text styles and effects were read from frame inspection; tools are inferred.
