"""KINE Engine v10.0 — Complete Blur, Drawing/Edge, Procedural, Opacity & Repeat Suites.

Covers all remaining AbsentMotion v5.6.5 categories in deterministic Linear RGBA32F CPU:
  - Blur: lensblur, boxblur, directionalblur, sharpen, unsharpmask, mosaic, vortexblur, linearstreaks
  - Drawing & Edge: innerglow, innershadow, outline, findedges, emboss, electricedges,
    roughenedges, cartoon, contourlines, ascii
  - Procedural: clouds, voronoi, lightning, lensflare, radialrays, starfield,
    scanlines, stripes, checker, iridescence
  - Opacity & Visibility: blockdissolve, dissolve, feather, flicker, pulseopacity, fadeinout
  - Repeat: compute_repeat_along_path, compute_scatter_repeat, apply_fx_videofeedback
"""

from __future__ import annotations

import math
from typing import Dict, List, Sequence, Tuple

import numpy as np

from .fx_vm import apply_fx_blur


def _safe_rgba(arr: np.ndarray) -> np.ndarray:
    a = np.asarray(arr, dtype=np.float32)
    return np.ascontiguousarray(np.nan_to_num(a, nan=0.0, posinf=0.0, neginf=0.0), dtype=np.float32)


def _fin(v: float, default: float = 0.0) -> float:
    try:
        fv = float(v)
        return fv if math.isfinite(fv) else default
    except Exception:
        return default


def _bilinear(src: np.ndarray, sx: np.ndarray, sy: np.ndarray) -> np.ndarray:
    h, w, _ = src.shape
    x = np.clip(sx, 0.0, max(0.0, w - 1.001))
    y = np.clip(sy, 0.0, max(0.0, h - 1.001))
    x0 = np.floor(x).astype(np.int32)
    y0 = np.floor(y).astype(np.int32)
    x1 = np.minimum(x0 + 1, w - 1)
    y1 = np.minimum(y0 + 1, h - 1)
    fx = (x - x0)[..., None].astype(np.float32)
    fy = (y - y0)[..., None].astype(np.float32)
    top = src[y0, x0] * (1.0 - fx) + src[y0, x1] * fx
    bot = src[y1, x0] * (1.0 - fx) + src[y1, x1] * fx
    return (top * (1.0 - fy) + bot * fy).astype(np.float32)


# ============================================================================
# BLUR SUITE
# ============================================================================

def apply_fx_boxblur(rgba_lin: np.ndarray, radius_px: float = 6.0) -> np.ndarray:
    src = _safe_rgba(rgba_lin)
    r = max(1, min(32, int(round(_fin(radius_px, 6.0)))))
    k = 2 * r + 1
    # Separable integral-image O(1) box blur
    pad_x = np.pad(src, ((0, 0), (r, r), (0, 0)), mode="edge")
    cs_x = np.cumsum(np.pad(pad_x, ((0, 0), (1, 0), (0, 0)), mode="constant"), axis=1)
    tmp = (cs_x[:, k:, :] - cs_x[:, :-k, :]) / float(k)
    pad_y = np.pad(tmp, ((r, r), (0, 0), (0, 0)), mode="edge")
    cs_y = np.cumsum(np.pad(pad_y, ((1, 0), (0, 0), (0, 0)), mode="constant"), axis=0)
    return ((cs_y[k:, :, :] - cs_y[:-k, :, :]) / float(k)).astype(np.float32)


def apply_fx_lensblur(rgba_lin: np.ndarray, radius_px: float = 8.0, highlight_gain: float = 1.4, samples: int = 18) -> np.ndarray:
    """AbsentMotion `Lens Blur`: Vogel-disk bokeh gather with highlight bloom weighting."""
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    r = max(0.5, min(32.0, _fin(radius_px, 8.0)))
    n = max(6, min(36, int(samples)))
    hg = max(1.0, min(4.0, _fin(highlight_gain, 1.4)))
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    acc = np.zeros_like(src)
    w_acc = np.zeros((h, w, 1), dtype=np.float32)
    golden = 2.399963229728653
    for i in range(n):
        rad = r * math.sqrt((i + 0.5) / float(n))
        ang = i * golden
        samp = _bilinear(src, xx + rad * math.cos(ang), yy + rad * math.sin(ang))
        luma = (0.2126 * samp[..., 0] + 0.7152 * samp[..., 1] + 0.0722 * samp[..., 2])[..., None]
        wt = 1.0 + np.maximum(0.0, luma - 0.65) * (hg - 1.0) * 3.0
        acc += samp * wt
        w_acc += wt
    return (acc / np.maximum(1e-5, w_acc)).astype(np.float32)


def apply_fx_directionalblur(rgba_lin: np.ndarray, strength_px: float = 16.0, angle_deg: float = 0.0, samples: int = 11) -> np.ndarray:
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    st = max(0.0, _fin(strength_px, 16.0))
    if st < 0.25:
        return src.copy()
    n = max(3, min(31, int(samples)))
    rad = math.radians(_fin(angle_deg, 0.0))
    dx, dy = math.cos(rad) * st, math.sin(rad) * st
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    acc = np.zeros_like(src)
    for i in range(n):
        u = (i / float(n - 1)) - 0.5
        acc += _bilinear(src, xx + u * dx, yy + u * dy)
    return (acc / float(n)).astype(np.float32)


def apply_fx_sharpen(rgba_lin: np.ndarray, amount: float = 0.8, radius_px: float = 1.5) -> np.ndarray:
    src = _safe_rgba(rgba_lin)
    bl = _safe_rgba(apply_fx_blur(src, sigma=max(0.5, _fin(radius_px, 1.5))))
    amt = max(0.0, min(4.0, _fin(amount, 0.8)))
    out = src.copy()
    out[..., :3] = np.maximum(0.0, src[..., :3] + (src[..., :3] - bl[..., :3]) * np.float32(amt))
    return out


def apply_fx_unsharpmask(rgba_lin: np.ndarray, amount: float = 1.2, radius_px: float = 2.0, threshold: float = 0.04) -> np.ndarray:
    src = _safe_rgba(rgba_lin)
    bl = _safe_rgba(apply_fx_blur(src, sigma=max(0.5, _fin(radius_px, 2.0))))
    diff = src[..., :3] - bl[..., :3]
    mask = (np.abs(diff) >= _fin(threshold, 0.04)).astype(np.float32)
    out = src.copy()
    out[..., :3] = np.maximum(0.0, src[..., :3] + diff * mask * np.float32(_fin(amount, 1.2)))
    return out


def apply_fx_mosaic(rgba_lin: np.ndarray, tiles_x: int = 24, tiles_y: int = 16) -> np.ndarray:
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    bx = max(1.0, w / float(max(2, int(tiles_x))))
    by = max(1.0, h / float(max(2, int(tiles_y))))
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    return _bilinear(src, np.floor(xx / bx) * bx + 0.5 * bx, np.floor(yy / by) * by + 0.5 * by)


def apply_fx_vortexblur(rgba_lin: np.ndarray, angle_deg: float = 20.0, zoom: float = 0.08, samples: int = 10) -> np.ndarray:
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    cx, cy = 0.5 * w, 0.5 * h
    n = max(3, min(24, int(samples)))
    ang_tot = math.radians(_fin(angle_deg, 20.0))
    zm = _fin(zoom, 0.08)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    dx, dy = xx - cx, yy - cy
    acc = np.zeros_like(src)
    for i in range(n):
        u = (i / float(n - 1)) - 0.5
        a = u * ang_tot
        s = 1.0 - u * zm
        ca, sa = math.cos(a) * s, math.sin(a) * s
        acc += _bilinear(src, cx + dx * ca - dy * sa, cy + dx * sa + dy * ca)
    return (acc / float(n)).astype(np.float32)


def apply_fx_linearstreaks(rgba_lin: np.ndarray, length_px: float = 28.0, angle_deg: float = 0.0, threshold: float = 0.5, intensity: float = 1.2) -> np.ndarray:
    src = _safe_rgba(rgba_lin)
    luma = 0.2126 * src[..., 0] + 0.7152 * src[..., 1] + 0.0722 * src[..., 2]
    bright = src * np.clip((luma - _fin(threshold, 0.5)) / max(0.05, 1.0 - _fin(threshold, 0.5)), 0.0, 1.0)[..., None]
    streak = apply_fx_directionalblur(bright, strength_px=length_px, angle_deg=angle_deg, samples=13)
    out = src.copy()
    out[..., :3] += streak[..., :3] * np.float32(max(0.0, _fin(intensity, 1.2)))
    return out


# ============================================================================
# DRAWING & EDGE SUITE (incl. Inner Glow & Inner Shadow)
# ============================================================================

def apply_fx_innerglow(
    rgba_lin: np.ndarray,
    radius_px: float = 12.0,
    color_lin: Tuple[float, float, float] = (0.3, 0.85, 1.0),
    intensity: float = 0.85,
) -> np.ndarray:
    """AbsentMotion `Inner Glow`: blurred inverse-alpha halo masked strictly inside the layer."""
    src = _safe_rgba(rgba_lin)
    a = np.clip(src[..., 3], 0.0, 1.0)
    inv_a = np.repeat((1.0 - a)[..., None], 4, axis=-1)
    bl = _safe_rgba(apply_fx_blur(inv_a, sigma=max(1.0, _fin(radius_px, 12.0))))[..., 0]
    glow_m = np.clip(bl * a * _fin(intensity, 0.85), 0.0, 2.0)[..., None]
    col = np.array([_fin(v) for v in color_lin], dtype=np.float32)
    out = src.copy()
    out[..., :3] += col * glow_m
    return out


def apply_fx_innershadow(
    rgba_lin: np.ndarray,
    dx_px: float = 6.0,
    dy_px: float = 6.0,
    blur_px: float = 10.0,
    color_lin: Tuple[float, float, float] = (0.0, 0.0, 0.0),
    opacity: float = 0.65,
) -> np.ndarray:
    """AbsentMotion `Inner Shadow`: offset inverted-alpha shadow composited inside layer alpha."""
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    a = np.clip(src[..., 3], 0.0, 1.0)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    inv_a_buf = np.repeat((1.0 - a)[..., None], 4, axis=-1)
    shifted = _bilinear(inv_a_buf, xx - _fin(dx_px, 6.0), yy - _fin(dy_px, 6.0))
    bl = _safe_rgba(apply_fx_blur(shifted, sigma=max(0.5, _fin(blur_px, 10.0))))[..., 0]
    sh_a = np.clip(bl * a * max(0.0, min(1.0, _fin(opacity, 0.65))), 0.0, 1.0)[..., None]
    col = np.array([_fin(v) for v in color_lin], dtype=np.float32)
    out = src.copy()
    out[..., :3] = src[..., :3] * (1.0 - sh_a) + col * sh_a * a[..., None]
    return out


def apply_fx_outline(
    rgba_lin: np.ndarray,
    width_px: float = 4.0,
    color_lin: Tuple[float, float, float] = (1.0, 1.0, 1.0),
    opacity: float = 1.0,
) -> np.ndarray:
    """AbsentMotion `Outline`: dilated alpha stroke placed cleanly behind source."""
    src = _safe_rgba(rgba_lin)
    a = np.clip(src[..., 3], 0.0, 1.0)
    a_buf = np.repeat(a[..., None], 4, axis=-1)
    bl = _safe_rgba(apply_fx_blur(a_buf, sigma=max(0.8, _fin(width_px, 4.0) * 0.65)))[..., 0]
    dilated = np.clip(bl * 2.8, 0.0, 1.0)
    ring_a = np.clip(dilated - a, 0.0, 1.0) * max(0.0, min(1.0, _fin(opacity, 1.0)))
    col = np.array([_fin(v) for v in color_lin], dtype=np.float32)
    out = np.empty_like(src)
    out[..., :3] = src[..., :3] + col * ring_a[..., None] * (1.0 - a[..., None])
    out[..., 3] = np.clip(a + ring_a * (1.0 - a), 0.0, 1.0)
    return out


def apply_fx_findedges(rgba_lin: np.ndarray, strength: float = 2.0, invert: bool = False) -> np.ndarray:
    src = _safe_rgba(rgba_lin)
    luma = 0.2126 * src[..., 0] + 0.7152 * src[..., 1] + 0.0722 * src[..., 2]
    gy, gx = np.gradient(luma)
    mag = np.clip(np.sqrt(gx * gx + gy * gy) * _fin(strength, 2.0) * 4.0, 0.0, 1.0)
    if invert:
        mag = 1.0 - mag
    a = src[..., 3:4]
    out = np.empty_like(src)
    out[..., :3] = mag[..., None] * a
    out[..., 3:4] = a
    return out


def apply_fx_emboss(rgba_lin: np.ndarray, angle_deg: float = 45.0, strength: float = 1.5) -> np.ndarray:
    src = _safe_rgba(rgba_lin)
    luma = 0.2126 * src[..., 0] + 0.7152 * src[..., 1] + 0.0722 * src[..., 2]
    gy, gx = np.gradient(luma)
    rad = math.radians(_fin(angle_deg, 45.0))
    val = np.clip(0.5 + (gx * math.cos(rad) + gy * math.sin(rad)) * _fin(strength, 1.5) * 4.0, 0.0, 1.0)
    a = src[..., 3:4]
    out = np.empty_like(src)
    out[..., :3] = val[..., None] * a
    out[..., 3:4] = a
    return out


def apply_fx_electricedges(
    rgba_lin: np.ndarray,
    color_lin: Tuple[float, float, float] = (0.2, 0.85, 1.0),
    intensity: float = 1.8,
    phase: float = 0.0,
) -> np.ndarray:
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    edges = apply_fx_findedges(src, strength=2.5)[..., 0]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    flicker = 0.65 + 0.35 * np.sin(xx * 0.25 + yy * 0.21 + _fin(phase, 0.0) * 8.0)
    col = np.array([_fin(v) for v in color_lin], dtype=np.float32)
    e_buf = np.zeros_like(src)
    e_buf[..., :3] = col * (edges * flicker * _fin(intensity, 1.8))[..., None]
    e_buf[..., 3] = np.clip(edges, 0.0, 1.0)
    glow = _safe_rgba(apply_fx_blur(e_buf, sigma=3.5))
    out = src.copy()
    out[..., :3] = src[..., :3] * 0.35 + e_buf[..., :3] + glow[..., :3]
    return out


def apply_fx_roughenedges(rgba_lin: np.ndarray, amount_px: float = 5.0, scale_px: float = 18.0, phase: float = 0.0) -> np.ndarray:
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    inv_s = 2.0 * math.pi / max(2.0, _fin(scale_px, 18.0))
    ph = _fin(phase, 0.0)
    amt = _fin(amount_px, 5.0)
    dx = np.sin(xx * inv_s + np.cos(yy * inv_s * 1.3 + ph)) * amt
    dy = np.cos(yy * inv_s + np.sin(xx * inv_s * 1.3 - ph)) * amt
    return _bilinear(src, xx + dx, yy + dy)


def apply_fx_cartoon(rgba_lin: np.ndarray, levels: int = 5, edge_strength: float = 2.2) -> np.ndarray:
    src = _safe_rgba(rgba_lin)
    a = np.clip(src[..., 3:4], 0.0, 1.0)
    rgb = np.where(a > 1e-6, src[..., :3] / np.maximum(a, 1e-6), 0.0)
    n = max(2, min(16, int(levels)))
    q = np.floor(np.clip(rgb, 0.0, 1.0) * (n - 1) + 0.5) / float(n - 1)
    edges = apply_fx_findedges(src, strength=edge_strength)[..., 0:1]
    ink = np.clip(1.0 - edges * 1.4, 0.0, 1.0)
    out = np.empty_like(src)
    out[..., :3] = q * ink * a
    out[..., 3:4] = a
    return out


def apply_fx_contourlines(rgba_lin: np.ndarray, bands: int = 8, line_width: float = 0.12) -> np.ndarray:
    src = _safe_rgba(rgba_lin)
    luma = 0.2126 * src[..., 0] + 0.7152 * src[..., 1] + 0.0722 * src[..., 2]
    frac = np.mod(luma * max(2, int(bands)), 1.0)
    line = (frac < max(0.02, min(0.5, _fin(line_width, 0.12)))).astype(np.float32)[..., None]
    out = src.copy()
    out[..., :3] = src[..., :3] * (1.0 - line * 0.7) + line * src[..., 3:4]
    return out


def apply_fx_ascii(rgba_lin: np.ndarray, cell_px: int = 8) -> np.ndarray:
    """Stylized block-glyph luminance quantization mimicking ASCII art cells."""
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    c = max(4, min(24, int(cell_px)))
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    samp = _bilinear(src, np.floor(xx / c) * c + 0.5 * c, np.floor(yy / c) * c + 0.5 * c)
    luma = np.clip(0.2126 * samp[..., 0] + 0.7152 * samp[..., 1] + 0.0722 * samp[..., 2], 0.0, 1.0)
    lx = (np.mod(xx, c) / c) - 0.5
    ly = (np.mod(yy, c) / c) - 0.5
    dist = np.maximum(np.abs(lx), np.abs(ly))
    glyph = (dist < 0.45 * np.sqrt(luma)).astype(np.float32)[..., None]
    out = samp.copy()
    out[..., :3] *= glyph
    return out


# ============================================================================
# PROCEDURAL GENERATOR SUITE
# ============================================================================

def apply_fx_clouds(rgba_lin: np.ndarray, scale_px: float = 64.0, evolution: float = 0.0, blend: float = 0.7, c1=(0.05, 0.12, 0.28), c2=(0.9, 0.95, 1.0)) -> np.ndarray:
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    f = 2.0 * math.pi / max(4.0, _fin(scale_px, 64.0))
    ev = _fin(evolution, 0.0)
    n = np.zeros((h, w), dtype=np.float32)
    amp = 0.5
    for k in range(4):
        n += amp * (0.5 + 0.5 * np.sin(xx * f + np.cos(yy * f * 0.9 + ev) + k * 1.1) * np.cos(yy * f - np.sin(xx * f * 0.8 - ev)))
        f *= 2.03
        amp *= 0.5
    n = np.clip(n, 0.0, 1.0)[..., None]
    col = np.array(c1, dtype=np.float32) * (1.0 - n) + np.array(c2, dtype=np.float32) * n
    b = max(0.0, min(1.0, _fin(blend, 0.7)))
    out = src.copy()
    out[..., :3] = src[..., :3] * (1.0 - b) + col * b
    out[..., 3] = np.maximum(src[..., 3], np.float32(b))
    return out


def apply_fx_voronoi(rgba_lin: np.ndarray, cells: int = 18, seed: int = 101, blend: float = 0.7) -> np.ndarray:
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    n = max(4, min(48, int(cells)))
    rng = np.random.default_rng(int(seed))
    px = rng.uniform(0.0, w, size=n).astype(np.float32)
    py = rng.uniform(0.0, h, size=n).astype(np.float32)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    min_d = np.full((h, w), 1e18, dtype=np.float32)
    for i in range(n):
        d = (xx - px[i]) ** 2 + (yy - py[i]) ** 2
        min_d = np.minimum(min_d, d)
    v = np.clip(np.sqrt(min_d) / max(1.0, math.sqrt(w * h / float(n))), 0.0, 1.0)[..., None]
    b = max(0.0, min(1.0, _fin(blend, 0.7)))
    out = src.copy()
    out[..., :3] = src[..., :3] * (1.0 - b) + v * b
    out[..., 3] = np.maximum(src[..., 3], np.float32(b))
    return out


def apply_fx_lightning(rgba_lin: np.ndarray, phase: float = 0.0, width_px: float = 4.0, color_lin=(0.45, 0.85, 1.0), intensity: float = 1.5) -> np.ndarray:
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    u = yy / max(1.0, float(h))
    ph = _fin(phase, 0.0)
    bolt_x = 0.5 * w + w * 0.18 * (
        0.5 * np.sin(u * 12.0 + ph * 5.0)
        + 0.3 * np.sin(u * 29.0 - ph * 9.0)
        + 0.2 * np.cos(u * 61.0 + ph * 13.0)
    )
    dist = np.abs(xx - bolt_x)
    core = np.exp(-(dist / max(0.8, _fin(width_px, 4.0))) ** 2)
    halo = np.exp(-dist / max(2.0, _fin(width_px, 4.0) * 5.0)) * 0.45
    col = np.array([_fin(v) for v in color_lin], dtype=np.float32)
    out = src.copy()
    out[..., :3] += (core[..., None] + col * halo[..., None]) * np.float32(_fin(intensity, 1.5))
    return out


def apply_fx_lensflare(rgba_lin: np.ndarray, cx_norm: float = 0.35, cy_norm: float = 0.35, intensity: float = 1.2, color_lin=(1.0, 0.85, 0.65)) -> np.ndarray:
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    cx, cy = _fin(cx_norm, 0.35) * w, _fin(cy_norm, 0.35) * h
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    diag = max(1.0, math.hypot(w, h))
    r = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2) / diag
    core = np.exp(-r * 14.0) + 0.35 * np.exp(-r * 3.5)
    # Anamorphic horizontal streak
    streak = np.exp(-np.abs(yy - cy) / max(1.5, h * 0.012)) * np.exp(-np.abs(xx - cx) / max(8.0, w * 0.35)) * 0.7
    # Ghost ring opposite center
    gx, gy = w - cx, h - cy
    gr = np.sqrt((xx - gx) ** 2 + (yy - gy) ** 2) / diag
    ghost = np.exp(-((gr - 0.12) / 0.025) ** 2) * 0.28
    col = np.array([_fin(v) for v in color_lin], dtype=np.float32)
    out = src.copy()
    out[..., :3] += col * ((core + streak + ghost) * _fin(intensity, 1.2))[..., None]
    return out


def apply_fx_radialrays(rgba_lin: np.ndarray, count: int = 12, phase_deg: float = 0.0, intensity: float = 0.5, color_lin=(1.0, 0.92, 0.75)) -> np.ndarray:
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    dx, dy = xx - 0.5 * w, yy - 0.5 * h
    ang = np.arctan2(dy, dx) + math.radians(_fin(phase_deg, 0.0))
    r = np.sqrt(dx * dx + dy * dy) / max(1.0, 0.5 * math.hypot(w, h))
    rays = (0.5 + 0.5 * np.cos(ang * max(2, int(count)))) ** 2 * np.exp(-r * 1.2)
    col = np.array([_fin(v) for v in color_lin], dtype=np.float32)
    out = src.copy()
    out[..., :3] += col * (rays * _fin(intensity, 0.5))[..., None]
    return out


def apply_fx_starfield(rgba_lin: np.ndarray, density: float = 0.004, seed: int = 42, brightness: float = 1.2) -> np.ndarray:
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    rng = np.random.default_rng(int(seed))
    n_stars = max(8, min(2000, int(w * h * max(1e-4, min(0.05, _fin(density, 0.004))))))
    sx = rng.integers(0, w, size=n_stars)
    sy = rng.integers(0, h, size=n_stars)
    sb = rng.uniform(0.35, 1.0, size=n_stars).astype(np.float32) * _fin(brightness, 1.2)
    out = src.copy()
    out[sy, sx, 0] += sb
    out[sy, sx, 1] += sb
    out[sy, sx, 2] += sb
    out[sy, sx, 3] = np.maximum(out[sy, sx, 3], np.minimum(1.0, sb))
    return out


def apply_fx_scanlines(rgba_lin: np.ndarray, spacing_px: float = 4.0, opacity: float = 0.35) -> np.ndarray:
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    sp = max(2.0, _fin(spacing_px, 4.0))
    op = max(0.0, min(1.0, _fin(opacity, 0.35)))
    y = np.arange(h, dtype=np.float32)[:, None]
    line = (0.5 + 0.5 * np.sin(y * (2.0 * math.pi / sp)))
    factor = (1.0 - op * (1.0 - line))[..., None]
    out = src.copy()
    out[..., :3] *= factor
    return out


def apply_fx_stripes(rgba_lin: np.ndarray, count: float = 12.0, angle_deg: float = 45.0, opacity: float = 0.35, color_lin=(1.0, 1.0, 1.0)) -> np.ndarray:
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    rad = math.radians(_fin(angle_deg, 45.0))
    u = (xx * math.cos(rad) + yy * math.sin(rad)) / max(1.0, float(max(w, h)))
    st = (np.mod(u * max(1.0, _fin(count, 12.0)), 1.0) < 0.5).astype(np.float32)[..., None]
    op = max(0.0, min(1.0, _fin(opacity, 0.35)))
    col = np.array([_fin(v) for v in color_lin], dtype=np.float32)
    out = src.copy()
    out[..., :3] = src[..., :3] * (1.0 - st * op) + col * (st * op)
    return out


def apply_fx_checker(rgba_lin: np.ndarray, size_px: float = 24.0, opacity: float = 0.4, color_lin=(0.85, 0.85, 0.9)) -> np.ndarray:
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    sz = max(2.0, _fin(size_px, 24.0))
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    chk = (((np.floor(xx / sz).astype(np.int32) + np.floor(yy / sz).astype(np.int32)) & 1) == 0).astype(np.float32)[..., None]
    op = max(0.0, min(1.0, _fin(opacity, 0.4)))
    col = np.array([_fin(v) for v in color_lin], dtype=np.float32)
    out = src.copy()
    out[..., :3] = src[..., :3] * (1.0 - chk * op) + col * (chk * op)
    return out


def apply_fx_iridescence(rgba_lin: np.ndarray, phase: float = 0.0, strength: float = 0.5) -> np.ndarray:
    src = _safe_rgba(rgba_lin)
    luma = 0.2126 * src[..., 0] + 0.7152 * src[..., 1] + 0.0722 * src[..., 2]
    p = luma * 6.2831853 + _fin(phase, 0.0)
    ir = np.stack([0.5 + 0.5 * np.sin(p), 0.5 + 0.5 * np.sin(p + 2.094), 0.5 + 0.5 * np.sin(p + 4.188)], axis=-1).astype(np.float32)
    st = max(0.0, min(1.0, _fin(strength, 0.5)))
    out = src.copy()
    out[..., :3] = src[..., :3] * (1.0 - st) + ir * src[..., 3:4] * st
    return out


# ============================================================================
# OPACITY & VISIBILITY SUITE
# ============================================================================

def apply_fx_blockdissolve(rgba_lin: np.ndarray, progress: float = 0.35, block_px: float = 16.0, seed: int = 17) -> np.ndarray:
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    p = max(0.0, min(1.0, _fin(progress, 0.35)))
    b = max(2.0, _fin(block_px, 16.0))
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    bx = np.floor(xx / b).astype(np.uint32)
    by = np.floor(yy / b).astype(np.uint32)
    hu = (bx * np.uint32(374761393) + by * np.uint32(668265263) + np.uint32(seed))
    hu = (hu ^ (hu >> np.uint32(13))) * np.uint32(1274126177)
    rv = (hu & np.uint32(0x00FFFFFF)).astype(np.float32) / 16777216.0
    keep = (rv >= p).astype(np.float32)[..., None]
    return (src * keep).astype(np.float32)


def apply_fx_dissolve(rgba_lin: np.ndarray, progress: float = 0.35, seed: int = 17) -> np.ndarray:
    return apply_fx_blockdissolve(rgba_lin, progress=progress, block_px=2.0, seed=seed)


def apply_fx_feather(rgba_lin: np.ndarray, radius_px: float = 12.0) -> np.ndarray:
    src = _safe_rgba(rgba_lin)
    a = np.clip(src[..., 3], 0.0, 1.0)
    a_buf = np.repeat(a[..., None], 4, axis=-1)
    fa = _safe_rgba(apply_fx_blur(a_buf, sigma=max(0.5, _fin(radius_px, 12.0))))[..., 0]
    rgb = np.where(a[..., None] > 1e-6, src[..., :3] / np.maximum(a[..., None], 1e-6), 0.0)
    out = np.empty_like(src)
    out[..., :3] = rgb * fa[..., None]
    out[..., 3] = fa
    return out


def apply_fx_flicker(rgba_lin: np.ndarray, t_sec: float = 0.0, freq: float = 12.0, strength: float = 0.4, seed: int = 9) -> np.ndarray:
    src = _safe_rgba(rgba_lin)
    step = int(math.floor(_fin(t_sec, 0.0) * max(1.0, _fin(freq, 12.0))))
    hu = ((step * 374761393 + int(seed) * 668265263) & 0xFFFFFFFF)
    hu = (((hu ^ (hu >> 13)) * 1274126177) & 0xFFFFFFFF)
    rv = (hu & 0x00FFFFFF) / 16777216.0
    mult = 1.0 - max(0.0, min(1.0, _fin(strength, 0.4))) * rv
    return (src * np.float32(mult)).astype(np.float32)


def apply_fx_pulseopacity(rgba_lin: np.ndarray, t_sec: float = 0.0, freq: float = 2.0, min_op: float = 0.35, max_op: float = 1.0) -> np.ndarray:
    src = _safe_rgba(rgba_lin)
    u = 0.5 + 0.5 * math.sin(2.0 * math.pi * _fin(freq, 2.0) * _fin(t_sec, 0.0))
    op = max(0.0, min(1.0, _fin(min_op, 0.35) + u * (_fin(max_op, 1.0) - _fin(min_op, 0.35))))
    return (src * np.float32(op)).astype(np.float32)


def apply_fx_fadeinout(rgba_lin: np.ndarray, t_sec: float = 0.5, dur_sec: float = 2.0, in_sec: float = 0.3, out_sec: float = 0.3) -> np.ndarray:
    src = _safe_rgba(rgba_lin)
    t = _fin(t_sec, 0.5)
    d = max(1e-3, _fin(dur_sec, 2.0))
    fi = min(1.0, max(0.0, t / max(1e-4, _fin(in_sec, 0.3)))) if in_sec > 0 else 1.0
    fo = min(1.0, max(0.0, (d - t) / max(1e-4, _fin(out_sec, 0.3)))) if out_sec > 0 else 1.0
    return (src * np.float32(min(fi, fo))).astype(np.float32)


# ============================================================================
# REPEAT EXTRAS (Repeat Along Path, Scatter Repeat, Video Feedback)
# ============================================================================

def compute_repeat_along_path(
    path_pts: Sequence[Tuple[float, float]],
    count: int = 8,
    start_u: float = 0.0,
    end_u: float = 1.0,
    orient: bool = True,
    scale_end: float = 1.0,
    alpha_end: float = 1.0,
) -> List[Dict[str, float]]:
    """AbsentMotion `Repeat Along Path`: distributes instances evenly by arc length along a polyline."""
    pts = np.asarray(path_pts, dtype=np.float64)
    n = max(1, int(count))
    if len(pts) < 2:
        return [{"dx": 0.0, "dy": 0.0, "drot": 0.0, "scale": 1.0, "alpha": 1.0} for _ in range(n)]
    diffs = np.diff(pts, axis=0)
    seg_lens = np.hypot(diffs[:, 0], diffs[:, 1])
    cum = np.concatenate([[0.0], np.cumsum(seg_lens)])
    tot = max(1e-6, float(cum[-1]))
    out: List[Dict[str, float]] = []
    for i in range(n):
        frac = i / float(max(1, n - 1)) if n > 1 else 0.0
        u = max(0.0, min(1.0, _fin(start_u, 0.0) + frac * (_fin(end_u, 1.0) - _fin(start_u, 0.0))))
        target_d = u * tot
        idx = int(np.searchsorted(cum, target_d, side="right")) - 1
        idx = max(0, min(len(pts) - 2, idx))
        local_u = (target_d - cum[idx]) / max(1e-6, seg_lens[idx])
        x = float(pts[idx, 0] + local_u * diffs[idx, 0])
        y = float(pts[idx, 1] + local_u * diffs[idx, 1])
        ang = math.degrees(math.atan2(float(diffs[idx, 1]), float(diffs[idx, 0]))) if orient else 0.0
        out.append({
            "dx": x,
            "dy": y,
            "drot": ang,
            "scale": 1.0 + frac * (_fin(scale_end, 1.0) - 1.0),
            "alpha": 1.0 + frac * (_fin(alpha_end, 1.0) - 1.0),
        })
    return out


def compute_scatter_repeat(
    count: int = 12,
    radius: float = 200.0,
    seed: int = 42,
    rot_spread_deg: float = 45.0,
    scale_min: float = 0.6,
    scale_max: float = 1.2,
) -> List[Dict[str, float]]:
    """AbsentMotion `Scatter Repeat` / `Scatter Field`."""
    rng = np.random.default_rng(int(seed))
    n = max(1, int(count))
    r_max = max(1.0, _fin(radius, 200.0))
    out: List[Dict[str, float]] = []
    for _ in range(n):
        ang = float(rng.uniform(0.0, 2.0 * math.pi))
        rad = r_max * math.sqrt(float(rng.random()))
        out.append({
            "dx": rad * math.cos(ang),
            "dy": rad * math.sin(ang),
            "drot": float(rng.uniform(-rot_spread_deg, rot_spread_deg)),
            "scale": float(rng.uniform(scale_min, scale_max)),
            "alpha": 1.0,
        })
    return out


def apply_fx_videofeedback(
    rgba_lin: np.ndarray,
    iterations: int = 5,
    scale_step: float = 0.94,
    rot_step_deg: float = 3.0,
    decay: float = 0.72,
) -> np.ndarray:
    """AbsentMotion `Video Feedback`: recursive zoomed/rotated optical trail."""
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    cx, cy = 0.5 * w, 0.5 * h
    n = max(1, min(16, int(iterations)))
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    dx, dy = xx - cx, yy - cy
    acc = src.copy()
    cur = src
    for k in range(1, n + 1):
        s = max(0.2, _fin(scale_step, 0.94)) ** k
        a = math.radians(_fin(rot_step_deg, 3.0) * k)
        ca, sa = math.cos(a) / s, math.sin(a) / s
        warped = _bilinear(cur, cx + dx * ca - dy * sa, cy + dx * sa + dy * ca) * np.float32(_fin(decay, 0.72) ** k)
        # Composite behind existing foreground
        inv_a = 1.0 - np.clip(acc[..., 3:4], 0.0, 1.0)
        acc = acc + warped * inv_a
    return np.nan_to_num(acc, nan=0.0, posinf=0.0, neginf=0.0).astype(np.float32)


__all__ = [
    "apply_fx_boxblur", "apply_fx_lensblur", "apply_fx_directionalblur",
    "apply_fx_sharpen", "apply_fx_unsharpmask", "apply_fx_mosaic",
    "apply_fx_vortexblur", "apply_fx_linearstreaks",
    "apply_fx_innerglow", "apply_fx_innershadow", "apply_fx_outline",
    "apply_fx_findedges", "apply_fx_emboss", "apply_fx_electricedges",
    "apply_fx_roughenedges", "apply_fx_cartoon", "apply_fx_contourlines", "apply_fx_ascii",
    "apply_fx_clouds", "apply_fx_voronoi", "apply_fx_lightning", "apply_fx_lensflare",
    "apply_fx_radialrays", "apply_fx_starfield", "apply_fx_scanlines",
    "apply_fx_stripes", "apply_fx_checker", "apply_fx_iridescence",
    "apply_fx_blockdissolve", "apply_fx_dissolve", "apply_fx_feather",
    "apply_fx_flicker", "apply_fx_pulseopacity", "apply_fx_fadeinout",
    "compute_repeat_along_path", "compute_scatter_repeat", "apply_fx_videofeedback",
]


# ═══════════════════════════════════════════════════════════════════════════════
# KINE v10.0 — Border & Shadow Pro Engine (Multi-Border + Gradient Stroke + Spread)
# ═══════════════════════════════════════════════════════════════════════════════

from typing import Any, Dict, Optional, Sequence

def apply_border_and_shadow_pro(
    rgba: np.ndarray,
    borders: Optional[Sequence[Dict[str, Any]]] = None,
    shadow_dx: float = 0.0,
    shadow_dy: float = 0.0,
    shadow_sigma: float = 0.0,
    shadow_spread: float = 0.0,
    shadow_color_lin: Tuple[float, float, float] = (0.0, 0.0, 0.0),
    shadow_opacity: float = 0.0,
    inner_shadow_dx: float = 0.0,
    inner_shadow_dy: float = 0.0,
    inner_shadow_sigma: float = 0.0,
    inner_shadow_color_lin: Tuple[float, float, float] = (0.0, 0.0, 0.0),
    inner_shadow_opacity: float = 0.0,
    inner_glow_sigma: float = 0.0,
    inner_glow_color_lin: Tuple[float, float, float] = (0.22, 0.74, 0.97),
    inner_glow_strength: float = 0.0,
) -> np.ndarray:
    """AbsentMotion Border & Shadow Pro Stack on premultiplied RGBA32F layer.

    Supports:
      - Drop shadow with positive/negative `shadow_spread` (morphological dilate/choke).
      - Multi-border stack (`borders`: list of dicts with `width_px`, `color_lin`,
        optional `grad_to_lin`, `angle_deg`, `align` in `("outer", "center", "inner")`).
      - Inner Shadow (`inner_shadow_*`) and Inner Glow (`inner_glow_*`).
    """
    out = np.asarray(rgba, dtype=np.float32).copy()
    h, w, _ = out.shape
    base_alpha = np.clip(out[..., 3], 0.0, 1.0)

    # 1. Inner Glow & Inner Shadow inside base silhouette
    if inner_glow_strength > 1e-4 and inner_glow_sigma > 0.1:
        out = apply_fx_innerglow(out, radius_px=inner_glow_sigma, color_lin=inner_glow_color_lin, intensity=inner_glow_strength)
    if inner_shadow_opacity > 1e-4 and (inner_shadow_sigma > 0.1 or abs(inner_shadow_dx) > 0.1 or abs(inner_shadow_dy) > 0.1):
        out = apply_fx_innershadow(
            out,
            dx_px=inner_shadow_dx,
            dy_px=inner_shadow_dy,
            blur_px=max(0.5, inner_shadow_sigma),
            color_lin=inner_shadow_color_lin,
            opacity=inner_shadow_opacity,
        )

    # 2. Multi-border stack (supports gradient strokes!)
    if borders:
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        xn = xx / max(1.0, float(w - 1)) - 0.5
        yn = yy / max(1.0, float(h - 1)) - 0.5
        for b in borders:
            bw = max(1, int(round(float(b.get("width_px", 3.0)))))
            c1 = b.get("color_lin", (1.0, 1.0, 1.0))
            c2 = b.get("grad_to_lin", None)
            ang = math.radians(float(b.get("angle_deg", 0.0)))
            align = str(b.get("align", "outer")).strip().lower()

            # Dilate / erode alpha via fast separable max/min box passes
            a_dil = base_alpha.copy()
            a_ero = base_alpha.copy()
            r_out = bw if align == "outer" else (bw // 2 if align == "center" else 0)
            r_in = 0 if align == "outer" else (bw - bw // 2 if align == "center" else bw)
            for _ in range(r_out):
                a_dil = np.maximum(
                    a_dil,
                    np.maximum(
                        np.maximum(np.roll(a_dil, 1, axis=0), np.roll(a_dil, -1, axis=0)),
                        np.maximum(np.roll(a_dil, 1, axis=1), np.roll(a_dil, -1, axis=1)),
                    ),
                )
            for _ in range(r_in):
                a_ero = np.minimum(
                    a_ero,
                    np.minimum(
                        np.minimum(np.roll(a_ero, 1, axis=0), np.roll(a_ero, -1, axis=0)),
                        np.minimum(np.roll(a_ero, 1, axis=1), np.roll(a_ero, -1, axis=1)),
                    ),
                )
            ring = np.clip(a_dil - a_ero, 0.0, 1.0)
            if c2 is not None:
                t_g = np.clip(0.5 + xn * math.cos(ang) + yn * math.sin(ang), 0.0, 1.0)[..., None]
                col = np.array(c1, dtype=np.float32) * (1.0 - t_g) + np.array(c2, dtype=np.float32) * t_g
            else:
                col = np.broadcast_to(np.array(c1, dtype=np.float32), (h, w, 3))
            b_rgba = np.zeros_like(out)
            b_rgba[..., :3] = col * ring[..., None]
            b_rgba[..., 3] = ring
            if align == "outer":
                # Composite border under foreground
                oa = np.clip(out[..., 3:4], 0.0, 1.0)
                out[..., :3] = out[..., :3] + b_rgba[..., :3] * (1.0 - oa)
                out[..., 3:4] = np.clip(oa + b_rgba[..., 3:4] * (1.0 - oa), 0.0, 1.0)
            else:
                # Composite border over foreground
                ba = b_rgba[..., 3:4]
                out[..., :3] = b_rgba[..., :3] + out[..., :3] * (1.0 - ba)
                out[..., 3:4] = np.clip(ba + out[..., 3:4] * (1.0 - ba), 0.0, 1.0)

    # 3. Drop shadow with spread/choke under the entire layer+borders
    if shadow_opacity > 1e-4:
        sh_a = np.clip(out[..., 3], 0.0, 1.0).copy()
        sp = int(round(float(shadow_spread)))
        if sp > 0:
            for _ in range(min(sp, 24)):
                sh_a = np.maximum(
                    sh_a,
                    np.maximum(
                        np.maximum(np.roll(sh_a, 1, axis=0), np.roll(sh_a, -1, axis=0)),
                        np.maximum(np.roll(sh_a, 1, axis=1), np.roll(sh_a, -1, axis=1)),
                    ),
                )
        elif sp < 0:
            for _ in range(min(-sp, 24)):
                sh_a = np.minimum(
                    sh_a,
                    np.minimum(
                        np.minimum(np.roll(sh_a, 1, axis=0), np.roll(sh_a, -1, axis=0)),
                        np.minimum(np.roll(sh_a, 1, axis=1), np.roll(sh_a, -1, axis=1)),
                    ),
                )
        # Shift shadow alpha
        sy = int(round(float(shadow_dy)))
        sx = int(round(float(shadow_dx)))
        sh_shift = np.zeros_like(sh_a)
        y_src0 = max(0, -sy)
        y_src1 = min(h, h - sy)
        x_src0 = max(0, -sx)
        x_src1 = min(w, w - sx)
        if y_src1 > y_src0 and x_src1 > x_src0:
            sh_shift[y_src0 + sy : y_src1 + sy, x_src0 + sx : x_src1 + sx] = sh_a[y_src0:y_src1, x_src0:x_src1]
        if shadow_sigma > 0.25:
            tmp = np.zeros((h, w, 4), dtype=np.float32)
            tmp[..., 3] = sh_shift
            sh_shift = apply_fx_blur(tmp, sigma=float(shadow_sigma))[..., 3]
        sh_alpha = np.clip(sh_shift * float(shadow_opacity), 0.0, 1.0)[..., None]
        sh_rgb = np.array(shadow_color_lin, dtype=np.float32).reshape(1, 1, 3) * sh_alpha
        oa = np.clip(out[..., 3:4], 0.0, 1.0)
        out[..., :3] = out[..., :3] + sh_rgb * (1.0 - oa)
        out[..., 3:4] = np.clip(oa + sh_alpha * (1.0 - oa), 0.0, 1.0)

    return np.nan_to_num(out, nan=0.0, posinf=1.0, neginf=0.0).astype(np.float32)
