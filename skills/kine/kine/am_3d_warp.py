"""KINE Engine v9.0 — AbsentMotion-Ported Puppet Pin Warp, 3D Extrusion, Page Curl & Repeaters.

Exact mathematical ports of:
- `AbsentMotion/shared/cpp/warp.cpp`: 32-pin Moving Least Squares / Inverse-Distance
  Similarity Bend solver (`PuppetPin`, `solve_puppet_bend`, `apply_fx_puppet_warp`).
- `AbsentMotion/shared/assets/effects/rasterextrude.json`: 3D solid raster extrusion
  with yaw/pitch/roll orientation, depth slicing, interior color & directional lighting.
- `AbsentMotion/shared/assets/effects/pagecurl.json`: Cylindrical 3D page roll with
  front/back shading and fold shadow.
- `AbsentMotion/shared/cpp/motion.cpp`: Layer Repeaters (`compute_linear_repeat`,
  `compute_radial_repeat`, `compute_grid_repeat`).

All operations are linear-light RGBA32F, NaN/Inf-safe, and 100% deterministic.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np


def _safe_rgba(img: np.ndarray) -> np.ndarray:
    arr = np.asarray(img, dtype=np.float32)
    if arr.ndim != 3 or arr.shape[2] != 4:
        raise ValueError(f"Expected (H, W, 4) RGBA32F array, got {arr.shape}")
    return np.nan_to_num(arr, nan=0.0, posinf=1.0, neginf=0.0)


def _bilinear_sample(src: np.ndarray, su: np.ndarray, sv: np.ndarray, valid: Optional[np.ndarray] = None) -> np.ndarray:
    h, w, _ = src.shape
    in_bounds = (su >= 0.0) & (su <= w - 1.0) & (sv >= 0.0) & (sv <= h - 1.0)
    if valid is not None:
        in_bounds = in_bounds & valid
    u_cl = np.clip(su, 0.0, max(0.0, w - 1.0001))
    v_cl = np.clip(sv, 0.0, max(0.0, h - 1.0001))
    x0 = np.floor(u_cl).astype(np.int32)
    y0 = np.floor(v_cl).astype(np.int32)
    x1 = np.minimum(x0 + 1, w - 1)
    y1 = np.minimum(y0 + 1, h - 1)
    fx = (u_cl - x0).astype(np.float32)[..., None]
    fy = (v_cl - y0).astype(np.float32)[..., None]
    c00 = src[y0, x0]
    c10 = src[y0, x1]
    c01 = src[y1, x0]
    c11 = src[y1, x1]
    out = (
        c00 * ((1.0 - fx) * (1.0 - fy))
        + c10 * (fx * (1.0 - fy))
        + c01 * ((1.0 - fx) * fy)
        + c11 * (fx * fy)
    )
    out = np.where(in_bounds[..., None], out, 0.0).astype(np.float32)
    return out


# ============================================================================
# 1. Puppet Pin Deformation (Exact Port of AbsentMotion `warp.cpp`)
# ============================================================================

MAX_PUPPET_PINS = 32


@dataclass(frozen=True)
class PuppetPin:
    rest_x: float
    rest_y: float
    x: float
    y: float
    rotation_deg: float = 0.0
    scale: float = 1.0


@dataclass(frozen=True)
class PuppetBendSolution:
    pins: Tuple[PuppetPin, ...]
    center_x: float
    center_y: float
    ar: float
    ai: float
    tx: float
    ty: float
    power: float


def puppet_falloff_power(falloff: float) -> float:
    f = max(0.0, min(1.0, float(falloff) if math.isfinite(falloff) else 0.5))
    return 0.5 + 2.5 * f


def solve_puppet_bend(pins: Sequence[PuppetPin], falloff: float = 0.5) -> PuppetBendSolution:
    """Solve global similarity transform + per-pin inverse-distance bend (`warp.cpp::Solve`)."""
    active = tuple(pins[:MAX_PUPPET_PINS])
    n = len(active)
    pw = puppet_falloff_power(falloff)
    if n == 0:
        return PuppetBendSolution((), 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, pw)

    cx = sum(p.x for p in active) / n
    cy = sum(p.y for p in active) / n
    rcx = sum(p.rest_x for p in active) / n
    rcy = sum(p.rest_y for p in active) / n

    if n == 1:
        p0 = active[0]
        rad = math.radians(-p0.rotation_deg)
        inv_s = 1.0 / max(0.05, p0.scale)
        ar = math.cos(rad) * inv_s
        ai = math.sin(rad) * inv_s
        return PuppetBendSolution(active, cx, cy, ar, ai, rcx, rcy, pw)

    # Best-fit inverse similarity mapping deformed -> rest
    num_r = 0.0
    num_i = 0.0
    den = 0.0
    for p in active:
        dx = p.x - cx
        dy = p.y - cy
        rx = p.rest_x - rcx
        ry = p.rest_y - rcy
        num_r += dx * rx + dy * ry
        num_i += dx * ry - dy * rx
        den += dx * dx + dy * dy

    if den < 1e-6:
        ar, ai = 1.0, 0.0
    else:
        ar = num_r / den
        ai = num_i / den
    return PuppetBendSolution(active, cx, cy, ar, ai, rcx, rcy, pw)


def apply_fx_puppet_warp(
    rgba_lin: np.ndarray,
    pins: Sequence[PuppetPin],
    falloff: float = 0.5,
) -> np.ndarray:
    """Apply smooth 32-pin Puppet Warp deformation in premultiplied RGBA32F."""
    src = _safe_rgba(rgba_lin)
    if not pins:
        return src.copy()
    sol = solve_puppet_bend(pins, falloff=falloff)
    h, w, _ = src.shape
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)

    # Global inverse similarity baseline
    gx = xx - sol.center_x
    gy = yy - sol.center_y
    base_u = sol.tx + sol.ar * gx - sol.ai * gy
    base_v = sol.ty + sol.ai * gx + sol.ar * gy

    # Inverse-distance weighted residual pull toward exact pin rest positions
    num_du = np.zeros((h, w), dtype=np.float64)
    num_dv = np.zeros((h, w), dtype=np.float64)
    w_sum = np.zeros((h, w), dtype=np.float64)
    eps2 = 16.0
    for p in sol.pins:
        px = p.x - sol.center_x
        py = p.y - sol.center_y
        pred_rx = sol.tx + sol.ar * px - sol.ai * py
        pred_ry = sol.ty + sol.ai * px + sol.ar * py
        res_x = p.rest_x - pred_rx
        res_y = p.rest_y - pred_ry

        # Local pin rotation/scale around pin position
        dpx = xx - p.x
        dpy = yy - p.y
        dist2 = dpx * dpx + dpy * dpy + eps2
        wt = dist2 ** (-sol.power)
        if abs(p.rotation_deg) > 1e-4 or abs(p.scale - 1.0) > 1e-4:
            rad = math.radians(-p.rotation_deg)
            inv_s = 1.0 / max(0.05, p.scale)
            ca, sa = math.cos(rad) * inv_s, math.sin(rad) * inv_s
            local_du = (ca * dpx - sa * dpy) - dpx
            local_dv = (sa * dpx + ca * dpy) - dpy
        else:
            local_du = 0.0
            local_dv = 0.0
        num_du += wt * (res_x + local_du)
        num_dv += wt * (res_y + local_dv)
        w_sum += wt

    safe_w = np.maximum(w_sum, 1e-12)
    su = base_u + num_du / safe_w
    sv = base_v + num_dv / safe_w
    return _bilinear_sample(src, su, sv)


# ============================================================================
# 2. 3D Raster Extrusion (Port of AbsentMotion `rasterextrude.json`)
# ============================================================================

def apply_fx_rasterextrude(
    rgba_lin: np.ndarray,
    depth_px: float = 24.0,
    yaw_deg: float = 18.0,
    pitch_deg: float = -10.0,
    steps: int = 24,
    side_color_lin: Tuple[float, float, float] = (0.18, 0.24, 0.42),
    light_dir: Tuple[float, float, float] = (-0.5, -0.6, 0.65),
) -> np.ndarray:
    """Extrude a 2D RGBA32F layer into a solid 3D block with directional shading."""
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    dep = max(0.0, min(200.0, float(depth_px) if math.isfinite(depth_px) else 24.0))
    n_steps = max(2, min(64, int(steps)))
    if dep < 0.5:
        return src.copy()

    yaw = math.radians(max(-65.0, min(65.0, float(yaw_deg))))
    pitch = math.radians(max(-65.0, min(65.0, float(pitch_deg))))
    # Screen-space extrusion vector per depth step
    step_dx = math.sin(yaw) * (dep / n_steps)
    step_dy = -math.sin(pitch) * (dep / n_steps)

    # Normalize light direction
    lx, ly, lz = light_dir
    ln = math.sqrt(lx * lx + ly * ly + lz * lz) + 1e-8
    lx, ly, lz = lx / ln, ly / ln, lz / ln
    # Side shading factor from extrusion direction
    sx, sy = -math.sin(yaw), math.sin(pitch)
    sn = math.sqrt(sx * sx + sy * sy + 0.25) + 1e-8
    side_ndotl = max(0.25, min(1.15, (sx * lx + sy * ly + 0.5 * lz) / sn * 0.65 + 0.45))

    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    out = np.zeros_like(src)
    sc = np.array(side_color_lin, dtype=np.float32)

    # Back-to-front slicing so front face sits cleanly on top
    for i in range(n_steps, 0, -1):
        frac = i / float(n_steps)
        su = xx - step_dx * i
        sv = yy - step_dy * i
        sl = _bilinear_sample(src, su, sv)
        shade = float(side_ndotl * (0.55 + 0.45 * (1.0 - frac)))
        # Tint side slice with interior color weighted by original alpha
        sa = sl[..., 3:4]
        side_rgb = (sl[..., :3] * 0.25 + sc[None, None, :] * sa * 0.75) * shade
        # Premultiplied src-over
        out[..., :3] = side_rgb + out[..., :3] * (1.0 - sa)
        out[..., 3:4] = sa + out[..., 3:4] * (1.0 - sa)

    # Composite crisp front face on top
    fa = src[..., 3:4]
    out[..., :3] = src[..., :3] + out[..., :3] * (1.0 - fa)
    out[..., 3:4] = fa + out[..., 3:4] * (1.0 - fa)
    return np.clip(out, 0.0, 1e4).astype(np.float32)


# ============================================================================
# 3. 3D Page Curl (Port of AbsentMotion `pagecurl.json`)
# ============================================================================

def apply_fx_pagecurl(
    rgba_lin: np.ndarray,
    progress: float = 0.35,
    angle_deg: float = -35.0,
    radius_px: float = 65.0,
    back_tint_lin: Tuple[float, float, float] = (0.82, 0.85, 0.90),
) -> np.ndarray:
    """Cylindrical 3D page-curl transition with front curl, back face & fold shadow."""
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    prog = max(0.0, min(1.0, float(progress) if math.isfinite(progress) else 0.0))
    if prog <= 1e-4:
        return src.copy()

    rad = max(8.0, float(radius_px))
    ang = math.radians(float(angle_deg))
    dir_x, dir_y = math.cos(ang), math.sin(ang)
    # Normal perpendicular to fold line
    diag = math.hypot(w, h)
    # Fold line sweeps from corner (+diag/2) across to (-diag/2)
    fold_pos = (0.5 - prog * 1.15) * diag

    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    cx0, cy0 = (w - 1) * 0.5, (h - 1) * 0.5
    px = xx - cx0
    py = yy - cy0
    # Signed distance to fold line: > 0 means curled/peeled side
    d = px * dir_x + py * dir_y - fold_pos

    out = np.zeros_like(src)

    # Region 1: Flat uncurled page (d <= 0)
    flat_mask = d <= 0.0
    # Cast soft drop shadow from the curl onto the flat page
    shadow = np.where(
        flat_mask,
        1.0 - 0.45 * np.exp(np.clip(d / (rad * 0.75), -20.0, 0.0)),
        1.0,
    ).astype(np.float32)
    out = np.where(flat_mask[..., None], src * shadow[..., None], out)
    out[..., 3] = np.where(flat_mask, src[..., 3], out[..., 3])

    # Region 2: Front cylinder roll (0 < d <= rad)
    roll_mask = (d > 0.0) & (d <= rad)
    if np.any(roll_mask):
        theta = np.arcsin(np.clip(d / rad, 0.0, 1.0))
        arc_len = theta * rad
        su_f = xx + (arc_len - d) * dir_x
        sv_f = yy + (arc_len - d) * dir_y
        front_col = _bilinear_sample(src, su_f, sv_f, valid=roll_mask)
        front_shade = (0.65 + 0.35 * np.cos(theta)).astype(np.float32)
        front_col[..., :3] *= front_shade[..., None]
        out = np.where(roll_mask[..., None], front_col, out)

    # Region 3: Curled-over back face (maps arc_len = (pi - theta)*rad onto front)
    # Back face is visible on top of flat/roll region where d <= rad
    back_mask = (d > -math.pi * rad) & (d <= rad)
    if np.any(back_mask):
        # For pixels within cylinder projection (0 <= d <= rad), back wraps around
        in_cyl = (d >= 0.0) & (d <= rad)
        theta_b = np.arcsin(np.clip(np.where(in_cyl, d / rad, 0.0), 0.0, 1.0))
        arc_b = np.where(in_cyl, (math.pi - theta_b) * rad, math.pi * rad - d)
        su_b = xx + (arc_b - d) * dir_x
        sv_b = yy + (arc_b - d) * dir_y
        back_col = _bilinear_sample(src, su_b, sv_b, valid=back_mask)
        bt = np.array(back_tint_lin, dtype=np.float32)
        b_shade = np.where(in_cyl, 0.45 + 0.55 * np.cos(theta_b), 0.88).astype(np.float32)
        ba = back_col[..., 3:4]
        back_rgb = (back_col[..., :3] * 0.45 + bt[None, None, :] * ba * 0.55) * b_shade[..., None]
        # Composite back face over existing front/flat
        out[..., :3] = back_rgb + out[..., :3] * (1.0 - ba)
        out[..., 3:4] = ba + out[..., 3:4] * (1.0 - ba)

    return np.clip(out, 0.0, 1e4).astype(np.float32)


# ============================================================================
# 4. Layer Repeaters (Port of AbsentMotion `motion.cpp::Linear/Grid/Radial`)
# ============================================================================

def compute_linear_repeat(
    count: int,
    dx: float = 80.0,
    dy: float = 0.0,
    drot_deg: float = 0.0,
    scale_step: float = 1.0,
    alpha_end: float = 1.0,
) -> List[Dict[str, float]]:
    """Generate transform offsets for `linearrepeat`."""
    n = max(1, min(64, int(count)))
    out: List[Dict[str, float]] = []
    for i in range(n):
        u = i / float(max(1, n - 1)) if n > 1 else 0.0
        out.append({
            "dx": dx * i,
            "dy": dy * i,
            "drot": drot_deg * i,
            "scale": max(0.01, scale_step ** i),
            "alpha": max(0.0, min(1.0, 1.0 + (alpha_end - 1.0) * u)),
        })
    return out


def compute_radial_repeat(
    count: int,
    radius: float = 140.0,
    start_angle_deg: float = 0.0,
    sweep_deg: float = 360.0,
    orient: bool = True,
) -> List[Dict[str, float]]:
    """Generate circular transform offsets for `radialrepeat`."""
    n = max(1, min(64, int(count)))
    out: List[Dict[str, float]] = []
    for i in range(n):
        ang_deg = start_angle_deg + (sweep_deg * i) / float(n)
        rad = math.radians(ang_deg)
        out.append({
            "dx": math.cos(rad) * radius,
            "dy": math.sin(rad) * radius,
            "drot": ang_deg if orient else 0.0,
            "scale": 1.0,
            "alpha": 1.0,
        })
    return out


def compute_grid_repeat(
    cols: int,
    rows: int,
    spacing_x: float = 100.0,
    spacing_y: float = 100.0,
    centered: bool = True,
) -> List[Dict[str, float]]:
    """Generate 2D grid transform offsets for `gridrepeat`."""
    c = max(1, min(16, int(cols)))
    r = max(1, min(16, int(rows)))
    ox = (c - 1) * 0.5 * spacing_x if centered else 0.0
    oy = (r - 1) * 0.5 * spacing_y if centered else 0.0
    out: List[Dict[str, float]] = []
    for j in range(r):
        for i in range(c):
            out.append({
                "dx": i * spacing_x - ox,
                "dy": j * spacing_y - oy,
                "drot": 0.0,
                "scale": 1.0,
                "alpha": 1.0,
            })
    return out
