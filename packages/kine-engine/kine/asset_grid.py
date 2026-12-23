"""KINE v5.7 Zero-Syntax-Tax Asset Ruler Grid & Alpha-BBox Grounding Utility (`kine grid`).

Pure Pillow + NumPy visual grounding tool allowing LLMs/VLMs to inspect exact pixel coordinates,
normalized 0..100% coordinates, Y-up ANC-1000 relative offsets, and alpha-channel opaque bounding
boxes on any raw PNG/JPEG raster asset before placing, cropping, or rigging it in KINE.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import numpy as np
from PIL import Image, ImageDraw

from .precision_anchors import CANONICAL_ANCHORS


def analyze_asset_alpha_bbox(im: Image.Image, alpha_thresh: int = 12) -> Dict[str, Any]:
    """Compute exact opaque bounding box, center of mass, and 9 canonical pivot points in pixels."""
    rgba = np.asarray(im.convert("RGBA"), dtype=np.uint8)
    h, w = rgba.shape[:2]
    alpha = rgba[:, :, 3]
    mask = alpha >= alpha_thresh

    if not np.any(mask):
        bx0, by0, bx1, by1 = 0, 0, w, h
        cx, cy = 0.5 * w, 0.5 * h
        opaque_pct = 0.0
    else:
        ys, xs = np.nonzero(mask)
        bx0, bx1 = int(xs.min()), int(xs.max()) + 1
        by0, by1 = int(ys.min()), int(ys.max()) + 1
        weights = alpha[mask].astype(np.float64)
        w_sum = float(np.sum(weights))
        cx = float(np.sum(xs * weights) / max(1e-9, w_sum))
        cy = float(np.sum(ys * weights) / max(1e-9, w_sum))
        opaque_pct = float(mask.mean()) * 100.0

    bw = max(1, bx1 - bx0)
    bh = max(1, by1 - by0)
    mid_x = 0.5 * (bx0 + bx1)
    mid_y = 0.5 * (by0 + by1)

    pivots: Dict[str, Dict[str, Any]] = {}
    for k in ("nw", "n", "ne", "w", "c", "e", "sw", "s", "se"):
        u, v = CANONICAL_ANCHORS[k]
        # Image pixel Y is down; canonical v=+1 is North (top = smaller pixel Y)
        px = mid_x + u * 0.5 * bw
        py = mid_y - v * 0.5 * bh
        pivots[k] = {
            "px": [round(px, 1), round(py, 1)],
            "norm_pct": [round(px / max(1, w) * 100.0, 1), round(py / max(1, h) * 100.0, 1)],
            "anc_offset_from_img_center": [
                round((px - 0.5 * w) / max(1, h) * 1000.0, 1),
                round((0.5 * h - py) / max(1, h) * 1000.0, 1),
            ],
        }

    return {
        "image_size_px": [w, h],
        "opaque_bbox_px": [bx0, by0, bx1, by1],
        "opaque_size_px": [bw, bh],
        "opaque_coverage_pct": round(opaque_pct, 2),
        "alpha_center_of_mass_px": [round(cx, 1), round(cy, 1)],
        "canonical_pivots": pivots,
    }


def render_asset_ruler_grid(
    image_path: Path,
    out_path: Path,
    step_px: int = 100,
    sub_step_px: int = 25,
    roi: Optional[Tuple[int, int, int, int]] = None,
) -> Dict[str, Any]:
    """Render a labeled pixel + % coordinate ruler grid over a raw raster asset (with optional ROI zoom)."""
    with Image.open(image_path) as raw_im:
        im_rgba = raw_im.convert("RGBA")

    meta = analyze_asset_alpha_bbox(im_rgba)
    full_w, full_h = im_rgba.size

    if roi is not None:
        rx0 = max(0, min(full_w - 1, int(roi[0])))
        ry0 = max(0, min(full_h - 1, int(roi[1])))
        rx1 = max(rx0 + 1, min(full_w, int(roi[2])))
        ry1 = max(ry0 + 1, min(full_h, int(roi[3])))
        work = im_rgba.crop((rx0, ry0, rx1, ry1))
        # Upscale small ROIs cleanly with nearest-neighbor so pixels stay sharp
        scale = 2 if max(work.size) < 400 else 1
        if scale > 1:
            work = work.resize((work.width * scale, work.height * scale), Image.Resampling.NEAREST)
    else:
        rx0, ry0, rx1, ry1 = 0, 0, full_w, full_h
        work = im_rgba.copy()
        scale = 1

    # Composite onto dark checkerboard for crisp alpha visibility
    w_px, h_px = work.size
    bg = Image.new("RGBA", (w_px, h_px), (18, 24, 38, 255))
    bg_draw = ImageDraw.Draw(bg)
    chk = 16
    for cy in range(0, h_px, chk):
        for cx in range(0, w_px, chk):
            if ((cx // chk) + (cy // chk)) % 2 == 0:
                bg_draw.rectangle([cx, cy, cx + chk - 1, cy + chk - 1], fill=(28, 36, 54, 255))
    comp = Image.alpha_composite(bg, work).convert("RGB")
    draw = ImageDraw.Draw(comp)

    step = max(10, int(step_px))
    sub = max(5, int(sub_step_px)) if sub_step_px > 0 else 0

    # Minor grid lines
    if sub > 0 and sub < step:
        for gx in range((rx0 // sub) * sub, rx1 + 1, sub):
            lx = int(round((gx - rx0) * scale))
            if 0 <= lx < w_px:
                draw.line([(lx, 0), (lx, h_px - 1)], fill=(51, 65, 85), width=1)
        for gy in range((ry0 // sub) * sub, ry1 + 1, sub):
            ly = int(round((gy - ry0) * scale))
            if 0 <= ly < h_px:
                draw.line([(0, ly), (w_px - 1, ly)], fill=(51, 65, 85), width=1)

    # Major ruler lines + coordinate labels
    for gx in range((rx0 // step) * step, rx1 + 1, step):
        lx = int(round((gx - rx0) * scale))
        if 0 <= lx < w_px:
            draw.line([(lx, 0), (lx, h_px - 1)], fill=(56, 189, 248), width=1)
            draw.rectangle([lx + 2, 2, lx + 42, 15], fill=(10, 14, 24))
            draw.text((lx + 4, 3), f"{gx}", fill=(56, 189, 248))
    for gy in range((ry0 // step) * step, ry1 + 1, step):
        ly = int(round((gy - ry0) * scale))
        if 0 <= ly < h_px:
            draw.line([(0, ly), (w_px - 1, ly)], fill=(56, 189, 248), width=1)
            draw.rectangle([2, ly + 2, 42, ly + 15], fill=(10, 14, 24))
            draw.text((4, ly + 3), f"{gy}", fill=(56, 189, 248))

    # Draw opaque alpha bbox & center of mass
    bx0, by0, bx1, by1 = meta["opaque_bbox_px"]
    obx0 = int(round((bx0 - rx0) * scale))
    oby0 = int(round((by0 - ry0) * scale))
    obx1 = int(round((bx1 - rx0) * scale))
    oby1 = int(round((by1 - ry0) * scale))
    draw.rectangle([obx0, oby0, obx1, oby1], outline=(250, 204, 21), width=2)

    cmx, cmy = meta["alpha_center_of_mass_px"]
    lcmx = int(round((cmx - rx0) * scale))
    lcmy = int(round((cmy - ry0) * scale))
    draw.ellipse([lcmx - 4, lcmy - 4, lcmx + 4, lcmy + 4], fill=(244, 63, 94), outline=(255, 255, 255))

    out_p = Path(out_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    comp.save(out_p)
    meta["output_grid_png"] = str(out_p)
    meta["roi_px"] = [rx0, ry0, rx1, ry1]
    return meta
