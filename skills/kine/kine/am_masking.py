"""KINE Engine v10.0 — Complete AbsentMotion Masking, Clipping & Keying Engine.

Implements:
  - `apply_group_mask`: Multi-layer Masking Group (`mask`, `exclude`, `luma`, `luma_inv`)
  - `apply_clipping_mask`: AbsentMotion `clipping-mask` (`SkBlendMode::kSrcATop`)
  - `apply_fx_chromakey`: YCbCr/RGB Chroma Key with smoothness & spill suppression
  - `apply_fx_lumakey`: Luminance Matte Key with soft feather & invert
  - `apply_fx_differencematte`: Difference Matte against reference color/frame
  - `apply_fx_mattechoker`: Alpha choke/spread + feather refinement
  - `apply_fx_mattefringe`: Alpha edge de-fringe & erosion
  - `apply_fx_solidmatte`: Solid color alpha fill matte
  - `apply_fx_crop`: Parametric 4-edge feathered crop
"""

from __future__ import annotations

import math
from typing import Optional, Tuple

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


def apply_group_mask(
    group_fb: np.ndarray,
    mask_fb: np.ndarray,
    mode: str = "mask",
) -> np.ndarray:
    """Apply an AbsentMotion Masking Group (`mask`, `exclude`, `luma`, `luma_inv`) to premultiplied RGBA32F."""
    g = _safe_rgba(group_fb)
    m = _safe_rgba(mask_fb)
    md = str(mode or "mask").strip().lower()
    if md in ("luma", "luma_inv"):
        ma = np.clip(m[..., 3], 0.0, 1.0)
        mc = np.where(ma[..., None] > 1e-6, m[..., :3] / np.maximum(ma[..., None], 1e-6), 0.0)
        luma = np.clip(0.2126 * mc[..., 0] + 0.7152 * mc[..., 1] + 0.0722 * mc[..., 2], 0.0, 1.0) * ma
        factor = (1.0 - luma) if md == "luma_inv" else luma
    elif md in ("exclude", "mask_inv", "invert"):
        factor = 1.0 - np.clip(m[..., 3], 0.0, 1.0)
    else:
        factor = np.clip(m[..., 3], 0.0, 1.0)
    return (g * factor[..., None]).astype(np.float32, copy=False)


def apply_clipping_mask(
    base_fb: np.ndarray,
    top_fb: np.ndarray,
    opacity: float = 1.0,
) -> np.ndarray:
    """AbsentMotion `clipping-mask` (`SkBlendMode::kSrcATop`): clips `top_fb` to `base_fb`'s alpha."""
    b = _safe_rgba(base_fb)
    t = _safe_rgba(top_fb) * np.float32(max(0.0, min(1.0, _fin(opacity, 1.0))))
    da = np.clip(b[..., 3:4], 0.0, 1.0)
    sa = np.clip(t[..., 3:4], 0.0, 1.0)
    # Porter-Duff SrcATop: Co = Cs*da + Cb*(1 - sa), Ao = da
    out = np.empty_like(b)
    out[..., :3] = t[..., :3] * da + b[..., :3] * (1.0 - sa)
    out[..., 3:4] = da
    return np.nan_to_num(out, nan=0.0, posinf=0.0, neginf=0.0).astype(np.float32, copy=False)


def apply_fx_chromakey(
    rgba_lin: np.ndarray,
    key_color_lin: Tuple[float, float, float] = (0.0, 1.0, 0.0),
    threshold: float = 0.28,
    feather: float = 0.12,
    spill_suppress: float = 0.5,
) -> np.ndarray:
    """AbsentMotion `Chroma Key` + `Key Spill Cleaner` in YCbCr chroma space."""
    src = _safe_rgba(rgba_lin)
    a = np.clip(src[..., 3], 0.0, 1.0)
    rgb = np.where(a[..., None] > 1e-6, src[..., :3] / np.maximum(a[..., None], 1e-6), 0.0)

    def _to_cbcr(r, g, b):
        cb = -0.168736 * r - 0.331264 * g + 0.5 * b
        cr = 0.5 * r - 0.418688 * g - 0.081312 * b
        return cb, cr

    cb, cr = _to_cbcr(rgb[..., 0], rgb[..., 1], rgb[..., 2])
    kcb, kcr = _to_cbcr(_fin(key_color_lin[0], 0.0), _fin(key_color_lin[1], 1.0), _fin(key_color_lin[2], 0.0))
    dist = np.sqrt((cb - kcb) ** 2 + (cr - kcr) ** 2)

    thr = max(0.01, _fin(threshold, 0.28))
    fth = max(0.005, _fin(feather, 0.12))
    u = np.clip((dist - thr) / fth, 0.0, 1.0)
    keep = u * u * (3.0 - 2.0 * u)

    # Spill suppression desaturates pixels near the key hue
    sp = max(0.0, min(1.0, _fin(spill_suppress, 0.5)))
    if sp > 1e-4:
        luma = 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]
        spill_w = (1.0 - np.clip(dist / (thr + fth * 2.0), 0.0, 1.0)) * sp
        rgb = rgb * (1.0 - spill_w[..., None]) + luma[..., None] * spill_w[..., None]

    new_a = a * keep
    out = np.empty_like(src)
    out[..., :3] = rgb * new_a[..., None]
    out[..., 3] = new_a
    return out


def apply_fx_lumakey(
    rgba_lin: np.ndarray,
    low: float = 0.15,
    high: float = 0.85,
    feather: float = 0.08,
    invert: bool = False,
) -> np.ndarray:
    """AbsentMotion `Luma Key`."""
    src = _safe_rgba(rgba_lin)
    a = np.clip(src[..., 3], 0.0, 1.0)
    rgb = np.where(a[..., None] > 1e-6, src[..., :3] / np.maximum(a[..., None], 1e-6), 0.0)
    luma = 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]
    lo = _fin(low, 0.15)
    hi = max(lo + 1e-3, _fin(high, 0.85))
    fth = max(1e-3, _fin(feather, 0.08))
    m_lo = np.clip((luma - (lo - fth)) / fth, 0.0, 1.0)
    m_hi = np.clip(((hi + fth) - luma) / fth, 0.0, 1.0)
    mask = m_lo * m_hi
    if invert:
        mask = 1.0 - mask
    return (src * mask[..., None]).astype(np.float32, copy=False)


def apply_fx_differencematte(
    rgba_lin: np.ndarray,
    ref_color_lin: Tuple[float, float, float] = (0.0, 0.0, 0.0),
    threshold: float = 0.12,
    feather: float = 0.06,
) -> np.ndarray:
    """AbsentMotion `Difference Matte`."""
    src = _safe_rgba(rgba_lin)
    a = np.clip(src[..., 3], 0.0, 1.0)
    rgb = np.where(a[..., None] > 1e-6, src[..., :3] / np.maximum(a[..., None], 1e-6), 0.0)
    ref = np.array([_fin(ref_color_lin[0]), _fin(ref_color_lin[1]), _fin(ref_color_lin[2])], dtype=np.float32)
    diff = np.sqrt(np.mean((rgb - ref) ** 2, axis=-1))
    thr = max(0.0, _fin(threshold, 0.12))
    fth = max(1e-3, _fin(feather, 0.06))
    u = np.clip((diff - thr) / fth, 0.0, 1.0)
    keep = u * u * (3.0 - 2.0 * u)
    return (src * keep[..., None]).astype(np.float32, copy=False)


def apply_fx_mattechoker(
    rgba_lin: np.ndarray,
    choke: float = 0.25,
    feather_px: float = 4.0,
) -> np.ndarray:
    """AbsentMotion `Matte Choker`: contracts (`choke > 0`) or expands (`choke < 0`) alpha edge."""
    src = _safe_rgba(rgba_lin)
    a = np.clip(src[..., 3], 0.0, 1.0)
    sig = max(0.8, _fin(feather_px, 4.0))
    a_buf = np.repeat(a[..., None], 4, axis=-1)
    blurred_a = _safe_rgba(apply_fx_blur(a_buf, sigma=sig))[..., 0]
    chk = max(-0.48, min(0.48, _fin(choke, 0.25)))
    center = 0.5 + chk
    new_a = np.clip((blurred_a - (center - 0.12)) / 0.24, 0.0, 1.0)
    new_a = new_a * new_a * (3.0 - 2.0 * new_a)
    rgb = np.where(a[..., None] > 1e-6, src[..., :3] / np.maximum(a[..., None], 1e-6), 0.0)
    out = np.empty_like(src)
    out[..., :3] = rgb * new_a[..., None]
    out[..., 3] = new_a
    return out


def apply_fx_mattefringe(
    rgba_lin: np.ndarray,
    shrink_px: float = 2.0,
) -> np.ndarray:
    """AbsentMotion `Matte Fringe`: cleans bright/colored alpha halos along edges."""
    return apply_fx_mattechoker(rgba_lin, choke=0.22, feather_px=max(1.0, _fin(shrink_px, 2.0)))


def apply_fx_solidmatte(
    rgba_lin: np.ndarray,
    color_lin: Tuple[float, float, float] = (1.0, 1.0, 1.0),
) -> np.ndarray:
    """AbsentMotion `Solid Matte`: fills layer's alpha silhouette with a solid linear color."""
    src = _safe_rgba(rgba_lin)
    a = np.clip(src[..., 3:4], 0.0, 1.0)
    out = np.empty_like(src)
    out[..., 0:1] = np.float32(_fin(color_lin[0], 1.0)) * a
    out[..., 1:2] = np.float32(_fin(color_lin[1], 1.0)) * a
    out[..., 2:3] = np.float32(_fin(color_lin[2], 1.0)) * a
    out[..., 3:4] = a
    return out


def apply_fx_crop(
    rgba_lin: np.ndarray,
    left: float = 0.0,
    right: float = 0.0,
    top: float = 0.0,
    bottom: float = 0.0,
    feather: float = 0.0,
) -> np.ndarray:
    """AbsentMotion `Crop`: normalized `[0..0.5]` 4-edge crop with smooth feather."""
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    l = max(0.0, min(0.95, _fin(left, 0.0)))
    r = max(0.0, min(0.95, _fin(right, 0.0)))
    t = max(0.0, min(0.95, _fin(top, 0.0)))
    b = max(0.0, min(0.95, _fin(bottom, 0.0)))
    f = max(1e-4, _fin(feather, 0.0))

    nx = np.linspace(0.0, 1.0, w, dtype=np.float32)[None, :]
    ny = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None]
    ml = np.clip((nx - l) / f, 0.0, 1.0) if l > 0.0 else np.ones_like(nx)
    mr = np.clip(((1.0 - r) - nx) / f, 0.0, 1.0) if r > 0.0 else np.ones_like(nx)
    mt = np.clip((ny - t) / f, 0.0, 1.0) if t > 0.0 else np.ones_like(ny)
    mb = np.clip(((1.0 - b) - ny) / f, 0.0, 1.0) if b > 0.0 else np.ones_like(ny)
    mask = (ml * mr) * (mt * mb)
    return (src * mask[..., None]).astype(np.float32, copy=False)


__all__ = [
    "apply_group_mask",
    "apply_clipping_mask",
    "apply_fx_chromakey",
    "apply_fx_lumakey",
    "apply_fx_differencematte",
    "apply_fx_mattechoker",
    "apply_fx_mattefringe",
    "apply_fx_solidmatte",
    "apply_fx_crop",
]
