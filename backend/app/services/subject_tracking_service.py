"""Lightweight CPU-only OpenCV human subject & face-framing tracker (no biometric recognition)."""

from pathlib import Path
import cv2
import numpy as np


def _get_face_cascade():
    cls = getattr(cv2, "CascadeClassifier", None) or getattr(
        getattr(cv2, "objdetect", None), "CascadeClassifier", None
    )
    data_mod = getattr(cv2, "data", None)
    if cls and data_mod and hasattr(data_mod, "haarcascades"):
        cascade = cls(data_mod.haarcascades + "haarcascade_frontalface_default.xml")
        if not cascade.empty():
            return cascade
    return None


def track_subject_x_positions(
    video_path: str | Path,
    start_time: float,
    end_time: float,
    sample_interval_sec: float = 0.8,
) -> list[dict[str, float]]:
    """Sample frames in [start_time, end_time] and return smoothed normalized X-center [0.0, 1.0]."""
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return [{"t": 0.0, "x_ratio": 0.5}]

    face_cascade = _get_face_cascade()
    hog_cls = getattr(cv2, "HOGDescriptor", None)
    hog = None
    if hog_cls and hasattr(cv2, "HOGDescriptor_getDefaultPeopleDetector"):
        hog = hog_cls()
        hog.setSVMDetector(cv2.HOGDescriptor_getDefaultPeopleDetector())

    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    raw_points: list[tuple[float, float]] = []
    prev_gray: np.ndarray | None = None

    try:
        t = start_time
        while t <= end_time:
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(t * fps))
            ok, frame = cap.read()
            if not ok or frame is None:
                break

            h, w = frame.shape[:2]
            scale = 320.0 / max(1, w)
            small = cv2.resize(frame, (320, max(1, int(h * scale))))
            gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)

            x_norm = None
            if face_cascade is not None:
                faces = face_cascade.detectMultiScale(
                    gray, scaleFactor=1.15, minNeighbors=4, minSize=(20, 20)
                )
                if len(faces) > 0:
                    fx, fy, fw, fh = max(faces, key=lambda b: b[2] * b[3])
                    x_norm = (fx + fw / 2.0) / 320.0

            if x_norm is None and hog is not None:
                rects, _ = hog.detectMultiScale(
                    small, winStride=(8, 8), padding=(8, 8), scale=1.08
                )
                if len(rects) > 0:
                    px, py, pw, ph = max(rects, key=lambda b: b[2] * b[3])
                    x_norm = (px + pw / 2.0) / 320.0

            # Fallback: motion + edge saliency center of mass (works on OpenCV 4.x & 5.x)
            if x_norm is None:
                edges = cv2.Canny(gray, 60, 150).astype(np.float32)
                if prev_gray is not None and prev_gray.shape == gray.shape:
                    diff = cv2.absdiff(gray, prev_gray).astype(np.float32)
                    weight_map = edges * 0.4 + diff * 0.6
                else:
                    weight_map = edges
                col_weights = np.sum(weight_map, axis=0)
                total_w = float(np.sum(col_weights))
                if total_w > 1e-3:
                    xs = np.arange(320, dtype=np.float32)
                    x_norm = float(np.sum(xs * col_weights) / total_w) / 320.0

            prev_gray = gray
            if x_norm is not None:
                raw_points.append(
                    (round(t - start_time, 2), max(0.15, min(0.85, float(x_norm))))
                )
            t += sample_interval_sec
    finally:
        cap.release()

    if not raw_points:
        return [{"t": 0.0, "x_ratio": 0.5}]

    # Exponential moving average smoothing to prevent sudden camera jumps
    smoothed: list[dict[str, float]] = []
    alpha = 0.28
    ema = raw_points[0][1]
    for ts, xr in raw_points:
        ema = alpha * xr + (1.0 - alpha) * ema
        smoothed.append({"t": ts, "x_ratio": round(ema, 3)})
    return smoothed
