"""Document Video Importer for PDF, DOCX, TXT, CSV, and XLSX files."""

import csv
import io
import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from fastapi import HTTPException

from app.core.database import get_db, log_activity

URL_RE = re.compile(r"https?://[^\s<>\"'\)\],;]+", re.IGNORECASE)


def _extract_text_from_bytes(filename: str, content: bytes) -> str:
    ext = Path(filename).suffix.lower()
    if ext in {".txt", ".csv"}:
        return content.decode("utf-8", errors="ignore")
    if ext == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(content))
        parts = []
        for page in reader.pages:
            parts.append(page.extract_text() or "")
            # Also extract PDF hyperlink annotations if present
            for annot in page.get("/Annots") or []:
                obj = annot.get_object()
                uri = obj.get("/A", {}).get("/URI")
                if uri:
                    parts.append(str(uri))
        return "\n".join(parts)
    if ext == ".docx":
        from docx import Document

        doc = Document(io.BytesIO(content))
        parts = [p.text for p in doc.paragraphs]
        for table in doc.tables:
            for row in table.rows:
                parts.extend(cell.text for cell in row.cells)
        return "\n".join(parts)
    if ext in {".xlsx", ".xlsm"}:
        from openpyxl import load_workbook

        wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        parts = []
        for sheet in wb.worksheets:
            for row in sheet.iter_rows(values_only=True):
                for cell in row:
                    if cell is not None:
                        parts.append(str(cell))
        return "\n".join(parts)
    raise HTTPException(
        status_code=400,
        detail=f"Unsupported document type '{ext}'. Allowed: PDF, DOCX, TXT, CSV, XLSX.",
    )


def identify_platform_and_id(url: str) -> tuple[str, str | None, bool]:
    """Identify platform (youtube, facebook, other), external video ID, and validity."""
    try:
        parsed = urlparse(url.strip())
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            return "invalid", None, False
        host = parsed.netloc.lower()
        if "youtube.com" in host or "youtu.be" in host:
            if "youtu.be" in host:
                vid = parsed.path.strip("/").split("/")[0]
                return "youtube", vid or None, bool(vid)
            qs = parse_qs(parsed.query)
            vid = qs.get("v", [None])[0]
            if not vid and "/shorts/" in parsed.path:
                vid = parsed.path.split("/shorts/")[1].split("/")[0]
            return "youtube", vid, bool(vid)
        if "facebook.com" in host or "fb.watch" in host:
            m = re.search(r"(?:/videos/|/reel/|v=)(\d+)", url)
            vid = m.group(1) if m else f"fb_{abs(hash(url)) % 10**10}"
            return "facebook", vid, True
        return "other", f"other_{abs(hash(url)) % 10**10}", True
    except Exception:
        return "invalid", None, False


def parse_document_links(filename: str, content: bytes) -> dict[str, Any]:
    """Extract, deduplicate, and classify video URLs from an uploaded document."""
    raw_text = _extract_text_from_bytes(filename, content)
    raw_urls = URL_RE.findall(raw_text)

    seen: set[str] = set()
    duplicate_count = 0
    valid_count = 0
    invalid_count = 0
    unsupported_count = 0
    items: list[dict[str, Any]] = []

    for raw_url in raw_urls:
        clean_url = raw_url.rstrip(".,;:)")
        if clean_url in seen:
            duplicate_count += 1
            continue
        seen.add(clean_url)

        platform, ext_id, is_valid = identify_platform_and_id(clean_url)
        if not is_valid or platform == "invalid":
            invalid_count += 1
            status = "invalid"
        elif platform == "other":
            unsupported_count += 1
            valid_count += 1
            status = "unsupported_source"
        else:
            valid_count += 1
            status = "pending_approval"

        items.append(
            {
                "url": clean_url,
                "platform": platform,
                "external_video_id": ext_id,
                "status": status,
                "note": "Discovery reference only; does not grant download rights.",
            }
        )

    ext = Path(filename).suffix.lower().lstrip(".")
    with get_db() as conn:
        cur = conn.execute(
            """
            INSERT INTO document_imports (
                document_name, file_type, extracted_count, valid_count,
                invalid_count, duplicate_count, unsupported_count, items_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                filename,
                ext,
                len(raw_urls),
                valid_count,
                invalid_count,
                duplicate_count,
                unsupported_count,
                json.dumps(items),
            ),
        )
        row = conn.execute(
            "SELECT * FROM document_imports WHERE id = ?", (cur.lastrowid,)
        ).fetchone()

    log_activity(
        "document_import",
        f"Parsed '{filename}': {len(raw_urls)} links, {valid_count} valid, {duplicate_count} duplicates.",
    )
    res = dict(row)
    res["items"] = items
    return res


def list_document_imports() -> list[dict[str, Any]]:
    with get_db() as conn:
        rows = conn.execute("SELECT * FROM document_imports ORDER BY id DESC LIMIT 30").fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["items"] = json.loads(d.get("items_json") or "[]")
        out.append(d)
    return out
