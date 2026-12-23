"""KINE Engine v9.0 — AbsentMotion-Ported Mograph FX Suite (C99/OpenMP SIMD + Linear RGBA32F).

Implements Wave 1 (Single-Pass Mograph Core), Wave 2 (Multi-Pass & Compositor),
and Wave 3 (Beat-Reactive FX) ported faithfully from AbsentMotion v5.6.5 SkSL shaders:
- Wave 1: `tiles`, `tileshift`, `lightsweep`, `rastertransform`, `stretchaxis`, `offset`,
  `radialblur`, `chromaticzoomblur`, `spinblur`, `zoomstreaks`, `wavewarp`, `bulge`,
  `wipe`, `radialwipe`, `fourcolor`, `filmgrain`, `halftone`, `rgbsplit`.
- Wave 2: `deepglow` (3-pass exponential falloff + filmic tone-map), `liquidglass`
  (refractive rounded glass + rim highlight), `turbulentdisplace`, `displacementmap`,
  `smoothbevel`, `longshadow`, `edgeglow`.
- Wave 3: `apply_fx_beat_reactive` (`beatflash`, `beatglow`, `beatpulse`, `beatrgbsplit`,
  `beatblur`, `beatglitch`, `beatshake`, `beatzoom`, `beatrotate`).

Hot kernels accelerate natively via `kine/c_accel/libkine_simd.so` when present,
with bit-consistent pure-NumPy fallbacks.
"""
from __future__ import annotations

import ctypes
import math
import os
from pathlib import Path
from typing import Optional, Sequence, Tuple

import numpy as np

from .fx_vm import apply_fx_blur
from .motion_modifiers import eval_beat_envelope


# --- Optional C99/OpenMP SIMD bindings ---
_LIB_SIMD = None


def _load_simd():
    global _LIB_SIMD
    if _LIB_SIMD is not None:
        return _LIB_SIMD
    so_path = Path(__file__).resolve().parent / "c_accel" / "libkine_simd.so"
    if not so_path.exists():
        _LIB_SIMD = False
        return False
    try:
        lib = ctypes.CDLL(str(so_path))
        c_fp = ctypes.POINTER(ctypes.c_float)
        lib.kine_fx_tiles_f32.argtypes = [
            c_fp, c_fp, ctypes.c_int, ctypes.c_int,
            ctypes.c_float, ctypes.c_int, ctypes.c_float, ctypes.c_float, ctypes.c_float,
        ]
        lib.kine_fx_chromatic_zoom_blur_f32.argtypes = [
            c_fp, c_fp, ctypes.c_int, ctypes.c_int,
            ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_int,
        ]
        lib.kine_fx_lightsweep_f32.argtypes = [
            c_fp, c_fp, ctypes.c_int, ctypes.c_int,
            ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float,
            ctypes.c_float, ctypes.c_float, ctypes.c_float,
        ]
        lib.kine_fx_wavewarp_f32.argtypes = [
            c_fp, c_fp, ctypes.c_int, ctypes.c_int,
            ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float,
        ]
        lib.kine_fx_turbulent_displace_f32.argtypes = [
            c_fp, c_fp, ctypes.c_int, ctypes.c_int,
            ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_int,
        ]
        lib.kine_fx_deepglow_combine_f32.argtypes = [
            c_fp, c_fp, c_fp, c_fp, c_fp, ctypes.c_int, ctypes.c_int,
            ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float,
            ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float,
        ]
        _LIB_SIMD = lib
        return lib
    except Exception:
        _LIB_SIMD = False
        return False


def _safe_rgba(img: np.ndarray) -> np.ndarray:
    arr = np.ascontiguousarray(img, dtype=np.float32)
    if arr.ndim != 3 or arr.shape[2] != 4:
        raise ValueError(f"Expected (H, W, 4) RGBA32F array, got {arr.shape}")
    return np.ascontiguousarray(np.nan_to_num(arr, nan=0.0, posinf=1e4, neginf=0.0), dtype=np.float32)


def _fin(x: float, default: float = 0.0) -> float:
    try:
        v = float(x)
        return v if math.isfinite(v) else default
    except (TypeError, ValueError):
        return default


def _bilinear_sample(src: np.ndarray, su: np.ndarray, sv: np.ndarray, clamp_edge: bool = False) -> np.ndarray:
    h, w, _ = src.shape
    if clamp_edge:
        in_b = np.ones((h, w), dtype=bool)
    else:
        in_b = (su >= 0.0) & (su <= w - 1.0) & (sv >= 0.0) & (sv <= h - 1.0)
    u_cl = np.clip(su, 0.0, max(0.0, w - 1.0001))
    v_cl = np.clip(sv, 0.0, max(0.0, h - 1.0001))
    x0 = np.floor(u_cl).astype(np.int32)
    y0 = np.floor(v_cl).astype(np.int32)
    x1 = np.minimum(x0 + 1, w - 1)
    y1 = np.minimum(y0 + 1, h - 1)
    fx = (u_cl - x0).astype(np.float32)[..., None]
    fy = (v_cl - y0).astype(np.float32)[..., None]
    out = (
        src[y0, x0] * ((1.0 - fx) * (1.0 - fy))
        + src[y0, x1] * (fx * (1.0 - fy))
        + src[y1, x0] * ((1.0 - fx) * fy)
        + src[y1, x1] * (fx * fy)
    )
    if not clamp_edge:
        out = np.where(in_b[..., None], out, 0.0)
    return out.astype(np.float32)


# ============================================================================
# WAVE 1 — Single-Pass Mograph Core FX
# ============================================================================

def apply_fx_tiles(
    rgba_lin: np.ndarray,
    crop: float = 1.0,
    mirror: bool = True,
    offset_x: float = 0.0,
    offset_y: float = 0.0,
    angle_deg: float = 0.0,
) -> np.ndarray:
    """AbsentMotion `tiles`: seamless tiling with crop, mirror, offset, and angle."""
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    c = max(0.05, min(20.0, _fin(crop, 1.0)))
    ox = _fin(offset_x, 0.0)
    oy = _fin(offset_y, 0.0)
    ang = _fin(angle_deg, 0.0)
    lib = _load_simd()
    if lib:
        dst = np.empty_like(src)
        lib.kine_fx_tiles_f32(
            src.ctypes.data_as(ctypes.POINTER(ctypes.c_float)),
            dst.ctypes.data_as(ctypes.POINTER(ctypes.c_float)),
            w, h, ctypes.c_float(c), 1 if mirror else 0,
            ctypes.c_float(ox), ctypes.c_float(oy), ctypes.c_float(ang),
        )
        return dst
    rad = math.radians(ang)
    ca, sa = math.cos(rad), math.sin(rad)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    nx = (xx + 0.5) / w - 0.5
    ny = (yy + 0.5) / h - 0.5
    rx = (nx * ca - ny * sa) * c + 0.5 + ox
    ry = (nx * sa + ny * ca) * c + 0.5 + oy
    if mirror:
        rx = np.mod(rx, 2.0)
        rx = np.where(rx > 1.0, 2.0 - rx, rx)
        ry = np.mod(ry, 2.0)
        ry = np.where(ry > 1.0, 2.0 - ry, ry)
    else:
        rx = np.mod(rx, 1.0)
        ry = np.mod(ry, 1.0)
    return _bilinear_sample(src, rx * (w - 1), ry * (h - 1), clamp_edge=True)


def apply_fx_tileshift(
    rgba_lin: np.ndarray,
    count: int = 6,
    strength: float = 0.15,
    seed: float = 1.0,
    phase: float = 0.0,
) -> np.ndarray:
    """AbsentMotion `tileshift`: divides layer into tiles and slides each tile."""
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    n = max(1, min(64, int(count)))
    st = _fin(strength, 0.15)
    sd = _fin(seed, 1.0)
    ph = _fin(phase, 0.0)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    tx = np.floor(xx / max(1.0, w / n))
    ty = np.floor(yy / max(1.0, h / n))
    h1 = np.sin(tx * 127.1 + ty * 311.7 + sd * 74.7) * 43758.5453
    h2 = np.sin(tx * 269.5 + ty * 183.3 + sd * 19.3) * 43758.5453
    dx = (h1 - np.floor(h1) - 0.5) * 2.0 * st * w * math.cos(ph * 2.0 * math.pi)
    dy = (h2 - np.floor(h2) - 0.5) * 2.0 * st * h * math.sin(ph * 2.0 * math.pi + 1.0)
    su = np.mod(xx + dx, w)
    sv = np.mod(yy + dy, h)
    return _bilinear_sample(src, su, sv, clamp_edge=True)


def apply_fx_lightsweep(
    rgba_lin: np.ndarray,
    progress: float = 0.5,
    angle_deg: float = -35.0,
    width_frac: float = 0.25,
    intensity: float = 0.85,
    color_lin: Tuple[float, float, float] = (1.0, 0.96, 0.88),
) -> np.ndarray:
    """AbsentMotion `lightsweep`: diagonal metallic sheen band across opaque layer."""
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    prog = _fin(progress, 0.5)
    ang = _fin(angle_deg, -35.0)
    wf = max(0.01, _fin(width_frac, 0.25))
    inten = max(0.0, _fin(intensity, 0.85))
    r_l, g_l, b_l = (_fin(c, 1.0) for c in color_lin)
    lib = _load_simd()
    if lib:
        dst = np.empty_like(src)
        lib.kine_fx_lightsweep_f32(
            src.ctypes.data_as(ctypes.POINTER(ctypes.c_float)),
            dst.ctypes.data_as(ctypes.POINTER(ctypes.c_float)),
            w, h, ctypes.c_float(prog), ctypes.c_float(ang),
            ctypes.c_float(wf), ctypes.c_float(inten),
            ctypes.c_float(r_l), ctypes.c_float(g_l), ctypes.c_float(b_l),
        )
        return dst
    rad = math.radians(ang)
    ca, sa = math.cos(rad), math.sin(rad)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    nx = (xx + 0.5) / w * 2.0 - 1.0
    ny = (yy + 0.5) / h * 2.0 - 1.0
    proj = nx * ca + ny * sa
    center = prog * 2.4 - 1.2
    dist = np.clip(np.abs(proj - center) / (wf * 0.5), 0.0, 1.0)
    band = 1.0 - dist * dist * (3.0 - 2.0 * dist)
    gain = (band * inten * src[..., 3])[..., None]
    out = src.copy()
    out[..., 0:3] += np.array([r_l, g_l, b_l], dtype=np.float32) * gain
    return out


def apply_fx_rastertransform(
    rgba_lin: np.ndarray,
    scale: float = 1.0,
    angle_deg: float = 0.0,
    offset_x_px: float = 0.0,
    offset_y_px: float = 0.0,
    alpha: float = 1.0,
    fill_orig: float = 0.0,
    mask_to_layer: bool = False,
) -> np.ndarray:
    """AbsentMotion `rastertransform`: post-FX scale/rotate/offset with fill & mask."""
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    sc = max(0.01, _fin(scale, 1.0))
    rad = math.radians(-_fin(angle_deg, 0.0))
    ca, sa = math.cos(rad) / sc, math.sin(rad) / sc
    cx, cy = (w - 1) * 0.5, (h - 1) * 0.5
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    dx = xx - cx - _fin(offset_x_px, 0.0)
    dy = yy - cy - _fin(offset_y_px, 0.0)
    su = ca * dx - sa * dy + cx
    sv = sa * dx + ca * dy + cy
    tr = _bilinear_sample(src, su, sv) * np.float32(max(0.0, min(1.0, _fin(alpha, 1.0))))
    if mask_to_layer:
        tr *= np.clip(src[..., 3:4], 0.0, 1.0)
    f = max(0.0, min(1.0, _fin(fill_orig, 0.0)))
    if f > 1e-4:
        base = src * np.float32(f)
        ta = np.clip(tr[..., 3:4], 0.0, 1.0)
        out = tr + base * (1.0 - ta)
        return out.astype(np.float32)
    return tr


def apply_fx_stretchaxis(
    rgba_lin: np.ndarray,
    scale: float = 1.35,
    angle_deg: float = 0.0,
    mask_to_layer: bool = False,
) -> np.ndarray:
    """AbsentMotion `stretchaxis`: stretches layer along any arbitrary angle."""
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    sc = max(0.05, min(20.0, _fin(scale, 1.0)))
    rad = math.radians(_fin(angle_deg, 0.0))
    ca, sa = math.cos(rad), math.sin(rad)
    cx, cy = (w - 1) * 0.5, (h - 1) * 0.5
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    dx, dy = xx - cx, yy - cy
    along = (dx * ca + dy * sa) / sc
    perp = -dx * sa + dy * ca
    su = along * ca - perp * sa + cx
    sv = along * sa + perp * ca + cy
    out = _bilinear_sample(src, su, sv)
    if mask_to_layer:
        out *= np.clip(src[..., 3:4], 0.0, 1.0)
    return out


def apply_fx_offset(
    rgba_lin: np.ndarray,
    offset_x_px: float = 0.0,
    offset_y_px: float = 0.0,
    seam_feather: float = 0.0,
) -> np.ndarray:
    """AbsentMotion `offset`: seamless wrap-around shift inside layer bounds."""
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    su = np.mod(xx - _fin(offset_x_px, 0.0), w)
    sv = np.mod(yy - _fin(offset_y_px, 0.0), h)
    out = _bilinear_sample(src, su, sv, clamp_edge=True)
    sf = max(0.0, min(0.5, _fin(seam_feather, 0.0)))
    if sf > 1e-4:
        fx = np.minimum(su / (sf * w), (w - 1 - su) / (sf * w))
        fy = np.minimum(sv / (sf * h), (h - 1 - sv) / (sf * h))
        edge_w = np.clip(np.minimum(fx, fy), 0.0, 1.0).astype(np.float32)
        out *= edge_w[..., None]
    return out


def apply_fx_radialblur(
    rgba_lin: np.ndarray,
    strength: float = 0.25,
    cx_norm: float = 0.5,
    cy_norm: float = 0.5,
    samples: int = 12,
) -> np.ndarray:
    """AbsentMotion `radialblur` (Zoom Blur)."""
    return apply_fx_chromaticzoomblur(
        rgba_lin, strength=strength, chroma_split=0.0, cx_norm=cx_norm, cy_norm=cy_norm, samples=samples
    )


def apply_fx_chromaticzoomblur(
    rgba_lin: np.ndarray,
    strength: float = 0.25,
    chroma_split: float = 0.35,
    cx_norm: float = 0.5,
    cy_norm: float = 0.5,
    samples: int = 12,
) -> np.ndarray:
    """AbsentMotion `chromaticzoomblur`: radial zoom blur with RGB chromatic spread."""
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    st = max(0.0, min(2.0, _fin(strength, 0.25)))
    if st < 1e-5:
        return src.copy()
    cs = max(-1.0, min(1.0, _fin(chroma_split, 0.35)))
    cx = _fin(cx_norm, 0.5) * (w - 1)
    cy = _fin(cy_norm, 0.5) * (h - 1)
    n = max(2, min(32, int(samples)))
    lib = _load_simd()
    if lib:
        dst = np.empty_like(src)
        lib.kine_fx_chromatic_zoom_blur_f32(
            src.ctypes.data_as(ctypes.POINTER(ctypes.c_float)),
            dst.ctypes.data_as(ctypes.POINTER(ctypes.c_float)),
            w, h, ctypes.c_float(cx), ctypes.c_float(cy),
            ctypes.c_float(st), ctypes.c_float(cs), n,
        )
        return dst
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    dx, dy = xx - cx, yy - cy
    out = np.zeros_like(src)
    for i in range(n):
        t = (i / float(n) - 0.5) * st
        tr = t * (1.0 + cs)
        tb = t * (1.0 - cs)
        sr = _bilinear_sample(src, cx + dx * (1.0 - tr), cy + dy * (1.0 - tr), clamp_edge=True)
        sg = _bilinear_sample(src, cx + dx * (1.0 - t), cy + dy * (1.0 - t), clamp_edge=True)
        sb = _bilinear_sample(src, cx + dx * (1.0 - tb), cy + dy * (1.0 - tb), clamp_edge=True)
        out[..., 0] += sr[..., 0]
        out[..., 1] += sg[..., 1]
        out[..., 2] += sb[..., 2]
        out[..., 3] += sg[..., 3]
    return (out / float(n)).astype(np.float32)


def apply_fx_spinblur(
    rgba_lin: np.ndarray,
    angle_deg: float = 18.0,
    cx_norm: float = 0.5,
    cy_norm: float = 0.5,
    samples: int = 10,
) -> np.ndarray:
    """AbsentMotion `spinblur`: rotational blur around center point."""
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    ang = _fin(angle_deg, 18.0)
    if abs(ang) < 1e-4:
        return src.copy()
    n = max(2, min(24, int(samples)))
    cx = _fin(cx_norm, 0.5) * (w - 1)
    cy = _fin(cy_norm, 0.5) * (h - 1)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    dx, dy = xx - cx, yy - cy
    out = np.zeros_like(src)
    for i in range(n):
        a = math.radians((i / float(n - 1) - 0.5) * ang)
        ca, sa = math.cos(a), math.sin(a)
        out += _bilinear_sample(src, cx + dx * ca - dy * sa, cy + dx * sa + dy * ca, clamp_edge=True)
    return (out / float(n)).astype(np.float32)


def apply_fx_zoomstreaks(
    rgba_lin: np.ndarray,
    strength: float = 0.35,
    threshold: float = 0.4,
    cx_norm: float = 0.5,
    cy_norm: float = 0.5,
    samples: int = 10,
) -> np.ndarray:
    """AbsentMotion `zoomstreaks`: shoots bright light streaks outward from center."""
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    st = max(0.0, min(1.5, _fin(strength, 0.35)))
    thr = max(0.0, _fin(threshold, 0.4))
    n = max(2, min(24, int(samples)))
    cx = _fin(cx_norm, 0.5) * (w - 1)
    cy = _fin(cy_norm, 0.5) * (h - 1)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    dx, dy = xx - cx, yy - cy
    best = src.copy()
    for i in range(1, n + 1):
        u = i / float(n)
        sc = 1.0 - u * st
        samp = _bilinear_sample(src, cx + dx * sc, cy + dy * sc, clamp_edge=False)
        luma = 0.2126 * samp[..., 0] + 0.7152 * samp[..., 1] + 0.0722 * samp[..., 2]
        mask = np.clip((luma - thr) * 4.0, 0.0, 1.0) * (1.0 - 0.65 * u)
        best[..., :3] = np.maximum(best[..., :3], samp[..., :3] * mask[..., None])
        best[..., 3] = np.maximum(best[..., 3], samp[..., 3] * mask)
    return best.astype(np.float32)


def apply_fx_wavewarp(
    rgba_lin: np.ndarray,
    phase: float = 0.0,
    angle_deg: float = 0.0,
    spacing_px: float = 64.0,
    magnitude_px: float = 12.0,
) -> np.ndarray:
    """AbsentMotion `wavewarp`: sine wave distortion."""
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    ph = _fin(phase, 0.0)
    ang = _fin(angle_deg, 0.0)
    sp = max(2.0, _fin(spacing_px, 64.0))
    mag = _fin(magnitude_px, 12.0)
    lib = _load_simd()
    if lib:
        dst = np.empty_like(src)
        lib.kine_fx_wavewarp_f32(
            src.ctypes.data_as(ctypes.POINTER(ctypes.c_float)),
            dst.ctypes.data_as(ctypes.POINTER(ctypes.c_float)),
            w, h, ctypes.c_float(ph), ctypes.c_float(ang),
            ctypes.c_float(sp), ctypes.c_float(mag),
        )
        return dst
    rad = math.radians(ang)
    dx_d, dy_d = math.cos(rad), math.sin(rad)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    disp = np.sin((xx * dx_d + yy * dy_d) * (2.0 * math.pi / sp) + ph * 2.0 * math.pi) * mag
    return _bilinear_sample(src, xx - dy_d * disp, yy + dx_d * disp, clamp_edge=True)


def apply_fx_bulge(
    rgba_lin: np.ndarray,
    strength: float = 0.45,
    radius_frac: float = 0.5,
    cx_norm: float = 0.5,
    cy_norm: float = 0.5,
) -> np.ndarray:
    """AbsentMotion `bulge` (Pinch/Bulge lens distortion)."""
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    st = max(-1.5, min(1.5, _fin(strength, 0.45)))
    rad = max(2.0, _fin(radius_frac, 0.5) * min(w, h) * 0.5)
    cx = _fin(cx_norm, 0.5) * (w - 1)
    cy = _fin(cy_norm, 0.5) * (h - 1)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    dx, dy = xx - cx, yy - cy
    dist = np.hypot(dx, dy)
    u = np.clip(dist / rad, 0.0, 1.0)
    factor = np.where(dist < rad, np.power(np.maximum(u, 1e-6), st) / np.maximum(u, 1e-6), 1.0)
    return _bilinear_sample(src, cx + dx * factor, cy + dy * factor, clamp_edge=True)


def apply_fx_wipe(
    rgba_lin: np.ndarray,
    start: float = 0.0,
    end: float = 1.0,
    angle_deg: float = 0.0,
    feather: float = 0.02,
) -> np.ndarray:
    """AbsentMotion `wipe`: directional linear alpha reveal wipe."""
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    rad = math.radians(_fin(angle_deg, 0.0))
    ca, sa = math.cos(rad), math.sin(rad)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    nx = (xx + 0.5) / w - 0.5
    ny = (yy + 0.5) / h - 0.5
    proj = nx * ca + ny * sa + 0.5
    f = max(1e-4, _fin(feather, 0.02))
    s0 = _fin(start, 0.0)
    s1 = _fin(end, 1.0)
    m_lo = np.clip((proj - s0) / f, 0.0, 1.0)
    m_hi = np.clip((s1 - proj) / f, 0.0, 1.0)
    m = (m_lo * m_hi)[..., None]
    return (src * m).astype(np.float32)


def apply_fx_radialwipe(
    rgba_lin: np.ndarray,
    progress: float = 0.5,
    start_angle_deg: float = -90.0,
    feather_deg: float = 2.0,
) -> np.ndarray:
    """AbsentMotion `radialwipe`: clock-hand wedge reveal."""
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    prog = max(0.0, min(1.0, _fin(progress, 0.5)))
    if prog >= 0.9999:
        return src.copy()
    if prog <= 1e-4:
        return np.zeros_like(src)
    cx, cy = (w - 1) * 0.5, (h - 1) * 0.5
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    ang = np.degrees(np.arctan2(yy - cy, xx - cx))
    rel = np.mod(ang - _fin(start_angle_deg, -90.0), 360.0)
    sweep = prog * 360.0
    f = max(0.1, _fin(feather_deg, 2.0))
    m = np.clip((sweep - rel) / f, 0.0, 1.0)[..., None]
    return (src * m).astype(np.float32)


def apply_fx_fourcolor(
    rgba_lin: np.ndarray,
    c1: Tuple[float, float, float] = (0.04, 0.08, 0.25),
    c2: Tuple[float, float, float] = (0.45, 0.12, 0.55),
    c3: Tuple[float, float, float] = (0.05, 0.45, 0.55),
    c4: Tuple[float, float, float] = (0.85, 0.35, 0.15),
    p1: Tuple[float, float] = (0.15, 0.15),
    p2: Tuple[float, float] = (0.85, 0.20),
    p3: Tuple[float, float] = (0.20, 0.85),
    p4: Tuple[float, float] = (0.85, 0.85),
    blend_amt: float = 1.0,
) -> np.ndarray:
    """AbsentMotion `fourcolor`: 4-point inverse-distance mesh gradient."""
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    u = (xx + 0.5) / w
    v = (yy + 0.5) / h
    pts = (p1, p2, p3, p4)
    cols = (c1, c2, c3, c4)
    num = np.zeros((h, w, 3), dtype=np.float32)
    den = np.zeros((h, w, 1), dtype=np.float32)
    for (px, py), col in zip(pts, cols):
        d2 = (u - px) ** 2 + (v - py) ** 2 + 0.04
        wt = (1.0 / (d2 * d2))[..., None]
        num += wt * np.array(col[:3], dtype=np.float32)[None, None, :]
        den += wt
    grad = num / np.maximum(den, 1e-6)
    amt = max(0.0, min(1.0, _fin(blend_amt, 1.0)))
    a = np.where(src[..., 3:4] > 1e-4, src[..., 3:4], 1.0)
    out = src.copy()
    out[..., :3] = src[..., :3] * (1.0 - amt) + grad * a * amt
    out[..., 3:4] = a
    return out.astype(np.float32)


def apply_fx_filmgrain(
    rgba_lin: np.ndarray,
    amount: float = 0.06,
    seed: int = 0,
    monochrome: bool = True,
) -> np.ndarray:
    """AbsentMotion `filmgrain`: deterministic film grain in linear-light RGBA32F."""
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    amt = max(0.0, min(0.5, _fin(amount, 0.06)))
    if amt < 1e-5:
        return src.copy()
    rng = np.random.default_rng(int(seed) & 0xFFFFFFFF)
    if monochrome:
        g = rng.standard_normal((h, w, 1), dtype=np.float32) * amt
    else:
        g = rng.standard_normal((h, w, 3), dtype=np.float32) * amt
    out = src.copy()
    out[..., :3] = np.clip(src[..., :3] + g * src[..., 3:4], 0.0, 1e4)
    return out


def apply_fx_halftone(
    rgba_lin: np.ndarray,
    dot_size_px: float = 8.0,
    angle_deg: float = 22.5,
    contrast: float = 1.2,
) -> np.ndarray:
    """AbsentMotion `halftone`: rotated halftone dot screen."""
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    cell = max(2.0, _fin(dot_size_px, 8.0))
    rad = math.radians(_fin(angle_deg, 22.5))
    ca, sa = math.cos(rad), math.sin(rad)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    rx = (xx * ca - yy * sa) / cell
    ry = (xx * sa + yy * ca) / cell
    fx = (rx - np.floor(rx)) - 0.5
    fy = (ry - np.floor(ry)) - 0.5
    dist = np.hypot(fx, fy)
    luma = 0.2126 * src[..., 0] + 0.7152 * src[..., 1] + 0.0722 * src[..., 2]
    r_dot = np.clip(np.sqrt(np.clip(luma * _fin(contrast, 1.2), 0.0, 1.0)) * 0.65, 0.0, 0.7)
    cov = np.clip((r_dot - dist) * cell + 0.5, 0.0, 1.0).astype(np.float32)
    out = src.copy()
    out[..., :3] = src[..., :3] * cov[..., None]
    return out


def apply_fx_rgbsplit(
    rgba_lin: np.ndarray,
    offset_px: float = 6.0,
    angle_deg: float = 0.0,
) -> np.ndarray:
    """AbsentMotion `rgbsplit`: shifts R and B channels in opposite directions along angle."""
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    off = _fin(offset_px, 6.0)
    rad = math.radians(_fin(angle_deg, 0.0))
    dx, dy = math.cos(rad) * off, math.sin(rad) * off
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    sr = _bilinear_sample(src, xx + dx, yy + dy, clamp_edge=True)
    sb = _bilinear_sample(src, xx - dx, yy - dy, clamp_edge=True)
    out = src.copy()
    out[..., 0] = sr[..., 0]
    out[..., 2] = sb[..., 2]
    out[..., 3] = np.maximum(src[..., 3], np.maximum(sr[..., 3], sb[..., 3]))
    return out


# ============================================================================
# WAVE 2 — Multi-Pass & Compositor FX
# ============================================================================

def apply_fx_deepglow(
    rgba_lin: np.ndarray,
    radius_px: float = 24.0,
    exposure_ev: float = 0.0,
    falloff: float = 0.5,
    opacity: float = 1.0,
    original: float = 1.0,
    tint_lin: Tuple[float, float, float] = (1.0, 1.0, 1.0),
    tint_amount: float = 0.0,
) -> np.ndarray:
    """Exact port of AbsentMotion `deepglow.json` (3-pass exponential falloff + filmic shoulder)."""
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    r = max(1.0, min(200.0, _fin(radius_px, 24.0)))
    b1 = _safe_rgba(apply_fx_blur(src, sigma=r * 0.35))
    b2 = _safe_rgba(apply_fx_blur(src, sigma=r * 1.0))
    b3 = _safe_rgba(apply_fx_blur(src, sigma=r * 2.4))
    ev = _fin(exposure_ev, 0.0)
    fo = max(0.0, min(1.0, _fin(falloff, 0.5)))
    op = max(0.0, min(1.0, _fin(opacity, 1.0)))
    orig_w = max(0.0, min(1.0, _fin(original, 1.0)))
    tr, tg, tb = (_fin(c, 1.0) for c in tint_lin)
    ta = max(0.0, min(1.0, _fin(tint_amount, 0.0)))

    lib = _load_simd()
    if lib:
        dst = np.empty_like(src)
        lib.kine_fx_deepglow_combine_f32(
            src.ctypes.data_as(ctypes.POINTER(ctypes.c_float)),
            b1.ctypes.data_as(ctypes.POINTER(ctypes.c_float)),
            b2.ctypes.data_as(ctypes.POINTER(ctypes.c_float)),
            b3.ctypes.data_as(ctypes.POINTER(ctypes.c_float)),
            dst.ctypes.data_as(ctypes.POINTER(ctypes.c_float)),
            w, h,
            ctypes.c_float(ev), ctypes.c_float(fo), ctypes.c_float(op), ctypes.c_float(orig_w),
            ctypes.c_float(tr), ctypes.c_float(tg), ctypes.c_float(tb), ctypes.c_float(ta),
        )
        return dst

    w1 = 2.0 ** (-1.5 * (1.0 - fo))
    w2 = 2.0 ** (-3.0 * (1.0 - fo))
    gain = (2.0 ** max(-6.0, min(6.0, ev))) * 2.5 * op
    g = (b1[..., :3] + w1 * b2[..., :3] + w2 * b3[..., :3]) * gain
    if ta > 1e-4:
        luma = (0.2126 * g[..., 0] + 0.7152 * g[..., 1] + 0.0722 * g[..., 2])[..., None]
        g = g * (1.0 - ta) + luma * np.array([tr, tg, tb], dtype=np.float32) * ta
    base = np.maximum(0.0, src[..., :3] * orig_w)
    a0 = np.clip(src[..., 3:4] * orig_w, 0.0, 1.0)
    room = np.maximum(1.0 - np.minimum(base, 1.0), 0.001)
    out_rgb = base + room * (1.0 - np.exp(-np.maximum(0.0, g) / room))
    glow_a = 1.0 - np.exp(-np.maximum(0.0, np.max(g, axis=-1, keepdims=True)))
    out_a = np.clip(a0 + (1.0 - a0) * glow_a, 0.0, 1.0)
    out = np.empty_like(src)
    out[..., :3] = np.clip(out_rgb, 0.0, 1e4)
    out[..., 3:4] = out_a
    return out


def apply_fx_turbulentdisplace(
    rgba_lin: np.ndarray,
    amount_px: float = 18.0,
    scale_px: float = 48.0,
    evolution: float = 0.0,
    octaves: int = 3,
) -> np.ndarray:
    """AbsentMotion `turbulentdisplace`: multi-octave fractal noise displacement."""
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    amt = _fin(amount_px, 18.0)
    sc = max(2.0, _fin(scale_px, 48.0))
    evo = _fin(evolution, 0.0)
    octv = max(1, min(6, int(octaves)))
    lib = _load_simd()
    if lib:
        dst = np.empty_like(src)
        lib.kine_fx_turbulent_displace_f32(
            src.ctypes.data_as(ctypes.POINTER(ctypes.c_float)),
            dst.ctypes.data_as(ctypes.POINTER(ctypes.c_float)),
            w, h, ctypes.c_float(amt), ctypes.c_float(sc), ctypes.c_float(evo), octv,
        )
        return dst
    def _hash2(ix: np.ndarray, iy: np.ndarray) -> np.ndarray:
        h_u = (ix.astype(np.uint32) * np.uint32(374761393) + iy.astype(np.uint32) * np.uint32(668265263))
        h_u = (h_u ^ (h_u >> np.uint32(13))) * np.uint32(1274126177)
        h_u = h_u ^ (h_u >> np.uint32(16))
        return (h_u & np.uint32(0x00FFFFFF)).astype(np.float32) * np.float32(1.0 / 16777216.0)

    def _fbm2(x: np.ndarray, y: np.ndarray) -> np.ndarray:
        total = np.zeros_like(x, dtype=np.float32)
        amp = np.float32(0.5)
        freq = np.float32(1.0)
        for _ in range(octv):
            xf = x * freq
            yf = y * freq
            ix = np.floor(xf).astype(np.int32)
            iy = np.floor(yf).astype(np.int32)
            fx = xf - ix.astype(np.float32)
            fy = yf - iy.astype(np.float32)
            ux = fx * fx * (np.float32(3.0) - np.float32(2.0) * fx)
            uy = fy * fy * (np.float32(3.0) - np.float32(2.0) * fy)
            a = _hash2(ix, iy)
            b = _hash2(ix + 1, iy)
            c = _hash2(ix, iy + 1)
            d = _hash2(ix + 1, iy + 1)
            vn = (a + (b - a) * ux) + ((c + (d - c) * ux) - (a + (b - a) * ux)) * uy
            total += amp * (vn * np.float32(2.0) - np.float32(1.0))
            freq = np.float32(freq * 2.02)
            amp = np.float32(amp * 0.5)
        return total

    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    inv_sc = np.float32(1.0 / sc)
    nx = xx * inv_sc
    ny = yy * inv_sc
    ox = _fbm2(nx + np.float32(evo * 1.13), ny + np.float32(17.3)) * np.float32(amt)
    oy = _fbm2(nx + np.float32(41.7), ny + np.float32(evo * 0.97 + 29.1)) * np.float32(amt)
    return _bilinear_sample(src, (xx + ox).astype(np.float64), (yy + oy).astype(np.float64), clamp_edge=True)


def apply_fx_liquidglass(
    backdrop_lin: np.ndarray,
    shape_mask_lin: Optional[np.ndarray] = None,
    refraction_px: float = 18.0,
    frost_sigma: float = 6.0,
    rim_intensity: float = 0.55,
    chroma_px: float = 2.0,
) -> np.ndarray:
    """AbsentMotion `liquidglass`: refractive rounded glass with rim highlight & dispersion."""
    bg = _safe_rgba(backdrop_lin)
    h, w, _ = bg.shape
    if shape_mask_lin is None:
        # Default rounded lens mask centered in frame
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        nx = (xx + 0.5) / w * 2.0 - 1.0
        ny = (yy + 0.5) / h * 2.0 - 1.0
        r = np.hypot(nx, ny)
        alpha = np.clip((0.75 - r) * 20.0, 0.0, 1.0)
    else:
        alpha = np.clip(_safe_rgba(shape_mask_lin)[..., 3], 0.0, 1.0)

    # Smooth alpha to get clean refraction surface normal near rim
    soft_a = _safe_rgba(apply_fx_blur(np.repeat(alpha[..., None], 4, axis=-1), sigma=max(2.0, _fin(frost_sigma, 6.0))))[..., 0]
    gy, gx = np.gradient(soft_a)
    refract = _fin(refraction_px, 18.0)
    blurred_bg = _safe_rgba(apply_fx_blur(bg, sigma=max(0.5, _fin(frost_sigma, 6.0) * 0.6))) if frost_sigma > 0.2 else bg

    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    su = xx - gx * refract * 4.0
    sv = yy - gy * refract * 4.0
    if abs(chroma_px) > 1e-3:
        sr = _bilinear_sample(blurred_bg, su + gx * chroma_px * 2.0, sv + gy * chroma_px * 2.0, clamp_edge=True)
        sg = _bilinear_sample(blurred_bg, su, sv, clamp_edge=True)
        sb = _bilinear_sample(blurred_bg, su - gx * chroma_px * 2.0, sv - gy * chroma_px * 2.0, clamp_edge=True)
        glass = np.stack([sr[..., 0], sg[..., 1], sb[..., 2], sg[..., 3]], axis=-1)
    else:
        glass = _bilinear_sample(blurred_bg, su, sv, clamp_edge=True)

    # Specular rim highlight along top-left glass edge
    grad_mag = np.hypot(gx, gy)
    rim = np.clip(grad_mag * 8.0, 0.0, 1.0) * (0.45 + 0.55 * np.clip((-gx * 0.7 - gy * 0.7) / (grad_mag + 1e-5), 0.0, 1.0))
    glass[..., :3] += (rim * _fin(rim_intensity, 0.55))[..., None]

    m = alpha[..., None]
    out = bg * (1.0 - m) + glass * m
    return np.clip(out, 0.0, 1e4).astype(np.float32)


def apply_fx_displacementmap(
    rgba_lin: np.ndarray,
    disp_map_lin: np.ndarray,
    strength_x_px: float = 24.0,
    strength_y_px: float = 24.0,
) -> np.ndarray:
    """AbsentMotion `displacementmap`: warps pixels using R/G channels of `disp_map_lin`."""
    src = _safe_rgba(rgba_lin)
    dm = _safe_rgba(disp_map_lin)
    h, w, _ = src.shape
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    dx = (np.clip(dm[..., 0], 0.0, 1.0) - 0.5) * 2.0 * _fin(strength_x_px, 24.0)
    dy = (np.clip(dm[..., 1], 0.0, 1.0) - 0.5) * 2.0 * _fin(strength_y_px, 24.0)
    return _bilinear_sample(src, xx + dx, yy + dy, clamp_edge=True)


def apply_fx_smoothbevel(
    rgba_lin: np.ndarray,
    depth_px: float = 6.0,
    light_angle_deg: float = -45.0,
    strength: float = 0.5,
) -> np.ndarray:
    """AbsentMotion `smoothbevel`: rounded alpha-gradient bevel lighting."""
    src = _safe_rgba(rgba_lin)
    a_img = np.repeat(np.clip(src[..., 3:4], 0.0, 1.0), 4, axis=-1)
    soft_a = _safe_rgba(apply_fx_blur(a_img, sigma=max(1.0, _fin(depth_px, 6.0))))[..., 0]
    gy, gx = np.gradient(soft_a)
    rad = math.radians(_fin(light_angle_deg, -45.0))
    lx, ly = math.cos(rad), math.sin(rad)
    dot = (gx * lx + gy * ly) * max(1.0, _fin(depth_px, 6.0)) * _fin(strength, 0.5)
    out = src.copy()
    out[..., :3] = np.clip(src[..., :3] + (dot * src[..., 3])[..., None], 0.0, 1e4)
    return out


def apply_fx_longshadow(
    rgba_lin: np.ndarray,
    length_px: float = 40.0,
    angle_deg: float = 45.0,
    shadow_color_lin: Tuple[float, float, float] = (0.02, 0.02, 0.04),
    opacity: float = 0.65,
    steps: int = 24,
) -> np.ndarray:
    """AbsentMotion `longshadow`: parallel directional shadow behind opaque shape."""
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    length = max(1.0, min(300.0, _fin(length_px, 40.0)))
    n = max(2, min(64, int(steps)))
    rad = math.radians(_fin(angle_deg, 45.0))
    dx = math.cos(rad) * (length / n)
    dy = math.sin(rad) * (length / n)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    sh_a = np.zeros((h, w), dtype=np.float32)
    for i in range(1, n + 1):
        decay = 1.0 - (i / float(n + 1)) * 0.75
        samp = _bilinear_sample(src, xx - dx * i, yy - dy * i, clamp_edge=False)
        sh_a = np.maximum(sh_a, samp[..., 3] * decay)
    sh_a = np.clip(sh_a * _fin(opacity, 0.65), 0.0, 1.0)[..., None]
    sc = np.array(shadow_color_lin, dtype=np.float32)[None, None, :]
    sh_rgb = sc * sh_a
    fa = np.clip(src[..., 3:4], 0.0, 1.0)
    out = np.empty_like(src)
    out[..., :3] = src[..., :3] + sh_rgb * (1.0 - fa)
    out[..., 3:4] = fa + sh_a * (1.0 - fa)
    return out.astype(np.float32)


def apply_fx_edgeglow(
    rgba_lin: np.ndarray,
    threshold: float = 0.15,
    glow_sigma: float = 8.0,
    intensity: float = 1.4,
    edge_color_lin: Tuple[float, float, float] = (0.15, 0.85, 1.0),
    darken_bg: float = 0.25,
) -> np.ndarray:
    """AbsentMotion `edgeglow`: Sobel edge detector + neon glow over darkened layer."""
    src = _safe_rgba(rgba_lin)
    luma = 0.2126 * src[..., 0] + 0.7152 * src[..., 1] + 0.0722 * src[..., 2]
    gy, gx = np.gradient(luma)
    mag = np.hypot(gx, gy)
    edge = np.clip((mag - _fin(threshold, 0.15)) * 4.0, 0.0, 1.0).astype(np.float32)
    ec = np.array(edge_color_lin, dtype=np.float32)
    edge_rgba = np.zeros_like(src)
    edge_rgba[..., :3] = edge[..., None] * ec[None, None, :] * _fin(intensity, 1.4)
    edge_rgba[..., 3] = edge
    glow = _safe_rgba(apply_fx_blur(edge_rgba, sigma=max(1.0, _fin(glow_sigma, 8.0))))
    out = src.copy()
    out[..., :3] = np.clip(src[..., :3] * _fin(darken_bg, 0.25) + edge_rgba[..., :3] + glow[..., :3], 0.0, 1e4)
    out[..., 3] = np.clip(np.maximum(src[..., 3], glow[..., 3]), 0.0, 1.0)
    return out


# ============================================================================
# WAVE 3 — Beat-Reactive FX Suite (Wired to `kine/audio.py` or BPM)
# ============================================================================

def apply_fx_beat_reactive(
    rgba_lin: np.ndarray,
    mode: str,
    t_sec: float,
    strength: float = 1.0,
    beat_times: Optional[Sequence[float]] = None,
    bpm: float = 120.0,
    decay: float = 0.22,
    offset: float = 0.0,
) -> np.ndarray:
    """Apply any of AbsentMotion's 9 beat-reactive effects synced to beat grid or BPM."""
    src = _safe_rgba(rgba_lin)
    env, bidx = eval_beat_envelope(t_sec, beat_times=beat_times, bpm=bpm, decay=decay, offset=offset)
    amt = env * _fin(strength, 1.0)
    if abs(amt) < 1e-4:
        return src.copy()
    m = str(mode).lower()
    if m == "beatflash":
        out = src.copy()
        out[..., :3] = np.clip(src[..., :3] + amt * 0.75 * src[..., 3:4], 0.0, 1e4)
        return out
    if m == "beatpulse":
        gain = 2.0 ** max(-3.0, min(3.0, amt * 1.2))
        out = src.copy()
        out[..., :3] = np.clip(src[..., :3] * gain, 0.0, 1e4)
        return out
    if m == "beatglow":
        return apply_fx_deepglow(src, radius_px=18.0, exposure_ev=amt * 1.5, opacity=min(1.0, amt))
    if m == "beatrgbsplit":
        return apply_fx_rgbsplit(src, offset_px=amt * 14.0, angle_deg=(bidx * 47) % 360)
    if m == "beatblur":
        return apply_fx_radialblur(src, strength=min(0.6, amt * 0.3), samples=8)
    if m == "beatglitch":
        return apply_fx_tileshift(src, count=8, strength=min(0.2, amt * 0.08), seed=float(bidx + 1))
    if m == "beatzoom":
        return apply_fx_rastertransform(src, scale=1.0 + amt * 0.14)
    if m == "beatrotate":
        sign = 1.0 if (bidx % 2 == 0) else -1.0
        return apply_fx_rastertransform(src, angle_deg=sign * amt * 8.0, scale=1.0 + amt * 0.08)
    if m == "beatshake":
        ang = (bidx * 137.5) % 360.0
        return apply_fx_rastertransform(
            src,
            offset_x_px=math.cos(math.radians(ang)) * amt * 24.0,
            offset_y_px=math.sin(math.radians(ang)) * amt * 24.0,
        )
    return src.copy()
