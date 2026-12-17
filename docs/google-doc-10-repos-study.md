# Google Doc Complete Study — 10 GitHub Repos & Video Editing Architecture

Source Google Doc: `https://docs.google.com/document/d/1GbO5-65WHRE1mXQr_0WAi2YvYaoVBrZc6W6RBIVls68/mobilebasic?urp=gmail_link`

---

## Verbatim Document Contents (All Lines & Links)

1. **HyperFrames**  
   *"Claude edits your footage or builds whole videos in HTML, then renders them to MP4."*  
   GitHub: https://github.com/heygen-com/hyperframes  
   Instagram reference: https://www.instagram.com/innovation/ (`@innovation`)

2. **FFmpeg Skill**  
   *"Gives Claude 42 local FFmpeg tools to cut, trim, caption and export your clips."*  
   GitHub: https://github.com/kajisho5/ffmpeg-skill  
   Instagram reference: https://www.instagram.com/innovation/ (`@innovation`)

3. **Whisper**  
   *"Turns the speech in any video into timestamped text, so Claude can edit by words."*  
   GitHub: https://github.com/openai/whisper  
   Instagram reference: https://www.instagram.com/innovation/ (`@innovation`)

4. **yt-dlp**  
   *"Downloads video and audio from YouTube and thousands of other sites, ready to edit."*  
   GitHub: https://github.com/yt-dlp/yt-dlp  
   Instagram reference: https://www.instagram.com/innovation/ (`@innovation`)  
   *(DAASTER Policy Note: YouTube downloading remains disabled to comply with YouTube API Terms of Service; use authorised local uploads and Google Drive imports.)*

5. **Claude Shorts**  
   *"Turns long videos into vertical Shorts and Reels with animated captions."*  
   GitHub: https://github.com/AgriciDaniel/claude-shorts  
   Instagram reference: https://www.instagram.com/innovation/ (`@innovation`)

6. **Ghost Editor**  
   *"Turns a raw talking-head take into a polished reel with captions and motion."*  
   GitHub: https://github.com/kurbaitaev/ghost-editor  
   Instagram reference: https://www.instagram.com/innovation/ (`@innovation`)

7. **Motion Skills**  
   *"50+ skills that teach Claude motion graphics, kinetic text and animation."*  
   GitHub: https://github.com/iart-ai/motion-skills  
   Instagram reference: https://www.instagram.com/innovation/ (`@innovation`)

8. **Awesome Claude Video Skills**  
   *"A tested, security-graded list of hundreds of Claude video skills."*  
   GitHub: https://github.com/zhuyansen/awesome-claude-video-skills  
   Instagram reference: https://www.instagram.com/innovation/ (`@innovation`)

9. **Three.js Skills**  
   *"Teaches Claude current Three.js so it can build 3D scenes and animations."*  
   GitHub: https://github.com/CloudAI-X/threejs-skills  
   Instagram reference: https://www.instagram.com/innovation/ (`@innovation`)

10. **MotionClone**  
    *"Copies the motion from a reference video onto new AI-generated clips."*  
    GitHub: https://github.com/LPengYang/MotionClone  
    Instagram reference: https://www.instagram.com/innovation/ (`@innovation`)

---

## Deep Technical Study of Every Linked Repository

### 1. `heygen-com/hyperframes`
- **Core Idea**: Deterministic HTML/CSS/JS video composition engine (`frameflow.define` / seekable frame rendering to MP4, Apache 2.0) — also exposed via hosted MCP (`https://mcp.heygen.com/mcp/hyperframes/`) and CLI (`npx skills add heygen-com/hyperframes`).
- **Editing Value for DAASTER**: Separates deterministic timeline data from final rendering so every title, cut, and graphic is seekable down to the exact frame. Used in DAASTER only when **Motion Graphics** is explicitly opted in.

### 2. `kajisho5/ffmpeg-skill`
- **Core Idea**: 41+ modular local FFmpeg tools covering silence removal (`-35 dB`), loudness normalization (`-14 LUFS`, `TP -1.5`), stabilization, low-light denoising, slow motion (`60fps`), green-screen compositing, and post-render measurement + self-review HTML checks.
- **Editing Value for DAASTER**: Measure every export (`duration`, `1080x1920`, `30 fps`, `-14 LUFS`), strip dead silences cleanly, and never guess filters without FFmpeg validation.

### 3. `openai/whisper` & `faster-whisper`
- **Core Idea**: Word-level timestamped multilingual speech recognition (English + Tamil supported in DAASTER via ElevenLabs Scribe v2 + Faster-Whisper INT8 CPU fallback).
- **Editing Value for DAASTER**: Cut strictly on word & sentence boundaries (`snap_boundaries`), never mid-word.

### 4. `yt-dlp/yt-dlp`
- **Core Idea**: Multi-site command-line extractor supporting metadata inspection and non-restricted downloads.
- **DAASTER Compliance**: Disabled for YouTube URLs per strict project policy; metadata discovery uses YouTube Data API v3 (`search.list`, `videos.list`), while source media comes from authorised local uploads or user Drive folders.

### 5. `AgriciDaniel/claude-shorts`
- **Core Idea**: 10-step longform-to-shortform workflow: Preflight → Transcribe → Content Classification (talking-head / screen / podcast) → 5-dimension Segment Scoring (hook, coherence, emotion, value, payoff) → Audio-aware boundary snapping → Subject/Cursor reframe tracking → Platform export.
- **Editing Value for DAASTER**: Always score the entire video first, snap cuts to silence/sentence endings, and optionally enable clean/bold captions only when requested.

### 6. `kurbaitaev/ghost-editor`
- **Core Idea**: Raw talking-head take cleanup — detects repeated bad tries, removes filler/stumbles, keeps the strongest take of each line, checks story coherence, keeps face uncluttered ("nothing on your face"), and verifies pause/sound/B-roll budgets before export.
- **Editing Value for DAASTER**: Never cover the speaker's face with captions or overlays; cut bad takes/dead air automatically in speech edits.

### 7. `iart-ai/motion-skills`
- **Core Idea**: 50+ motion design skills covering kinetic typography, animated counters, lower thirds, explainer cards, and beat-synced text animations (`npx iart-motion`).
- **Editing Value for DAASTER**: Applied **strictly when Motion Graphics mode is turned ON** by the user; kept OFF for clean cuts.

### 8. `zhuyansen/awesome-claude-video-skills`
- **Core Idea**: Curated benchmark of 691 Claude video skills categorized across Rendering Frameworks, Editing, Shorts, Motion Graphics, Explainers, Avatars, and Music Videos — noting execution speed vs quality trade-offs on local hardware.
- **Editing Value for DAASTER**: Validates lightweight local FFmpeg + OpenCV execution on 8 GB CPU machines over slow browser-bundle renders for standard cuts.

### 9. `CloudAI-X/threejs-skills`
- **Core Idea**: Current `three@0.186` / R3F / WebGPU TSL rules avoiding outdated APIs (`HDRLoader`, `Timer`, `RenderPipeline`).
- **Editing Value for DAASTER**: Reference knowledge for optional 3D motion-graphic scenes outside FFmpeg timeline cutting.

### 10. `LPengYang/MotionClone`
- **Core Idea**: Training-free sparse temporal-attention motion transfer from a reference clip to Stable Diffusion / AnimateDiff (requires PyTorch + Python 3.11 + multi-GB GPU VRAM checkpoints).
- **DAASTER Hardware Fit**: Kept as reference research (an 8 GB RAM CPU-only Windows PC cannot run AnimateDiff SD 1.5 inference locally without a dedicated GPU); instead DAASTER uses measured shot-pace & transition cloning (`ReferenceReel`) plus FFmpeg motion effects.
