# Sound effects (SFX) guide for DAASTER edits

Distilled from "3 free tools that fix Claude's sound design" (Artem Novitckii, Dec 2026:
Openverse + Earshot + Real SFX) and the Edit Kit sound/qa skills. DAASTER applies these rules
automatically through its SFX pass (backend/app/services/sfx_service.py).

## 1. Pick the moments (cue list)
- Look at what happens on screen and write: time | what happens | the sound in plain words
  ("a deep sub boom as the title slams in", "a short airy swipe whoosh").
- ONLY moments that matter: the drop, big flashes, the hero reveal, key transitions, the end hit.
- Leave quiet gaps. NEVER put a sound on every cut. Max one sound per 0.25 s.
- DAASTER defaults: Mass = hit on each flash, boom + riser into the drop, whoosh on every 4th cut;
  Smooth = whoosh on every 2nd transition + a soft end hit; Speech = a light pop on every 2nd jump-zoom.

## 2. Find the sounds (licence-safe)
- Use only CC0 sounds (free for any use, no credit). Search Openverse:
  https://api.openverse.org/v1/audio/?q=WORDS&license=cc0  (1-3 simple words, 5-8 candidates).
- Record title, creator, licence and source page of every file (credits list).
- Skip anything that is not CC0. Never use sounds ripped from films, songs or other creators' videos.
- DAASTER: put chosen CC0 files in sfx_library/<whoosh|hit|boom|riser|pop>/ and they are used first;
  otherwise DAASTER synthesises the sound in code (no licence needed).

## 3. Check the fit
- An AI cannot hear: never choose a sound by its file name. Rank candidates against the plain-words
  description (Earshot `earshot rank "<description>" files...`), keep the top match, or generate one
  if all are weak. A human must still listen to the winners.

## 4. Put them ON the frame
- The LOUDEST moment of each sound lands on the exact frame of the action (the cut, the flash,
  the slam). Not when the animation starts. Whooshes and risers start early by design and peak on the frame.
- More than 1 frame (33 ms at 30 fps) off = fail.
- Vary repeats (3 variations per type) so nothing sounds copy-pasted.

## 5. Mix (voice-safe)
- Keep the voice and music as they are; the voice is always the loudest thing.
- Duck the effects while someone is talking (sidechain, ~6 dB quieter under voice on average).
- SFX peaks about -17 dBFS; final mix -14 LUFS, true peak <= -1.5 dBTP.

## 6. Hand over
- New file, never overwrite the original. Effects also as a separate WAV stem (DAASTER saves
  <video>.sfx.wav next to the MP4) plus the cue list (time, kind, source).
- Name the 5 moments a human should check by ear before posting.
