"""Shot boundaries (spec §4) and subject tracking for reframing (spec §5).

Shots: one low-res FFmpeg pass gives, per frame, the scene-change score and the average brightness.
A real cut is a sharp single-frame spike; camera moves and pans raise the score over many frames and are
NOT cuts. Fades go through black; flashes through white; dissolves are a slow hump (marked uncertain).

Tracking: OpenCV's bundled face finders (no download), 2 frames a second. This is for framing only:
no face recognition and no identity - the crop follows the main face it was already following.
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
from pathlib import Path

import numpy as np

from app.services.ffprobe import find_binary

CACHE = Path(__file__).resolve().parents[3] / "output" / "quick" / "cache"


def _key(src: Path, tag: str) -> Path:
    st = src.stat()
    h = hashlib.sha1(f"{src}|{st.st_size}|{st.st_mtime}|{tag}".encode()).hexdigest()[:16]
    CACHE.mkdir(parents=True, exist_ok=True)
    return CACHE / f"{tag}_{h}.json"


# ---------------------------------------------------------------------------- shots
def frame_stats(src: Path, crop: str = "") -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Per frame: time, scene score (0..1), average luma (0..255)."""
    proc = subprocess.run(
        [find_binary("ffmpeg") or "ffmpeg", "-hide_banner", "-v", "error", "-i", str(src), "-an",
         "-vf", f"{crop}scale=160:-2,signalstats,select='gte(scene\\,0)',metadata=print:file=-", "-f", "null", "-"],
        capture_output=True, text=True, encoding="utf-8", errors="ignore", check=False)
    t, s, y = [], [], []
    cur: dict = {}
    for line in proc.stdout.splitlines():
        m = re.search(r"pts_time:([\d.]+)", line)
        if m:
            if cur.get("t") is not None:
                t.append(cur["t"]); s.append(cur.get("s", 0.0)); y.append(cur.get("y", 0.0))
            cur = {"t": float(m.group(1))}
        elif "scene_score=" in line:
            cur["s"] = float(line.split("=")[1])
        elif "YAVG=" in line:
            cur["y"] = float(line.split("=")[1])
    if cur.get("t") is not None:
        t.append(cur["t"]); s.append(cur.get("s", 0.0)); y.append(cur.get("y", 0.0))
    return np.array(t), np.array(s), np.array(y)


def detect_shots(src: Path, duration: float, crop: str = "") -> dict:
    """{"boundaries": [{t, frame, type, confidence, method}], "moves": [[a, b]], "shots": [[a, b]]}"""
    cache = _key(src, "shots")
    if cache.exists():
        return json.loads(cache.read_text(encoding="utf-8"))
    t, s, y = frame_stats(src, crop)
    out: list[dict] = []
    moves: list[list[float]] = []
    n = len(t)
    if n:
        fps = (n - 1) / max(1e-6, t[-1] - t[0]) if n > 1 else 30.0
        # Hard cuts: a sharp spike well above the local level, with quiet neighbours.
        for i in range(1, n - 1):
            if s[i] < 0.22:
                continue
            lo, hi = max(0, i - 7), min(n, i + 8)
            nb = np.concatenate([s[lo:i], s[i + 1:hi]])
            local = float(np.median(nb)) if len(nb) else 0.0
            if s[i] >= 3 * local + 0.12 and s[i - 1] < s[i] * 0.6 and s[i + 1] < s[i] * 0.6:
                out.append({"t": round(float(t[i]), 3), "frame": i, "type": "hard cut",
                            "confidence": round(min(1.0, (s[i] - local) / 0.45), 2), "method": "scene-score spike"})
            elif local > 0.08:
                if moves and t[i] - moves[-1][1] < 1.0:
                    moves[-1][1] = round(float(t[i]), 2)
                else:
                    moves.append([round(float(t[i]), 2), round(float(t[i]), 2)])
        # Fades through black, flashes through white.
        def runs(mask: np.ndarray) -> list[tuple[int, int]]:
            r, a = [], None
            for i, m in enumerate(mask):
                if m and a is None:
                    a = i
                if not m and a is not None:
                    r.append((a, i - 1)); a = None
            if a is not None:
                r.append((a, n - 1))
            return r

        for a, b in runs(y < 18):
            if b - a >= 1:
                mid = (a + b) // 2
                out.append({"t": round(float(t[mid]), 3), "frame": int(mid), "type": "fade", "confidence": 0.9,
                            "method": "brightness through black"})
        med = float(np.median(y))
        for a, b in runs((y > 215) & (y > med * 1.5)):
            if b - a <= 8:
                out.append({"t": round(float(t[a]), 3), "frame": int(a), "type": "flash", "confidence": 0.8,
                            "method": "brightness through white"})
        # Dissolves: a hump of moderate change over 8-40 frames with calm on both sides.
        hump = s > 0.06
        for a, b in runs(hump):
            ln = b - a + 1
            if 8 <= ln <= 40:
                before = s[max(0, a - 10):a]
                after = s[b + 1:b + 11]
                if len(before) and len(after) and before.mean() < 0.03 and after.mean() < 0.03 and s[a:b + 1].max() < 0.22:
                    mid = (a + b) // 2
                    out.append({"t": round(float(t[mid]), 3), "frame": int(mid), "type": "dissolve (uncertain)",
                                "confidence": 0.5, "method": "slow change hump"})
        out.sort(key=lambda x: x["t"])
        merged: list[dict] = []
        for b in out:
            if merged and b["t"] - merged[-1]["t"] < 0.5:
                if b["confidence"] > merged[-1]["confidence"]:
                    merged[-1] = b
                continue
            merged.append(b)
        out = merged
        for b in out:
            b["frame"] = int(round(b["t"] * fps))
    cuts = [b["t"] for b in out if b["type"] in ("hard cut", "fade") and 0.5 < b["t"] < duration - 0.5]
    edges = [0.0, *cuts, duration]
    res = {"boundaries": out, "moves": [m for m in moves if m[1] - m[0] >= 0.5],
           "shots": [[a, b] for a, b in zip(edges, edges[1:]) if b - a >= 0.5]}
    cache.write_text(json.dumps(res), encoding="utf-8")
    return res


# ---------------------------------------------------------------------------- tracking
def _cascades():
    import cv2

    d = Path(cv2.data.haarcascades)
    return (cv2.CascadeClassifier(str(d / "haarcascade_frontalface_default.xml")),
            cv2.CascadeClassifier(str(d / "haarcascade_profileface.xml")))


def track_faces(src: Path, duration: float, src_w: int, src_h: int, crop: str = "", fps: float = 2.0) -> list[dict]:
    """[{t, faces: [[cx, cy, w] as fractions of the picture]}] for the whole video, cached."""
    cache = _key(src, "faces2")
    if cache.exists():
        return json.loads(cache.read_text(encoding="utf-8"))
    import cv2

    m = re.match(r"crop=(\d+):(\d+)", crop or "")
    cw, ch = (int(m.group(1)), int(m.group(2))) if m else (src_w, src_h)
    W = 640  # faces in a wide shot are small: below ~480 px the detector misses them
    H = max(2, int(round(W * ch / max(1, cw) / 2)) * 2)
    proc = subprocess.Popen(
        [find_binary("ffmpeg") or "ffmpeg", "-hide_banner", "-v", "error", "-i", str(src), "-an",
         "-vf", f"{crop}fps={fps},scale={W}:{H},format=gray", "-f", "rawvideo", "-"],
        stdout=subprocess.PIPE)
    front, side = _cascades()
    out, k = [], 0
    prev = None
    size = W * H
    while True:
        buf = proc.stdout.read(size) if proc.stdout else b""
        if len(buf) < size:
            break
        img = np.frombuffer(buf, dtype=np.uint8).reshape(H, W)
        img = cv2.equalizeHist(img)
        minsz = max(20, W // 32)
        found = list(front.detectMultiScale(img, 1.1, 5, minSize=(minsz, minsz)))
        if not found:
            found = list(side.detectMultiScale(img, 1.1, 5, minSize=(minsz, minsz)))
            found += [(W - x - w, y, w, h) for x, y, w, h in side.detectMultiScale(cv2.flip(img, 1), 1.1, 5, minSize=(minsz, minsz))]
        # 4th value: how much the picture inside the face changed since the last sample (a printed
        # face on a poster barely changes; a real person talks and moves).
        def _motion(x: int, y: int, w: int, h: int) -> float:
            if prev is None:
                return -1.0
            return round(float(np.abs(img[y:y + h, x:x + w].astype(np.int16) - prev[y:y + h, x:x + w]).mean()), 2)

        out.append({"t": round(k / fps, 2),
                    "faces": [[round((x + w / 2) / W, 4), round((y + h / 2) / H, 4), round(w / W, 4), _motion(x, y, w, h)]
                              for x, y, w, h in found]})
        prev = img
        k += 1
    proc.wait()
    cache.write_text(json.dumps(out), encoding="utf-8")
    return out


class Reframer:
    """Per-part crop that keeps the main face in frame (spec §5).

    One position per part - or one smooth pan when the subject moves inside it - so the crop never jitters;
    it only jumps at cuts. Parts where no face is seen clearly stay centred and are reported."""

    def __init__(self, src: Path, duration: float, src_w: int, src_h: int, out_w: int, out_h: int,
                 crop_x: float, pre_crop: str = "") -> None:
        self.out_w, self.out_h = out_w, out_h
        self.manual = crop_x is not None and crop_x >= 0
        self.crop_x = crop_x if self.manual else 0.5
        m = re.match(r"crop=(\d+):(\d+)", pre_crop or "")
        cw, ch = (int(m.group(1)), int(m.group(2))) if m else (src_w, src_h)
        # Only worth tracking when the frame is cut down a lot sideways (landscape -> vertical/square).
        self.active = (not self.manual) and cw and ch and (cw / ch) > (out_w / out_h) * 1.15
        self.track = track_faces(src, duration, src_w, src_h, pre_crop) if self.active else []
        self.prev: float | None = None
        self.parts: list[dict] = []
        self.cuts = ([b["t"] for b in detect_shots(src, duration, pre_crop)["boundaries"] if b["type"] in ("hard cut", "fade")]
                     if self.active else [])

    def _pick(self, faces: list[list[float]]) -> tuple[list[float] | None, bool]:
        if not faces:
            return None, False
        live = [f for f in faces if len(f) < 4 or f[3] < 0 or f[3] >= 4]  # ignore faces in posters/photos
        faces = live or faces
        big = max(f[2] for f in faces)
        multi = sum(1 for f in faces if f[2] >= big * 0.6) >= 2
        if self.prev is None:
            f = max(faces, key=lambda f: f[2])
        else:  # continuity: stay with the face we were following, unless it's tiny
            near = min(faces, key=lambda f: abs(f[0] - self.prev))
            f = near if near[2] >= big * 0.5 else max(faces, key=lambda f: f[2])
        return f, multi

    def _shot_of(self, t: float) -> tuple[float, float]:
        edges = [0.0, *self.cuts, 1e9]
        for x, y in zip(edges, edges[1:]):
            if x <= t < y:
                return x, y
        return 0.0, 1e9

    def _piece(self, a: float, b: float, t0: float) -> tuple[str, dict]:
        """Expression for the face x (0..1) over [a, b] of one shot; t0 = part start (t=0 in the filter)."""
        sa, sb = self._shot_of((a + b) / 2)  # never look across a camera cut
        samples = [x for x in self.track if max(a - 0.25, sa) <= x["t"] <= min(b + 0.25, sb - 0.01)]
        pts, multi = [], 0
        for x in samples:
            f, mm = self._pick(x["faces"])
            multi += mm
            if f:
                pts.append((x["t"], f[0]))
                self.prev = f[0]
        seen = len(pts) / max(1, len(samples))
        rec = {"from": round(a, 2), "to": round(b, 2), "seen": round(seen, 2), "multi": multi > len(samples) * 0.3}
        if seen < 0.4 or not pts:
            # Too few sightings in this short piece: use where he is elsewhere in the SAME shot (±6 s).
            near = [self._pick(x["faces"])[0] for x in self.track
                    if max(sa, a - 6) <= x["t"] <= min(sb, b + 6) and x["faces"]]
            near = [f[0] for f in near if f]
            if len(near) >= 3:
                fx = float(np.median(near))
                rec.update(x=round(fx, 3), mode="hold (from the same shot)")
                return f"{fx:.4f}", rec
            rec.update(x=0.5, mode="centre (no clear face)")
            return "0.5", rec
        xs = [p[1] for p in pts]
        third = max(1, len(xs) // 3)
        x0, x1 = float(np.median(xs[:third])), float(np.median(xs[-third:]))
        if abs(x1 - x0) < 0.06:
            fx = float(np.median(xs))
            rec.update(x=round(fx, 3), mode="hold")
            return f"{fx:.4f}", rec
        rec.update(x=round(x0, 3), x_end=round(x1, 3), mode="pan")  # one eased pan across the piece
        d = max(0.1, b - a)
        p = f"min(max(t-{a - t0:.3f}\\,0)/{d:.3f}\\,1)"
        return f"({x0:.4f}+({x1 - x0:.4f})*({p})*({p})*(3-2*({p})))", rec

    def crop(self, a: float, b: float) -> str:
        w, h = self.out_w, self.out_h
        if not self.active:
            return f"crop={w}:{h}:(iw-{w})*{self.crop_x:.3f}:(ih-{h})/2"
        # Split the part at camera cuts: the crop may only jump where the picture itself cuts.
        inner = [c for c in self.cuts if a + 0.05 < c < b - 0.05]
        edges = [a, *inner, b]
        pieces = [self._piece(x, y, a) for x, y in zip(edges, edges[1:])]
        for _, rec in pieces:
            self.parts.append(rec)
        expr = pieces[-1][0]
        for (e, _), c in zip(reversed(pieces[:-1]), reversed(inner)):
            expr = f"if(lt(t\\,{c - a:.3f})\\,{e}\\,{expr})"
        return f"crop={w}:{h}:max(0\\,min(iw-{w}\\,({expr})*iw-{w}/2)):(ih-{h})/2"

    def report(self) -> dict | None:
        if not self.active:
            return {"mode": "manual" if self.manual else "not needed", "parts": []}
        low = sum(1 for p in self.parts if p["mode"].startswith("centre"))
        return {"mode": "follow speaker", "parts": self.parts, "low_confidence": low,
                "two_people": sum(1 for p in self.parts if p["multi"])}


def make_reframer(src: Path, duration: float, out_w: int, out_h: int, crop_x: float, pre_crop: str = "") -> Reframer:
    out = subprocess.run([find_binary("ffprobe") or "ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=width,height", "-of", "csv=p=0", str(src)], capture_output=True, text=True, check=False)
    try:
        w, h = (int(x) for x in out.stdout.strip().split(",")[:2])
    except ValueError:
        w, h = out_w, out_h
    return Reframer(src, duration, w, h, out_w, out_h, crop_x, pre_crop)
