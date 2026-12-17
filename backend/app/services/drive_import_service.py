"""Import the user's own videos from a shared Google Drive folder or file link (gdown)."""

import hashlib
import re
import shutil
import tempfile
from pathlib import Path

from app.core.config import settings
from app.core.database import get_db

VIDEO_EXT = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v", ".mts", ".3gp"}
MAX_FILES = 100


def is_drive_url(url: str) -> bool:
    return bool(re.search(r"drive\.google\.com/(drive/(u/\d+/)?folders/|file/d/|open\?id=|uc\?)", url))


def import_drive(url: str, progress=None, only_ids: list[str] | None = None) -> list[int]:
    import gdown

    from app.api.media import _compute_sha256, _register_original_file

    dest_dir = Path(settings.DAASTER_MEDIA_DIR) / "original"
    dest_dir.mkdir(parents=True, exist_ok=True)
    ids: list[int] = []
    say = progress or (lambda *a: None)
    with tempfile.TemporaryDirectory() as tmp:
        say(0, 1, "Opening the Drive link...")
        if "/folders/" in url:
            try:
                listing = gdown.download_folder(url=url, output=tmp, quiet=True, skip_download=True, timeout=30, retries=2) or []
            except Exception as exc:  # noqa: BLE001
                raise RuntimeError(f"Couldn't open that Drive folder. Set Share -> General access -> 'Anyone with the link'. ({str(exc)[:160]})") from exc
            todo = [f for f in listing if Path(f.path).suffix.lower() in VIDEO_EXT]
            if only_ids:
                todo = [f for f in todo if f.id in set(only_ids)]
            todo = todo[:MAX_FILES]
            if not todo:
                raise RuntimeError(f"No video files found in that folder ({len(listing)} files seen). Share it as 'Anyone with the link'.")
            vids: list[tuple[Path, str]] = []
            for n, f in enumerate(todo, 1):
                name = Path(f.path).name
                def cb(done, total, n=n, name=name):
                    mb = f"{done/1e6:.0f}" + (f"/{total/1e6:.0f}" if total else "")
                    say(n - 1 + (done / total if total else 0), len(todo), f"{name} - {mb} MB")
                say(n - 1, len(todo), f"Downloading {name}")
                try:
                    out = gdown.download(id=f.id, output=str(Path(tmp) / name), quiet=True, progress=cb, timeout=60, retries=2)
                except Exception:  # noqa: BLE001 - skip one bad file, keep the rest
                    out = None
                if out:
                    vids.append((Path(out), f"https://drive.google.com/file/d/{f.id}/view"))
        else:
            def cb1(done, total):
                say(done / total if total else 0, 1, f"{done/1e6:.0f}" + (f"/{total/1e6:.0f}" if total else "") + " MB")
            f = gdown.download(url=url, output=tmp + "/", quiet=True, fuzzy=True, progress=cb1, timeout=60, retries=2)
            m = re.search(r"(?:/d/|id=)([\w-]{20,})", url)
            src_link = f"https://drive.google.com/file/d/{m.group(1)}/view" if m else url
            vids = [(Path(f), src_link)] if f and Path(f).suffix.lower() in VIDEO_EXT else []
        if not vids:
            raise RuntimeError("Nothing downloaded. In Google Drive: Share -> General access -> 'Anyone with the link', and check the files are videos.")
        for p, src_link in vids:
            h = _compute_sha256(p)
            with get_db() as conn:
                row = conn.execute("SELECT id FROM source_media WHERE file_hash = ?", (h,)).fetchone()
            if row:
                ids.append(row["id"])
                continue
            dest = dest_dir / f"{h[:12]}_{p.name}"
            shutil.move(str(p), dest)
            try:
                rec = _register_original_file(dest, p.name, h, src_link, "google_drive",
                                              "Imported from the user's Google Drive", True)
                ids.append(rec["id"])
            except Exception:  # noqa: BLE001 - skip unreadable files, keep going
                continue
    return ids


def thumb_url(file_id: str, width: int = 480) -> str:
    return f"https://drive.google.com/thumbnail?id={file_id}&sz=w{width}"


def _match_downloaded(items: list[dict]) -> list[dict]:
    """Tag each Drive item with already_downloaded + media_id by matching source_url ID or filename."""
    with get_db() as conn:
        rows = conn.execute("SELECT id, file_name, source_url, file_path FROM source_media").fetchall()
    by_name: dict[str, int] = {}
    by_drive_id: dict[str, int] = {}
    for r in rows:
        if r["file_path"] and not Path(r["file_path"]).exists():
            continue
        by_name[str(r["file_name"] or "").lower()] = int(r["id"])
        su = str(r["source_url"] or "")
        m = re.search(r"(?:/d/|id=)([\w-]{20,})", su)
        if m:
            by_drive_id[m.group(1)] = int(r["id"])
    out = []
    for it in items:
        mid = by_drive_id.get(it["id"]) or by_name.get(str(it.get("name") or "").lower())
        out.append({**it, "already_downloaded": mid is not None, "media_id": mid})
    return out


def list_drive(url: str) -> list[dict]:
    """See what is in a shared folder without downloading any video (names + Drive thumbnails + local status)."""
    import gdown

    if "/folders/" not in url:
        m = re.search(r"(?:/d/|id=)([\w-]{20,})", url)
        if not m:
            raise RuntimeError("Couldn't read a file id from that link.")
        return _match_downloaded([{"id": m.group(1), "name": "Drive file", "thumb": thumb_url(m.group(1))}])
    with tempfile.TemporaryDirectory() as tmp:
        try:
            listing = gdown.download_folder(url=url, output=tmp, quiet=True, skip_download=True, timeout=30, retries=2) or []
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(f"Couldn't open that Drive folder. Set Share -> General access -> 'Anyone with the link'. ({str(exc)[:160]})") from exc
    vids = [f for f in listing if Path(f.path).suffix.lower() in VIDEO_EXT][:MAX_FILES]
    return _match_downloaded([
        {
            "id": f.id,
            "name": Path(f.path).name,
            "folder": str(Path(f.local_path).parent.name) if getattr(f, "local_path", None) else "",
            "thumb": thumb_url(f.id),
        }
        for f in vids
    ])


def rank_thumbnails(files: list[dict], brief: str = "") -> list[dict]:
    """Gemini looks at each Drive thumbnail (a few KB each, no video download) and scores it for editing."""
    import json
    import urllib.request

    from google.genai import types

    from app.services.editing_guides import guide_instruction
    from app.services.gemini_ai import _extract_json_block, _get_client, _log_usage

    parts: list = [("Score each Drive video 0-100 for how good it is to edit into a reel (subject, energy, "
                    "light, framing), judging from its thumbnail and name. " + (f"The user wants: {brief}. " if brief else "")
                    + 'Return JSON only: {"files":[{"i":0,"score":80,"style":"mass|smooth|speech","note":"max 10 words"}]}')]
    for i, f in enumerate(files[:60]):
        try:
            with urllib.request.urlopen(thumb_url(f["id"], 320), timeout=15) as r:  # noqa: S310 - fixed Google host
                img = r.read(400_000)
            parts += [f"Video {i}: {f['name']}", types.Part.from_bytes(data=img, mime_type="image/jpeg")]
        except Exception:  # noqa: BLE001 - no thumbnail yet: judge by name only
            parts.append(f"Video {i}: {f['name']} (no thumbnail)")
    client = _get_client()
    resp = client.models.generate_content(
        model=settings.GEMINI_MODEL, contents=parts,
        config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0.2,
                                           system_instruction=guide_instruction() or None))
    _log_usage("drive_thumb_rank", resp)
    by = {int(x.get("i", -1)): x for x in json.loads(_extract_json_block(resp.text or "")).get("files", [])}
    out = []
    for i, f in enumerate(files):
        x = by.get(i, {})
        out.append({**f, "score": int(x.get("score", 0) or 0), "style": str(x.get("style", "")),
                    "note": str(x.get("note", ""))[:80]})
    return sorted(out, key=lambda f: -f["score"])
