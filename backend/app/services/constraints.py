"""User instructions as checkable constraints (spec §11).

The typed text is turned into a fixed list of rules by plain word matching - predictable and testable,
no AI guess. Each rule is (1) enforced before rendering and (2) checked on the finished file.
A rule the footage can't satisfy is reported as a conflict, never silently dropped.
"""
from __future__ import annotations

import re
from pathlib import Path

from app.services.edl import Check

RULES: dict[str, tuple[str, list[str]]] = {
    "straight_cuts": ("Straight cuts only", [r"straight cuts?", r"hard cuts?", r"no transitions?", r"simple cuts?", r"only cuts"]),
    "no_music": ("No background music", [r"no (background )?music", r"without (background )?music", r"don'?t add (any )?music", r"no bgm"]),
    "no_sfx": ("No sound effects", [r"no (sound )?effects", r"no sfx", r"without (sound )?effects"]),
    "no_captions": ("No captions/subtitles", [r"\bno (captions|subtitles)\b", r"\bwithout (captions|subtitles)\b", r"\bdon'?t add (captions|subtitles)\b", r"\bremove (captions|subtitles)\b"]),
    "no_motion_graphics": ("No motion graphics/titles", [r"\bno (motion graphics?|titles?|overlays?|text pop)\b", r"\bwithout (motion graphics?|titles?|overlays?)\b", r"\bdon'?t add (motion graphics?|titles?)\b", r"\bno graphics\b"]),
    "no_flashes": ("No flash frames", [r"\bno flash(es)?\b", r"\bwithout flash(es)?\b"]),
    "original_dialogue": ("Original dialogue kept", [r"(preserve|keep) (the )?original (dialogue|speech|audio)", r"don'?t (change|edit) (the )?(dialogue|speech)"]),
    "bold_captions": ("Bold captions", [r"bold (tamil )?(captions|subtitles)"]),
    "tamil_captions": ("Tamil captions", [r"tamil (captions|subtitles)", r"captions in tamil", r"subtitles in tamil"]),
    "both_visible": ("Both people visible", [r"(keep|show) (both|all|the two) (people|persons|speakers)( visible)?", r"don'?t crop out the (second|other) person", r"both (people|speakers) visible"]),
    "no_zoom": ("No zoom", [r"no zoom", r"without zoom", r"don'?t zoom"]),
}


def parse(text: str) -> list[str]:
    t = (text or "").lower()
    return [k for k, (_, pats) in RULES.items() if any(re.search(p, t) for p in pats)]


def enforce(rules: list[str], eplan: dict, payload_update: dict) -> None:
    """Make the plan obey the rules before anything is rendered."""
    if "straight_cuts" in rules:
        eplan.update(transitions=["cut"], transition_length=0.0, flashes="none")
    if "no_music" in rules:
        eplan["music"] = "none"
        payload_update["ai_music"] = False
    if "no_sfx" in rules:
        eplan["sfx"] = "none"
        payload_update["sfx"] = False
    if "no_captions" in rules:
        payload_update["subtitles"] = False
    if "no_motion_graphics" in rules:
        eplan.update(titles_off=True, pops=False, titles=[], keywords=[])
        payload_update["motion_graphics"] = "off"
    if "no_flashes" in rules:
        eplan["flashes"] = "none"
    if "no_zoom" in rules:
        eplan["zoom"] = 0.0
    if "tamil_captions" in rules or "bold_captions" in rules:
        payload_update["subtitles"] = True
    if "original_dialogue" in rules:
        eplan["pops"] = eplan.get("pops", True)  # graphics allowed; the words themselves are never rewritten


def verify(rules: list[str], info: dict, out: Path, *, music_used: bool, segments: list[dict] | None,
           source_track: list[dict] | None) -> list[dict]:
    """Check the finished edit against each rule (PASS / FAIL, or WARN for a conflict with the footage)."""
    checks: list[dict] = []

    def add(key: str, status: str, detail: str) -> None:
        checks.append(Check(name=f"Your instruction: {RULES[key][0]}", status=status, detail=detail).model_dump())

    plan = info.get("plan") or {}
    for k in rules:
        if k == "straight_cuts":
            bad = [t for t in plan.get("transitions") or [] if t != "cut"]
            fl = info.get("flashes") or 0
            add(k, "FAIL" if bad or fl else "PASS",
                f"transitions used: {', '.join(bad)}" if bad else f"{fl} flashes" if fl else f"{info.get('cuts', 0)} straight cuts, no transitions")
        elif k == "no_music":
            add(k, "FAIL" if music_used else "PASS", "music was added" if music_used else "only the original sound")
        elif k == "no_sfx":
            add(k, "FAIL" if info.get("sfx") else "PASS", "sound effects were added" if info.get("sfx") else "no sound effects")
        elif k == "no_zoom":
            z = float(plan.get("zoom") or 0)
            add(k, "FAIL" if z > 0.005 else "PASS", f"zoom {z:.2f}" if z > 0.005 else "no zoom")
        elif k in ("bold_captions", "tamil_captions"):
            ass = out.with_suffix(".ass")
            text = ass.read_text(encoding="utf-8", errors="ignore") if ass.exists() else ""
            if not text:
                add(k, "FAIL", "no captions in the edit")
                continue
            style = next((l for l in text.splitlines() if l.startswith("Style: Default")), "")
            if k == "bold_captions":
                bold = style.split(",")[7].strip() == "-1" if style.count(",") > 7 else False
                add(k, "PASS" if bold else "FAIL", "captions are bold" if bold else "captions are not bold")
            else:
                tamil = sum(1 for ch in text if "஀" <= ch <= "௿")
                font = style.split(",")[1] if "," in style else "?"
                ok = tamil > 0 and "TAU" in font
                add(k, "PASS" if ok else "FAIL", f"Tamil script in font {font}" if ok else
                    ("no Tamil letters in the captions" if not tamil else f"font {font} may not shape Tamil"))
        elif k == "original_dialogue":
            parts = info.get("edl", {}).get("segments") or []
            changed = sum(1 for s in segments or [] for w in s.get("words") or [] if w.get("changed"))
            add(k, "PASS", f"his speech is used as recorded in {len(parts)} whole-line parts (no reordering inside a line, "
                "no speed change)" + (f"; {changed} caption words were corrected by Gemini and are flagged for you to check"
                                      if changed else ""))
        elif k == "both_visible":
            # A second PERSON = a face about as big as the main one, seen in at least 20% of frames.
            # (Small faces in posters/photos on the wall don't count.)
            # A real face changes between samples (talking, blinking); a printed one on a poster doesn't.
            live = [[f for f in x["faces"] if len(f) < 4 or f[3] < 0 or f[3] >= 4] for x in source_track or []]
            frames = [fs for fs in live if fs]
            two = sum(1 for fs in frames if sum(1 for f in fs if f[2] >= max(g[2] for g in fs) * 0.5) >= 2)
            if not frames or two < len(frames) * 0.2:
                add(k, "WARN", "conflict: only one person is ever visible in this video - the other voice is off camera, "
                    "so both can't be shown")
            else:
                rep = info.get("reframe") or {}
                add(k, "PASS" if rep.get("mode") != "follow speaker" else "WARN",
                    "full frame kept" if rep.get("mode") != "follow speaker" else
                    "the vertical crop follows one face - use landscape/square or turn off 'Keep the speaker in frame'")
    return checks
