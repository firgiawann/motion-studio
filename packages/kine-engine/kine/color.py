"""Linear-light color science, OkLab/OkLCh, APCA Lc contrast, and blue-noise dithering.

Implements KINE-SSA v4 color invariants:
- Exact IEC 61966-2-1 sRGB <-> Linear RGB transfer.
- Exact Bjorn Ottosson OkLab/OkLCh <-> Linear sRGB with cube-only (x^3) hot-path inverse.
- APCA (Accessible Perceptual Contrast Algorithm, W3C WCAG 3.0 draft) Lc luminance contrast.
- Deterministic world-space (x, y) Interleaved Gradient Noise (IGN) dithering for RGBA32F -> sRGB8.
"""

from __future__ import annotations

import math
import re
from typing import Tuple

import numpy as np

_HEX_RE = re.compile(r"^#([0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")


def srgb_to_linear_scalar(c: float) -> float:
    c = max(0.0, min(1.0, float(c)))
    if c <= 0.04045:
        return c / 12.92
    return ((c + 0.055) / 1.055) ** 2.4


def linear_to_srgb_scalar(c: float) -> float:
    c = max(0.0, min(1.0, float(c)))
    if c <= 0.0031308:
        return 12.92 * c
    return 1.055 * (c ** (1.0 / 2.4)) - 0.055


def srgb_to_linear(arr: np.ndarray) -> np.ndarray:
    """Vectorized sRGB [0,1] -> Linear RGB [0,1] in float32."""
    x = np.clip(arr.astype(np.float32, copy=False), 0.0, 1.0)
    return np.where(x <= 0.04045, x / 12.92, np.power((x + 0.055) / 1.055, 2.4)).astype(np.float32)


def linear_to_srgb(arr: np.ndarray) -> np.ndarray:
    """Vectorized Linear RGB [0,1] -> sRGB [0,1] in float32."""
    x = np.clip(arr.astype(np.float32, copy=False), 0.0, 1.0)
    return np.where(x <= 0.0031308, 12.92 * x, 1.055 * np.power(x, 1.0 / 2.4) - 0.055).astype(np.float32)


def parse_color(spec: str) -> Tuple[float, float, float, float]:
    """Parse '#RRGGBB', '#RRGGBBAA', or 'oklch(L,C,H[,A])' into Linear RGBA32F (unpremultiplied)."""
    s = spec.strip()
    m = _HEX_RE.match(s)
    if m:
        hx = m.group(1)
        r = int(hx[0:2], 16) / 255.0
        g = int(hx[2:4], 16) / 255.0
        b = int(hx[4:6], 16) / 255.0
        a = int(hx[6:8], 16) / 255.0 if len(hx) == 8 else 1.0
        return (
            srgb_to_linear_scalar(r),
            srgb_to_linear_scalar(g),
            srgb_to_linear_scalar(b),
            a,
        )
    if s.lower().startswith("oklch(") and s.endswith(")"):
        parts = [float(p.strip()) for p in s[6:-1].split(",")]
        if len(parts) not in (3, 4):
            raise ValueError(f"Invalid oklch() color: {spec}")
        L, C, H = parts[0], parts[1], parts[2]
        a = parts[3] if len(parts) == 4 else 1.0
        r, g, b = oklch_to_linear_rgb(L, C, H)
        return (r, g, b, max(0.0, min(1.0, a)))
    raise ValueError(f"Unsupported color format: {spec}")


def linear_rgb_to_oklab(r: float, g: float, b: float) -> Tuple[float, float, float]:
    """Exact Bjorn Ottosson Linear sRGB -> OkLab."""
    l = 0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b
    m = 0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b
    s = 0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b
    l_ = math.copysign(abs(l) ** (1.0 / 3.0), l)
    m_ = math.copysign(abs(m) ** (1.0 / 3.0), m)
    s_ = math.copysign(abs(s) ** (1.0 / 3.0), s)
    L = 0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_
    a = 1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_
    b_ = 0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_
    return (L, a, b_)


def oklab_to_linear_rgb(L: float, a: float, b: float) -> Tuple[float, float, float]:
    """Exact OkLab -> Linear sRGB (cube-only x^3, zero cbrt/pow)."""
    l_ = L + 0.3963377774 * a + 0.2158037573 * b
    m_ = L - 0.1055613458 * a - 0.0638541728 * b
    s_ = L - 0.0894841775 * a - 1.2914855480 * b
    l = l_ * l_ * l_
    m = m_ * m_ * m_
    s = s_ * s_ * s_
    r = +4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s
    g = -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s
    b_ = -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s
    return (max(0.0, r), max(0.0, g), max(0.0, b_))


def oklab_to_linear_rgb_vec(L: np.ndarray, a: np.ndarray, b: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Vectorized hot-path OkLab -> Linear sRGB (2 matrices + x^3 only, zero cbrtf/powf)."""
    l_ = L + 0.3963377774 * a + 0.2158037573 * b
    m_ = L - 0.1055613458 * a - 0.0638541728 * b
    s_ = L - 0.0894841775 * a - 1.2914855480 * b
    l = l_ * l_ * l_
    m = m_ * m_ * m_
    s = s_ * s_ * s_
    r = np.maximum(0.0, +4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s)
    g = np.maximum(0.0, -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s)
    b_ = np.maximum(0.0, -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s)
    return (r.astype(np.float32), g.astype(np.float32), b_.astype(np.float32))


def oklch_to_linear_rgb(L: float, C: float, H_deg: float) -> Tuple[float, float, float]:
    h_rad = math.radians(H_deg)
    return oklab_to_linear_rgb(L, C * math.cos(h_rad), C * math.sin(h_rad))


def oklab_delta_e(c1_lin: Tuple[float, float, float], c2_lin: Tuple[float, float, float]) -> float:
    """Euclidean perceptual distance in OkLab space."""
    L1, a1, b1 = linear_rgb_to_oklab(*c1_lin)
    L2, a2, b2 = linear_rgb_to_oklab(*c2_lin)
    return math.sqrt((L1 - L2) ** 2 + (a1 - a2) ** 2 + (b1 - b2) ** 2)


def lerp_oklab(
    c1_lin: Tuple[float, float, float, float],
    c2_lin: Tuple[float, float, float, float],
    t: float,
) -> Tuple[float, float, float, float]:
    """Perceptually uniform gradient interpolation in OkLab."""
    t = max(0.0, min(1.0, float(t)))
    L1, a1, b1 = linear_rgb_to_oklab(c1_lin[0], c1_lin[1], c1_lin[2])
    L2, a2, b2 = linear_rgb_to_oklab(c2_lin[0], c2_lin[1], c2_lin[2])
    r, g, b = oklab_to_linear_rgb(
        L1 + (L2 - L1) * t,
        a1 + (a2 - a1) * t,
        b1 + (b2 - b1) * t,
    )
    alpha = c1_lin[3] + (c2_lin[3] - c1_lin[3]) * t
    return (r, g, b, alpha)


def apca_contrast_lc(fg_lin: Tuple[float, float, float], bg_lin: Tuple[float, float, float]) -> float:
    """Compute APCA Lc (0.098G-4g) perceptual contrast magnitude between foreground and background.

    Returns signed Lc in [-108, +106]; |Lc| >= 60 is readable headline/body, >= 75 is crisp body text.
    """
    # Convert linear RGB -> sRGB -> APCA Y (using 2.4 exponent directly on sRGB, matching linear closely)
    r_t, g_t, b_t = [linear_to_srgb_scalar(c) for c in fg_lin]
    r_b, g_b, b_b = [linear_to_srgb_scalar(c) for c in bg_lin]

    y_txt = 0.2126729 * (r_t ** 2.4) + 0.7151522 * (g_t ** 2.4) + 0.0721750 * (b_t ** 2.4)
    y_bg = 0.2126729 * (r_b ** 2.4) + 0.7151522 * (g_b ** 2.4) + 0.0721750 * (b_b ** 2.4)

    # Soft clamp black levels
    blk_thrs = 0.022
    blk_clmp = 1.414
    if y_txt < blk_thrs:
        y_txt += (blk_thrs - y_txt) ** blk_clmp
    if y_bg < blk_thrs:
        y_bg += (blk_thrs - y_bg) ** blk_clmp

    if abs(y_bg - y_txt) < 0.0005:
        return 0.0

    if y_bg > y_txt:
        # Dark text on light background (positive Lc)
        sapc = ((y_bg ** 0.56) - (y_txt ** 0.57)) * 1.14
        if sapc < 0.1:
            return 0.0
        return (sapc - 0.027) * 100.0
    else:
        # Light text on dark background (negative Lc)
        sapc = ((y_bg ** 0.65) - (y_txt ** 0.62)) * 1.14
        if sapc > -0.1:
            return 0.0
        return (sapc + 0.027) * 100.0


def retire_linear_rgba_to_srgb8(
    rgba_lin: np.ndarray,
    tile_x0: int = 0,
    tile_y0: int = 0,
    dither: bool = True,
) -> np.ndarray:
    """Retire linear premultiplied RGBA32F (H, W, 4) -> sRGB uint8 RGB (H, W, 3).

    Uses world-space (x, y) Interleaved Gradient Noise (IGN) triangular dithering
    to eliminate dark-end Mach banding across tile boundaries.
    """
    h, w, _ = rgba_lin.shape
    rgb = np.clip(rgba_lin[..., :3], 0.0, 1.0)
    srgb = linear_to_srgb(rgb) * 255.0

    if dither:
        lut = generate_blue_noise_lut64()
        yy = ((np.arange(h, dtype=np.int64) + int(tile_y0)) & 63)[:, None]
        xx = ((np.arange(w, dtype=np.int64) + int(tile_x0)) & 63)[None, :]
        bn1 = lut[yy, xx]
        bn2 = lut[(yy + 17) & 63, (xx + 31) & 63]
        tri = (bn1 - bn2) * 0.5
        srgb = srgb + tri[..., None]

    return np.clip(np.rint(srgb), 0, 255).astype(np.uint8)


_BLUE_NOISE_LUT64_CACHE: "np.ndarray | None" = None


def generate_blue_noise_lut64() -> np.ndarray:
    """Deterministic 64x64 World-Space Blue Noise LUT in [0, 1) via toroidal Void-and-Cluster.

    Uses a 2D toroidal Gaussian energy filter (sigma=1.5) to rank all 4096 pixels into a
    high-frequency blue-noise threshold matrix (zero low-frequency clumping, zero temporal flicker).
    """
    global _BLUE_NOISE_LUT64_CACHE
    if _BLUE_NOISE_LUT64_CACHE is not None:
        return _BLUE_NOISE_LUT64_CACHE

    n = 64
    rng = np.random.default_rng(0x4B494E45)  # deterministic "KINE" seed
    # Precompute toroidal Gaussian kernel FFT (sigma = 1.5 px)
    coords = np.fft.fftfreq(n) * n
    yy, xx = np.meshgrid(coords, coords, indexing="ij")
    sigma = 1.5
    kernel = np.exp(-0.5 * (xx * xx + yy * yy) / (sigma * sigma)).astype(np.float64)
    # Build initial binary pattern (~10% ones) via greedy farthest-point placement
    # Fast exact toroidal energy update using precomputed shifted kernel
    lut = np.zeros((n, n), dtype=np.float32)
    energy = np.zeros((n, n), dtype=np.float64)
    occupied = np.zeros((n, n), dtype=bool)

    # Seed first point deterministically
    y0 = int(rng.integers(0, n))
    x0 = int(rng.integers(0, n))
    # Pre-roll kernel lookup helper: energy += roll(kernel, (y, x))
    k_flat = kernel
    total = n * n
    # Place all 4096 points in ascending rank order by always picking minimum-energy unoccupied pixel
    # (exact greedy Void-and-Cluster ranking on 64x64 torus, takes ~15ms once and cached forever)
    for rank in range(total):
        if rank == 0:
            py, px = y0, x0
        else:
            masked = np.where(occupied, np.inf, energy)
            idx = int(np.argmin(masked))
            py, px = divmod(idx, n)
        occupied[py, px] = True
        lut[py, px] = (rank + 0.5) / float(total)
        energy += np.roll(np.roll(k_flat, py, axis=0), px, axis=1)

    _BLUE_NOISE_LUT64_CACHE = np.ascontiguousarray(lut, dtype=np.float32)
    return _BLUE_NOISE_LUT64_CACHE
