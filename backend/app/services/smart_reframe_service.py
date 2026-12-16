"""Smart Reframe Engine: dynamic virtual camera crop & multi-aspect ratio support."""

from pathlib import Path
from typing import Any

from app.services.subject_tracking_service import track_subject_x_positions

ASPECT_DIMENSIONS: dict[str, tuple[int, int]] = {
    "9:16": (1080, 1920),
    "16:9": (1920, 1080),
    "1:1": (1080, 1080),
    "4:5": (1080, 1350),
}


def build_reframe_filters(
    source_path: str | Path,
    source_width: int | None,
    source_height: int | None,
    start_time: float,
    end_time: float,
    aspect_ratio: str = "9:16",
    crop_mode: str = "smart_subject",
    manual_crop_x: float = 0.5,
) -> tuple[list[str], dict[str, Any]]:
    """Build FFmpeg crop+scale filters using smooth subject tracking or manual framing."""
    target_w, target_h = ASPECT_DIMENSIONS.get(aspect_ratio, (1080, 1920))
    target_ar = target_w / target_h

    if not source_width or not source_height:
        return [
            f"scale={target_w}:{target_h}:force_original_aspect_ratio=decrease,pad={target_w}:{target_h}:(ow-iw)/2:(oh-ih)/2:black"
        ], {"mode": "pad_fallback", "aspect_ratio": aspect_ratio}

    src_ar = source_width / source_height
    if abs(src_ar - target_ar) < 0.03:
        return [f"scale={target_w}:{target_h}:flags=lanczos"], {
            "mode": "direct_scale",
            "aspect_ratio": aspect_ratio,
        }

    if src_ar <= target_ar:
        return [
            f"scale={target_w}:{target_h}:force_original_aspect_ratio=decrease,pad={target_w}:{target_h}:(ow-iw)/2:(oh-ih)/2:black"
        ], {"mode": "letterbox_pad", "aspect_ratio": aspect_ratio}

    # Source is wider than target -> horizontal smart crop
    if crop_mode == "smart_subject":
        track = track_subject_x_positions(source_path, start_time, end_time)
    else:
        track = [{"t": 0.0, "x_ratio": max(0.0, min(1.0, manual_crop_x))}]

    if len(track) <= 1:
        x_ratio = track[0]["x_ratio"] if track else max(0.0, min(1.0, manual_crop_x))
        filters = [
            f"crop='ih*{target_w}/{target_h}':'ih':'(iw-ih*{target_w}/{target_h})*{x_ratio:.3f}':0",
            f"scale={target_w}:{target_h}:flags=lanczos",
        ]
        return filters, {"mode": crop_mode, "x_ratio": x_ratio, "keyframes": len(track)}

    # Build smooth piecewise linear FFmpeg expression across tracked keyframes
    expr_parts: list[str] = []
    for i in range(len(track) - 1):
        t0, x0 = track[i]["t"], track[i]["x_ratio"]
        t1, x1 = track[i + 1]["t"], track[i + 1]["x_ratio"]
        dt = max(0.05, t1 - t0)
        seg_expr = f"({x0:.3f}+({x1 - x0:.3f})*(t-{t0:.2f})/{dt:.2f})"
        expr_parts.append(f"if(between(t,{t0:.2f},{t1:.2f}),{seg_expr},")
    last_x = track[-1]["x_ratio"]
    full_ratio_expr = "".join(expr_parts) + f"{last_x:.3f}" + (")" * len(expr_parts))

    filters = [
        f"crop='ih*{target_w}/{target_h}':'ih':'(iw-ih*{target_w}/{target_h})*({full_ratio_expr})':0",
        f"scale={target_w}:{target_h}:flags=lanczos",
    ]
    return filters, {
        "mode": "smart_subject_dynamic",
        "keyframes": len(track),
        "aspect_ratio": aspect_ratio,
    }
