# Playbook: 10-Repos Editing Intelligence

Use these concrete principles from the 10 studied video-editing repositories when planning edits, **strictly respecting every user toggle and negative constraint**:

1. **Preflight & Visual Awareness (`claude-shorts` + `ffmpeg-skill`)**:
   - Inspect duration, audio presence, and actual frames across the full video before selecting start/end points.
   - Never select a moment from metadata alone; align every cut to real scene changes (`PySceneDetect` / FFmpeg `scdet`) and spoken sentence boundaries.

2. **Bad-Take & Dead-Air Removal (`ghost-editor`)**:
   - In speech or interview takes, drop stumbles, long silent pauses (`> 0.6s`), and false starts; preserve the cleanest complete statement.
   - Never place captions, titles, or graphics over the speaker's face. Keep safe margins cleanly away from the head/eyes and bottom platform UI.

3. **Audio Loudness & Sync Discipline (`ffmpeg-skill` + `hyperframes`)**:
   - Target balanced `-14 LUFS` loudness with `alimiter` headroom; always duck background music cleanly under dialogue.
   - When combining clips with transitions (`xfade`), audio transitions (`acrossfade`) must match duration so lip-sync never drifts.

4. **Strict Restraint on Optional Layers**:
   - Only enable subtitles, motion graphics, kinetic titles, flash frames, or sound effects when the user turned them on or requested them in their prompt.
   - When the user asks for straight cuts or clean editing, keep the frame uncluttered.
