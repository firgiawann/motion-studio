"""KINE Engine v10.0 — Complete AbsentMotion Color & Light FX Suite (20 Effects).

All kernels operate cleanly in Linear-Light Premultiplied RGBA32F with strict
unpremultiply/repremultiply alpha preservation and NaN/Inf guards:
  levels, hsl, colorbalance, colortemp, duotone, gradientmap, gradientoverlay,
  highlightsshadows, channelmixer, invert, colorize, hotcolor, posterize,
  solarize, threshold, brightnesscontrast, bumpmap, darkglow, lightglow, channelremap.
"""

from __future__ import annotations

import math
from typing import Tuple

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


def _unpremul(src: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    a = np.clip(src[..., 3:4], 0.0, 1.0)
    rgb = np.where(a > 1e-6, src[..., :3] / np.maximum(a, 1e-6), 0.0)
    return rgb, a


def _repremul(rgb: np.ndarray, a: np.ndarray) -> np.ndarray:
    out = np.empty((rgb.shape[0], rgb.shape[1], 4), dtype=np.float32)
    out[..., :3] = np.nan_to_num(rgb, nan=0.0, posinf=0.0, neginf=0.0) * a
    out[..., 3:4] = a
    return out


def _rgb_to_hsl(rgb: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    c = np.clip(rgb, 0.0, 1.0)
    r, g, b = c[..., 0], c[..., 1], c[..., 2]
    cmax = np.maximum(np.maximum(r, g), b)
    cmin = np.minimum(np.minimum(r, g), b)
    delta = cmax - cmin
    l = 0.5 * (cmax + cmin)
    s = np.where(delta > 1e-6, delta / np.maximum(1e-6, 1.0 - np.abs(2.0 * l - 1.0)), 0.0)
    h = np.zeros_like(l)
    m_r = (delta > 1e-6) & (cmax == r)
    m_g = (delta > 1e-6) & (cmax == g) & (~m_r)
    m_b = (delta > 1e-6) & (~m_r) & (~m_g)
    h = np.where(m_r, ((g - b) / np.maximum(1e-6, delta)) % 6.0, h)
    h = np.where(m_g, ((b - r) / np.maximum(1e-6, delta)) + 2.0, h)
    h = np.where(m_b, ((r - g) / np.maximum(1e-6, delta)) + 4.0, h)
    h = (h / 6.0) % 1.0
    return h, s, l


def _hsl_to_rgb(h: np.ndarray, s: np.ndarray, l: np.ndarray) -> np.ndarray:
    s = np.clip(s, 0.0, 1.0)
    l = np.clip(l, 0.0, 1.0)
    c = (1.0 - np.abs(2.0 * l - 1.0)) * s
    h6 = (h % 1.0) * 6.0
    x = c * (1.0 - np.abs((h6 % 2.0) - 1.0))
    m = l - 0.5 * c
    z = np.zeros_like(c)
    r = np.where(h6 < 1, c, np.where(h6 < 2, x, np.where(h6 < 3, z, np.where(h6 < 4, z, np.where(h6 < 5, x, c)))))
    g = np.where(h6 < 1, x, np.where(h6 < 2, c, np.where(h6 < 3, c, np.where(h6 < 4, x, np.where(h6 < 5, z, z)))))
    b = np.where(h6 < 1, z, np.where(h6 < 2, z, np.where(h6 < 3, x, np.where(h6 < 4, c, np.where(h6 < 5, c, x)))))
    return np.stack([r + m, g + m, b + m], axis=-1).astype(np.float32)


def apply_fx_levels(
    rgba_lin: np.ndarray,
    in_black: float = 0.0,
    in_white: float = 1.0,
    gamma: float = 1.0,
    out_black: float = 0.0,
    out_white: float = 1.0,
) -> np.ndarray:
    src = _safe_rgba(rgba_lin)
    rgb, a = _unpremul(src)
    ib = _fin(in_black, 0.0)
    iw = max(ib + 1e-4, _fin(in_white, 1.0))
    gm = max(0.05, min(10.0, _fin(gamma, 1.0)))
    ob = _fin(out_black, 0.0)
    ow = _fin(out_white, 1.0)
    u = np.clip((rgb - ib) / (iw - ib), 0.0, 1.0)
    u = np.power(u, 1.0 / gm)
    res = ob + u * (ow - ob)
    return _repremul(np.maximum(0.0, res), a)


def apply_fx_hsl(
    rgba_lin: np.ndarray,
    hue_shift_deg: float = 0.0,
    saturation: float = 0.0,
    lightness: float = 0.0,
) -> np.ndarray:
    src = _safe_rgba(rgba_lin)
    rgb, a = _unpremul(src)
    h, s, l = _rgb_to_hsl(rgb)
    h = (h + _fin(hue_shift_deg, 0.0) / 360.0) % 1.0
    s = np.clip(s + _fin(saturation, 0.0), 0.0, 1.0)
    l = np.clip(l + _fin(lightness, 0.0), 0.0, 1.0)
    return _repremul(_hsl_to_rgb(h, s, l), a)


def apply_fx_colorbalance(
    rgba_lin: np.ndarray,
    shadows: Tuple[float, float, float] = (0.0, 0.0, 0.0),
    midtones: Tuple[float, float, float] = (0.0, 0.0, 0.0),
    highlights: Tuple[float, float, float] = (0.0, 0.0, 0.0),
) -> np.ndarray:
    src = _safe_rgba(rgba_lin)
    rgb, a = _unpremul(src)
    luma = np.clip(0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2], 0.0, 1.0)[..., None]
    w_sh = np.clip(1.0 - luma * 2.0, 0.0, 1.0) ** 2
    w_hi = np.clip(luma * 2.0 - 1.0, 0.0, 1.0) ** 2
    w_mid = np.clip(1.0 - w_sh - w_hi, 0.0, 1.0)
    sh = np.array([_fin(v) for v in shadows], dtype=np.float32)
    md = np.array([_fin(v) for v in midtones], dtype=np.float32)
    hi = np.array([_fin(v) for v in highlights], dtype=np.float32)
    res = np.maximum(0.0, rgb + w_sh * sh + w_mid * md + w_hi * hi)
    return _repremul(res, a)


def apply_fx_colortemp(
    rgba_lin: np.ndarray,
    temperature: float = 0.0,
    tint: float = 0.0,
) -> np.ndarray:
    """Adjust warm/cool temperature `[-1..1]` and green/magenta tint `[-1..1]`."""
    src = _safe_rgba(rgba_lin)
    rgb, a = _unpremul(src)
    tp = max(-1.0, min(1.0, _fin(temperature, 0.0)))
    tn = max(-1.0, min(1.0, _fin(tint, 0.0)))
    gains = np.array([1.0 + 0.35 * tp, 1.0 - 0.25 * tn, 1.0 - 0.35 * tp], dtype=np.float32)
    return _repremul(np.maximum(0.0, rgb * gains), a)


def apply_fx_duotone(
    rgba_lin: np.ndarray,
    dark_lin: Tuple[float, float, float] = (0.04, 0.08, 0.22),
    light_lin: Tuple[float, float, float] = (0.98, 0.45, 0.18),
    mix: float = 1.0,
) -> np.ndarray:
    src = _safe_rgba(rgba_lin)
    rgb, a = _unpremul(src)
    luma = np.clip(0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2], 0.0, 1.0)[..., None]
    c0 = np.array([_fin(v) for v in dark_lin], dtype=np.float32)
    c1 = np.array([_fin(v) for v in light_lin], dtype=np.float32)
    duo = c0 * (1.0 - luma) + c1 * luma
    m = max(0.0, min(1.0, _fin(mix, 1.0)))
    return _repremul(rgb * (1.0 - m) + duo * m, a)


def apply_fx_gradientmap(
    rgba_lin: np.ndarray,
    c0_lin: Tuple[float, float, float] = (0.02, 0.04, 0.15),
    c1_lin: Tuple[float, float, float] = (0.55, 0.12, 0.65),
    c2_lin: Tuple[float, float, float] = (0.99, 0.85, 0.28),
    mix: float = 1.0,
) -> np.ndarray:
    src = _safe_rgba(rgba_lin)
    rgb, a = _unpremul(src)
    luma = np.clip(0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2], 0.0, 1.0)[..., None]
    c0 = np.array([_fin(v) for v in c0_lin], dtype=np.float32)
    c1 = np.array([_fin(v) for v in c1_lin], dtype=np.float32)
    c2 = np.array([_fin(v) for v in c2_lin], dtype=np.float32)
    lo = c0 + (c1 - c0) * np.clip(luma * 2.0, 0.0, 1.0)
    hi = c1 + (c2 - c1) * np.clip((luma - 0.5) * 2.0, 0.0, 1.0)
    mapped = np.where(luma < 0.5, lo, hi)
    m = max(0.0, min(1.0, _fin(mix, 1.0)))
    return _repremul(rgb * (1.0 - m) + mapped * m, a)


def apply_fx_gradientoverlay(
    rgba_lin: np.ndarray,
    c0_lin: Tuple[float, float, float] = (0.12, 0.55, 0.98),
    c1_lin: Tuple[float, float, float] = (0.85, 0.22, 0.65),
    angle_deg: float = 45.0,
    mix: float = 0.75,
) -> np.ndarray:
    src = _safe_rgba(rgba_lin)
    rgb, a = _unpremul(src)
    h, w, _ = src.shape
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    nx = (xx / max(1, w - 1)) - 0.5
    ny = (yy / max(1, h - 1)) - 0.5
    rad = math.radians(_fin(angle_deg, 45.0))
    u = np.clip(nx * math.cos(rad) + ny * math.sin(rad) + 0.5, 0.0, 1.0)[..., None]
    c0 = np.array([_fin(v) for v in c0_lin], dtype=np.float32)
    c1 = np.array([_fin(v) for v in c1_lin], dtype=np.float32)
    grad = c0 * (1.0 - u) + c1 * u
    m = max(0.0, min(1.0, _fin(mix, 0.75)))
    return _repremul(rgb * (1.0 - m) + grad * m, a)


def apply_fx_highlightsshadows(
    rgba_lin: np.ndarray,
    highlights: float = 0.0,
    shadows: float = 0.0,
) -> np.ndarray:
    src = _safe_rgba(rgba_lin)
    rgb, a = _unpremul(src)
    luma = np.clip(0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2], 0.0, 1.0)[..., None]
    hi = _fin(highlights, 0.0)
    sh = _fin(shadows, 0.0)
    res = rgb + sh * ((1.0 - luma) ** 2) * 0.5 + hi * (luma ** 2) * 0.5
    return _repremul(np.maximum(0.0, res), a)


def apply_fx_channelmixer(
    rgba_lin: np.ndarray,
    mat3: Tuple[Tuple[float, float, float], Tuple[float, float, float], Tuple[float, float, float]] = (
        (1.0, 0.0, 0.0),
        (0.0, 1.0, 0.0),
        (0.0, 0.0, 1.0),
    ),
) -> np.ndarray:
    src = _safe_rgba(rgba_lin)
    rgb, a = _unpremul(src)
    m = np.asarray(mat3, dtype=np.float32)
    res = np.maximum(0.0, rgb @ m.T)
    return _repremul(res, a)


def apply_fx_invert(rgba_lin: np.ndarray, amount: float = 1.0) -> np.ndarray:
    src = _safe_rgba(rgba_lin)
    rgb, a = _unpremul(src)
    amt = max(0.0, min(1.0, _fin(amount, 1.0)))
    inv = np.maximum(0.0, 1.0 - np.clip(rgb, 0.0, 1.0))
    return _repremul(rgb * (1.0 - amt) + inv * amt, a)


def apply_fx_colorize(
    rgba_lin: np.ndarray,
    tint_lin: Tuple[float, float, float] = (0.2, 0.7, 1.0),
    amount: float = 1.0,
) -> np.ndarray:
    src = _safe_rgba(rgba_lin)
    rgb, a = _unpremul(src)
    luma = (0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2])[..., None]
    tinted = luma * np.array([_fin(v) for v in tint_lin], dtype=np.float32)
    amt = max(0.0, min(1.0, _fin(amount, 1.0)))
    return _repremul(rgb * (1.0 - amt) + tinted * amt, a)


def apply_fx_hotcolor(rgba_lin: np.ndarray, strength: float = 1.0) -> np.ndarray:
    """AbsentMotion `Hot Color`: thermal black->red->orange->yellow->white palette."""
    src = _safe_rgba(rgba_lin)
    rgb, a = _unpremul(src)
    l = np.clip(0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2], 0.0, 1.0)
    r = np.clip(l * 2.8, 0.0, 1.0)
    g = np.clip((l - 0.35) * 2.6, 0.0, 1.0)
    b = np.clip((l - 0.72) * 3.5, 0.0, 1.0)
    hot = np.stack([r, g, b], axis=-1).astype(np.float32)
    st = max(0.0, min(1.0, _fin(strength, 1.0)))
    return _repremul(rgb * (1.0 - st) + hot * st, a)


def apply_fx_posterize(rgba_lin: np.ndarray, levels: int = 6) -> np.ndarray:
    src = _safe_rgba(rgba_lin)
    rgb, a = _unpremul(src)
    n = max(2, min(64, int(levels)))
    q = np.floor(np.clip(rgb, 0.0, 1.0) * (n - 1) + 0.5) / float(n - 1)
    return _repremul(q, a)


def apply_fx_solarize(rgba_lin: np.ndarray, threshold: float = 0.5) -> np.ndarray:
    src = _safe_rgba(rgba_lin)
    rgb, a = _unpremul(src)
    thr = max(0.05, min(0.95, _fin(threshold, 0.5)))
    c = np.clip(rgb, 0.0, 1.0)
    res = np.where(c > thr, 1.0 - c, c)
    return _repremul(res, a)


def apply_fx_threshold(rgba_lin: np.ndarray, threshold: float = 0.5, feather: float = 0.02) -> np.ndarray:
    src = _safe_rgba(rgba_lin)
    rgb, a = _unpremul(src)
    luma = 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]
    thr = _fin(threshold, 0.5)
    fth = max(1e-4, _fin(feather, 0.02))
    bw = np.clip((luma - (thr - fth)) / (2.0 * fth), 0.0, 1.0)[..., None]
    return _repremul(np.repeat(bw, 3, axis=-1), a)


def apply_fx_brightnesscontrast(
    rgba_lin: np.ndarray,
    brightness: float = 0.0,
    contrast: float = 0.0,
) -> np.ndarray:
    src = _safe_rgba(rgba_lin)
    rgb, a = _unpremul(src)
    br = _fin(brightness, 0.0)
    ct = max(-0.95, min(4.0, _fin(contrast, 0.0)))
    res = (rgb - 0.5) * (1.0 + ct) + 0.5 + br
    return _repremul(np.maximum(0.0, res), a)


def apply_fx_bumpmap(
    rgba_lin: np.ndarray,
    strength: float = 1.2,
    light_angle_deg: float = 45.0,
) -> np.ndarray:
    src = _safe_rgba(rgba_lin)
    rgb, a = _unpremul(src)
    luma = 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]
    gy, gx = np.gradient(luma)
    rad = math.radians(_fin(light_angle_deg, 45.0))
    lx, ly = math.cos(rad), math.sin(rad)
    st = _fin(strength, 1.2)
    shade = np.clip(1.0 + (gx * lx + gy * ly) * st * 4.0, 0.2, 2.5)[..., None]
    return _repremul(rgb * shade, a)


def apply_fx_darkglow(
    rgba_lin: np.ndarray,
    radius_px: float = 14.0,
    strength: float = 0.65,
) -> np.ndarray:
    """AbsentMotion `Dark Glow`: inverted-luminance shadow halo."""
    src = _safe_rgba(rgba_lin)
    r = max(1.0, _fin(radius_px, 14.0))
    st = max(0.0, min(2.0, _fin(strength, 0.65)))
    bl = _safe_rgba(apply_fx_blur(src, sigma=r))
    dark_factor = np.clip(1.0 - st * (1.0 - np.clip(bl[..., :3], 0.0, 1.0)), 0.0, 1.0)
    out = src.copy()
    out[..., :3] = src[..., :3] * dark_factor
    return out


def apply_fx_lightglow(
    rgba_lin: np.ndarray,
    radius_px: float = 16.0,
    threshold: float = 0.5,
    intensity: float = 0.9,
) -> np.ndarray:
    """AbsentMotion `Light Glow`: thresholded linear-light screen bloom."""
    src = _safe_rgba(rgba_lin)
    r = max(1.0, _fin(radius_px, 16.0))
    thr = max(0.0, _fin(threshold, 0.5))
    inten = max(0.0, _fin(intensity, 0.9))
    bright = src.copy()
    luma = 0.2126 * src[..., 0] + 0.7152 * src[..., 1] + 0.0722 * src[..., 2]
    mask = np.clip((luma - thr) / max(0.05, 1.0 - thr), 0.0, 1.0)[..., None]
    bright[..., :3] *= mask
    bl = _safe_rgba(apply_fx_blur(bright, sigma=r))
    out = src.copy()
    out[..., :3] = src[..., :3] + bl[..., :3] * np.float32(inten)
    return out


def apply_fx_channelremap(
    rgba_lin: np.ndarray,
    r_src: str = "r",
    g_src: str = "g",
    b_src: str = "b",
    a_src: str = "a",
) -> np.ndarray:
    """AbsentMotion `Channel Remap (RGB)`."""
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    ch_map = {
        "r": src[..., 0],
        "g": src[..., 1],
        "b": src[..., 2],
        "a": src[..., 3],
        "0": np.zeros((h, w), dtype=np.float32),
        "1": np.ones((h, w), dtype=np.float32),
        "y": 0.2126 * src[..., 0] + 0.7152 * src[..., 1] + 0.0722 * src[..., 2],
    }
    out = np.empty_like(src)
    out[..., 0] = ch_map.get(str(r_src).lower(), src[..., 0])
    out[..., 1] = ch_map.get(str(g_src).lower(), src[..., 1])
    out[..., 2] = ch_map.get(str(b_src).lower(), src[..., 2])
    out[..., 3] = np.clip(ch_map.get(str(a_src).lower(), src[..., 3]), 0.0, 1.0)
    return out


__all__ = [
    "apply_fx_levels",
    "apply_fx_hsl",
    "apply_fx_colorbalance",
    "apply_fx_colortemp",
    "apply_fx_duotone",
    "apply_fx_gradientmap",
    "apply_fx_gradientoverlay",
    "apply_fx_highlightsshadows",
    "apply_fx_channelmixer",
    "apply_fx_invert",
    "apply_fx_colorize",
    "apply_fx_hotcolor",
    "apply_fx_posterize",
    "apply_fx_solarize",
    "apply_fx_threshold",
    "apply_fx_brightnesscontrast",
    "apply_fx_bumpmap",
    "apply_fx_darkglow",
    "apply_fx_lightglow",
    "apply_fx_channelremap",
]
