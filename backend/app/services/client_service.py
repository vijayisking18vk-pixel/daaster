"""Clients: each one's brand - name lines, typography, colours, logo, guidelines and the kind of content
(political elevation, business, ...). Picking a client makes every edit look like it belongs to them."""
from __future__ import annotations

import json
import re
import threading
from pathlib import Path
from typing import Any

from app.core.config import PROJECT_ROOT, settings
from app.core.database import get_db

LOGO_DIR = PROJECT_ROOT / "output" / "clients"
FONT_DIR = Path(settings.DAASTER_DATA_DIR) / "fonts"  # libass reads fonts from here
_local = threading.local()

# What each kind of client means for the editor: which guides Gemini must follow first.
KINDS: dict[str, dict[str, Any]] = {
    "political": {"label": "Political (elevation / mass reels)",
                  "guides": ["learned-from-your-edits.md", "political-mass-reel-editor.md"],
                  "style": "mass"},
    "business": {"label": "Business / brand", "guides": [], "style": "smooth"},
    "personal": {"label": "Personal / creator", "guides": [], "style": "smooth"},
    "other": {"label": "Other", "guides": [], "style": None},
}
# Words in the instructions that mean "political" even without a client.
POLITICAL_WORDS = re.compile(r"politic|elevation|mass reel|rally|party|leader|campaign|தலைவர்|கழக|கட்சி|அரசியல்", re.I)


def _ensure() -> None:
    with get_db() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS clients (
            id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, kind TEXT DEFAULT 'other',
            lines TEXT DEFAULT '[]', colors TEXT DEFAULT '{}', font TEXT DEFAULT '', tamil_font TEXT DEFAULT '',
            logo TEXT DEFAULT '', guidelines TEXT DEFAULT '', created_at TEXT DEFAULT CURRENT_TIMESTAMP)""")


def _row(r: Any) -> dict:
    d = dict(r)
    d["lines"] = json.loads(d.get("lines") or "[]")
    d["colors"] = json.loads(d.get("colors") or "{}")
    d["has_logo"] = bool(d.get("logo")) and Path(d["logo"]).exists()
    return d


def list_clients() -> list[dict]:
    _ensure()
    with get_db() as c:
        return [_row(r) for r in c.execute("SELECT * FROM clients ORDER BY name")]


def get(cid: int) -> dict | None:
    _ensure()
    with get_db() as c:
        r = c.execute("SELECT * FROM clients WHERE id = ?", (cid,)).fetchone()
    return _row(r) if r else None


def save(data: dict, cid: int | None = None) -> dict:
    _ensure()
    vals = (data["name"].strip(), data.get("kind") or "other", json.dumps([l for l in data.get("lines") or [] if l.strip()],
            ensure_ascii=False), json.dumps(data.get("colors") or {}), data.get("font") or "",
            data.get("tamil_font") or "", data.get("guidelines") or "")
    with get_db() as c:
        if cid:
            c.execute("UPDATE clients SET name=?, kind=?, lines=?, colors=?, font=?, tamil_font=?, guidelines=? WHERE id=?",
                      (*vals, cid))
        else:
            cid = c.execute("INSERT INTO clients (name, kind, lines, colors, font, tamil_font, guidelines) VALUES (?,?,?,?,?,?,?)",
                            vals).lastrowid
    return get(cid)  # type: ignore[arg-type]


def set_logo(cid: int, path: Path) -> None:
    with get_db() as c:
        c.execute("UPDATE clients SET logo = ? WHERE id = ?", (str(path), cid))


def delete(cid: int) -> None:
    cl = get(cid)
    if cl and cl.get("logo"):
        Path(cl["logo"]).unlink(missing_ok=True)
    with get_db() as c:
        c.execute("DELETE FROM clients WHERE id = ?", (cid,))


def add_font(data: bytes, filename: str) -> str:
    """Store a font where the renderer finds it; return its family name (what captions/titles ask for)."""
    from io import BytesIO

    from fontTools.ttLib import TTFont

    ext = Path(filename).suffix.lower()
    if ext not in (".ttf", ".otf"):
        raise ValueError("Use a .ttf or .otf font file.")
    f = TTFont(BytesIO(data))
    name = f["name"]
    family = (name.getDebugName(16) or name.getDebugName(1) or Path(filename).stem).strip()
    style = (name.getDebugName(17) or name.getDebugName(2) or "").strip()
    FONT_DIR.mkdir(parents=True, exist_ok=True)
    (FONT_DIR / re.sub(r"[^\w.-]", "_", Path(filename).name)).write_bytes(data)
    return f"{family} {style}".strip() if style and style.lower() not in ("regular", "normal") else family


def fonts() -> list[str]:
    from fontTools.ttLib import TTFont

    out = []
    for p in sorted(FONT_DIR.glob("*.[ot]tf")) if FONT_DIR.exists() else []:
        try:
            n = TTFont(str(p))["name"]
            fam = (n.getDebugName(16) or n.getDebugName(1) or p.stem).strip()
            sty = (n.getDebugName(17) or n.getDebugName(2) or "").strip()
            out.append(f"{fam} {sty}".strip() if sty and sty.lower() not in ("regular", "normal") else fam)
        except Exception:  # noqa: BLE001
            continue
    return sorted(set(out))


# ---- the client for the edit running in this thread ----
def set_current(client: dict | None) -> None:
    _local.client = client


def current() -> dict | None:
    return getattr(_local, "client", None)


def brief(client: dict | None, instructions: str = "") -> str:
    """Brand block for every Gemini call, plus which guides rank first for this kind of client."""
    kind = (client or {}).get("kind") or ("political" if POLITICAL_WORDS.search(instructions or "") else "")
    out = []
    if client:
        c = client.get("colors") or {}
        out.append(f"### CLIENT: {client['name']} - every edit must look like it belongs to this client\n"
                   f"Name / title lines (use exactly as written, never reword or translate): "
                   + " | ".join(client.get("lines") or []) + "\n"
                   f"Brand colours: {', '.join(f'{k} {v}' for k, v in c.items() if v)}\n"
                   f"Typography: {client.get('font') or 'house font'}"
                   + (f", Tamil: {client['tamil_font']}" if client.get("tamil_font") else "") + "\n"
                   + (f"Brand guidelines:\n{client['guidelines'].strip()}\n" if client.get("guidelines") else ""))
    if kind in KINDS and KINDS[kind]["guides"]:
        out.append(f"### This is {KINDS[kind]['label']} content: follow "
                   + " and ".join(KINDS[kind]["guides"]) + " FIRST - their story order, cut rhythm, "
                   "hero hold and closing card - before the other guides.")
    return "\n\n".join(out)


def ass_colour(hex_colour: str, alpha: str = "00") -> str:
    """#RRGGBB -> ASS &HAABBGGRR."""
    h = (hex_colour or "").lstrip("#")
    if not re.fullmatch(r"[0-9a-fA-F]{6}", h):
        return ""
    return f"&H{alpha}{h[4:6]}{h[2:4]}{h[0:2]}".upper()
