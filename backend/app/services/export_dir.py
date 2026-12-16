"""Where finished videos are kept: the user's export folder (D:\\DAAS by default, DAASTER_EXPORT_DIR in .env).
Videos are built in the work folder (fonts live on the app drive) and moved here when finished."""
from __future__ import annotations

import shutil
from pathlib import Path

from app.core.config import settings


def folder() -> Path:
    d = Path(getattr(settings, "DAASTER_EXPORT_DIR", "") or r"D:\DAAS")
    d.mkdir(parents=True, exist_ok=True)
    return d


def move_in(path: Path, sub: str = "") -> Path:
    """Move a finished file into the export folder (keeps its name); returns the new path."""
    dest_dir = folder() / sub if sub else folder()
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / path.name
    if path.resolve() != dest.resolve():
        shutil.move(str(path), str(dest))
    return dest


def export_render(result: dict) -> dict:
    """Clip renders (Clip pages / automation): move the video and point the result at its new home."""
    src = Path(result["file_path"])
    if not src.exists():
        return result
    day = Path(result.get("output_dir") or src.parent).name
    dest = move_in(src, f"clips/{day}")
    return {**result, "file_path": str(dest), "output_dir": str(dest.parent)}
