"""Editing guides: Markdown playbooks that steer every DAASTER edit.

- editing_guides/*.md        -> always sent to Gemini as house-style instructions.
- editing_guides/library/*/  -> full kits (e.g. an uploaded .zip). Too big to send whole, so
                                 only an index of their skills (name + one-line description) goes in.
Gemini isn't retrained; the guides are sent as instructions with every request.
"""

import re
import shutil
import threading
import zipfile
from pathlib import Path

from app.core.config import PROJECT_ROOT

GUIDES_DIR = PROJECT_ROOT / "editing_guides"
LIBRARY_DIR = GUIDES_DIR / "library"
MAX_CHARS = 70000
INDEX_CHARS = 2500
_local = threading.local()


def set_user_brief(text: str) -> None:
    """The user's own instructions for the edit running in this thread (shot picking follows them)."""
    _local.brief = text


def list_guides() -> list[dict]:
    if not GUIDES_DIR.exists():
        return []
    out = [{"name": p.name, "chars": p.stat().st_size} for p in sorted(GUIDES_DIR.glob("*.md"))]
    if LIBRARY_DIR.exists():
        for d in sorted(p for p in LIBRARY_DIR.iterdir() if p.is_dir()):
            out.append({"name": f"{d.name} (library, {sum(1 for _ in d.rglob('*.md'))} files)", "chars": 0})
    return out


def _library_index() -> str:
    if not LIBRARY_DIR.exists():
        return ""
    lines = []
    for skill in sorted(LIBRARY_DIR.rglob("SKILL.md")):
        head = skill.read_text(encoding="utf-8", errors="ignore")[:1500]
        m = re.search(r"^description:\s*\"?(.+?)\"?\s*$", head, re.M)
        desc = (m.group(1) if m else "").split(". ")[0][:160]
        lines.append(f"- {skill.parent.name}: {desc}")
    return ("### Reference skills available (library)\n" + "\n".join(lines))[:INDEX_CHARS] if lines else ""


def load_guides() -> str:
    if not GUIDES_DIR.exists():
        return ""
    texts = []
    for p in sorted(GUIDES_DIR.glob("*.md")):
        try:
            texts.append((p.stem, p.read_text(encoding="utf-8")))
        except OSError:
            continue
    index = _library_index()
    budget = MAX_CHARS - len(index)
    # Fair share: small guides go in whole, big ones split what is left, so none is dropped.
    remaining = sorted(texts, key=lambda t: len(t[1]))
    sized = {}
    while remaining:
        share = budget // len(remaining)
        name, body = remaining.pop(0)
        sized[name] = body[:share]
        budget -= len(sized[name])
    parts = [f"### Editing guide: {n}\n{sized[n]}" for n, _ in texts]
    if index:
        parts.append(index)
    return "\n\n".join(parts)


def guide_instruction() -> str:
    text = load_guides()
    if not text:
        return _brief_block().strip()
    return (
        "Follow the user's editing guides below as the house style. Obey every guardrail. "
        "Treat [MEASURED] items as targets and [PLAYBOOK] items as conventions.\n\n" + text
        + _brief_block()
    )


def set_user_refs(images: list[bytes]) -> None:
    """Reference photos the user attached to the instructions (shown to Gemini when picking shots)."""
    _local.refs = images


def user_refs() -> list[bytes]:
    return getattr(_local, "refs", [])


def user_brief() -> str:
    return getattr(_local, "brief", "")


def _brief_block() -> str:
    from app.services.edit_feedback_service import preference_brief

    from app.services import client_service as cs

    prefs = preference_brief()
    brand = cs.brief(cs.current(), getattr(_local, "brief", ""))
    return ("\n\n" + brand if brand else "") + ("\n\n" + prefs if prefs else "") + _instruction_block()


def _instruction_block() -> str:
    brief = getattr(_local, "brief", "")
    return ("\n\n### THE USER'S INSTRUCTIONS FOR THIS EDIT (follow them first; only the guardrails rank higher)\n"
            + brief) if brief else ""


def import_zip(zip_path: Path, name: str) -> dict:
    """Unpack Markdown/text skills from a kit into the library (skipping node_modules/.git/ci noise)."""
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "kit"
    dest = LIBRARY_DIR / slug
    if dest.exists():
        shutil.rmtree(dest)
    count = 0
    skip_dirs = {"node_modules", ".git", ".github", "__pycache__", ".next", "dist"}
    with zipfile.ZipFile(zip_path) as z:
        for info in z.infolist():
            fn = info.filename
            if info.is_dir() or not fn.lower().endswith((".md", ".txt")):
                continue
            parts = [p for p in Path(fn).parts if p not in ("", ".", "..")]
            if not parts or any(p in skip_dirs for p in parts) or info.file_size > 500_000:
                continue
            target = dest.joinpath(*parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(z.read(info))
            count += 1
    return {"library": slug, "files": count, "skills": len(list(dest.rglob("SKILL.md"))) if dest.exists() else 0}


STYLE_SKILLS = {
    "smooth": [
        "ffmpeg-skill", "hyperframes", "seam-craft", "cut-the-curve", "motion-doctrine",
        "reels", "video-shotcraft", "music-to-video", "edit", "shorts-clip-picker",
        "hf-motion-doctrine", "animation-principles",
    ],
    "mass": [
        "ffmpeg-skill", "claude-shorts", "reels", "music-to-video", "fx", "cut-the-curve",
        "video-shotcraft", "edit", "motion-art-direction", "motion-doctrine",
        "hf-cut-the-curve", "animation-principles",
    ],
    "speech": [
        "ghost-editor", "claude-shorts", "ffmpeg-skill", "talking-head-recut",
        "captions-overlay", "reels", "edit", "shorts-clip-picker",
        "talking-head-b-roll", "lower-thirds",
    ],
}
SKILL_BUDGET = 24000


def _collect_skills() -> dict[str, Path]:
    skills: dict[str, Path] = {}
    if not LIBRARY_DIR.exists():
        return skills
    for p in LIBRARY_DIR.rglob("SKILL.md"):
        parent = p.parent.name
        skills[parent] = p
        # Also alias root-level repo skills like `ghost-editor-main` -> `ghost-editor`
        clean = re.sub(r"-(main|master)$", "", parent)
        if clean and clean not in skills:
            skills[clean] = p
    for pack in LIBRARY_DIR.iterdir():
        if pack.is_dir():
            readme = next(pack.glob("*/README.md"), None) or next(pack.glob("README.md"), None)
            if pack.name not in skills and readme:
                skills[pack.name] = readme
    return skills


MOTION_ONLY_SKILLS = {
    "hyperframes", "captions-overlay", "motion-art-direction", "motion-doctrine",
    "hf-motion-doctrine", "animation-principles", "talking-head-b-roll", "lower-thirds",
    "animated-infographic", "chart-animation", "explainer-video", "javascript-animation",
    "remotion-video", "repo-launch-video", "oversized-cursor", "changelog-video",
}


def skill_bodies(style: str, brief: str = "", include_motion: bool = True) -> tuple[str, list[str]]:
    """Full text of the library skills that fit this edit. Motion/caption skills load only when include_motion=True."""
    if not LIBRARY_DIR.exists():
        return "", []
    skills = _collect_skills()
    low = brief.lower()
    named = [n for n in skills if n in low or n.replace("-", " ") in low]
    order = named + [n for n in STYLE_SKILLS.get(style, []) if n not in named]
    order = [
        n for n in order
        if n in skills and (include_motion or n not in MOTION_ONLY_SKILLS or n in named)
    ]
    if not order:
        return "", []
    share = SKILL_BUDGET // len(order)
    parts = []
    for n in order:
        body = skills[n].read_text(encoding="utf-8", errors="ignore")
        body = re.sub(r"^---.*?---\s*", "", body, flags=re.S)  # drop front matter
        parts.append(f"### Skill: {n}\n{body[:share]}")
    return "\n\n".join(parts), order
