"""KINE Engine v10.0 — Complete AbsentMotion Distortion & Warp FX Suite (17 Effects).

Pure-NumPy Linear-Light Premultiplied RGBA32F kernels with deterministic math & NaN/Inf guards:
  fractalwarp, kaleidoscope, polarcoords, ripple, circularripple, bend, curl,
  swirl, mirror, pixelate, pixelsort, glitch, brokenglass, hextile, viewer360,
  polardisplace, innerpinch.
"""

from __future__ import annotations

import math
from typing import Tuple

import numpy as np


def _safe_rgba(arr: np.ndarray) -> np.ndarray:
    a = np.asarray(arr, dtype=np.float32)
    return np.ascontiguousarray(np.nan_to_num(a, nan=0.0, posinf=0.0, neginf=0.0), dtype=np.float32)


def _fin(v: float, default: float = 0.0) -> float:
    try:
        fv = float(v)
        return fv if math.isfinite(fv) else default
    except Exception:
        return default


def _bilinear_sample(src: np.ndarray, sx: np.ndarray, sy: np.ndarray, wrap: bool = False) -> np.ndarray:
    h, w, _ = src.shape
    if wrap:
        x = np.mod(sx, float(w))
        y = np.mod(sy, float(h))
        x0 = np.floor(x).astype(np.int32) % w
        y0 = np.floor(y).astype(np.int32) % h
        x1 = (x0 + 1) % w
        y1 = (y0 + 1) % h
    else:
        x = np.clip(sx, 0.0, max(0.0, w - 1.001))
        y = np.clip(sy, 0.0, max(0.0, h - 1.001))
        x0 = np.floor(x).astype(np.int32)
        y0 = np.floor(y).astype(np.int32)
        x1 = np.minimum(x0 + 1, w - 1)
        y1 = np.minimum(y0 + 1, h - 1)
    fx = (x - np.floor(x))[..., None].astype(np.float32)
    fy = (y - np.floor(y))[..., None].astype(np.float32)
    top = src[y0, x0] * (1.0 - fx) + src[y0, x1] * fx
    bot = src[y1, x0] * (1.0 - fx) + src[y1, x1] * fx
    return np.nan_to_num(top * (1.0 - fy) + bot * fy, nan=0.0, posinf=0.0, neginf=0.0).astype(np.float32)


def apply_fx_fractalwarp(
    rgba_lin: np.ndarray,
    magnitude_px: float = 24.0,
    scale_px: float = 64.0,
    phase: float = 0.0,
    octaves: int = 4,
    lacunarity: float = 2.0,
) -> np.ndarray:
    """AbsentMotion `Fractal Warp`: multi-octave domain-warped fBm displacement."""
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    mag = _fin(magnitude_px, 24.0)
    sc = max(4.0, _fin(scale_px, 64.0))
    ph = _fin(phase, 0.0)
    octv = max(1, min(6, int(octaves)))
    lac = max(1.2, min(3.5, _fin(lacunarity, 2.0)))

    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    ox = np.zeros((h, w), dtype=np.float32)
    oy = np.zeros((h, w), dtype=np.float32)
    amp = 0.5
    freq = 2.0 * math.pi / sc
    for i in range(octv):
        ang = i * 0.73 + ph
        ox += amp * np.sin(xx * freq + np.cos(yy * freq * 0.85 + ang) + ph * (1.0 + 0.3 * i))
        oy += amp * np.cos(yy * freq + np.sin(xx * freq * 0.85 - ang) - ph * (1.0 + 0.25 * i))
        freq *= lac
        amp *= 0.5
    return _bilinear_sample(src, xx + ox * mag, yy + oy * mag, wrap=False)


def apply_fx_kaleidoscope(
    rgba_lin: np.ndarray,
    slices: int = 6,
    angle_deg: float = 0.0,
    cx_norm: float = 0.5,
    cy_norm: float = 0.5,
) -> np.ndarray:
    """AbsentMotion `Kaleidoscope`: N-fold mirrored polar wedge reflection."""
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    n = max(2, min(32, int(slices)))
    cx = _fin(cx_norm, 0.5) * w
    cy = _fin(cy_norm, 0.5) * h
    rot = math.radians(_fin(angle_deg, 0.0))

    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    dx = xx - cx
    dy = yy - cy
    r = np.sqrt(dx * dx + dy * dy)
    theta = np.arctan2(dy, dx) + rot
    seg = 2.0 * math.pi / float(n)
    a = np.mod(theta, seg)
    a = np.where(a > 0.5 * seg, seg - a, a)
    sx = cx + r * np.cos(a)
    sy = cy + r * np.sin(a)
    return _bilinear_sample(src, sx, sy, wrap=False)


def apply_fx_polarcoords(
    rgba_lin: np.ndarray,
    amount: float = 1.0,
    inverse: bool = False,
) -> np.ndarray:
    """AbsentMotion `Polar Coordinates`: Rectangular <-> Polar coordinate warp."""
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    amt = max(0.0, min(1.0, _fin(amount, 1.0)))
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    if not inverse:
        # Rect to Polar
        nx = (xx - 0.5 * w) / max(1.0, 0.5 * w)
        ny = (yy - 0.5 * h) / max(1.0, 0.5 * h)
        r = np.sqrt(nx * nx + ny * ny)
        ang = (np.arctan2(ny, nx) + math.pi) / (2.0 * math.pi)
        px = ang * (w - 1)
        py = np.clip(r, 0.0, 1.0) * (h - 1)
    else:
        # Polar to Rect
        ang = (xx / max(1, w - 1)) * 2.0 * math.pi - math.pi
        r = yy / max(1, h - 1)
        px = (0.5 + 0.5 * r * np.cos(ang)) * (w - 1)
        py = (0.5 + 0.5 * r * np.sin(ang)) * (h - 1)
    sx = xx * (1.0 - amt) + px * amt
    sy = yy * (1.0 - amt) + py * amt
    return _bilinear_sample(src, sx, sy, wrap=False)


def apply_fx_ripple(
    rgba_lin: np.ndarray,
    frequency: float = 10.0,
    amplitude_px: float = 12.0,
    phase: float = 0.0,
    angle_deg: float = 0.0,
) -> np.ndarray:
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    rad = math.radians(_fin(angle_deg, 0.0))
    c, s = math.cos(rad), math.sin(rad)
    along = (xx * c + yy * s) / max(1.0, float(max(w, h)))
    disp = np.sin(along * _fin(frequency, 10.0) * 2.0 * math.pi + _fin(phase, 0.0)) * _fin(amplitude_px, 12.0)
    return _bilinear_sample(src, xx - s * disp, yy + c * disp)


def apply_fx_circularripple(
    rgba_lin: np.ndarray,
    frequency: float = 12.0,
    amplitude_px: float = 14.0,
    phase: float = 0.0,
    cx_norm: float = 0.5,
    cy_norm: float = 0.5,
    decay: float = 1.5,
) -> np.ndarray:
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    cx, cy = _fin(cx_norm, 0.5) * w, _fin(cy_norm, 0.5) * h
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    dx, dy = xx - cx, yy - cy
    r_px = np.sqrt(dx * dx + dy * dy)
    r_n = r_px / max(1.0, 0.5 * math.hypot(w, h))
    env = np.exp(-max(0.0, _fin(decay, 1.5)) * r_n)
    disp = np.sin(r_n * _fin(frequency, 12.0) * 2.0 * math.pi - _fin(phase, 0.0)) * _fin(amplitude_px, 14.0) * env
    inv_r = 1.0 / np.maximum(1e-4, r_px)
    return _bilinear_sample(src, xx + dx * inv_r * disp, yy + dy * inv_r * disp)


def apply_fx_bend(
    rgba_lin: np.ndarray,
    angle_deg: float = 35.0,
    axis: str = "vertical",
) -> np.ndarray:
    """AbsentMotion `Bend`: circular arc bending along vertical or horizontal axis."""
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    ang = _fin(angle_deg, 35.0)
    if abs(ang) < 1e-3:
        return src.copy()
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    k = math.radians(ang)
    if str(axis).lower().startswith("h"):
        u = (xx - 0.5 * w) / max(1.0, float(w))
        v = (yy - 0.5 * h) / max(1.0, float(h))
        curve = (1.0 - np.cos(u * k)) / max(1e-4, abs(k)) * (1.0 if k >= 0 else -1.0)
        sx = xx
        sy = yy - curve * h * 0.5
    else:
        v = (yy - 0.5 * h) / max(1.0, float(h))
        curve = (1.0 - np.cos(v * k)) / max(1e-4, abs(k)) * (1.0 if k >= 0 else -1.0)
        sx = xx - curve * w * 0.5
        sy = yy
    return _bilinear_sample(src, sx, sy)


def apply_fx_swirl(
    rgba_lin: np.ndarray,
    angle_deg: float = 90.0,
    radius_frac: float = 0.5,
    cx_norm: float = 0.5,
    cy_norm: float = 0.5,
) -> np.ndarray:
    """AbsentMotion `Swirl` / `Curl`: radial vortex twist."""
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    cx, cy = _fin(cx_norm, 0.5) * w, _fin(cy_norm, 0.5) * h
    rad_px = max(4.0, _fin(radius_frac, 0.5) * min(w, h))
    max_ang = math.radians(_fin(angle_deg, 90.0))
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    dx, dy = xx - cx, yy - cy
    r = np.sqrt(dx * dx + dy * dy)
    u = np.clip(1.0 - r / rad_px, 0.0, 1.0)
    twist = max_ang * u * u
    ct, st = np.cos(twist), np.sin(twist)
    sx = cx + dx * ct - dy * st
    sy = cy + dx * st + dy * ct
    return _bilinear_sample(src, sx, sy)


def apply_fx_curl(
    rgba_lin: np.ndarray,
    strength: float = 45.0,
    radius_frac: float = 0.55,
) -> np.ndarray:
    return apply_fx_swirl(rgba_lin, angle_deg=strength, radius_frac=radius_frac)


def apply_fx_mirror(
    rgba_lin: np.ndarray,
    angle_deg: float = 0.0,
    offset_norm: float = 0.0,
) -> np.ndarray:
    """AbsentMotion `Mirror`: reflection across arbitrary oriented line."""
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    rad = math.radians(_fin(angle_deg, 0.0))
    nx, ny = math.cos(rad), math.sin(rad)
    cx = (0.5 + _fin(offset_norm, 0.0) * nx) * w
    cy = (0.5 + _fin(offset_norm, 0.0) * ny) * h
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    d = (xx - cx) * nx + (yy - cy) * ny
    flip = d < 0.0
    sx = np.where(flip, xx - 2.0 * d * nx, xx)
    sy = np.where(flip, yy - 2.0 * d * ny, yy)
    return _bilinear_sample(src, sx, sy)


def apply_fx_pixelate(rgba_lin: np.ndarray, block_px: float = 10.0) -> np.ndarray:
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    b = max(1.0, _fin(block_px, 10.0))
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    sx = np.floor(xx / b) * b + 0.5 * b
    sy = np.floor(yy / b) * b + 0.5 * b
    return _bilinear_sample(src, sx, sy)


def apply_fx_pixelsort(
    rgba_lin: np.ndarray,
    threshold: float = 0.35,
    vertical: bool = False,
) -> np.ndarray:
    """AbsentMotion `Pixel Sort`: sorts bright spans by luminance along rows or columns."""
    src = _safe_rgba(rgba_lin)
    work = np.transpose(src, (1, 0, 2)).copy() if vertical else src.copy()
    luma = 0.2126 * work[..., 0] + 0.7152 * work[..., 1] + 0.0722 * work[..., 2]
    thr = _fin(threshold, 0.35)
    h, w, _ = work.shape
    for y in range(h):
        mask = luma[y] >= thr
        if not bool(np.any(mask)):
            continue
        idx = np.where(mask)[0]
        order = np.argsort(luma[y, idx])
        work[y, idx] = work[y, idx[order]]
    return np.transpose(work, (1, 0, 2)).copy() if vertical else work


def apply_fx_glitch(
    rgba_lin: np.ndarray,
    strength: float = 0.25,
    slices: int = 16,
    chroma_px: float = 6.0,
    seed: int = 1337,
) -> np.ndarray:
    """AbsentMotion `Glitch`: deterministic horizontal slice jitter + RGB channel split."""
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    st = max(0.0, min(2.0, _fin(strength, 0.25)))
    ns = max(2, min(64, int(slices)))
    rng = np.random.default_rng(int(seed))
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    slice_id = np.clip((yy * ns / max(1, h)).astype(np.int32), 0, ns - 1)
    shifts = rng.uniform(-1.0, 1.0, size=ns).astype(np.float32) * (w * 0.12 * st)
    active = (rng.random(ns) < min(0.85, 0.35 + 0.4 * st)).astype(np.float32)
    dx = (shifts * active)[slice_id]
    cp = _fin(chroma_px, 6.0) * st
    out_r = _bilinear_sample(src, xx + dx + cp, yy, wrap=True)[..., 0]
    out_g = _bilinear_sample(src, xx + dx, yy, wrap=True)[..., 1]
    out_b = _bilinear_sample(src, xx + dx - cp, yy, wrap=True)[..., 2]
    out_a = _bilinear_sample(src, xx + dx, yy, wrap=True)[..., 3]
    return np.stack([out_r, out_g, out_b, out_a], axis=-1).astype(np.float32)


def apply_fx_brokenglass(
    rgba_lin: np.ndarray,
    cells: int = 14,
    refract_px: float = 16.0,
    seed: int = 42,
) -> np.ndarray:
    """AbsentMotion `Broken Glass`: Voronoi shard refraction with facet highlights."""
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    n = max(4, min(48, int(cells)))
    rng = np.random.default_rng(int(seed))
    pts_x = rng.uniform(0.0, w, size=n).astype(np.float32)
    pts_y = rng.uniform(0.0, h, size=n).astype(np.float32)
    off_x = rng.uniform(-1.0, 1.0, size=n).astype(np.float32) * _fin(refract_px, 16.0)
    off_y = rng.uniform(-1.0, 1.0, size=n).astype(np.float32) * _fin(refract_px, 16.0)

    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    best_d = np.full((h, w), 1e18, dtype=np.float32)
    second_d = np.full((h, w), 1e18, dtype=np.float32)
    best_id = np.zeros((h, w), dtype=np.int32)
    for i in range(n):
        d = (xx - pts_x[i]) ** 2 + (yy - pts_y[i]) ** 2
        closer = d < best_d
        second_d = np.where(closer, best_d, np.minimum(second_d, d))
        best_id = np.where(closer, i, best_id)
        best_d = np.where(closer, d, best_d)

    out = _bilinear_sample(src, xx + off_x[best_id], yy + off_y[best_id])
    edge = np.exp(-np.abs(np.sqrt(second_d) - np.sqrt(best_d)) * 0.75) * 0.25
    out[..., :3] += (edge * out[..., 3])[..., None]
    return out


def apply_fx_hextile(
    rgba_lin: np.ndarray,
    size_px: float = 36.0,
    shift_px: float = 8.0,
    seed: int = 7,
) -> np.ndarray:
    """AbsentMotion `Hexagon Tiling` / `Hexagon Tile Shift`."""
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    sz = max(6.0, _fin(size_px, 36.0))
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    q = (2.0 / 3.0) * xx / sz
    r = (-1.0 / 3.0 * xx + (math.sqrt(3.0) / 3.0) * yy) / sz
    rq = np.round(q).astype(np.int32)
    rr = np.round(r).astype(np.int32)
    h_u = (rq.astype(np.uint32) * np.uint32(374761393) + rr.astype(np.uint32) * np.uint32(668265263) + np.uint32(seed))
    h_u = (h_u ^ (h_u >> np.uint32(13))) * np.uint32(1274126177)
    rx = ((h_u & np.uint32(0xFFFF)).astype(np.float32) / 32768.0 - 1.0) * _fin(shift_px, 8.0)
    ry = (((h_u >> np.uint32(16)) & np.uint32(0xFFFF)).astype(np.float32) / 32768.0 - 1.0) * _fin(shift_px, 8.0)
    return _bilinear_sample(src, xx + rx, yy + ry, wrap=True)


def apply_fx_viewer360(
    rgba_lin: np.ndarray,
    yaw_deg: float = 0.0,
    pitch_deg: float = 0.0,
    fov_deg: float = 90.0,
) -> np.ndarray:
    """AbsentMotion `360° Viewer`: rectilinear pinhole projection from equirectangular input."""
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    fov = max(20.0, min(160.0, _fin(fov_deg, 90.0)))
    f = 1.0 / math.tan(math.radians(fov * 0.5))
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    aspect = w / max(1.0, float(h))
    nx = ((xx / max(1, w - 1)) * 2.0 - 1.0) * aspect
    ny = 1.0 - (yy / max(1, h - 1)) * 2.0
    nz = np.full_like(nx, f)
    inv_l = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz)
    dx, dy, dz = nx * inv_l, ny * inv_l, nz * inv_l

    cp, sp = math.cos(math.radians(_fin(pitch_deg, 0.0))), math.sin(math.radians(_fin(pitch_deg, 0.0)))
    dy1 = cp * dy - sp * dz
    dz1 = sp * dy + cp * dz
    cy, sy = math.cos(math.radians(_fin(yaw_deg, 0.0))), math.sin(math.radians(_fin(yaw_deg, 0.0)))
    dx2 = cy * dx + sy * dz1
    dz2 = -sy * dx + cy * dz1

    lon = np.arctan2(dx2, dz2)
    lat = np.arcsin(np.clip(dy1, -1.0, 1.0))
    u = (lon / (2.0 * math.pi) + 0.5) * (w - 1)
    v = (0.5 - lat / math.pi) * (h - 1)
    return _bilinear_sample(src, u, v, wrap=True)


def apply_fx_polardisplace(
    rgba_lin: np.ndarray,
    radius_px: float = 16.0,
    angle_deg: float = 30.0,
    cx_norm: float = 0.5,
    cy_norm: float = 0.5,
) -> np.ndarray:
    """AbsentMotion `Polar Displacement Map`."""
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    cx, cy = _fin(cx_norm, 0.5) * w, _fin(cy_norm, 0.5) * h
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    luma = 0.2126 * src[..., 0] + 0.7152 * src[..., 1] + 0.0722 * src[..., 2]
    dx, dy = xx - cx, yy - cy
    r = np.sqrt(dx * dx + dy * dy) + (luma - 0.5) * _fin(radius_px, 16.0)
    ang = np.arctan2(dy, dx) + (luma - 0.5) * math.radians(_fin(angle_deg, 30.0))
    return _bilinear_sample(src, cx + r * np.cos(ang), cy + r * np.sin(ang))


def apply_fx_innerpinch(
    rgba_lin: np.ndarray,
    strength: float = 0.4,
    radius_frac: float = 0.45,
) -> np.ndarray:
    """AbsentMotion `Inner Pinch/Bulge`: localized pinch inside radius without outer distortion."""
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    cx, cy = 0.5 * w, 0.5 * h
    rad = max(4.0, _fin(radius_frac, 0.45) * min(w, h))
    st = max(-0.95, min(2.0, _fin(strength, 0.4)))
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    dx, dy = xx - cx, yy - cy
    r = np.sqrt(dx * dx + dy * dy)
    rn = np.clip(r / rad, 0.0, 1.0)
    scale = np.where(r < rad, np.power(np.maximum(1e-5, rn), st), 1.0)
    sx = cx + dx * scale
    sy = cy + dy * scale
    return _bilinear_sample(src, sx, sy)


__all__ = [
    "apply_fx_fractalwarp",
    "apply_fx_kaleidoscope",
    "apply_fx_polarcoords",
    "apply_fx_ripple",
    "apply_fx_circularripple",
    "apply_fx_bend",
    "apply_fx_swirl",
    "apply_fx_curl",
    "apply_fx_mirror",
    "apply_fx_pixelate",
    "apply_fx_pixelsort",
    "apply_fx_glitch",
    "apply_fx_brokenglass",
    "apply_fx_hextile",
    "apply_fx_viewer360",
    "apply_fx_polardisplace",
    "apply_fx_innerpinch",
]
