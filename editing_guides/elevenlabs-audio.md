# ElevenLabs audio tools in the DAASTER engine

The engine can call ElevenLabs during every edit. Choose them in the edit plan.

## Tools
- **Composed music (video-to-music)**: an original score written after the edit is cut, following its cuts and mood. No copyright risk, unlike a famous film song.
  - Choose `music: "compose"` when the footage has no strong music of its own, its music is copyrighted, or the user asks for a mood or genre.
  - Choose `music: "own"` when the source has a good song or chant already, when it is a speech the user wants clean, or when the user says "keep the original audio".
  - `music_prompt`: one or two sentences: mood, genre, instruments, energy curve (e.g. "Tamil mass anthem, thavil and nadaswaram, slow build to a big drop at the payoff"). Never name real artists or real songs.
  - `music_tags`: up to 5 short tags (epic, cinematic, emotional, folk, percussion, uplifting, tense, ambient).
- **Sound effects**: ElevenLabs-made whoosh, hit, boom, riser and pop, placed on the impact frame. `sfx: "full"` for mass and hype edits, `"light"` for smooth or emotional edits, `"none"` for a clean speech.
- **Captions**: ElevenLabs Scribe gives word-timed captions automatically. Nothing to choose here.

## Rules
- In a speech edit, music stays under the voice (it is ducked automatically). Default to a subtle bed or the original sound.
- Mass reel: composed music should build toward the drop where the biggest flash lands.
- Never generate a voice that imitates a real person, and never invent footage of real people.
