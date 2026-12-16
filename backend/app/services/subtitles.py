"""DAASTER Typography & Subtitle Studio: 12 presets, font availability check, custom font upload, ASS generation."""

import os
from pathlib import Path
from typing import Any

from app.core.database import get_db

RECOMMENDED_FONTS = [
    {"name": "Inter", "category": "Modern geometric"},
    {"name": "Montserrat", "category": "Bold sans serif"},
    {"name": "Poppins", "category": "Modern geometric"},
    {"name": "Oswald", "category": "Condensed display"},
    {"name": "Bebas Neue", "category": "Heavy headline"},
    {"name": "Anton", "category": "Heavy headline"},
    {"name": "Archivo Black", "category": "Bold sans serif"},
    {"name": "Roboto Condensed", "category": "Condensed display"},
    {"name": "DM Sans", "category": "Minimalist"},
    {"name": "Playfair Display", "category": "Editorial serif"},
    {"name": "Libre Baskerville", "category": "Cinematic serif"},
    {"name": "Noto Sans Tamil", "category": "Tamil-compatible"},
    {"name": "Arial", "category": "System fallback"},
]

SUBTITLE_PRESETS: dict[str, dict[str, Any]] = {
    "Classic White": {"font": "Arial", "size": 58, "primary": "#FFFFFF", "highlight": "#FACC15", "outline": 3, "shadow": 1, "box": False},
    "Bold Yellow": {"font": "Montserrat", "size": 62, "primary": "#FACC15", "highlight": "#FFFFFF", "outline": 4, "shadow": 2, "box": False},
    "Cinematic White": {"font": "DM Sans", "size": 52, "primary": "#F5F3EF", "highlight": "#FF86BE", "outline": 2, "shadow": 2, "box": False},
    "Red Emphasis": {"font": "Oswald", "size": 60, "primary": "#FFFFFF", "highlight": "#EF4444", "outline": 3, "shadow": 1, "box": False},
    "Minimal Clean": {"font": "Inter", "size": 48, "primary": "#FFFFFF", "highlight": "#38BDF8", "outline": 2, "shadow": 0, "box": False},
    "Karaoke Highlight": {"font": "Poppins", "size": 60, "primary": "#FFFFFF", "highlight": "#22C55E", "outline": 3, "shadow": 1, "box": False},
    "Word-by-Word": {"font": "Bebas Neue", "size": 68, "primary": "#FFFFFF", "highlight": "#FACC15", "outline": 4, "shadow": 2, "box": False},
    "Editorial": {"font": "Playfair Display", "size": 54, "primary": "#F5F3EF", "highlight": "#FDE047", "outline": 2, "shadow": 1, "box": True},
    "Vintage Subtitle": {"font": "Libre Baskerville", "size": 50, "primary": "#FDE68A", "highlight": "#FFFFFF", "outline": 2, "shadow": 2, "box": False},
    "Heavy Bold": {"font": "Anton", "size": 66, "primary": "#FFFFFF", "highlight": "#FB923C", "outline": 4, "shadow": 2, "box": False},
    "Two-Colour": {"font": "DM Sans", "size": 56, "primary": "#FFFFFF", "highlight": "#FF86BE", "outline": 3, "shadow": 1, "box": False},
    "Documentary": {"font": "Roboto Condensed", "size": 50, "primary": "#FFFFFF", "highlight": "#93C5FD", "outline": 2, "shadow": 1, "box": True},
}


def check_available_fonts() -> list[dict[str, Any]]:
    """Check which recommended fonts exist in Windows Fonts or custom_fonts table."""
    win_fonts_dir = Path(os.environ.get("WINDIR", "C:\\Windows")) / "Fonts"
    installed_files = set()
    if win_fonts_dir.exists():
        installed_files = {p.stem.lower() for p in win_fonts_dir.iterdir() if p.is_file()}

    with get_db() as conn:
        custom_rows = conn.execute("SELECT font_name, category FROM custom_fonts").fetchall()
    custom_names = {r["font_name"].lower() for r in custom_rows}

    result = []
    for f in RECOMMENDED_FONTS:
        norm = f["name"].lower().replace(" ", "")
        available = (
            f["name"].lower() in custom_names
            or any(norm in fname for fname in installed_files)
            or f["name"] == "Arial"
        )
        result.append({**f, "available": available})
    for r in custom_rows:
        if r["font_name"] not in {x["name"] for x in result}:
            result.append({"name": r["font_name"], "category": r["category"], "available": True})
    return result


def _format_ass_time(seconds: float) -> str:
    seconds = max(0.0, seconds)
    hrs = int(seconds // 3600)
    mins = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    cs = int(round((seconds - int(seconds)) * 100))
    if cs >= 100:
        cs = 99
    return f"{hrs}:{mins:02d}:{secs:02d}.{cs:02d}"


def _hex_to_ass_bgr(hex_color: str, default: str = "&H00FFFFFF") -> str:
    c = hex_color.strip().lstrip("#")
    if len(c) != 6:
        return default
    r, g, b = c[0:2], c[2:4], c[4:6]
    return f"&H00{b.upper()}{g.upper()}{r.upper()}"


def _wrap_words(words: list[dict[str, Any]], max_chars: int) -> list[list[dict[str, Any]]]:
    lines: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []
    current_len = 0
    for w in words:
        token = w["word"]
        add_len = len(token) + (1 if current else 0)
        if current and current_len + add_len > max_chars:
            lines.append(current)
            current = [w]
            current_len = len(token)
        else:
            current.append(w)
            current_len += add_len
    if current:
        lines.append(current)
    return lines


def _norm(t: str) -> str:
    return "".join(ch for ch in t.lower() if ch.isalnum() or "\u0b80" <= ch <= "\u0bff")


def is_keyword(word: str, keywords: list[str] | None) -> bool:
    w = _norm(word)
    if len(w) < 2 or not keywords:
        return False
    return any(w == _norm(k) or (len(w) >= 4 and w in [_norm(x) for x in k.split()]) for k in keywords)


def natural_chunks(words: list[dict], max_chars: int) -> list[list[dict]]:
    """Caption lines that break where speech breaks (spec §3.2): after punctuation, at pauses,
    otherwise at about 4 words / max_chars - and never leave one short word on its own."""
    chunks: list[list[dict]] = []
    cur: list[dict] = []
    for i, w in enumerate(words):
        cur.append(w)
        nxt = words[i + 1] if i + 1 < len(words) else None
        chars = sum(len(x["word"]) + 1 for x in cur)
        brk = (w["word"][-1:] in ".?!,।;:" or (nxt is not None and nxt["start"] - w["end"] > 0.35)
               or len(cur) >= 4 or chars >= max_chars)
        if brk:
            chunks.append(cur)
            cur = []
    if cur:
        if chunks and len(cur) == 1 and len(chunks[-1]) < 5:
            chunks[-1] += cur
        else:
            chunks.append(cur)
    return chunks


def generate_ass_subtitles(
    segments: list[dict[str, Any]],
    clip_start: float,
    clip_end: float,
    output_path: str | Path,
    font_name: str = "Arial",
    font_size: int = 58,
    primary_color: str = "#FFFFFF",
    highlight_color: str = "#FACC15",
    margin_v: int = 280,
    outline: int = 3,
    shadow: int = 1,
    max_chars_per_line: int = 28,
    background_box: bool = False,
    karaoke: bool = False,
    keywords: list[str] | None = None,
) -> Path:
    """Create an ASS subtitle file for a 1080x1920 vertical clip."""
    ass_primary = _hex_to_ass_bgr(primary_color, "&H00FFFFFF")
    ass_highlight = _hex_to_ass_bgr(highlight_color, "&H0015CCFA")
    border_style = 3 if background_box else 1

    header = f"""[Script Info]
Title: DAASTER Subtitles
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{font_name},{font_size},{ass_primary},{ass_highlight},&H00000000,&H99000000,-1,0,0,0,100,100,0,0,{border_style},{outline},{shadow},2,60,60,{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

    events: list[str] = []
    for seg in segments:
        seg_start = float(seg.get("start", 0))
        seg_end = float(seg.get("end", 0))
        if seg_end <= clip_start or seg_start >= clip_end:
            continue

        words = seg.get("words") or []
        if words:
            clipped_words = [
                {
                    "word": w["word"],
                    "start": max(0.0, float(w["start"]) - clip_start),
                    "end": min(clip_end - clip_start, float(w["end"]) - clip_start),
                }
                for w in words
                if float(w["end"]) > clip_start and float(w["start"]) < clip_end and w.get("word")
            ]
            chunks = natural_chunks(clipped_words, max_chars_per_line * 2)
            for ci, chunk in enumerate(chunks):
                if not chunk:
                    continue
                wrapped = _wrap_words(chunk, max_chars_per_line)
                # The chunk stays up from its first word until the next chunk starts (or a 0.6 s pause),
                # and exactly one highlight event is on screen at any moment - no stacked copies.
                nxt = chunks[ci + 1][0]["start"] if ci + 1 < len(chunks) else None
                chunk_end = chunk[-1]["end"] + 0.35
                if nxt is not None:
                    chunk_end = min(chunk_end if nxt - chunk[-1]["end"] > 0.6 else nxt, nxt)
                if not karaoke:
                    # Spec §3.3: clean default - the line appears whole; only key words are coloured.
                    def _tok(w: dict) -> str:
                        t = w["word"].replace("{", "").replace("}", "")
                        return f"{{\\c{ass_highlight}&}}{t}{{\\c{ass_primary}&}}" if is_keyword(w["word"], keywords) else t

                    body = "\\N".join(" ".join(_tok(w) for w in line) for line in wrapped)
                    if chunk_end - chunk[0]["start"] >= 0.04:
                        events.append(f"Dialogue: 0,{_format_ass_time(chunk[0]['start'])},{_format_ass_time(chunk_end)},Default,,0,0,0,,{{\\fad(120,80)}}{body}")
                    continue
                for wi, active_word in enumerate(chunk):
                    w_start = active_word["start"] if wi else chunk[0]["start"]
                    w_end = chunk[wi + 1]["start"] if wi + 1 < len(chunk) else chunk_end
                    if w_end - w_start < 0.04:
                        continue
                    line_strs = []
                    for line in wrapped:
                        parts = []
                        for w in line:
                            safe_tok = w["word"].replace("{", "").replace("}", "")
                            if w is active_word:
                                parts.append(f"{{\\c{ass_highlight}&}}{safe_tok}{{\\c{ass_primary}&}}")
                            else:
                                parts.append(safe_tok)
                        line_strs.append(" ".join(parts))
                    text_body = "\\N".join(line_strs)
                    events.append(
                        f"Dialogue: 0,{_format_ass_time(w_start)},{_format_ass_time(w_end)},Default,,0,0,0,,{text_body}"
                    )
        else:
            rel_start = max(0.0, seg_start - clip_start)
            rel_end = min(clip_end - clip_start, seg_end - clip_start)
            if rel_end <= rel_start:
                continue
            text = (seg.get("text") or "").strip().replace("{", "").replace("}", "")
            events.append(
                f"Dialogue: 0,{_format_ass_time(rel_start)},{_format_ass_time(rel_end)},Default,,0,0,0,,{text}"
            )

    # One caption on screen at a time: cut each event where the next one starts.
    def _secs(ts: str) -> float:
        h, m, sec = ts.split(":")
        return int(h) * 3600 + int(m) * 60 + float(sec)

    parsed = []
    for e in events:
        head, text = e.split(",,0,0,0,,", 1)
        _, st, en, *_ = head.split(",")
        parsed.append([_secs(st), _secs(en), text])
    parsed.sort(key=lambda x: x[0])
    events = []
    for k, (st, en, text) in enumerate(parsed):
        if k + 1 < len(parsed):
            en = min(en, parsed[k + 1][0])
        en = min(en, clip_end - clip_start)  # never past the end of the video
        if en - st >= 0.04:
            events.append(f"Dialogue: 0,{_format_ass_time(st)},{_format_ass_time(en)},Default,,0,0,0,,{text}")
    out_path = Path(output_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(header + "\n".join(events) + "\n", encoding="utf-8")
    return out_path
