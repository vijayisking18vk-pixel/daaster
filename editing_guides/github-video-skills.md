# Rules from the GitHub video skills the user installed (Dec 2026)

Sources: claude-shorts (AgriciDaniel), ghost-editor (kurbaitaev), motion-skills (iart-ai), HyperFrames skills
(heygen-com), ffmpeg-skill (kajisho5). Full texts are in editing_guides/library/github-video-skills/.
Transcription stays ElevenLabs Scribe (Whisper is only the fallback).

## Picking the moment (claude-shorts scoring rubric)
Score every candidate stretch 0-100 on five things, weighted:
- **Hook 30%**: the first 3 s must stop the scroll - a bold or contrarian claim, a curiosity gap, a value promise,
  a mid-action start. "So today I want to talk about..." scores 10-40. Specific numbers, named people or places,
  and "I did / we did" experience add 5-10.
- **Stands on its own 25%**: someone who never saw the rest must understand it. Red flags: "as I said earlier",
  "going back to", he/she/this/that with nothing before it, ending mid-sentence.
- **Emotion 20%**: conviction, a surprising reveal, humour, a personal story beat a flat list of facts.
- **Value 15%**: concrete steps, numbers, results; penalise stretches that are >30 % filler or repetition.
- **Payoff 10%**: end on a punchline, a result, a call to action, or at least a finished thought.
Skip anything under 60. Peak engagement 25-40 s; 15-55 s is fine.

## Cutting speech (ghost-editor + claude-shorts)
- Cut on WORD times, never on whole-segment times. In = first word - 0.10 to 0.15 s; out = last word + 0.20 to 0.30 s
  (only into silence, never into a neighbouring word).
- Extend an ending to the next sentence end if it is within 3 s.
- Keep a one-breath run of sentences as one piece. Leave about 0.2 s of breath between sentences.
- Remove false starts and repeated takes: keep the later, fluent attempt of a sentence.
- Hide a jump cut with a shot-size change or a very short dissolve (0.2 s), NOT a zoom on every cut - at most three
  punch-ins in a whole reel. Calibration from top reels: ~95 % of transitions are hard cuts, median shot ~3 s on talking heads.
- The picture must cover the whole reel: never leave a black tail after the voice ends on talking-head edits
  (hold the last frame).

## Captions and text (ghost-editor, HyperFrames captions-overlay, lower-thirds)
- Captions never cover the face; keep them in the lower band below the chin or the upper band above the head.
- Captions >= 48 px tall at 1080x1920 with >= 3:1 contrast; light accent colours need dark text.
- One idea on screen at a time; it leaves when the line moves on. One card in a band at a time.
- Key facts (numbers, names, results) land ON the word that says them; context can arrive ~6 frames early;
  punchlines wait for the reveal word.
- Name straps / lower thirds: small (name ~50-80 px at 1080p, role about half), inside the 5 % safe area, on their
  own backing band so they read over any footage, still while being read, motion only on the way in and out.
- No em dashes in on-screen text. Never show words the speaker did not say.

## Motion (motion-skills animation-principles + motion-art-direction, HyperFrames motion doctrine)
- Pick ONE motion language per edit and reuse it: one easing family, one timing unit, one transition family.
  Mixing styles reads as "cheap".
- Enter = ease-out (fast in, soft settle), exit = ease-in, move = ease-in-out. Linear only for loops.
  Political / mass energy = "Energetic": 100-250 ms moves, 15-30 % overshoot on hits.
- Durations: small text 200-400 ms, full-screen cards 400-800 ms, camera-style pushes 0.8-2 s.
- Stagger grouped lines 40-80 ms apart; hold still >= 0.3 s after each beat; no idle wobble.
- How a shot exits sets how the next enters (direction continuity); stillness before the climax makes it land.
- Restraint: decide what NOT to move. Fewer, clearer graphics beat one per line.

## Talking-head treatments (talking-head-b-roll)
For each line choose: **A speaker** alone (opening line, opinion, emotion, call to action, closing line),
**B overlay** (a key word, number or logo beside the face), or **C cover** (full-frame graphic for numbers,
steps, comparisons). Open on A and close on A; no A stretch longer than ~8 s; C stretches 3-8 s.

## Sound and delivery (ghost-editor, ffmpeg-skill)
- Voice loudness fixed first; music ducks under every spoken line; SFX are relative to the voice
  (whoosh about -12 dB, impact about -8 dB vs the voice peak) and never sit on top of a word.
- Audible SFX about 0.4-0.9 per 10 s, on graphics rather than on every cut.
- Deliver H.264 1080x1920 30 fps, -14 LUFS, true peak <= -1 dB.
