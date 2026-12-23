"""KINE v7.0 Pure-Math 5-DoF Object/Camera Kinematics Tracker & Speed-Graph Inverter.

Implements the complete 5-stage kinematics pipeline in pure NumPy + Pillow (zero
mandatory OpenCV/SciPy dependencies, optional cv2 acceleration where available):

  Stage 1 — 4-DoF Camera Stabilization & Per-Shot Background Isolation:
      * Pure-NumPy Log-Polar FFT magnitude phase correlation for rotation
        (`rot_deg`) and isotropic zoom (`zoom_scale`, `log_zoom`), followed by
        sub-pixel parabolic-refined phase correlation for `(dx_px, dy_px)`.
      * Per-shot sliding median background `B_k` partitioned at true shot cuts
        so UI/mograph background color flips never corrupt foreground masks.

  Stage 2 — Multi-Object Identity Locking:
      * 6-state Constant-Velocity Kalman Filter `[cx, cy, vx, vy, log_s, rot]`
        with Joseph-form covariance update (strictly PSD & numerically stable).
      * Exact pure-NumPy Hungarian (Munkres) optimal assignment over combined
        normalized distance + `(1 - IoU)` + `(1 - cosine_appearance)`.
      * Occlusion grace buffer (`max_age = 5` frames).

  Stage 3 — Sub-Pixel 5-DoF Per-Object State Extraction (`px, py, scale, rot, opacity`):
      * Weighted sub-pixel centroid `(px, py)` (camera-compensated world-space).
      * Second-moment inertia tensor eigenvalues `(lambda_1, lambda_2)` for
        `scale_x`, `scale_y`, `scale`, and principal orientation `rot_deg` with
        continuous phase unwrapping (`np.unwrap`).
      * Normalized ROI-vs-background contrast energy for `opacity in [0, 1]`.

  Stage 4 — Savitzky-Golay Denoising & 4-Rule Keyframe Change-Point Splitting:
      * Exact Vandermonde least-squares Savitzky-Golay filter (order 3) giving
        smoothed `x(t)`, analytic velocity `v(t)`, and acceleration `a(t)`.
      * Splits atomic motion segments at Motion Onset, Hold/Plateau Entry,
        Sign Reversal (`v[t-1]*v[t] < 0`), and Impulse Kick (`|a|` / jerk peak).

  Stage 5 — Exact Speed-Graph & 4-Axis Curve Inversion + Impulse Sharpness Audit:
      * Extracts `peak_at`, impulse ratio `gamma = max|u'| / mean|u'|`, `onset`
        (`snap` / `weighted` / `steady`), `settle` (`overshoot` / `glide` / `stop`),
        and `sharpness` per atomic keyframe segment.
      * `compare_impulse_sharpness` compares candidate vs. reference impulse
        sharpness to flag Tier-1 `SUSPECT_OVER_SMOOTHED_IMPULSE`.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image, ImageDraw

from .pulse_model import extract_appearance_descriptor

_EPS = 1e-6


# ---------------------------------------------------------------------------
# Numeric & Image Helpers
# ---------------------------------------------------------------------------


def _to_float_rgb(frame: np.ndarray) -> np.ndarray:
    arr = np.asarray(frame)
    if arr.ndim == 2:
        arr = np.stack([arr, arr, arr], axis=-1)
    elif arr.ndim == 3 and arr.shape[2] >= 3:
        arr = arr[..., :3]
    else:
        raise ValueError(f"Expected 2D/3D RGB frame, got shape {arr.shape}")
    out = arr.astype(np.float32, copy=False)
    if out.size == 0:
        return out
    max_v = float(np.nanmax(out)) if np.any(np.isfinite(out)) else 0.0
    if max_v > 1.5:
        out = out / 255.0
    return np.clip(np.nan_to_num(out, nan=0.0, posinf=1.0, neginf=0.0), 0.0, 1.0)


def _to_luma(frame: np.ndarray) -> np.ndarray:
    rgb = _to_float_rgb(frame)
    if rgb.size == 0:
        return np.zeros((0, 0), dtype=np.float32)
    return (0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]).astype(np.float32)


def _parabolic_subpixel_offset(arr: np.ndarray, idx: int) -> float:
    """3-point quadratic sub-pixel peak refinement on a cyclic 1D slice."""
    n = int(arr.shape[0])
    if n < 3:
        return 0.0
    v_m = float(arr[(idx - 1) % n])
    v_0 = float(arr[idx % n])
    v_p = float(arr[(idx + 1) % n])
    denom = v_m - 2.0 * v_0 + v_p
    if abs(denom) < 1e-9 or not math.isfinite(denom):
        return 0.0
    delta = 0.5 * (v_m - v_p) / denom
    return float(max(-0.5, min(0.5, delta))) if math.isfinite(delta) else 0.0


def _bilinear_sample(img: np.ndarray, ys: np.ndarray, xs: np.ndarray) -> np.ndarray:
    """Vectorized bilinear interpolation with clamp-to-edge boundaries."""
    h, w = img.shape[:2]
    x = np.clip(xs, 0.0, float(max(0, w - 1)))
    y = np.clip(ys, 0.0, float(max(0, h - 1)))
    x0 = np.floor(x).astype(np.int32)
    y0 = np.floor(y).astype(np.int32)
    x1 = np.minimum(x0 + 1, w - 1)
    y1 = np.minimum(y0 + 1, h - 1)
    wx = (x - x0).astype(np.float32)
    wy = (y - y0).astype(np.float32)
    v00 = img[y0, x0]
    v01 = img[y0, x1]
    v10 = img[y1, x0]
    v11 = img[y1, x1]
    return (
        v00 * (1.0 - wx) * (1.0 - wy)
        + v01 * wx * (1.0 - wy)
        + v10 * (1.0 - wx) * wy
        + v11 * wx * wy
    )


def _phase_corr_2d(a: np.ndarray, b: np.ndarray) -> Tuple[float, float, float]:
    """Sub-pixel 2D phase correlation returning `(dx, dy, confidence)`.

    Positive `(dx, dy)` means `b` is shifted by `(+dx, +dy)` relative to `a`.
    """
    h, w = a.shape[:2]
    if h < 8 or w < 8:
        return 0.0, 0.0, 0.0
    a0 = a - float(np.mean(a))
    b0 = b - float(np.mean(b))
    if float(np.std(a0)) < 1e-5 or float(np.std(b0)) < 1e-5:
        return 0.0, 0.0, 0.0

    win = (np.hanning(h)[:, None] * np.hanning(w)[None, :]).astype(np.float32)
    fa = np.fft.rfft2(a0 * win)
    fb = np.fft.rfft2(b0 * win)
    cross = fb * np.conj(fa)
    mag = np.abs(cross)
    corr = np.fft.irfft2(cross / np.maximum(mag, 1e-7), s=(h, w))
    corr = np.nan_to_num(corr, nan=0.0, posinf=0.0, neginf=0.0)

    peak_idx = int(np.argmax(corr))
    py, px = divmod(peak_idx, w)
    peak_val = float(corr[py, px])
    mean_abs = float(np.mean(np.abs(corr))) + _EPS
    snr = peak_val / mean_abs
    conf = float(np.clip((snr - 2.0) / 14.0, 0.0, 1.0))

    sub_x = _parabolic_subpixel_offset(corr[py, :], px)
    sub_y = _parabolic_subpixel_offset(corr[:, px], py)
    dx = float(px if px <= w // 2 else px - w) + sub_x
    dy = float(py if py <= h // 2 else py - h) + sub_y
    return (
        dx if math.isfinite(dx) else 0.0,
        dy if math.isfinite(dy) else 0.0,
        conf if math.isfinite(conf) else 0.0,
    )


# ---------------------------------------------------------------------------
# Stage 1: Pure-NumPy 4-DoF Log-Polar FFT Camera Estimator & Per-Shot BG
# ---------------------------------------------------------------------------


def _highpass_emphasis(h: int, w: int) -> np.ndarray:
    """Cosine-squared high-pass filter suppressing DC/edge leakage in FFT magnitude."""
    yy = np.linspace(-0.5, 0.5, h, dtype=np.float32)[:, None]
    xx = np.linspace(-0.5, 0.5, w, dtype=np.float32)[None, :]
    x_term = np.cos(math.pi * xx) * np.cos(math.pi * yy)
    hp = (1.0 - x_term) * (2.0 - x_term)
    return np.clip(hp, 0.0, 1.0).astype(np.float32)


def _log_polar_transform(mag: np.ndarray, n_angles: int = 180, n_radii: int = 64) -> Tuple[np.ndarray, float]:
    """Resample centered FFT magnitude spectrum onto `(n_angles, n_radii)` log-polar grid.

    Covers `[0, pi)` (sufficient for real-image symmetric FFT magnitude, giving
    `180 / n_angles` deg/px resolution). Returns `(grid, log_base_step)`.
    """
    h, w = mag.shape[:2]
    cy = 0.5 * (h - 1)
    cx = 0.5 * (w - 1)
    r_min = max(2.0, 0.04 * min(h, w))
    r_max = max(r_min + 2.0, 0.46 * min(h, w))
    log_r = np.linspace(math.log(r_min), math.log(r_max), n_radii, dtype=np.float32)
    radii = np.exp(log_r)[None, :]  # 1 x n_radii
    angles = np.linspace(0.0, math.pi, n_angles, endpoint=False, dtype=np.float32)[:, None]

    xs = cx + radii * np.cos(angles)
    ys = cy + radii * np.sin(angles)
    grid = _bilinear_sample(mag, ys, xs)
    log_step = float((math.log(r_max) - math.log(r_min)) / max(1, n_radii - 1))
    return grid, log_step


def estimate_camera_4dof_logpolar(
    frame_a: np.ndarray,
    frame_b: np.ndarray,
    max_dim: int = 160,
) -> Dict[str, float]:
    """Pure-NumPy 4-DoF camera estimator `(dx_px, dy_px, zoom_scale, log_zoom, rot_deg, conf)`.

    Uses translation-invariant FFT magnitude in Log-Polar coordinates to recover
    rotation and isotropic scale, then applies inverse similarity warp to `frame_b`
    and recovers sub-pixel translation `(dx_px, dy_px)`.
    """
    la_full = _to_luma(frame_a)
    lb_full = _to_luma(frame_b)
    if la_full.shape != lb_full.shape or la_full.size == 0:
        return {
            "dx_px": 0.0, "dy_px": 0.0, "zoom_scale": 1.0, "log_zoom": 0.0,
            "rot_deg": 0.0, "persp_norm": 0.0, "inlier_ratio": 0.0, "reproj_err": 99.0, "conf": 0.0,
        }

    h, w = la_full.shape[:2]
    ds = min(1.0, float(max_dim) / float(max(h, w, 1)))
    if ds < 0.999:
        nh = max(24, int(round(h * ds)))
        nw = max(24, int(round(w * ds)))
        la = np.asarray(Image.fromarray((la_full * 255).astype(np.uint8)).resize((nw, nh), Image.BILINEAR), dtype=np.float32) / 255.0
        lb = np.asarray(Image.fromarray((lb_full * 255).astype(np.uint8)).resize((nw, nh), Image.BILINEAR), dtype=np.float32) / 255.0
    else:
        nh, nw = h, w
        la, lb = la_full, lb_full

    if float(np.std(la)) < 1e-4 or float(np.std(lb)) < 1e-4:
        return {
            "dx_px": 0.0, "dy_px": 0.0, "zoom_scale": 1.0, "log_zoom": 0.0,
            "rot_deg": 0.0, "persp_norm": 0.0, "inlier_ratio": 0.0, "reproj_err": 99.0, "conf": 0.0,
        }

    # Square padded/cropped spectrum for isotropic radial frequency scaling
    s_dim = min(nh, nw)
    y_off = (nh - s_dim) // 2
    x_off = (nw - s_dim) // 2
    sa = la[y_off : y_off + s_dim, x_off : x_off + s_dim]
    sb = lb[y_off : y_off + s_dim, x_off : x_off + s_dim]

    win_s = (np.hanning(s_dim)[:, None] * np.hanning(s_dim)[None, :]).astype(np.float32)
    hp = _highpass_emphasis(s_dim, s_dim)
    ma = np.log1p(np.abs(np.fft.fftshift(np.fft.fft2((sa - sa.mean()) * win_s)))) * hp
    mb = np.log1p(np.abs(np.fft.fftshift(np.fft.fft2((sb - sb.mean()) * win_s)))) * hp

    n_ang, n_rad = 180, 64
    lpa, log_step = _log_polar_transform(ma, n_angles=n_ang, n_radii=n_rad)
    lpb, _ = _log_polar_transform(mb, n_angles=n_ang, n_radii=n_rad)

    d_rad, d_ang, lp_conf = _phase_corr_2d(lpa, lpb)
    # In FFT domain: spatial scale s scales frequency by 1/s => log(r_b) = log(r_a) - log(s)
    # Therefore d_rad = -log(s) / log_step => log_zoom = -d_rad * log_step
    if lp_conf >= 0.12:
        log_zoom = float(np.clip(-d_rad * log_step, -0.5, 0.5))
        zoom_scale = float(math.exp(log_zoom))
        rot_deg = float(d_ang * (180.0 / float(n_ang)))
        if rot_deg > 90.0:
            rot_deg -= 180.0
        elif rot_deg < -90.0:
            rot_deg += 180.0
    else:
        log_zoom = 0.0
        zoom_scale = 1.0
        rot_deg = 0.0

    # Inverse-warp lb by (-rot_deg, 1/zoom_scale) around center to isolate pure translation
    if abs(rot_deg) > 0.25 or abs(log_zoom) > 0.005:
        yy, xx = np.mgrid[0:nh, 0:nw].astype(np.float32)
        cy, cx = 0.5 * (nh - 1), 0.5 * (nw - 1)
        dx_g = xx - cx
        dy_g = yy - cy
        rad_ang = math.radians(rot_deg)
        ca, sa_r = math.cos(rad_ang), math.sin(rad_ang)
        src_x = cx + zoom_scale * (ca * dx_g - sa_r * dy_g)
        src_y = cy + zoom_scale * (sa_r * dx_g + ca * dy_g)
        lb_aligned = _bilinear_sample(lb, src_y, src_x)
    else:
        lb_aligned = lb

    dx_s, dy_s, tr_conf = _phase_corr_2d(la, lb_aligned)
    inv_ds = 1.0 / max(ds, _EPS)
    dx_px = float(dx_s * inv_ds)
    dy_px = float(dy_s * inv_ds)
    conf = float(np.clip(max(tr_conf, 0.5 * lp_conf), 0.0, 1.0))

    return {
        "dx_px": round(dx_px, 4),
        "dy_px": round(dy_px, 4),
        "zoom_scale": round(zoom_scale, 6),
        "log_zoom": round(log_zoom, 6),
        "rot_deg": round(rot_deg, 4),
        "persp_norm": 0.0,
        "inlier_ratio": round(conf, 4),
        "reproj_err": round(max(0.0, (1.0 - conf) * 4.0), 4),
        "conf": round(conf, 4),
    }


def estimate_per_shot_backgrounds(
    frames: Sequence[np.ndarray],
    cut_mad_thresh: float = 0.28,
) -> Tuple[List[int], List[np.ndarray]]:
    """Partition frames into shots and compute per-shot median RGB background `B_k`.

    Returns `(shot_ids_per_frame, shot_backgrounds_rgb_f32)`.
    """
    n = len(frames)
    if n == 0:
        return [], []
    rgb_list = [_to_float_rgb(f) for f in frames]
    shot_bounds = [0]
    for i in range(1, n):
        mad = float(np.mean(np.abs(rgb_list[i] - rgb_list[i - 1])))
        if mad >= cut_mad_thresh:
            shot_bounds.append(i)
    shot_bounds.append(n)

    shot_ids = [0] * n
    bgs: List[np.ndarray] = []
    for s_idx in range(len(shot_bounds) - 1):
        a, b = shot_bounds[s_idx], shot_bounds[s_idx + 1]
        for k in range(a, b):
            shot_ids[k] = s_idx
        sample_idx = np.linspace(a, b - 1, min(b - a, 15), dtype=int)
        stack = np.stack([rgb_list[k] for k in sample_idx], axis=0)
        bgs.append(np.median(stack, axis=0).astype(np.float32))
    return shot_ids, bgs


# ---------------------------------------------------------------------------
# Stage 2: Pure-NumPy Hungarian Algorithm + 6-State Kalman Multi-Object Tracker
# ---------------------------------------------------------------------------


def hungarian_min_cost(cost_matrix: np.ndarray) -> List[Tuple[int, int]]:
    """Exact O(N^3) Hungarian (Munkres / Jonker-Volgenant potential) assignment.

    Handles arbitrary rectangular matrices `(R, C)` with finite non-negative or
    signed costs. Pure NumPy — zero SciPy dependency.
    """
    C = np.asarray(cost_matrix, dtype=np.float64)
    if C.ndim != 2 or C.size == 0:
        return []
    n_rows, n_cols = C.shape
    transposed = False
    if n_rows > n_cols:
        C = C.T
        n_rows, n_cols = C.shape
        transposed = True

    C = np.nan_to_num(C, nan=1e6, posinf=1e6, neginf=-1e6)
    u = np.zeros(n_rows + 1, dtype=np.float64)
    v = np.zeros(n_cols + 1, dtype=np.float64)
    p = np.zeros(n_cols + 1, dtype=np.int32)
    way = np.zeros(n_cols + 1, dtype=np.int32)

    for i in range(1, n_rows + 1):
        p[0] = i
        j0 = 0
        minv = np.full(n_cols + 1, np.inf, dtype=np.float64)
        used = np.zeros(n_cols + 1, dtype=bool)
        while True:
            used[j0] = True
            i0 = int(p[j0])
            delta = np.inf
            j1 = 0
            row_cost = C[i0 - 1]
            for j in range(1, n_cols + 1):
                if not used[j]:
                    cur = row_cost[j - 1] - u[i0] - v[j]
                    if cur < minv[j]:
                        minv[j] = cur
                        way[j] = j0
                    if minv[j] < delta:
                        delta = minv[j]
                        j1 = j
            for j in range(n_cols + 1):
                if used[j]:
                    u[p[j]] += delta
                    v[j] -= delta
                else:
                    minv[j] -= delta
            j0 = j1
            if p[j0] == 0:
                break
        while True:
            j1 = int(way[j0])
            p[j0] = p[j1]
            j0 = j1
            if j0 == 0:
                break

    pairs: List[Tuple[int, int]] = []
    for j in range(1, n_cols + 1):
        if p[j] > 0:
            r_idx, c_idx = int(p[j] - 1), int(j - 1)
            pairs.append((c_idx, r_idx) if transposed else (r_idx, c_idx))
    pairs.sort()
    return pairs


class KalmanTrack6D:
    """6-state Constant-Velocity Kalman Filter `[cx, cy, vx, vy, log_s, rot_deg]`."""

    def __init__(self, cx: float, cy: float, log_s: float = 0.0, rot_deg: float = 0.0) -> None:
        self.x = np.array([cx, cy, 0.0, 0.0, log_s, rot_deg], dtype=np.float64)
        self.P = np.diag([16.0, 16.0, 100.0, 100.0, 0.25, 25.0]).astype(np.float64)
        self.H = np.array(
            [
                [1.0, 0.0, 0.0, 0.0, 0.0, 0.0],
                [0.0, 1.0, 0.0, 0.0, 0.0, 0.0],
                [0.0, 0.0, 0.0, 0.0, 1.0, 0.0],
                [0.0, 0.0, 0.0, 0.0, 0.0, 1.0],
            ],
            dtype=np.float64,
        )
        self.Q = np.diag([2.0, 2.0, 12.0, 12.0, 0.02, 2.0]).astype(np.float64)
        self.R = np.diag([4.0, 4.0, 0.04, 4.0]).astype(np.float64)

    def predict(self, dt: float = 1.0) -> np.ndarray:
        F = np.eye(6, dtype=np.float64)
        F[0, 2] = dt
        F[1, 3] = dt
        self.x = F @ self.x
        self.P = F @ self.P @ F.T + self.Q
        return self.x.copy()

    def update(self, cx: float, cy: float, log_s: float, rot_deg: float) -> np.ndarray:
        z = np.array([cx, cy, log_s, rot_deg], dtype=np.float64)
        # Unwrap measured angle relative to predicted state to avoid 180/360 jumps
        z[3] = self.x[5] + ((z[3] - self.x[5] + 180.0) % 360.0 - 180.0)
        y = z - (self.H @ self.x)
        S = self.H @ self.P @ self.H.T + self.R
        K = self.P @ self.H.T @ np.linalg.inv(S)
        self.x = self.x + K @ y
        I_KH = np.eye(6, dtype=np.float64) - K @ self.H
        # Joseph-form update guarantees symmetry & positive semi-definiteness
        self.P = I_KH @ self.P @ I_KH.T + K @ self.R @ K.T
        return self.x.copy()


# ---------------------------------------------------------------------------
# Stage 3: Sub-Pixel 5-DoF Per-Object State Extraction
# ---------------------------------------------------------------------------


@dataclass
class ObjectObs5D:
    frame_idx: int
    t_sec: float
    px: float
    py: float
    w: float
    h: float
    area: float
    scale_x: float
    scale_y: float
    scale: float
    rot_deg: float
    opacity: float
    bbox: Tuple[int, int, int, int]  # (x0, y0, x1, y1) pixel coords
    appearance: np.ndarray = field(default_factory=lambda: np.zeros(16, dtype=np.float32))


def extract_object_5dof(
    frame_rgb: np.ndarray,
    bg_rgb: np.ndarray,
    mask_bool: np.ndarray,
    frame_idx: int,
    t_sec: float,
    cam_offset_x: float = 0.0,
    cam_offset_y: float = 0.0,
) -> Optional[ObjectObs5D]:
    """Extract sub-pixel `(px, py, scale_x, scale_y, scale, rot_deg, opacity)` from mask."""
    frame_rgb = _to_float_rgb(frame_rgb)
    bg_rgb = _to_float_rgb(bg_rgb)
    h_img, w_img = frame_rgb.shape[:2]
    ys, xs = np.nonzero(mask_bool)
    if ys.size < 4:
        return None

    diff_map = np.mean(np.abs(frame_rgb - bg_rgb), axis=2)
    weights = np.maximum(diff_map[ys, xs].astype(np.float64), 1e-4)
    w_sum = float(np.sum(weights))
    if w_sum <= _EPS:
        return None

    cx_px = float(np.sum(xs * weights) / w_sum)
    cy_px = float(np.sum(ys * weights) / w_sum)

    # KINE Y-up centered coords, compensated by cumulative camera pan
    px = (cx_px - 0.5 * w_img) - cam_offset_x
    py = (0.5 * h_img - cy_px) - cam_offset_y

    # Second-moment inertia tensor (weighted)
    dx = xs.astype(np.float64) - cx_px
    dy = -(ys.astype(np.float64) - cy_px)  # Y-up for consistent CCW angle
    mu20 = float(np.sum(weights * dx * dx) / w_sum)
    mu02 = float(np.sum(weights * dy * dy) / w_sum)
    mu11 = float(np.sum(weights * dx * dy) / w_sum)

    tr = mu20 + mu02
    disc = math.sqrt(max(0.0, (mu20 - mu02) ** 2 + 4.0 * mu11 * mu11))
    lam1 = max(1e-4, 0.5 * (tr + disc))
    lam2 = max(1e-4, 0.5 * (tr - disc))
    # Equivalent semi-axes (for uniform ellipse, semi-axis = 2 * sqrt(lambda))
    scale_x = 2.0 * math.sqrt(lam1)
    scale_y = 2.0 * math.sqrt(lam2)
    scale_geom = math.sqrt(max(1e-6, scale_x * scale_y))

    # Principal orientation in degrees ([-90, 90]) — only meaningful if anisotropic
    aniso = (lam1 - lam2) / max(lam1 + lam2, _EPS)
    rot_deg = math.degrees(0.5 * math.atan2(2.0 * mu11, mu20 - mu02)) if aniso >= 0.05 else 0.0

    x0, x1 = int(xs.min()), int(xs.max()) + 1
    y0, y1 = int(ys.min()), int(ys.max()) + 1
    roi_energy = float(np.mean(diff_map[ys, xs]))
    frame_u8 = (np.clip(frame_rgb, 0.0, 1.0) * 255.0).astype(np.uint8)
    app = extract_appearance_descriptor(frame_u8, float(cx_px), float(cy_px), float(max(1, x1 - x0)), float(max(1, y1 - y0)))

    return ObjectObs5D(
        frame_idx=frame_idx,
        t_sec=float(t_sec),
        px=float(px),
        py=float(py),
        w=float(x1 - x0),
        h=float(y1 - y0),
        area=float(ys.size),
        scale_x=float(scale_x),
        scale_y=float(scale_y),
        scale=float(scale_geom),
        rot_deg=float(rot_deg),
        opacity=float(roi_energy),  # normalized across track lifetime after tracking
        bbox=(x0, y0, x1, y1),
        appearance=np.asarray(app, dtype=np.float32),
    )


def _bbox_iou(a: Tuple[int, int, int, int], b: Tuple[int, int, int, int]) -> float:
    ix0 = max(a[0], b[0])
    iy0 = max(a[1], b[1])
    ix1 = min(a[2], b[2])
    iy1 = min(a[3], b[3])
    iw = max(0, ix1 - ix0)
    ih = max(0, iy1 - iy0)
    inter = float(iw * ih)
    if inter <= 0.0:
        return 0.0
    area_a = float(max(1, (a[2] - a[0]) * (a[3] - a[1])))
    area_b = float(max(1, (b[2] - b[0]) * (b[3] - b[1])))
    return inter / max(_EPS, area_a + area_b - inter)


def _cosine_dist(a: np.ndarray, b: np.ndarray) -> float:
    na = float(np.linalg.norm(a))
    nb = float(np.linalg.norm(b))
    if na < _EPS or nb < _EPS:
        return 0.5
    cos = float(np.dot(a, b) / (na * nb))
    return float(max(0.0, min(1.0, 1.0 - cos)))


@dataclass
class TrackedObject5D:
    track_id: str
    kalman: KalmanTrack6D
    observations: List[ObjectObs5D] = field(default_factory=list)
    missed_frames: int = 0
    active: bool = True

    def finalize_normalized_channels(self) -> None:
        """Unwrap rotation, normalize scale relative to initial frame, and normalize opacity."""
        if not self.observations:
            return
        # Normalize scale to initial observation so scale starts at 1.0
        s0 = max(1e-3, self.observations[0].scale)
        sx0 = max(1e-3, self.observations[0].scale_x)
        sy0 = max(1e-3, self.observations[0].scale_y)
        max_op = max(1e-3, max(o.opacity for o in self.observations))

        # Unwrap rotation (period 180° for PCA principal axis, continuous across frames)
        raw_rads = np.deg2rad([o.rot_deg * 2.0 for o in self.observations])
        unwrapped_deg = np.rad2deg(np.unwrap(raw_rads)) * 0.5

        for idx, o in enumerate(self.observations):
            o.scale = float(o.scale / s0)
            o.scale_x = float(o.scale_x / sx0)
            o.scale_y = float(o.scale_y / sy0)
            o.rot_deg = float(unwrapped_deg[idx])
            o.opacity = float(np.clip(o.opacity / max_op, 0.0, 1.0))


class MultiObjectTracker:
    """Kalman + Hungarian + Appearance multi-object tracker with occlusion grace buffer."""

    def __init__(self, frame_diag: float = 400.0, max_age: int = 5, gate_cost: float = 0.85) -> None:
        self.frame_diag = max(32.0, float(frame_diag))
        self.max_age = max(1, int(max_age))
        self.gate_cost = float(gate_cost)
        self.tracks: List[TrackedObject5D] = []
        self._next_id = 1

    def step(self, detections: Sequence[ObjectObs5D]) -> None:
        active = [t for t in self.tracks if t.active]
        preds = [t.kalman.predict(1.0) for t in active]

        matched_t = set()
        matched_d = set()
        if active and detections:
            cost = np.full((len(active), len(detections)), 1e3, dtype=np.float64)
            for i, tr in enumerate(active):
                px_p, py_p = float(preds[i][0]), float(preds[i][1])
                last_obs = tr.observations[-1]
                for j, det in enumerate(detections):
                    dist_n = math.hypot(det.px - px_p, det.py - py_p) / (0.35 * self.frame_diag)
                    iou_d = 1.0 - _bbox_iou(last_obs.bbox, det.bbox)
                    app_d = _cosine_dist(last_obs.appearance, det.appearance)
                    c_val = 0.50 * min(2.0, dist_n) + 0.25 * iou_d + 0.25 * app_d
                    cost[i, j] = c_val

            for i, j in hungarian_min_cost(cost):
                if cost[i, j] <= self.gate_cost:
                    det = detections[j]
                    tr = active[i]
                    tr.kalman.update(det.px, det.py, math.log(max(1e-3, det.scale)), det.rot_deg)
                    tr.observations.append(det)
                    tr.missed_frames = 0
                    matched_t.add(i)
                    matched_d.add(j)

        for i, tr in enumerate(active):
            if i not in matched_t:
                tr.missed_frames += 1
                if tr.missed_frames > self.max_age:
                    tr.active = False

        for j, det in enumerate(detections):
            if j not in matched_d:
                kf = KalmanTrack6D(det.px, det.py, math.log(max(1e-3, det.scale)), det.rot_deg)
                self.tracks.append(
                    TrackedObject5D(
                        track_id=f"obj_{self._next_id:02d}",
                        kalman=kf,
                        observations=[det],
                    )
                )
                self._next_id += 1

    def finalize(self, min_frames: int = 3) -> List[TrackedObject5D]:
        out = [t for t in self.tracks if len(t.observations) >= min_frames]
        for t in out:
            t.finalize_normalized_channels()
        out.sort(key=lambda t: -max(o.area for o in t.observations))
        return out


# ---------------------------------------------------------------------------
# Stage 4: Savitzky-Golay Denoising & 4-Rule Keyframe Change-Point Splitting
# ---------------------------------------------------------------------------


def savitzky_golay_1d(
    y: Sequence[float],
    dt: float = 1.0 / 30.0,
    window: int = 5,
    polyorder: int = 3,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Pure-NumPy Vandermonde Savitzky-Golay smoother + analytic 1st/2nd derivatives.

    Preserves sharp velocity impulses without Gaussian peak attenuation.
    Returns `(y_smooth, vel, acc)`.
    """
    arr = np.asarray(y, dtype=np.float64)
    arr = np.nan_to_num(arr, nan=0.0, posinf=0.0, neginf=0.0)
    n = int(arr.shape[0])
    dt_s = max(_EPS, float(dt))
    if n < 3:
        vel = np.gradient(arr, dt_s) if n >= 2 else np.zeros_like(arr)
        return arr.copy(), vel, np.zeros_like(arr)

    w = int(window)
    if w % 2 == 0:
        w += 1
    w = max(3, min(w, n if n % 2 == 1 else n - 1))
    deg = min(int(polyorder), w - 1)
    half = w // 2

    # Build exact Vandermonde pseudoinverse for centered window [-half..+half]
    t_rel = np.arange(-half, half + 1, dtype=np.float64) * dt_s
    V = np.vander(t_rel, N=deg + 1, increasing=True)
    pinv = np.linalg.pinv(V)
    c0 = pinv[0]
    c1 = pinv[1] if deg >= 1 else np.zeros(w)
    c2 = (2.0 * pinv[2]) if deg >= 2 else np.zeros(w)

    # Edge-reflect padding
    pad = np.pad(arr, (half, half), mode="edge")
    y_s = np.empty(n, dtype=np.float64)
    v_s = np.empty(n, dtype=np.float64)
    a_s = np.empty(n, dtype=np.float64)
    for i in range(n):
        seg = pad[i : i + w]
        y_s[i] = float(np.dot(c0, seg))
        v_s[i] = float(np.dot(c1, seg))
        a_s[i] = float(np.dot(c2, seg))
    return y_s, v_s, a_s


def segment_keyframes_1d(
    times: Sequence[float],
    values: Sequence[float],
    min_seg_frames: int = 3,
    min_delta: float = 1e-3,
) -> List[Tuple[int, int, str]]:
    """Split a 1D trajectory into atomic motion segments `(i0, i1, reason)`.

    Detects 4 physical keyframe transitions:
      1. Motion Onset (exiting rest plateau)
      2. Hold / Plateau Entry (entering rest plateau >= 2 frames)
      3. Sign Reversal (`v[i-1] * v[i] < 0`)
      4. Impulse Kick (strong acceleration/jerk re-impulse peak)
    Returns only active motion segments (hold plateaus are excluded).
    """
    n = len(values)
    if n < 2:
        return []
    ts = np.asarray(times, dtype=np.float64)
    dt = float(np.median(np.diff(ts))) if n >= 2 else (1.0 / 30.0)
    dt = max(_EPS, dt)

    y_s, v_s, a_s = savitzky_golay_1d(values, dt=dt, window=5, polyorder=3)
    span = float(np.ptp(y_s))
    if span < min_delta:
        return []

    v_abs = np.abs(v_s)
    v_peak = float(np.max(v_abs))
    if v_peak <= _EPS:
        return []
    total_dur = max(dt, float(ts[-1] - ts[0]))
    v_rest_thresh = max(0.06 * v_peak, 0.25 * min_delta / max(0.25, total_dur))

    # 1) Identify active vs rest frames
    is_moving = v_abs >= v_rest_thresh
    # Bridge single-frame dips inside continuous motion
    for i in range(1, n - 1):
        if not is_moving[i] and is_moving[i - 1] and is_moving[i + 1]:
            is_moving[i] = True

    # Collect raw split indices
    splits = {0, n - 1}
    for i in range(1, n - 1):
        # Motion onset or hold entry
        if is_moving[i] != is_moving[i - 1]:
            splits.add(i)
        # Sign reversal (only where velocity is non-trivial)
        if v_s[i - 1] * v_s[i] < 0.0 and max(v_abs[i - 1], v_abs[i]) >= 0.12 * v_peak:
            splits.add(i)

    # Impulse kick detection via local peaks in |a(t)| above 2.5x median |a|
    a_abs = np.abs(a_s)
    a_med = float(np.median(a_abs)) + _EPS
    a_peak = float(np.max(a_abs))
    if a_peak > 3.0 * a_med:
        kick_thresh = max(0.55 * a_peak, 3.0 * a_med)
        for i in range(2, n - 2):
            if is_moving[i] and a_abs[i] >= kick_thresh and a_abs[i] >= a_abs[i - 1] and a_abs[i] >= a_abs[i + 1]:
                # Only split if velocity is re-accelerating after slowing down
                if v_abs[i - 1] < 0.35 * v_peak and v_abs[i + 1] > v_abs[i - 1] * 1.4:
                    splits.add(i)

    ordered = sorted(splits)
    # Merge overly tiny adjacent split points
    merged = [ordered[0]]
    for idx in ordered[1:]:
        if idx - merged[-1] >= min_seg_frames or idx == n - 1:
            merged.append(idx)

    segments: List[Tuple[int, int, str]] = []
    for k in range(len(merged) - 1):
        i0, i1 = merged[k], merged[k + 1]
        if i1 - i0 < 2:
            continue
        seg_delta = abs(float(values[i1]) - float(values[i0]))
        seg_ptp = float(np.ptp(values[i0 : i1 + 1]))
        if max(seg_delta, seg_ptp) < min_delta:
            continue
        # Skip pure rest plateaus
        if float(np.mean(v_abs[i0 : i1 + 1])) < 0.5 * v_rest_thresh:
            continue
        reason = "motion_segment"
        if v_s[i0] * v_s[min(n - 1, i0 + 1)] < 0:
            reason = "sign_reversal"
        elif i0 > 0 and not is_moving[i0 - 1]:
            reason = "motion_onset"
        segments.append((i0, i1, reason))

    # Fallback: if signal clearly moved overall but thresholding filtered all sub-segments
    if not segments and abs(float(values[-1]) - float(values[0])) >= min_delta:
        segments.append((0, n - 1, "single_span"))
    return segments


# ---------------------------------------------------------------------------
# Stage 5: Exact Speed-Graph & 4-Axis Curve Inversion + Impulse Sharpness Audit
# ---------------------------------------------------------------------------



def _canonical_am_speed_profile(preset: str, taus: np.ndarray) -> np.ndarray:
    """Evaluate normalized unit-mean analytical speed profile for canonical AM presets."""
    from ..curves import CURVE_PRESETS, eval_curve

    spec = CURVE_PRESETS.get(preset)
    if spec is None:
        return np.ones_like(taus, dtype=np.float64)
    vals = np.array([abs(eval_curve(spec, float(t)).v) for t in taus], dtype=np.float64)
    m = float(np.mean(vals))
    return vals / max(m, _EPS)


def classify_am_curve_preset(
    tau: np.ndarray,
    speed_u: np.ndarray,
    gamma: float,
    init_ratio: float,
    peak_at: float,
    overshoot_amp: float,
    u_obs: Optional[np.ndarray] = None,
) -> Tuple[str, float]:
    """Match an inverted trajectory to the closest Alight-Motion-calibrated semantic preset
    using noise-robust joint displacement + normalized speed-profile L2 matching.

    Returns `(am_preset, rmse)` where `am_preset` is one of:
    `~am_main`, `~am_entry`, `~am_exit`, `~am_ui`, `~linear`, `~elastic`, `~step_beat`.
    """
    from ..curves import CURVE_PRESETS, eval_curve

    if overshoot_amp >= 0.04:
        return ("~elastic", 0.0)

    # Normalize observed speed profile to unit mean
    obs_norm = speed_u / max(float(np.mean(speed_u)), _EPS)
    candidates = ("am_main", "am_entry", "am_exit", "am_ui", "linear")
    best_name = "am_main"
    best_rmse = 1e9
    for cname in candidates:
        prof = _canonical_am_speed_profile(cname, tau)
        v_rmse = float(np.sqrt(np.mean((obs_norm - prof) ** 2)))
        if u_obs is not None:
            spec = CURVE_PRESETS[cname]
            p_ref = np.array([eval_curve(spec, float(t)).p for t in tau], dtype=np.float64)
            p_rmse = float(np.sqrt(np.mean((u_obs - p_ref) ** 2)))
            score = 0.35 * v_rmse + 2.5 * p_rmse
        else:
            score = v_rmse
        # Disambiguate am_entry vs am_main using physical onset velocity ratio
        if cname == "am_entry" and init_ratio < 0.35:
            score += 0.35
        if cname == "am_main" and init_ratio > 0.65:
            score += 0.25
        if cname == "am_exit" and peak_at < 0.48:
            score += 0.35
        if score < best_rmse:
            best_rmse = score
            best_name = cname
    return (f"~{best_name}", round(best_rmse, 4))


def invert_speed_graph_segment(
    times: Sequence[float],
    values: Sequence[float],
) -> Dict[str, Any]:
    """Invert an atomic segment `[t0..t1]` directly into 4-axis KINE curve parameters.

    Returns `{onset, peak_at, sharpness, settle, gamma, peak_speed, mean_speed,
    overshoot_amp, v0, v1, t0, t1, kine_curve, rmse_norm}`.
    """
    ts = np.asarray(times, dtype=np.float64)
    ys = np.asarray(values, dtype=np.float64)
    n = int(ys.shape[0])
    if n < 2:
        return {
            "onset": "steady", "peak_at": 0.5, "sharpness": 0.1, "settle": "stop",
            "gamma": 1.0, "peak_speed": 0.0, "mean_speed": 0.0, "overshoot_amp": 0.0,
            "v0": float(ys[0]) if n else 0.0, "v1": float(ys[-1]) if n else 0.0,
            "t0": float(ts[0]) if n else 0.0, "t1": float(ts[-1]) if n else 0.0,
            "kine_curve": "linear", "rmse_norm": 0.0,
            "am_preset": "~linear", "am_preset_rmse": 0.0,
            "mean_accel": 0.0, "p95_accel": 0.0,
        }

    t0, t1 = float(ts[0]), float(ts[-1])
    dur = max(_EPS, t1 - t0)
    v0, v1 = float(ys[0]), float(ys[-1])
    dv = v1 - v0
    if abs(dv) < _EPS:
        dv = float(np.ptp(ys)) or 1.0

    u = (ys - v0) / dv
    tau = (ts - t0) / dur
    dt_tau = max(_EPS, float(np.median(np.diff(tau))))
    u_s, du_dtau, _ = savitzky_golay_1d(u, dt=dt_tau, window=min(5, n if n % 2 == 1 else max(3, n - 1)), polyorder=min(3, n - 1))
    speed_u = np.abs(du_dtau)

    peak_idx = int(np.argmax(speed_u))
    peak_at = float(np.clip(tau[peak_idx], 0.05, 0.95))
    peak_u = float(speed_u[peak_idx])
    mean_u = float(np.mean(speed_u)) + _EPS
    gamma = float(np.clip(peak_u / mean_u, 1.0, 8.0))

    # Map impulse ratio gamma [1.0 .. 4.5] -> KINE sharpness [0.05 .. 0.95]
    sharpness = float(np.clip((gamma - 1.0) / 3.2, 0.05, 0.95))

    # Onset classification from gamma + initial speed ratio (constant-speed linear -> steady)
    init_ratio = float(speed_u[0] / max(peak_u, _EPS))
    if gamma < 1.25:
        onset = "steady"
    elif init_ratio >= 0.45:
        onset = "snap"
    elif init_ratio <= 0.18 and sharpness >= 0.20:
        onset = "weighted"
    else:
        onset = "steady"

    # Settle classification: overshoot vs glide tail vs stop
    max_u = float(np.max(u_s))
    overshoot_amp = max(0.0, max_u - 1.0)
    tail_ratio = float(speed_u[-1] / max(peak_u, _EPS))
    if overshoot_amp >= 0.04:
        settle = f"overshoot({overshoot_amp:.2f})"
    elif tail_ratio >= 0.06:
        settle = "glide"
    else:
        settle = "stop"

    kine_curve = (
        f"curve(onset={onset}, peak_at={peak_at:.2f}, sharpness={sharpness:.2f}, settle={settle})"
    )
    real_speeds = np.abs(np.diff(ys) / np.maximum(np.diff(ts), _EPS))
    peak_speed = float(np.max(real_speeds)) if real_speeds.size else 0.0
    mean_speed = float(np.mean(real_speeds)) if real_speeds.size else 0.0

    # Normalized smoothness residual between raw u and smoothed u_s
    rmse_norm = float(math.sqrt(float(np.mean((u - u_s) ** 2))))
    am_preset, am_preset_rmse = classify_am_curve_preset(
        tau, speed_u, gamma, init_ratio, peak_at, overshoot_amp, u_obs=u_s
    )
    if real_speeds.size >= 2:
        dt_mid = np.maximum(np.diff(ts)[:-1], _EPS)
        real_acc = np.abs(np.diff(real_speeds)) / dt_mid
        mean_accel = float(np.mean(real_acc))
        p95_accel = float(np.percentile(real_acc, 95))
    else:
        mean_accel = 0.0
        p95_accel = 0.0

    return {
        "onset": onset,
        "peak_at": round(peak_at, 3),
        "sharpness": round(sharpness, 3),
        "settle": settle,
        "gamma": round(gamma, 3),
        "peak_speed": round(peak_speed, 3),
        "mean_speed": round(mean_speed, 3),
        "mean_accel": round(mean_accel, 4),
        "p95_accel": round(p95_accel, 4),
        "overshoot_amp": round(overshoot_amp, 4),
        "v0": round(v0, 3),
        "v1": round(v1, 3),
        "t0": round(t0, 4),
        "t1": round(t1, 4),
        "kine_curve": kine_curve,
        "am_preset": am_preset,
        "am_preset_rmse": am_preset_rmse,
        "rmse_norm": round(rmse_norm, 4),
    }


def extract_multikeyframe_channel(
    times: Sequence[float],
    values: Sequence[float],
    min_delta: float = 1e-3,
) -> List[Dict[str, Any]]:
    """Segment a 1D channel into atomic keyframes and invert each segment's speed graph."""
    segs = segment_keyframes_1d(times, values, min_seg_frames=3, min_delta=min_delta)
    out: List[Dict[str, Any]] = []
    for i0, i1, reason in segs:
        inv = invert_speed_graph_segment(times[i0 : i1 + 1], values[i0 : i1 + 1])
        inv["i0"] = i0
        inv["i1"] = i1
        inv["split_reason"] = reason
        out.append(inv)
    return out


def compare_impulse_sharpness(
    ref_values: Sequence[float],
    cand_values: Sequence[float],
    times: Sequence[float],
    gamma_ratio_thresh: float = 0.58,
    peak_ratio_thresh: float = 0.65,
) -> Dict[str, Any]:
    """Compare speed-graph impulse sharpness (`gamma` & `peak_speed`) of cand vs ref.

    Flags `over_smoothed=True` when candidate motion is significantly more floaty
    than a snappy reference (`ref_gamma >= 1.85` and both ratios drop below thresholds).
    """
    ref_inv = invert_speed_graph_segment(times, ref_values)
    cand_inv = invert_speed_graph_segment(times, cand_values)
    g_ratio = cand_inv["gamma"] / max(ref_inv["gamma"], _EPS)
    p_ratio = cand_inv["peak_speed"] / max(ref_inv["peak_speed"], _EPS)
    over_smoothed = bool(
        ref_inv["gamma"] >= 1.85
        and g_ratio < gamma_ratio_thresh
        and p_ratio < peak_ratio_thresh
    )
    return {
        "over_smoothed": over_smoothed,
        "ref_gamma": ref_inv["gamma"],
        "cand_gamma": cand_inv["gamma"],
        "gamma_ratio": round(g_ratio, 3),
        "ref_peak_speed": ref_inv["peak_speed"],
        "cand_peak_speed": cand_inv["peak_speed"],
        "peak_ratio": round(p_ratio, 3),
        "ref_peak_at": ref_inv["peak_at"],
        "cand_peak_at": cand_inv["peak_at"],
    }




def compare_windowed_impulse_sharpness(
    ref_speeds: Sequence[float],
    cand_speeds: Sequence[float],
    fps: float = 30.0,
    window_s: float = 3.0,
    step_s: float = 1.0,
    min_active_speed: float = 0.5,
    accel_ratio_thresh: float = 0.52,
    p95_accel_ratio_thresh: float = 0.55,
    gamma_ratio_thresh: float = 0.60,
) -> Dict[str, Any]:
    """KINE v8.0 Sliding-Window Impulse & Floaty-Drift Audit.

    Solves the v7.0 global-gamma blind spot where sparse whip-pan spikes inflate
    the 60-second cumulative gamma and mask long floaty `~drift` stretches between
    whip-pans. Audits every sliding window independently on:
      1. Local impulse sharpness ratio (`cand_gamma / ref_gamma`)
      2. Mean acceleration ratio (`cand_mean_accel / ref_mean_accel`)
      3. P95 acceleration ratio (`cand_p95_accel / ref_p95_accel`)
      4. Mid-energy mush fraction (`cand_mid_mush` vs `ref_mid_mush`)
    """
    r_spd = np.nan_to_num(np.asarray(ref_speeds, dtype=np.float64), nan=0.0, posinf=0.0, neginf=0.0)
    c_spd = np.nan_to_num(np.asarray(cand_speeds, dtype=np.float64), nan=0.0, posinf=0.0, neginf=0.0)
    n = int(min(r_spd.shape[0], c_spd.shape[0]))
    fps_f = max(1.0, float(fps))
    if n < 6:
        return {
            "over_smoothed": False,
            "active_windows": 0,
            "flagged_windows": 0,
            "floaty_window_frac": 0.0,
            "worst_window": None,
            "windows": [],
        }

    r_spd = np.abs(r_spd[:n])
    c_spd = np.abs(c_spd[:n])
    r_acc = np.abs(np.diff(r_spd)) * fps_f
    c_acc = np.abs(np.diff(c_spd)) * fps_f

    win_n = max(6, min(n, int(round(window_s * fps_f))))
    step_n = max(1, int(round(step_s * fps_f)))

    # Reference scale for mid-energy mush band [0.15 .. 0.45] of ref p95 speed
    ref_p95_global = float(np.percentile(r_spd, 95)) if n > 0 else 1.0
    mush_lo = 0.12 * max(ref_p95_global, _EPS)
    mush_hi = 0.45 * max(ref_p95_global, _EPS)

    windows: List[Dict[str, Any]] = []
    flagged_list: List[Dict[str, Any]] = []
    active_count = 0

    starts = list(range(0, max(1, n - win_n + 1), step_n))
    if starts[-1] + win_n < n:
        starts.append(n - win_n)

    for s_idx in starts:
        e_idx = min(n, s_idx + win_n)
        rw = r_spd[s_idx:e_idx]
        cw = c_spd[s_idx:e_idx]
        raw_acc_r = r_acc[s_idx : max(s_idx + 1, e_idx - 1)]
        raw_acc_c = c_acc[s_idx : max(s_idx + 1, e_idx - 1)]

        r_mean = float(np.mean(rw))
        if r_mean < min_active_speed:
            continue
        active_count += 1

        r_peak = float(np.max(rw))
        c_mean = float(np.mean(cw))
        c_peak = float(np.max(cw))
        r_gamma = float(np.clip(r_peak / max(r_mean, _EPS), 1.0, 12.0))
        c_gamma = float(np.clip(c_peak / max(c_mean, _EPS), 1.0, 12.0))
        g_ratio = c_gamma / max(r_gamma, _EPS)

        r_ma = float(np.mean(raw_acc_r))
        c_ma = float(np.mean(raw_acc_c))
        ma_ratio = c_ma / max(r_ma, _EPS)

        r_p95a = float(np.percentile(raw_acc_r, 95))
        c_p95a = float(np.percentile(raw_acc_c, 95))
        p95a_ratio = c_p95a / max(r_p95a, _EPS)

        r_mush = float(np.mean((rw >= mush_lo) & (rw <= mush_hi)))
        c_mush = float(np.mean((cw >= mush_lo) & (cw <= mush_hi)))
        mush_excess = c_mush - r_mush

        # A window is over-smoothed / floaty if REF has real impulse (r_gamma >= 1.65)
        # AND candidate's acceleration energy collapses OR gamma drops with elevated mid-mush.
        is_floaty = bool(
            r_gamma >= 1.65
            and (
                (ma_ratio < accel_ratio_thresh and p95a_ratio < p95_accel_ratio_thresh)
                or (g_ratio < gamma_ratio_thresh and mush_excess >= 0.10)
                or (g_ratio < gamma_ratio_thresh * 0.85 and p95a_ratio < 0.65)
            )
        )
        # Severity score in [0..1]
        deficit = max(0.0, 1.0 - min(g_ratio, ma_ratio, p95a_ratio))
        w_rec = {
            "t_start_s": round(s_idx / fps_f, 3),
            "t_end_s": round((e_idx - 1) / fps_f, 3),
            "frame_mid": int((s_idx + e_idx) // 2),
            "ref_gamma": round(r_gamma, 3),
            "cand_gamma": round(c_gamma, 3),
            "gamma_ratio": round(g_ratio, 3),
            "mean_accel_ratio": round(ma_ratio, 3),
            "p95_accel_ratio": round(p95a_ratio, 3),
            "ref_mid_mush": round(r_mush, 3),
            "cand_mid_mush": round(c_mush, 3),
            "over_smoothed": is_floaty,
            "deficit": round(deficit, 3),
        }
        windows.append(w_rec)
        if is_floaty:
            flagged_list.append(w_rec)

    floaty_frac = float(len(flagged_list)) / float(max(1, active_count))
    worst = max(flagged_list, key=lambda x: x["deficit"]) if flagged_list else None
    return {
        "over_smoothed": bool(len(flagged_list) >= 1),
        "active_windows": active_count,
        "flagged_windows": len(flagged_list),
        "floaty_window_frac": round(floaty_frac, 4),
        "worst_window": worst,
        "windows": windows,
    }


def compute_channel_rhythm_stats(segments: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """Summarize segment pacing & AM-family curve distribution for `.ktp` diagnostics."""
    if not segments:
        return {
            "segment_count": 0,
            "median_seg_dur_s": 0.0,
            "min_seg_dur_s": 0.0,
            "max_seg_dur_s": 0.0,
            "short_chop_count": 0,
            "am_preset_counts": {},
        }
    durs = [max(0.0, float(s.get("t1", 0.0)) - float(s.get("t0", 0.0))) for s in segments]
    counts: Dict[str, int] = {}
    for s in segments:
        pr = str(s.get("am_preset", "~am_main"))
        counts[pr] = counts.get(pr, 0) + 1
    return {
        "segment_count": len(segments),
        "median_seg_dur_s": round(float(np.median(durs)), 4),
        "min_seg_dur_s": round(float(np.min(durs)), 4),
        "max_seg_dur_s": round(float(np.max(durs)), 4),
        "short_chop_count": int(sum(1 for d in durs if d < 0.60)),
        "am_preset_counts": counts,
    }


# ---------------------------------------------------------------------------
# End-to-End 5-Stage Video Kinematics Extractor
# ---------------------------------------------------------------------------


def _connected_components_masks(fg_bool: np.ndarray, min_area: int = 16) -> List[np.ndarray]:
    """Pure-NumPy 4-connected component labeling returning boolean masks."""
    h, w = fg_bool.shape[:2]
    visited = np.zeros((h, w), dtype=bool)
    masks: List[np.ndarray] = []
    ys, xs = np.nonzero(fg_bool)
    for y_start, x_start in zip(ys.tolist(), xs.tolist()):
        if visited[y_start, x_start]:
            continue
        stack = [(y_start, x_start)]
        visited[y_start, x_start] = True
        pts: List[Tuple[int, int]] = []
        while stack:
            cy, cx = stack.pop()
            pts.append((cy, cx))
            if cy > 0 and fg_bool[cy - 1, cx] and not visited[cy - 1, cx]:
                visited[cy - 1, cx] = True
                stack.append((cy - 1, cx))
            if cy + 1 < h and fg_bool[cy + 1, cx] and not visited[cy + 1, cx]:
                visited[cy + 1, cx] = True
                stack.append((cy + 1, cx))
            if cx > 0 and fg_bool[cy, cx - 1] and not visited[cy, cx - 1]:
                visited[cy, cx - 1] = True
                stack.append((cy, cx - 1))
            if cx + 1 < w and fg_bool[cy, cx + 1] and not visited[cy, cx + 1]:
                visited[cy, cx + 1] = True
                stack.append((cy, cx + 1))
        if len(pts) >= min_area:
            m = np.zeros((h, w), dtype=bool)
            py = [p[0] for p in pts]
            px = [p[1] for p in pts]
            m[py, px] = True
            masks.append(m)
    return masks


def track_video_kinematics(
    frames: Sequence[np.ndarray],
    fps: float = 30.0,
    fg_diff_thresh: float = 0.08,
    min_blob_area: int = 16,
    max_objects: int = 12,
) -> Dict[str, Any]:
    """Run all 5 kinematics stages on a frame sequence and return full structured JSON."""
    n = len(frames)
    if n < 2:
        return {"kine_version": "7.0.0", "fps": fps, "frames": n, "camera": {}, "objects": []}

    rgb_frames = [_to_float_rgb(f) for f in frames]
    h, w = rgb_frames[0].shape[:2]
    times = [float(i) / max(1.0, fps) for i in range(n)]

    # Stage 1: 4-DoF Camera + Per-Shot Backgrounds
    shot_ids, shot_bgs = estimate_per_shot_backgrounds(rgb_frames)
    cam_dx = [0.0]
    cam_dy = [0.0]
    cam_lzoom = [0.0]
    cam_rot = [0.0]
    for i in range(1, n):
        if shot_ids[i] != shot_ids[i - 1]:
            cam_dx.append(0.0)
            cam_dy.append(0.0)
            cam_lzoom.append(0.0)
            cam_rot.append(0.0)
        else:
            c4 = estimate_camera_4dof_logpolar(rgb_frames[i - 1], rgb_frames[i])
            cam_dx.append(c4["dx_px"])
            cam_dy.append(c4["dy_px"])
            cam_lzoom.append(c4["log_zoom"])
            cam_rot.append(c4["rot_deg"])

    cum_cx = np.cumsum(cam_dx).tolist()
    cum_cy = np.cumsum(cam_dy).tolist()
    cum_zoom = np.exp(np.cumsum(cam_lzoom)).tolist()
    cum_rot = np.cumsum(cam_rot).tolist()

    # Stage 2 & 3: Foreground 5-DoF extraction + Kalman/Hungarian Multi-Object Tracking
    tracker = MultiObjectTracker(frame_diag=math.hypot(w, h), max_age=5)
    for i in range(n):
        bg = shot_bgs[shot_ids[i]]
        diff = np.mean(np.abs(rgb_frames[i] - bg), axis=2)
        fg = diff >= fg_diff_thresh
        masks = _connected_components_masks(fg, min_area=min_blob_area)
        dets: List[ObjectObs5D] = []
        for m in masks:
            obs = extract_object_5dof(
                rgb_frames[i], bg, m, i, times[i],
                cam_offset_x=cum_cx[i], cam_offset_y=cum_cy[i],
            )
            if obs is not None:
                dets.append(obs)
        tracker.step(dets)

    tracked = tracker.finalize(min_frames=3)[:max_objects]

    # Stage 4 & 5: Multi-keyframe segmentation & speed-graph inversion
    cam_channels = {
        "px": extract_multikeyframe_channel(times, cum_cx, min_delta=4.0),
        "py": extract_multikeyframe_channel(times, cum_cy, min_delta=4.0),
        "zoom": extract_multikeyframe_channel(times, cum_zoom, min_delta=0.03),
        "rot": extract_multikeyframe_channel(times, cum_rot, min_delta=1.5),
    }

    obj_reports: List[Dict[str, Any]] = []
    for tr in tracked:
        o_times = [o.t_sec for o in tr.observations]
        channels = {
            "px": extract_multikeyframe_channel(o_times, [o.px for o in tr.observations], min_delta=3.0),
            "py": extract_multikeyframe_channel(o_times, [o.py for o in tr.observations], min_delta=3.0),
            "scale": extract_multikeyframe_channel(o_times, [o.scale for o in tr.observations], min_delta=0.06),
            "rot": extract_multikeyframe_channel(o_times, [o.rot_deg for o in tr.observations], min_delta=3.0),
            "opacity": extract_multikeyframe_channel(o_times, [o.opacity for o in tr.observations], min_delta=0.15),
        }
        obj_reports.append(
            {
                "id": tr.track_id,
                "t_in": round(o_times[0], 4),
                "t_out": round(o_times[-1], 4),
                "frame_count": len(tr.observations),
                "channels": channels,
            }
        )

    return {
        "kine_version": "7.0.0",
        "fps": round(fps, 3),
        "frames": n,
        "shot_count": len(shot_bgs),
        "camera": cam_channels,
        "objects": obj_reports,
    }
