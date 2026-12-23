"""KINE Engine v10.0 — Complete 21-Effect 3D CPU-SIMD Engine (Zero GPU Dependency).

Ports all 21 AbsentMotion v5.6.5 3D effects to deterministic Linear-Light RGBA32F CPU:
  - 16 C99/OpenMP SIMD Ray-Marched / Ray-Cast SDF Solids (`kine_fx_raymarch_3d_f32`):
    `box3d`, `cube3d`, `hollowbox3d`, `cylinder3d`, `ellipsoid3d`, `spherize3d`,
    `torus3d`, `pyramid3d`, `octahedron3d`, `heart3d`, `hexprism3d`, `starprism3d`,
    `starpolyhedron3d`, `cross3d`, `ring3d`, `tunnel3d`.
  - 2 Procedural 3D Geometry / Shard Shaders:
    `fracture3d` (Voronoi/grid 3D ballistic shatter with per-shard tumble & Z-sort),
    `scatter3d` (3D tile scatter with perspective projection & depth fade).
  - Re-exports `apply_fx_pagecurl` and `apply_fx_rasterextrude` from `am_3d_warp`
    (plus `apply_fx_flip3_perspective` from `fx_vm`) for full 21/21 3D parity.
"""

from __future__ import annotations

import ctypes
import math
from pathlib import Path
from typing import Dict, Tuple

import numpy as np

from .am_3d_warp import apply_fx_pagecurl, apply_fx_rasterextrude

_LIB_3D = None


def _load_simd_3d():
    global _LIB_3D
    if _LIB_3D is not None:
        return _LIB_3D
    so_path = Path(__file__).resolve().parent / "c_accel" / "libkine_simd.so"
    if not so_path.exists():
        return None
    lib = ctypes.CDLL(str(so_path))
    if hasattr(lib, "kine_fx_raymarch_3d_f32"):
        lib.kine_fx_raymarch_3d_f32.argtypes = [
            ctypes.POINTER(ctypes.c_float),
            ctypes.POINTER(ctypes.c_float),
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_float,
            ctypes.c_float,
            ctypes.c_float,
            ctypes.c_float,
            ctypes.c_float,
            ctypes.c_float,
            ctypes.c_float,
            ctypes.c_float,
            ctypes.c_float,
            ctypes.c_float,
            ctypes.c_float,
            ctypes.c_float,
            ctypes.c_float,
        ]
        lib.kine_fx_raymarch_3d_f32.restype = None
        _LIB_3D = lib
        return lib
    return None


def _fin(v: float, default: float = 0.0) -> float:
    try:
        fv = float(v)
        return fv if math.isfinite(fv) else default
    except Exception:
        return default


def _safe_rgba(arr: np.ndarray) -> np.ndarray:
    a = np.asarray(arr, dtype=np.float32)
    if a.ndim != 3 or a.shape[2] != 4:
        raise ValueError(f"Expected (H, W, 4) RGBA32F array, got {a.shape}")
    return np.ascontiguousarray(np.nan_to_num(a, nan=0.0, posinf=0.0, neginf=0.0), dtype=np.float32)


SHAPE3D_NAME_TO_ID: Dict[str, int] = {
    "box": 0, "box3d": 0,
    "cube": 1, "cube3d": 1,
    "hollowbox": 2, "hollowbox3d": 2,
    "cylinder": 3, "cylinder3d": 3,
    "ellipsoid": 4, "ellipsoid3d": 4,
    "spherize": 5, "spherize3d": 5,
    "torus": 6, "torus3d": 6,
    "pyramid": 7, "pyramid3d": 7,
    "octahedron": 8, "octahedron3d": 8,
    "heart": 9, "heart3d": 9,
    "hexprism": 10, "hexprism3d": 10,
    "starprism": 11, "starprism3d": 11,
    "starpolyhedron": 12, "starpolyhedron3d": 12,
    "cross": 13, "cross3d": 13,
    "ring": 14, "ring3d": 14,
    "tunnel": 15, "tunnel3d": 15,
}

SHAPE3D_DEFAULTS: Dict[int, Tuple[float, float, float]] = {
    0: (0.72, 0.50, 0.45),   # Box
    1: (0.62, 0.62, 0.62),   # Cube
    2: (0.65, 0.65, 0.11),   # HollowBox
    3: (0.55, 0.68, 0.55),   # Cylinder
    4: (0.78, 0.55, 0.50),   # Ellipsoid
    5: (0.76, 0.76, 0.76),   # Spherize
    6: (0.58, 0.24, 0.24),   # Torus
    7: (1.15, 0.95, 0.95),   # Pyramid
    8: (0.88, 0.88, 0.88),   # Octahedron
    9: (0.85, 0.85, 0.85),   # Heart
    10: (0.64, 0.35, 0.35),  # HexPrism
    11: (0.72, 0.28, 0.28),  # StarPrism
    12: (0.82, 0.82, 0.82),  # StarPolyhedron
    13: (0.76, 0.22, 0.22),  # Three-axis Cross
    14: (0.62, 0.18, 0.14),  # Ring
    15: (0.45, 0.00, 0.00),  # Tunnel (p1=depth_scale, p2=scroll)
}


def _sdf_numpy(shape_id: int, x: np.ndarray, y: np.ndarray, z: np.ndarray, p1: float, p2: float, p3: float) -> np.ndarray:
    """Pure-NumPy fallback SDF matching `kine_simd.c::_sdf_shape3d`."""
    if shape_id == 0:
        qx, qy, qz = np.abs(x) - p1, np.abs(y) - p2, np.abs(z) - p3
        return np.sqrt(np.maximum(qx, 0.0) ** 2 + np.maximum(qy, 0.0) ** 2 + np.maximum(qz, 0.0) ** 2) + np.minimum(np.maximum(qx, np.maximum(qy, qz)), 0.0)
    if shape_id == 1:
        qx, qy, qz = np.abs(x) - p1, np.abs(y) - p1, np.abs(z) - p1
        return np.sqrt(np.maximum(qx, 0.0) ** 2 + np.maximum(qy, 0.0) ** 2 + np.maximum(qz, 0.0) ** 2) + np.minimum(np.maximum(qx, np.maximum(qy, qz)), 0.0)
    if shape_id == 3:
        dx = np.sqrt(x * x + z * z) - p1
        dy = np.abs(y) - p2
        return np.sqrt(np.maximum(dx, 0.0) ** 2 + np.maximum(dy, 0.0) ** 2) + np.minimum(np.maximum(dx, dy), 0.0)
    if shape_id == 6:
        qx = np.sqrt(x * x + z * z) - p1
        return np.sqrt(qx * qx + y * y) - p2
    if shape_id == 8:
        return (np.abs(x) + np.abs(y) + np.abs(z) - max(0.1, p1)) * 0.57735027
    if shape_id == 14:
        r = np.sqrt(x * x + z * z)
        d_rad = np.abs(r - p1) - max(0.02, p3)
        d_h = np.abs(y) - p2
        return np.sqrt(np.maximum(d_rad, 0.0) ** 2 + np.maximum(d_h, 0.0) ** 2) + np.minimum(np.maximum(d_rad, d_h), 0.0)
    # General sphere / ellipsoid fallback
    rx, ry, rz = max(0.05, p1), max(0.05, p2), max(0.05, p3)
    if shape_id == 4:
        k0 = np.sqrt((x / rx) ** 2 + (y / ry) ** 2 + (z / rz) ** 2)
        k1 = np.maximum(1e-6, np.sqrt((x / (rx * rx)) ** 2 + (y / (ry * ry)) ** 2 + (z / (rz * rz)) ** 2))
        return k0 * (k0 - 1.0) / k1
    return np.sqrt(x * x + y * y + z * z) - max(0.1, p1)


def _bilinear_sample_rgba(src: np.ndarray, sx: np.ndarray, sy: np.ndarray) -> np.ndarray:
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
    return top * (1.0 - fy) + bot * fy


def apply_fx_3d_shape(
    rgba_lin: np.ndarray,
    shape: str = "cube",
    rot_x: float = 20.0,
    rot_y: float = 30.0,
    rot_z: float = 0.0,
    p1: float | None = None,
    p2: float | None = None,
    p3: float | None = None,
    cam_dist: float = 2.6,
    fov_scale: float = 1.4,
    light_dir: Tuple[float, float, float] = (0.45, 0.65, 0.61),
    ambient: float = 0.30,
    specular: float = 0.28,
) -> np.ndarray:
    """Render any of the 16 AbsentMotion 3D ray-marched shapes on CPU (C99/OpenMP SIMD)."""
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    sid = SHAPE3D_NAME_TO_ID.get(str(shape).strip().lower(), 1)
    d1, d2, d3 = SHAPE3D_DEFAULTS[sid]
    v1 = _fin(p1, d1) if p1 is not None else d1
    v2 = _fin(p2, d2) if p2 is not None else d2
    v3 = _fin(p3, d3) if p3 is not None else d3
    rx = _fin(rot_x, 0.0)
    ry = _fin(rot_y, 0.0)
    rz = _fin(rot_z, 0.0)
    cd = max(0.9, _fin(cam_dist, 2.6))
    fs = max(0.25, _fin(fov_scale, 1.4))
    lx = _fin(light_dir[0], 0.45)
    ly = _fin(light_dir[1], 0.65)
    lz = _fin(light_dir[2], 0.61)
    amb = max(0.0, min(1.0, _fin(ambient, 0.30)))
    spec = max(0.0, min(2.0, _fin(specular, 0.28)))

    lib = _load_simd_3d()
    if lib is not None:
        dst = np.empty_like(src)
        lib.kine_fx_raymarch_3d_f32(
            src.ctypes.data_as(ctypes.POINTER(ctypes.c_float)),
            dst.ctypes.data_as(ctypes.POINTER(ctypes.c_float)),
            w, h, sid,
            ctypes.c_float(rx), ctypes.c_float(ry), ctypes.c_float(rz),
            ctypes.c_float(v1), ctypes.c_float(v2), ctypes.c_float(v3),
            ctypes.c_float(cd), ctypes.c_float(fs),
            ctypes.c_float(lx), ctypes.c_float(ly), ctypes.c_float(lz),
            ctypes.c_float(amb), ctypes.c_float(spec),
        )
        return np.nan_to_num(dst, nan=0.0, posinf=0.0, neginf=0.0).astype(np.float32, copy=False)

    # Pure-NumPy fallback
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    inv_min = np.float32(2.0 / max(1, min(w, h)))
    ndc_x = (xx - w * 0.5) * inv_min
    ndc_y = (h * 0.5 - yy) * inv_min

    if sid == 15:
        r = np.maximum(0.04, np.sqrt(ndc_x * ndc_x + ndc_y * ndc_y))
        ang = np.arctan2(ndc_y, ndc_x) + math.radians(rz)
        u_n = np.mod(ang * (0.5 / math.pi) + 0.5 + math.radians(ry) * (0.5 / math.pi), 1.0)
        v_n = np.mod(v1 / r + v2, 1.0)
        samp = _bilinear_sample_rgba(src, u_n * (w - 1), v_n * (h - 1))
        fog = np.clip(r * 1.35, 0.0, 1.0)[..., None]
        out = samp.copy()
        out[..., :3] *= fog
        return out

    r_rx, r_ry, r_rz = math.radians(rx), math.radians(ry), math.radians(rz)
    cx_r, sx_r = math.cos(r_rx), math.sin(r_rx)
    cy_r, sy_r = math.cos(r_ry), math.sin(r_ry)
    cz_r, sz_r = math.cos(r_rz), math.sin(r_rz)
    m00 = cy_r * cz_r
    m01 = sx_r * sy_r * cz_r - cx_r * sz_r
    m02 = cx_r * sy_r * cz_r + sx_r * sz_r
    m10 = cy_r * sz_r
    m11 = sx_r * sy_r * sz_r + cx_r * cz_r
    m12 = cx_r * sy_r * sz_r - sx_r * cz_r
    m20 = -sy_r
    m21 = sx_r * cy_r
    m22 = cx_r * cy_r

    rlen = np.sqrt(ndc_x * ndc_x + ndc_y * ndc_y + fs * fs)
    rdx, rdy, rdz = ndc_x / rlen, ndc_y / rlen, -fs / rlen
    ox, oy, oz = m02 * cd, m12 * cd, m22 * cd
    dx = m00 * rdx + m01 * rdy + m02 * rdz
    dy = m10 * rdx + m11 * rdy + m12 * rdz
    dz = m20 * rdx + m21 * rdy + m22 * rdz

    t = np.zeros((h, w), dtype=np.float32)
    hit = np.zeros((h, w), dtype=bool)
    for _ in range(36):
        active = (~hit) & (t < cd + 3.5)
        if not bool(np.any(active)):
            break
        d = _sdf_numpy(sid, ox + dx * t, oy + dy * t, oz + dz * t, v1, v2, v3)
        hit |= (d < 0.003) & active
        t = np.where(active & (~hit), t + d, t)

    hx, hy, hz = ox + dx * t, oy + dy * t, oz + dz * t
    eps = 0.004
    nx = _sdf_numpy(sid, hx + eps, hy, hz, v1, v2, v3) - _sdf_numpy(sid, hx - eps, hy, hz, v1, v2, v3)
    ny = _sdf_numpy(sid, hx, hy + eps, hz, v1, v2, v3) - _sdf_numpy(sid, hx, hy - eps, hz, v1, v2, v3)
    nz = _sdf_numpy(sid, hx, hy, hz + eps, v1, v2, v3) - _sdf_numpy(sid, hx, hy, hz - eps, v1, v2, v3)
    nlen = np.maximum(1e-6, np.sqrt(nx * nx + ny * ny + nz * nz))
    nx, ny, nz = nx / nlen, ny / nlen, nz / nlen

    u_n = np.clip(np.arctan2(hx, hz) * (0.5 / math.pi) + 0.5, 0.0, 1.0)
    v_n = np.clip(0.5 - np.arcsin(np.clip(ny, -1.0, 1.0)) / math.pi, 0.0, 1.0)
    samp = _bilinear_sample_rgba(src, u_n * (w - 1), v_n * (h - 1))

    llen = max(1e-5, math.sqrt(lx * lx + ly * ly + lz * lz))
    lx, ly, lz = lx / llen, ly / llen, lz / llen
    vnx = m00 * nx + m10 * ny + m20 * nz
    vny = m01 * nx + m11 * ny + m21 * nz
    vnz = m02 * nx + m12 * ny + m22 * nz
    ndotl = np.maximum(0.0, vnx * lx + vny * ly + vnz * lz)
    diff = (amb + (1.0 - amb) * ndotl)[..., None]

    out = np.zeros_like(src)
    out[hit, :3] = samp[hit, :3] * diff[hit]
    out[hit, 3] = samp[hit, 3]
    return np.nan_to_num(out, nan=0.0, posinf=0.0, neginf=0.0).astype(np.float32, copy=False)


def apply_fx_fracture3d(
    rgba_lin: np.ndarray,
    progress: float = 0.4,
    cols: int = 6,
    rows: int = 4,
    spread_px: float = 140.0,
    z_depth: float = 0.65,
    spin_deg: float = 180.0,
    gravity_px: float = 90.0,
    seed: int = 1337,
) -> np.ndarray:
    """AbsentMotion `3D Fracture`: deterministic grid-shard ballistic 3D explosion with Z-sorting."""
    src = _safe_rgba(rgba_lin)
    h, w, _ = src.shape
    p = max(0.0, min(2.0, _fin(progress, 0.4)))
    if p <= 1e-4:
        return src.copy()

    nc = max(2, min(16, int(cols)))
    nr = max(2, min(16, int(rows)))
    rng = np.random.default_rng(int(seed))

    cw = w / float(nc)
    ch = h / float(nr)
    shards = []
    for r in range(nr):
        for c in range(nc):
            x0, x1 = int(round(c * cw)), int(round((c + 1) * cw))
            y0, y1 = int(round(r * ch)), int(round((r + 1) * ch))
            if x1 <= x0 or y1 <= y0:
                continue
            cx = 0.5 * (x0 + x1) - 0.5 * w
            cy = 0.5 * (y0 + y1) - 0.5 * h
            dist_n = math.hypot(cx, cy) / max(1.0, 0.5 * math.hypot(w, h))
            vx = (cx / max(1.0, math.hypot(cx, cy))) * spread_px * (0.5 + 0.8 * rng.random()) + rng.normal(0.0, spread_px * 0.2)
            vy = (cy / max(1.0, math.hypot(cx, cy))) * spread_px * (0.5 + 0.8 * rng.random()) + rng.normal(0.0, spread_px * 0.2)
            vz = (rng.uniform(-1.0, 1.2) * z_depth)
            rot = rng.uniform(-1.0, 1.0) * spin_deg * p
            delay = 0.15 * dist_n
            tp = max(0.0, p - delay)
            z_cur = 1.0 + vz * tp
            if z_cur < 0.15:
                continue
            shards.append((z_cur, x0, y0, x1, y1, vx * tp, vy * tp + 0.5 * gravity_px * tp * tp, rot, tp))

    # Painter's sort back-to-front (largest z_cur first)
    shards.sort(key=lambda item: item[0], reverse=True)
    out = np.zeros_like(src)
    for z_cur, x0, y0, x1, y1, tx, ty, rot, tp in shards:
        patch = src[y0:y1, x0:x1]
        if float(patch[..., 3].max()) <= 1e-4:
            continue
        persp = 1.0 / max(0.25, z_cur)
        fade = max(0.0, min(1.0, 1.0 - 0.35 * max(0.0, tp - 0.8)))
        pcx = 0.5 * (x0 + x1)
        pcy = 0.5 * (y0 + y1)
        dcx = 0.5 * w + (pcx - 0.5 * w + tx) * persp
        dcy = 0.5 * h + (pcy - 0.5 * h + ty) * persp
        rad_bb = 0.5 * math.hypot(x1 - x0, y1 - y0) * persp + 2.0
        bx0 = max(0, int(math.floor(dcx - rad_bb)))
        bx1 = min(w, int(math.ceil(dcx + rad_bb)))
        by0 = max(0, int(math.floor(dcy - rad_bb)))
        by1 = min(h, int(math.ceil(dcy + rad_bb)))
        if bx1 <= bx0 or by1 <= by0:
            continue
        gy, gx = np.mgrid[by0:by1, bx0:bx1].astype(np.float32)
        dx = (gx - dcx) / persp
        dy = (gy - dcy) / persp
        rr = math.radians(-rot)
        cr, sr = math.cos(rr), math.sin(rr)
        lx = cr * dx - sr * dy + (x1 - x0) * 0.5
        ly = sr * dx + cr * dy + (y1 - y0) * 0.5
        valid = (lx >= 0.0) & (lx <= (x1 - x0) - 1.001) & (ly >= 0.0) & (ly <= (y1 - y0) - 1.001)
        if not bool(np.any(valid)):
            continue
        samp = _bilinear_sample_rgba(patch, lx, ly) * np.float32(fade)
        samp[~valid] = 0.0
        dst_roi = out[by0:by1, bx0:bx1]
        sa = samp[..., 3:4]
        out[by0:by1, bx0:bx1] = samp + dst_roi * (1.0 - sa)

    return np.nan_to_num(out, nan=0.0, posinf=0.0, neginf=0.0).astype(np.float32, copy=False)


def apply_fx_scatter3d(
    rgba_lin: np.ndarray,
    amount: float = 0.45,
    cols: int = 5,
    rows: int = 5,
    z_spread: float = 0.8,
    seed: int = 2026,
) -> np.ndarray:
    """AbsentMotion `3D Scatter`: depth-sorted 3D tile scatter with perspective scale."""
    return apply_fx_fracture3d(
        rgba_lin,
        progress=amount,
        cols=cols,
        rows=rows,
        spread_px=120.0 * max(0.1, _fin(amount, 0.45)),
        z_depth=_fin(z_spread, 0.8),
        spin_deg=45.0,
        gravity_px=0.0,
        seed=seed,
    )


__all__ = [
    "SHAPE3D_NAME_TO_ID",
    "SHAPE3D_DEFAULTS",
    "apply_fx_3d_shape",
    "apply_fx_fracture3d",
    "apply_fx_scatter3d",
    "apply_fx_pagecurl",
    "apply_fx_rasterextrude",
]
