"""Production-Grade Deterministic 2D Vector Geometry & Shape Modifier Engine.

All coordinates use ANC-1000 float64 ``(x, y)`` tuples or ``(N, 2)`` NumPy
float64 arrays. Pure Python + NumPy only, zero external dependencies, 100%
deterministic, zero warnings.

Modules implemented:
1. Analytical Shape Generators (rect, circle, ellipse, capsule, regular poly,
   star, arc / ring sector, line)
2. Path Modifiers (exact circular corner filleting, parallel contour offset,
   hash-deterministic Philox/SplitMix64 wiggle)
3. Stroke Craft (arc-length dashing with wrap-around offset, caps, joins,
   smoothstep variable-width tapering)
4. Shape Repeater (linear, radial, grid with per-step transform & opacity)
5. True 2D Polygon Boolean Operations (union, subtract, intersect, xor) via
   exact planar subdivision, adaptive-probe winding classification, and
   non-crossing half-edge cycle extraction, plus signed area and SVG path export.
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

__all__ = [
    "polygon_signed_area",
    "polys_to_svg_d",
    "make_rect_poly",
    "make_circle_poly",
    "make_ellipse_poly",
    "make_capsule_poly",
    "make_poly_regular",
    "make_star_poly",
    "make_arc_poly",
    "make_line_poly",
    "round_corners",
    "offset_path",
    "wiggle_path",
    "dash_polyline",
    "build_stroke_polygons",
    "apply_repeater",
    "boolean_op",
]

_EPS = 1e-12
_SNAP_EPS = 1e-9


# ============================================================================
# Core Polygon Helpers & SVG Export
# ============================================================================

def _as_poly(poly: np.ndarray) -> np.ndarray:
    """Convert input to contiguous (N, 2) float64 array."""
    arr = np.asarray(poly, dtype=np.float64)
    if arr.size == 0:
        return np.empty((0, 2), dtype=np.float64)
    if arr.ndim != 2 or arr.shape[1] != 2:
        raise ValueError(f"Expected (N, 2) polyline array, got shape {arr.shape}")
    return np.ascontiguousarray(arr, dtype=np.float64)


def _dedup_consecutive(pts: np.ndarray, closed: bool = True, tol: float = 1e-11) -> np.ndarray:
    """Remove consecutive near-duplicate vertices (and closing duplicate if closed)."""
    if len(pts) == 0:
        return np.empty((0, 2), dtype=np.float64)
    out = [pts[0]]
    tol_sq = tol * tol
    for i in range(1, len(pts)):
        dx = pts[i, 0] - out[-1][0]
        dy = pts[i, 1] - out[-1][1]
        if dx * dx + dy * dy > tol_sq:
            out.append(pts[i])
    if closed and len(out) > 1:
        dx = out[-1][0] - out[0][0]
        dy = out[-1][1] - out[0][1]
        if dx * dx + dy * dy <= tol_sq:
            out.pop()
    return np.asarray(out, dtype=np.float64)


def polygon_signed_area(poly: np.ndarray) -> float:
    """Compute exact Shoelace signed area of a 2D polygon.

    Positive (> 0) for CCW orientation, negative (< 0) for CW orientation.
    """
    pts = _as_poly(poly)
    if len(pts) < 3:
        return 0.0
    x = pts[:, 0]
    y = pts[:, 1]
    return float(0.5 * np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))


def _fmt_num(val: float, precision: int = 4) -> str:
    if abs(val) < 10.0 ** (-(precision + 2)):
        return "0"
    s = f"{val:.{precision}f}"
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def polys_to_svg_d(
    polys: Sequence[np.ndarray],
    closed: bool = True,
    precision: int = 4,
) -> str:
    """Serialize polylines into an SVG path ``d`` string (M / L / Z).

    Compatible directly with ``kine.geometry.parse_svg_path`` and KINE morphing.
    """
    parts: List[str] = []
    for raw in polys:
        pts = _as_poly(raw)
        if len(pts) == 0:
            continue
        if closed and len(pts) < 2:
            continue
        seg = [f"M {_fmt_num(pts[0, 0], precision)} {_fmt_num(pts[0, 1], precision)}"]
        for i in range(1, len(pts)):
            seg.append(f"L {_fmt_num(pts[i, 0], precision)} {_fmt_num(pts[i, 1], precision)}")
        if closed:
            seg.append("Z")
        parts.append(" ".join(seg))
    return " ".join(parts)


# ============================================================================
# 1. Analytical Shape Generators
# ============================================================================

def make_rect_poly(
    w: float,
    h: float,
    r: float = 0.0,
    arc_steps: int = 12,
) -> List[np.ndarray]:
    """Generate a centered CCW rectangle or exact rounded rectangle."""
    w = float(w)
    h = float(h)
    if w <= 0.0 or h <= 0.0:
        return []
    hw = 0.5 * w
    hh = 0.5 * h
    r_clamped = max(0.0, min(float(r), min(hw, hh)))
    if r_clamped <= _EPS:
        pts = np.array(
            [[-hw, -hh], [hw, -hh], [hw, hh], [-hw, hh]],
            dtype=np.float64,
        )
        return [pts]

    steps = max(2, int(arc_steps))
    corners = (
        (hw - r_clamped, -hh + r_clamped, -0.5 * math.pi, 0.0),
        (hw - r_clamped, hh - r_clamped, 0.0, 0.5 * math.pi),
        (-hw + r_clamped, hh - r_clamped, 0.5 * math.pi, math.pi),
        (-hw + r_clamped, -hh + r_clamped, math.pi, 1.5 * math.pi),
    )
    chunks: List[np.ndarray] = []
    for cx, cy, a0, a1 in corners:
        ang = np.linspace(a0, a1, steps + 1, dtype=np.float64)
        chunk = np.column_stack((cx + r_clamped * np.cos(ang), cy + r_clamped * np.sin(ang)))
        chunks.append(chunk)
    pts = _dedup_consecutive(np.vstack(chunks), closed=True)
    return [pts] if len(pts) >= 3 else []


def make_circle_poly(radius: float, steps: int = 64) -> List[np.ndarray]:
    """Generate a centered CCW circle polygon."""
    radius = float(radius)
    if radius <= 0.0:
        return []
    n = max(3, int(steps))
    theta = np.linspace(0.0, 2.0 * math.pi, n, endpoint=False, dtype=np.float64)
    pts = np.column_stack((radius * np.cos(theta), radius * np.sin(theta)))
    return [np.ascontiguousarray(pts, dtype=np.float64)]


def make_ellipse_poly(rx: float, ry: float, steps: int = 64) -> List[np.ndarray]:
    """Generate a centered CCW ellipse polygon."""
    rx = float(rx)
    ry = float(ry)
    if rx <= 0.0 or ry <= 0.0:
        return []
    n = max(3, int(steps))
    theta = np.linspace(0.0, 2.0 * math.pi, n, endpoint=False, dtype=np.float64)
    pts = np.column_stack((rx * np.cos(theta), ry * np.sin(theta)))
    return [np.ascontiguousarray(pts, dtype=np.float64)]


def make_capsule_poly(w: float, h: float, arc_steps: int = 16) -> List[np.ndarray]:
    """Generate a centered CCW capsule (stadium/pill) polygon."""
    w = float(w)
    h = float(h)
    if w <= 0.0 or h <= 0.0:
        return []
    return make_rect_poly(w, h, r=0.5 * min(w, h), arc_steps=arc_steps)


def make_poly_regular(
    sides: int,
    radius: float,
    corner_r: float = 0.0,
    rot_deg: float = 0.0,
) -> List[np.ndarray]:
    """Generate a centered CCW regular polygon with optional corner filleting."""
    radius = float(radius)
    n = max(3, int(sides))
    if radius <= 0.0:
        return []
    base = math.radians(float(rot_deg))
    theta = base + np.linspace(0.0, 2.0 * math.pi, n, endpoint=False, dtype=np.float64)
    pts = np.column_stack((radius * np.cos(theta), radius * np.sin(theta)))
    pts = np.ascontiguousarray(pts, dtype=np.float64)
    if corner_r > _EPS:
        pts = round_corners(pts, float(corner_r), closed=True)
    return [pts]


def make_star_poly(
    points: int,
    r_outer: float,
    r_inner: float,
    corner_r: float = 0.0,
    rot_deg: float = 0.0,
) -> List[np.ndarray]:
    """Generate a centered CCW star polygon with optional corner filleting."""
    n_pts = max(2, int(points))
    r_outer = float(r_outer)
    r_inner = float(r_inner)
    if r_outer <= 0.0 or r_inner <= 0.0:
        return []
    total = 2 * n_pts
    base = math.radians(float(rot_deg))
    idx = np.arange(total, dtype=np.float64)
    theta = base + idx * (math.pi / n_pts)
    radii = np.where((np.arange(total) % 2) == 0, r_outer, r_inner)
    pts = np.column_stack((radii * np.cos(theta), radii * np.sin(theta)))
    pts = np.ascontiguousarray(pts, dtype=np.float64)
    if corner_r > _EPS:
        pts = round_corners(pts, float(corner_r), closed=True)
    return [pts]


def make_arc_poly(
    radius: float,
    start_deg: float,
    end_deg: float,
    thickness: float = 0.0,
    steps: int = 64,
) -> Tuple[List[np.ndarray], bool]:
    """Generate an open circular arc or a closed ring sector polygon.

    If ``thickness > 0``, returns ``(polys, True)`` where ``polys`` is a closed
    ring sector (or outer CCW + inner CW annulus if full 360 deg).
    If ``thickness <= 0``, returns ``([open_arc], False)``.
    """
    radius = float(radius)
    start_deg = float(start_deg)
    end_deg = float(end_deg)
    thickness = float(thickness)
    closed = thickness > 0.0
    sweep_deg = end_deg - start_deg
    if radius <= 0.0 or abs(sweep_deg) <= _EPS:
        return ([], closed)

    n = max(2, int(steps))
    a0 = math.radians(start_deg)
    a1 = math.radians(end_deg)

    if not closed:
        theta = np.linspace(a0, a1, n + 1, dtype=np.float64)
        pts = np.column_stack((radius * np.cos(theta), radius * np.sin(theta)))
        return ([np.ascontiguousarray(pts, dtype=np.float64)], False)

    r_out = radius + 0.5 * thickness
    r_in = max(0.0, radius - 0.5 * thickness)

    if abs(sweep_deg) >= 360.0 - 1e-9:
        outer = make_circle_poly(r_out, steps=max(3, n))[0]
        if r_in > _EPS:
            inner = make_circle_poly(r_in, steps=max(3, n))[0][::-1].copy()
            return ([outer, inner], True)
        return ([outer], True)

    theta = np.linspace(a0, a1, n + 1, dtype=np.float64)
    outer_arc = np.column_stack((r_out * np.cos(theta), r_out * np.sin(theta)))
    if r_in > _EPS:
        theta_rev = theta[::-1]
        inner_arc = np.column_stack((r_in * np.cos(theta_rev), r_in * np.sin(theta_rev)))
        pts = np.vstack((outer_arc, inner_arc))
    else:
        pts = np.vstack((outer_arc, np.array([[0.0, 0.0]], dtype=np.float64)))
    pts = _dedup_consecutive(pts, closed=True)
    if polygon_signed_area(pts) < 0.0:
        pts = pts[::-1].copy()
    return ([np.ascontiguousarray(pts, dtype=np.float64)], True)


def make_line_poly(
    p1: Tuple[float, float],
    p2: Tuple[float, float],
) -> List[np.ndarray]:
    """Generate a 2-point open line segment polyline."""
    pts = np.array(
        [[float(p1[0]), float(p1[1])], [float(p2[0]), float(p2[1])]],
        dtype=np.float64,
    )
    return [pts]


# ============================================================================
# 2. Path Modifiers
# ============================================================================

def round_corners(
    poly: np.ndarray,
    radius: float,
    closed: bool = True,
    arc_steps: int = 8,
) -> np.ndarray:
    """Apply exact circular filleting at vertices, clamped to half adjacent edge length."""
    pts = _dedup_consecutive(_as_poly(poly), closed=closed)
    radius = float(radius)
    n = len(pts)
    if radius <= _EPS or n < 3:
        return pts.copy()

    steps = max(2, int(arc_steps))
    out: List[np.ndarray] = []

    for i in range(n):
        if not closed and (i == 0 or i == n - 1):
            out.append(pts[i : i + 1])
            continue

        p_prev = pts[(i - 1) % n]
        p_curr = pts[i]
        p_next = pts[(i + 1) % n]

        v_in = p_prev - p_curr
        v_out = p_next - p_curr
        len_in = float(math.hypot(v_in[0], v_in[1]))
        len_out = float(math.hypot(v_out[0], v_out[1]))
        if len_in <= _EPS or len_out <= _EPS:
            out.append(p_curr.reshape(1, 2))
            continue

        d_in = v_in / len_in
        d_out = v_out / len_out
        dot_val = max(-1.0, min(1.0, float(d_in[0] * d_out[0] + d_in[1] * d_out[1])))
        alpha = math.acos(dot_val)

        if alpha < 1e-6 or (math.pi - alpha) < 1e-6:
            out.append(p_curr.reshape(1, 2))
            continue

        half_alpha = 0.5 * alpha
        tan_half = math.tan(half_alpha)
        sin_half = math.sin(half_alpha)
        t_ideal = radius / tan_half
        t_max = 0.5 * min(len_in, len_out)
        t = min(t_ideal, t_max)
        r_eff = t * tan_half

        if r_eff <= _EPS or t <= _EPS:
            out.append(p_curr.reshape(1, 2))
            continue

        t1 = p_curr + d_in * t
        t2 = p_curr + d_out * t
        bis = d_in + d_out
        bis_len = float(math.hypot(bis[0], bis[1]))
        if bis_len <= _EPS:
            out.append(p_curr.reshape(1, 2))
            continue
        bis /= bis_len
        center = p_curr + bis * (r_eff / sin_half)

        a1 = math.atan2(t1[1] - center[1], t1[0] - center[0])
        a2 = math.atan2(t2[1] - center[1], t2[0] - center[0])
        da = (a2 - a1 + math.pi) % (2.0 * math.pi) - math.pi

        ang = np.linspace(a1, a1 + da, steps + 1, dtype=np.float64)
        arc = np.column_stack((center[0] + r_eff * np.cos(ang), center[1] + r_eff * np.sin(ang)))
        out.append(arc)

    if not out:
        return np.empty((0, 2), dtype=np.float64)
    return _dedup_consecutive(np.vstack(out), closed=closed)


def _line_intersection(
    p1: np.ndarray,
    d1: np.ndarray,
    p2: np.ndarray,
    d2: np.ndarray,
) -> Optional[np.ndarray]:
    """Intersect infinite lines p1 + t*d1 and p2 + u*d2."""
    denom = float(d1[0] * d2[1] - d1[1] * d2[0])
    if abs(denom) <= 1e-12:
        return None
    diff = p2 - p1
    t = float((diff[0] * d2[1] - diff[1] * d2[0]) / denom)
    return p1 + t * d1


def _raw_offset_single(
    poly: np.ndarray,
    delta: float,
    join: str,
    miter_limit: float,
    arc_res_rad: float = math.pi / 12.0,
) -> np.ndarray:
    """Build raw parallel offset polyline for a single closed contour."""
    pts = _dedup_consecutive(_as_poly(poly), closed=True)
    n = len(pts)
    if n < 3:
        return np.empty((0, 2), dtype=np.float64)

    # Edge unit tangents and right-hand outward normals (for CCW outer / CW hole)
    edges = np.roll(pts, -1, axis=0) - pts
    lengths = np.hypot(edges[:, 0], edges[:, 1])
    valid = lengths > _EPS
    if not np.all(valid):
        pts = pts[valid]
        n = len(pts)
        if n < 3:
            return np.empty((0, 2), dtype=np.float64)
        edges = np.roll(pts, -1, axis=0) - pts
        lengths = np.hypot(edges[:, 0], edges[:, 1])

    tangents = edges / lengths[:, None]
    normals = np.column_stack((tangents[:, 1], -tangents[:, 0]))

    abs_d = abs(delta)
    out: List[np.ndarray] = []

    for i in range(n):
        ip = (i - 1) % n
        p = pts[i]
        t_prev = tangents[ip]
        t_next = tangents[i]
        n_prev = normals[ip]
        n_next = normals[i]

        a = p + delta * n_prev
        b = p + delta * n_next

        turn_cross = float(t_prev[0] * t_next[1] - t_prev[1] * t_next[0])
        is_outer_corner = (turn_cross * delta) > 1e-12

        if is_outer_corner:
            if join == "bevel":
                out.append(a.reshape(1, 2))
                out.append(b.reshape(1, 2))
            elif join == "miter":
                denom = 1.0 + float(n_prev[0] * n_next[0] + n_prev[1] * n_next[1])
                if denom > 1e-12:
                    bis = (n_prev + n_next) / denom
                    miter_pt = p + delta * bis
                    ratio = float(math.hypot(miter_pt[0] - p[0], miter_pt[1] - p[1])) / abs_d
                    if ratio <= miter_limit:
                        out.append(miter_pt.reshape(1, 2))
                    else:
                        out.append(a.reshape(1, 2))
                        out.append(b.reshape(1, 2))
                else:
                    out.append(a.reshape(1, 2))
                    out.append(b.reshape(1, 2))
            else:  # "round"
                a1 = math.atan2(a[1] - p[1], a[0] - p[0])
                a2 = math.atan2(b[1] - p[1], b[0] - p[0])
                da = (a2 - a1 + math.pi) % (2.0 * math.pi) - math.pi
                # Ensure arc sweeps in the outer direction
                if delta > 0.0 and da < 0.0:
                    da += 2.0 * math.pi
                elif delta < 0.0 and da > 0.0:
                    da -= 2.0 * math.pi
                steps = max(2, int(math.ceil(abs(da) / arc_res_rad)))
                ang = np.linspace(a1, a1 + da, steps + 1, dtype=np.float64)
                arc = np.column_stack((p[0] + abs_d * np.cos(ang), p[1] + abs_d * np.sin(ang)))
                out.append(arc)
        else:
            # Inner / reflex corner or nearly collinear
            inter = _line_intersection(a, t_prev, b, t_next)
            if inter is not None:
                dist = float(math.hypot(inter[0] - p[0], inter[1] - p[1]))
                if dist <= max(miter_limit, 4.0) * abs_d + 1e-9:
                    out.append(inter.reshape(1, 2))
                else:
                    out.append(a.reshape(1, 2))
                    out.append(b.reshape(1, 2))
            else:
                out.append(a.reshape(1, 2))

    if not out:
        return np.empty((0, 2), dtype=np.float64)
    return _dedup_consecutive(np.vstack(out), closed=True)


def _has_self_intersection(poly: np.ndarray) -> bool:
    """Return True if a closed polygon has any non-adjacent intersecting edges."""
    n = len(poly)
    if n < 4:
        return False
    p0 = poly
    p1 = np.roll(poly, -1, axis=0)
    min_x = np.minimum(p0[:, 0], p1[:, 0])
    max_x = np.maximum(p0[:, 0], p1[:, 0])
    min_y = np.minimum(p0[:, 1], p1[:, 1])
    max_y = np.maximum(p0[:, 1], p1[:, 1])

    for i in range(n):
        ax, ay = p0[i, 0], p0[i, 1]
        bx, by = p1[i, 0], p1[i, 1]
        d1x, d1y = bx - ax, by - ay
        j_start = i + 2
        j_end = n - 1 if i == 0 else n
        for j in range(j_start, j_end):
            if max_x[i] < min_x[j] - 1e-11 or max_x[j] < min_x[i] - 1e-11:
                continue
            if max_y[i] < min_y[j] - 1e-11 or max_y[j] < min_y[i] - 1e-11:
                continue
            cx, cy = p0[j, 0], p0[j, 1]
            dx, dy = p1[j, 0], p1[j, 1]
            d2x, d2y = dx - cx, dy - cy
            denom = d1x * d2y - d1y * d2x
            if abs(denom) <= 1e-12:
                continue
            rx, ry = cx - ax, cy - ay
            t = (rx * d2y - ry * d2x) / denom
            u = (rx * d1y - ry * d1x) / denom
            if -1e-10 <= t <= 1.0 + 1e-10 and -1e-10 <= u <= 1.0 + 1e-10:
                return True
    return False


def _point_to_polys_min_dist_sq(px: float, py: float, polys: Sequence[np.ndarray]) -> float:
    """Minimum squared Euclidean distance from point (px, py) to boundary of polys."""
    best = float("inf")
    for poly in polys:
        if len(poly) < 2:
            continue
        p0 = poly
        p1 = np.roll(poly, -1, axis=0)
        ex = p1[:, 0] - p0[:, 0]
        ey = p1[:, 1] - p0[:, 1]
        len_sq = ex * ex + ey * ey
        valid = len_sq > _EPS
        if not np.any(valid):
            continue
        dx = px - p0[valid, 0]
        dy = py - p0[valid, 1]
        t = np.clip((dx * ex[valid] + dy * ey[valid]) / len_sq[valid], 0.0, 1.0)
        qx = p0[valid, 0] + t * ex[valid]
        qy = p0[valid, 1] + t * ey[valid]
        d2 = float(np.min((px - qx) ** 2 + (py - qy) ** 2))
        if d2 < best:
            best = d2
    return best


def offset_path(
    polys: List[np.ndarray],
    delta: float,
    join: str = "round",
    miter_limit: float = 4.0,
) -> List[np.ndarray]:
    """Expand (delta > 0) or contract (delta < 0) closed polygon contours."""
    if join not in ("miter", "round", "bevel"):
        raise ValueError(f"Unsupported join style: {join!r}")
    delta = float(delta)
    miter_limit = max(1.0, float(miter_limit))

    cleaned = [_dedup_consecutive(_as_poly(p), closed=True) for p in polys]
    cleaned = [p for p in cleaned if len(p) >= 3 and abs(polygon_signed_area(p)) > _EPS]
    if not cleaned:
        return []
    if abs(delta) <= _EPS:
        return [p.copy() for p in cleaned]

    results: List[np.ndarray] = []
    for orig in cleaned:
        orig_area = polygon_signed_area(orig)
        raw = _raw_offset_single(orig, delta, join=join, miter_limit=miter_limit)
        if len(raw) < 3:
            continue

        raw_area = polygon_signed_area(raw)
        has_si = _has_self_intersection(raw)

        if not has_si:
            # If negative offset inverted or collapsed the contour, detect and discard
            if (orig_area > 0.0 and raw_area <= 1e-10) or (orig_area < 0.0 and raw_area >= -1e-10):
                continue
            is_contraction = (orig_area > 0.0 and delta < 0.0) or (orig_area < 0.0 and delta > 0.0)
            if is_contraction:
                # Guard against double-inversion (180-deg flip preserving positive area):
                # every valid contracted edge midpoint must lie inside orig at distance >= |delta|.
                orig_ccw = orig if orig_area > 0.0 else orig[::-1].copy()
                mids = 0.5 * (raw + np.roll(raw, -1, axis=0))
                min_d2 = min(_point_to_polys_min_dist_sq(float(m[0]), float(m[1]), [orig_ccw]) for m in mids)
                if min_d2 < (0.98 * abs(delta)) ** 2:
                    continue
                if not all(_winding_number(float(m[0]), float(m[1]), [orig_ccw]) != 0 for m in mids):
                    continue
            results.append(raw)
        else:
            # Resolve self-intersections via exact planar arrangement + winding/distance classification
            resolved = _resolve_self_intersecting_offset(orig, raw, delta)
            results.extend(resolved)

    # If multiple polygons were expanded and overlap, union them cleanly
    if len(results) > 1 and delta > 0.0 and all(polygon_signed_area(p) > 0.0 for p in results):
        acc = [results[0]]
        for nxt in results[1:]:
            acc = boolean_op(acc, [nxt], op="union")
        return acc
    return results


def _resolve_self_intersecting_offset(
    orig: np.ndarray,
    raw_offset: np.ndarray,
    delta: float,
) -> List[np.ndarray]:
    """Clean a self-intersecting raw offset contour using exact planar subdivision."""
    orig_ccw = orig if polygon_signed_area(orig) > 0.0 else orig[::-1].copy()
    is_orig_hole = polygon_signed_area(orig) < 0.0
    effective_delta = -delta if is_orig_hole else delta
    abs_d = abs(effective_delta)

    segs = _extract_segments([raw_offset])
    if not segs:
        return []
    verts, undir_edges = _build_planar_arrangement(segs)
    if not undir_edges:
        return []

    kept: List[Tuple[int, int]] = []
    edge_segs = np.array([[verts[u][0], verts[u][1], verts[v][0], verts[v][1]] for u, v in undir_edges], dtype=np.float64)

    raw_ccw = raw_offset if not is_orig_hole else raw_offset[::-1].copy()

    def _in_offset(px: float, py: float) -> bool:
        inside_orig = _winding_number(px, py, [orig_ccw]) != 0
        wn_raw = _winding_number(px, py, [raw_ccw])
        if effective_delta > 0.0:
            return inside_orig or (wn_raw > 0)
        d2 = _point_to_polys_min_dist_sq(px, py, [orig_ccw])
        return inside_orig and (wn_raw > 0) and (d2 >= (0.98 * abs_d) ** 2)

    for idx, (u, v) in enumerate(undir_edges):
        pu = verts[u]
        pv = verts[v]
        mx = 0.5 * (pu[0] + pv[0])
        my = 0.5 * (pu[1] + pv[1])
        dx = pv[0] - pu[0]
        dy = pv[1] - pu[1]
        elen = math.hypot(dx, dy)
        if elen <= _EPS:
            continue
        nx, ny = -dy / elen, dx / elen  # left normal
        probe = _adaptive_probe_dist(mx, my, elen, idx, edge_segs)
        in_l = _in_offset(mx + probe * nx, my + probe * ny)
        in_r = _in_offset(mx - probe * nx, my - probe * ny)
        if in_l and not in_r:
            kept.append((u, v))
        elif in_r and not in_l:
            kept.append((v, u))

    loops = _extract_cycles_from_half_edges(verts, kept)
    if is_orig_hole:
        loops = [lp[::-1].copy() for lp in loops]
    return loops


# --- Deterministic Hash Noise (SplitMix64 / Philox-style, zero global RNG) ---

def _mix64(x: int) -> int:
    x = (x + 0x9E3779B97F4A7C15) & 0xFFFFFFFFFFFFFFFF
    x = ((x ^ (x >> 30)) * 0xBF58476D1CE4E5B9) & 0xFFFFFFFFFFFFFFFF
    x = ((x ^ (x >> 27)) * 0x94D049BB133111EB) & 0xFFFFFFFFFFFFFFFF
    x = x ^ (x >> 31)
    return x & 0xFFFFFFFFFFFFFFFF


def _hash_1d(ix: int, seed: int) -> float:
    h = _mix64((ix & 0xFFFFFFFFFFFFFFFF) ^ _mix64(seed & 0xFFFFFFFFFFFFFFFF))
    # Map top 53 bits to [-1.0, 1.0]
    return ((h >> 11) * (1.0 / (1 << 53))) * 2.0 - 1.0


def _hash_2d(ix: int, iy: int, seed: int) -> float:
    h = _mix64(
        (ix & 0xFFFFFFFFFFFFFFFF)
        ^ _mix64((iy & 0xFFFFFFFFFFFFFFFF) ^ _mix64(seed & 0xFFFFFFFFFFFFFFFF))
    )
    return ((h >> 11) * (1.0 / (1 << 53))) * 2.0 - 1.0


def _fade(t: float) -> float:
    return t * t * t * (t * (t * 6.0 - 15.0) + 10.0)


def _value_noise_1d(x: float, seed: int) -> float:
    i0 = math.floor(x)
    f = x - i0
    u = _fade(f)
    v0 = _hash_1d(i0, seed)
    v1 = _hash_1d(i0 + 1, seed)
    return v0 + (v1 - v0) * u


def _value_noise_2d(x: float, y: float, seed: int) -> float:
    ix = math.floor(x)
    iy = math.floor(y)
    fx = x - ix
    fy = y - iy
    u = _fade(fx)
    v = _fade(fy)
    v00 = _hash_2d(ix, iy, seed)
    v10 = _hash_2d(ix + 1, iy, seed)
    v01 = _hash_2d(ix, iy + 1, seed)
    v11 = _hash_2d(ix + 1, iy + 1, seed)
    nx0 = v00 + (v10 - v00) * u
    nx1 = v01 + (v11 - v01) * u
    return nx0 + (nx1 - nx0) * v


def wiggle_path(
    poly: np.ndarray,
    amp: float,
    freq: float = 4.0,
    seed: int = 0,
    closed: bool = True,
    subdivs: int = 4,
) -> np.ndarray:
    """Apply hash-deterministic per-vertex normal displacement (zero global RNG)."""
    pts = _dedup_consecutive(_as_poly(poly), closed=closed)
    n = len(pts)
    if n < 2:
        return pts.copy()

    sub = max(1, int(subdivs))
    amp = float(amp)
    freq = float(freq)
    seed = int(seed)

    # Subdivide segments
    n_segs = n if closed else (n - 1)
    sub_pts_list: List[np.ndarray] = []
    for i in range(n_segs):
        p0 = pts[i]
        p1 = pts[(i + 1) % n]
        ts = np.linspace(0.0, 1.0, sub, endpoint=False, dtype=np.float64)[:, None]
        sub_pts_list.append(p0 + ts * (p1 - p0))
    if not closed:
        sub_pts_list.append(pts[-1:].copy())
    spts = np.vstack(sub_pts_list)
    m = len(spts)
    if abs(amp) <= _EPS or m < 2:
        return spts

    # Compute cumulative arc length
    if closed:
        diffs = np.roll(spts, -1, axis=0) - spts
        seg_lens = np.hypot(diffs[:, 0], diffs[:, 1])
        total_len = float(np.sum(seg_lens))
        cum_s = np.concatenate(([0.0], np.cumsum(seg_lens[:-1])))
    else:
        diffs = spts[1:] - spts[:-1]
        seg_lens = np.hypot(diffs[:, 0], diffs[:, 1])
        total_len = float(np.sum(seg_lens))
        cum_s = np.concatenate(([0.0], np.cumsum(seg_lens)))

    if total_len <= _EPS:
        return spts

    # Compute smooth per-vertex normals
    normals = np.zeros((m, 2), dtype=np.float64)
    if closed:
        tangents = np.zeros_like(diffs)
        valid = seg_lens > _EPS
        tangents[valid] = diffs[valid] / seg_lens[valid, None]
        seg_n = np.column_stack((tangents[:, 1], -tangents[:, 0]))
        prev_n = np.roll(seg_n, 1, axis=0)
        avg_n = prev_n + seg_n
        alen = np.hypot(avg_n[:, 0], avg_n[:, 1])
        ok = alen > _EPS
        normals[ok] = avg_n[ok] / alen[ok, None]
        normals[~ok] = seg_n[~ok]
    else:
        tangents = np.zeros_like(diffs)
        valid = seg_lens > _EPS
        tangents[valid] = diffs[valid] / seg_lens[valid, None]
        seg_n = np.column_stack((tangents[:, 1], -tangents[:, 0]))
        normals[0] = seg_n[0]
        normals[-1] = seg_n[-1]
        if m > 2:
            avg_n = seg_n[:-1] + seg_n[1:]
            alen = np.hypot(avg_n[:, 0], avg_n[:, 1])
            ok = alen > _EPS
            normals[1:-1][ok] = avg_n[ok] / alen[ok, None]
            normals[1:-1][~ok] = seg_n[1:][~ok]

    # Deterministic noise evaluation (2D circle sampling for C2 seamless closed curves)
    disp = np.empty(m, dtype=np.float64)
    if closed:
        radius = max(1e-6, freq / (2.0 * math.pi))
        for i in range(m):
            ang = 2.0 * math.pi * (cum_s[i] / total_len)
            disp[i] = amp * _value_noise_2d(radius * math.cos(ang), radius * math.sin(ang), seed)
    else:
        for i in range(m):
            u = (cum_s[i] / total_len) * freq
            disp[i] = amp * _value_noise_1d(u, seed)

    return np.ascontiguousarray(spts + normals * disp[:, None], dtype=np.float64)


# ============================================================================
# 3. Stroke Craft (Dash, Cap, Join, Variable-Width Taper)
# ============================================================================

def _sample_polyline_at(pts: np.ndarray, cum_s: np.ndarray, s: float) -> np.ndarray:
    """Linearly interpolate a point at arc length ``s`` along ``pts``."""
    if s <= 0.0:
        return pts[0].copy()
    if s >= cum_s[-1]:
        return pts[-1].copy()
    idx = int(np.searchsorted(cum_s, s, side="right")) - 1
    idx = max(0, min(idx, len(pts) - 2))
    seg_len = cum_s[idx + 1] - cum_s[idx]
    if seg_len <= _EPS:
        return pts[idx].copy()
    t = (s - cum_s[idx]) / seg_len
    return pts[idx] + t * (pts[idx + 1] - pts[idx])


def _slice_polyline(pts: np.ndarray, cum_s: np.ndarray, s0: float, s1: float) -> np.ndarray:
    """Extract sub-polyline from arc length ``s0`` to ``s1`` preserving interior corners."""
    p_start = _sample_polyline_at(pts, cum_s, s0)
    p_end = _sample_polyline_at(pts, cum_s, s1)
    i0 = int(np.searchsorted(cum_s, s0, side="right"))
    i1 = int(np.searchsorted(cum_s, s1, side="left"))
    pieces = [p_start.reshape(1, 2)]
    if i0 < i1:
        pieces.append(pts[i0:i1])
    pieces.append(p_end.reshape(1, 2))
    return _dedup_consecutive(np.vstack(pieces), closed=False)


def dash_polyline(
    poly: np.ndarray,
    dash: Sequence[float],
    dash_offset: float = 0.0,
    closed: bool = False,
) -> List[np.ndarray]:
    """Exact arc-length dashing of a polyline with wrap-around ``dash_offset``."""
    pts = _dedup_consecutive(_as_poly(poly), closed=closed)
    if len(pts) < 2:
        return []
    if closed:
        pts = np.vstack((pts, pts[0:1]))

    pattern = [float(x) for x in dash if float(x) >= 0.0]
    if not pattern or sum(pattern) <= _EPS:
        return [pts.copy()]
    if len(pattern) % 2 == 1:
        pattern = pattern + pattern

    period = sum(pattern)
    if period <= _EPS:
        return [pts.copy()]

    diffs = pts[1:] - pts[:-1]
    seg_lens = np.hypot(diffs[:, 0], diffs[:, 1])
    cum_s = np.concatenate(([0.0], np.cumsum(seg_lens)))
    total_len = float(cum_s[-1])
    if total_len <= _EPS:
        return []

    offset = float(dash_offset) % period
    idx = 0
    while offset >= pattern[idx] - _EPS:
        offset -= pattern[idx]
        idx = (idx + 1) % len(pattern)
        if offset < 0.0:
            offset = 0.0
            break
    rem = pattern[idx] - offset
    is_on = (idx % 2) == 0

    out: List[np.ndarray] = []
    s_curr = 0.0
    while s_curr < total_len - _EPS:
        step = min(rem, total_len - s_curr)
        s_next = s_curr + step
        if is_on and step > _EPS:
            seg = _slice_polyline(pts, cum_s, s_curr, s_next)
            if len(seg) >= 2:
                out.append(seg)
        s_curr = s_next
        idx = (idx + 1) % len(pattern)
        rem = pattern[idx]
        is_on = (idx % 2) == 0

    return out


def _smoothstep(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return x * x * (3.0 - 2.0 * x)


def _subdivide_for_taper(
    pts: np.ndarray,
    taper_start: float,
    taper_end: float,
    min_taper_steps: int = 24,
) -> Tuple[np.ndarray, np.ndarray, float]:
    """Subdivide polyline so tapered zones have smooth arc-length sampling."""
    diffs = pts[1:] - pts[:-1]
    seg_lens = np.hypot(diffs[:, 0], diffs[:, 1])
    total_len = float(np.sum(seg_lens))
    if total_len <= _EPS:
        return pts, np.zeros(len(pts), dtype=np.float64), 0.0

    max_step = total_len / float(max(min_taper_steps, 16))
    if taper_start > _EPS:
        max_step = min(max_step, (taper_start * total_len) / float(min_taper_steps))
    if taper_end > _EPS:
        max_step = min(max_step, (taper_end * total_len) / float(min_taper_steps))
    max_step = max(max_step, total_len / 512.0)

    chunks: List[np.ndarray] = []
    for i in range(len(pts) - 1):
        sl = float(seg_lens[i])
        if sl <= _EPS:
            continue
        k = max(1, int(math.ceil(sl / max_step)))
        ts = np.linspace(0.0, 1.0, k, endpoint=False, dtype=np.float64)[:, None]
        chunks.append(pts[i] + ts * (pts[i + 1] - pts[i]))
    chunks.append(pts[-1:].copy())
    spts = _dedup_consecutive(np.vstack(chunks), closed=False)
    sdiffs = spts[1:] - spts[:-1]
    slens = np.hypot(sdiffs[:, 0], sdiffs[:, 1])
    cum_s = np.concatenate(([0.0], np.cumsum(slens)))
    return spts, cum_s, float(cum_s[-1])


def _arc_points(
    center: np.ndarray,
    radius: float,
    a_start: float,
    a_end: float,
    ccw: bool,
    step_rad: float = math.pi / 12.0,
) -> np.ndarray:
    """Sample circular arc from angle a_start to a_end in specified direction."""
    if ccw:
        da = (a_end - a_start) % (2.0 * math.pi)
    else:
        da = -((a_start - a_end) % (2.0 * math.pi))
    steps = max(2, int(math.ceil(abs(da) / step_rad)))
    ang = np.linspace(a_start, a_start + da, steps + 1, dtype=np.float64)
    return np.column_stack((center[0] + radius * np.cos(ang), center[1] + radius * np.sin(ang)))


def _stroke_open_polyline(
    pts: np.ndarray,
    width: float,
    cap: str,
    join: str,
    miter_limit: float,
    taper_start: float,
    taper_end: float,
) -> Optional[np.ndarray]:
    """Build a single closed CCW polygon representing a stroked open polyline."""
    pts = _dedup_consecutive(_as_poly(pts), closed=False)
    if len(pts) < 2:
        return None

    ts = max(0.0, min(1.0, float(taper_start)))
    te = max(0.0, min(1.0, float(taper_end)))
    has_taper = (ts > _EPS) or (te > _EPS)

    if has_taper:
        pts, cum_s, total_len = _subdivide_for_taper(pts, ts, te)
    else:
        diffs = pts[1:] - pts[:-1]
        seg_lens = np.hypot(diffs[:, 0], diffs[:, 1])
        cum_s = np.concatenate(([0.0], np.cumsum(seg_lens)))
        total_len = float(cum_s[-1])

    if total_len <= _EPS or len(pts) < 2:
        return None

    n = len(pts)
    diffs = pts[1:] - pts[:-1]
    seg_lens = np.hypot(diffs[:, 0], diffs[:, 1])
    tangents = diffs / seg_lens[:, None]
    # Left normal (-ty, tx), right normal (ty, -tx)
    n_left = np.column_stack((-tangents[:, 1], tangents[:, 0]))
    n_right = -n_left

    def _hw(idx: int) -> float:
        u = cum_s[idx] / total_len
        factor = 1.0
        if ts > _EPS and u < ts:
            factor *= _smoothstep(u / ts)
        if te > _EPS and (1.0 - u) < te:
            factor *= _smoothstep((1.0 - u) / te)
        return 0.5 * width * factor

    hws = np.array([_hw(i) for i in range(n)], dtype=np.float64)

    left_rail: List[np.ndarray] = []
    right_rail: List[np.ndarray] = []

    # Start points
    left_rail.append((pts[0] + hws[0] * n_left[0]).reshape(1, 2))
    right_rail.append((pts[0] + hws[0] * n_right[0]).reshape(1, 2))

    # Interior vertices
    for i in range(1, n - 1):
        p = pts[i]
        hw = hws[i]
        t_prev = tangents[i - 1]
        t_next = tangents[i]
        nl_prev, nl_next = n_left[i - 1], n_left[i]
        nr_prev, nr_next = n_right[i - 1], n_right[i]

        if hw <= _EPS:
            left_rail.append(p.reshape(1, 2))
            right_rail.append(p.reshape(1, 2))
            continue

        la, lb = p + hw * nl_prev, p + hw * nl_next
        ra, rb = p + hw * nr_prev, p + hw * nr_next
        turn = float(t_prev[0] * t_next[1] - t_prev[1] * t_next[0])

        def _append_outer(rail: List[np.ndarray], pa: np.ndarray, pb: np.ndarray, na: np.ndarray, nb: np.ndarray, ccw_arc: bool) -> None:
            if join == "bevel":
                rail.append(pa.reshape(1, 2))
                rail.append(pb.reshape(1, 2))
            elif join == "miter":
                denom = 1.0 + float(na[0] * nb[0] + na[1] * nb[1])
                if denom > 1e-12:
                    m_pt = p + hw * ((na + nb) / denom)
                    ratio = float(math.hypot(m_pt[0] - p[0], m_pt[1] - p[1])) / hw
                    if ratio <= miter_limit:
                        rail.append(m_pt.reshape(1, 2))
                        return
                rail.append(pa.reshape(1, 2))
                rail.append(pb.reshape(1, 2))
            else:  # round
                a1 = math.atan2(pa[1] - p[1], pa[0] - p[0])
                a2 = math.atan2(pb[1] - p[1], pb[0] - p[0])
                rail.append(_arc_points(p, hw, a1, a2, ccw=ccw_arc))

        def _append_inner(rail: List[np.ndarray], pa: np.ndarray, pb: np.ndarray) -> None:
            inter = _line_intersection(pa, t_prev, pb, t_next)
            if inter is not None:
                dist = float(math.hypot(inter[0] - p[0], inter[1] - p[1]))
                if dist <= max(miter_limit, 4.0) * hw + 1e-9:
                    rail.append(inter.reshape(1, 2))
                    return
            rail.append(pa.reshape(1, 2))
            rail.append(pb.reshape(1, 2))

        if turn > 1e-10:
            # Left turn -> right rail is OUTER (CCW sweep), left rail is INNER
            _append_inner(left_rail, la, lb)
            _append_outer(right_rail, ra, rb, nr_prev, nr_next, ccw_arc=True)
        elif turn < -1e-10:
            # Right turn -> left rail is OUTER (CW sweep), right rail is INNER
            _append_outer(left_rail, la, lb, nl_prev, nl_next, ccw_arc=False)
            _append_inner(right_rail, ra, rb)
        else:
            left_rail.append(lb.reshape(1, 2))
            right_rail.append(rb.reshape(1, 2))

    # End points
    left_rail.append((pts[-1] + hws[-1] * n_left[-1]).reshape(1, 2))
    right_rail.append((pts[-1] + hws[-1] * n_right[-1]).reshape(1, 2))

    L_arr = np.vstack(left_rail)
    R_arr = np.vstack(right_rail)

    # Assemble polygon in CCW order: right_rail (forward) -> end_cap -> reversed(left_rail) -> start_cap
    # Verify: moving along +x, right_rail is y=-hw (bottom), left_rail is y=+hw (top).
    # Bottom (+x) -> end_cap (up) -> Top (-x) -> start_cap (down) = CCW!
    chunks: List[np.ndarray] = [R_arr]

    # End cap (from R_arr[-1] to L_arr[-1])
    hw_end = hws[-1]
    t_end = tangents[-1]
    if hw_end > _EPS:
        if cap == "square":
            chunks.append((R_arr[-1] + hw_end * t_end).reshape(1, 2))
            chunks.append((L_arr[-1] + hw_end * t_end).reshape(1, 2))
        elif cap == "round":
            a1 = math.atan2(R_arr[-1, 1] - pts[-1, 1], R_arr[-1, 0] - pts[-1, 0])
            a2 = math.atan2(L_arr[-1, 1] - pts[-1, 1], L_arr[-1, 0] - pts[-1, 0])
            chunks.append(_arc_points(pts[-1], hw_end, a1, a2, ccw=True))

    chunks.append(L_arr[::-1])

    # Start cap (from L_arr[0] to R_arr[0])
    hw_start = hws[0]
    t_start = tangents[0]
    if hw_start > _EPS:
        if cap == "square":
            chunks.append((L_arr[0] - hw_start * t_start).reshape(1, 2))
            chunks.append((R_arr[0] - hw_start * t_start).reshape(1, 2))
        elif cap == "round":
            a1 = math.atan2(L_arr[0, 1] - pts[0, 1], L_arr[0, 0] - pts[0, 0])
            a2 = math.atan2(R_arr[0, 1] - pts[0, 1], R_arr[0, 0] - pts[0, 0])
            chunks.append(_arc_points(pts[0], hw_start, a1, a2, ccw=True))

    poly_out = _dedup_consecutive(np.vstack(chunks), closed=True)
    if len(poly_out) < 3:
        return None
    if polygon_signed_area(poly_out) < 0.0:
        poly_out = poly_out[::-1].copy()
    return np.ascontiguousarray(poly_out, dtype=np.float64)


def build_stroke_polygons(
    poly: np.ndarray,
    width: float,
    closed: bool = False,
    cap: str = "round",
    join: str = "round",
    miter_limit: float = 4.0,
    dash: Optional[Sequence[float]] = None,
    dash_offset: float = 0.0,
    taper_start: float = 0.0,
    taper_end: float = 0.0,
) -> List[np.ndarray]:
    """Expand a polyline into filled stroke polygons with cap, join, dash, and taper."""
    width = float(width)
    if width <= _EPS:
        return []
    if cap not in ("butt", "round", "square"):
        raise ValueError(f"Unsupported cap style: {cap!r}")
    if join not in ("miter", "round", "bevel"):
        raise ValueError(f"Unsupported join style: {join!r}")
    miter_limit = max(1.0, float(miter_limit))

    pts = _dedup_consecutive(_as_poly(poly), closed=closed)
    if len(pts) < 2:
        return []

    if dash is not None and len(dash) > 0:
        pieces = dash_polyline(pts, dash=dash, dash_offset=dash_offset, closed=closed)
        out: List[np.ndarray] = []
        for seg in pieces:
            sp = _stroke_open_polyline(
                seg,
                width=width,
                cap=cap,
                join=join,
                miter_limit=miter_limit,
                taper_start=taper_start,
                taper_end=taper_end,
            )
            if sp is not None:
                out.append(sp)
        return out

    has_taper = (float(taper_start) > _EPS) or (float(taper_end) > _EPS)

    if closed and not has_taper and len(pts) >= 3:
        # Uniform closed stroke: outer CCW contour (+w/2) + inner CW hole (-w/2)
        ccw = pts if polygon_signed_area(pts) >= 0.0 else pts[::-1].copy()
        hw = 0.5 * width
        outer = offset_path([ccw], +hw, join=join, miter_limit=miter_limit)
        inner = offset_path([ccw], -hw, join=join, miter_limit=miter_limit)
        out_polys: List[np.ndarray] = []
        for o in outer:
            out_polys.append(o if polygon_signed_area(o) >= 0.0 else o[::-1].copy())
        for h in inner:
            # Holes must be CW (negative signed area)
            out_polys.append(h if polygon_signed_area(h) <= 0.0 else h[::-1].copy())
        return out_polys

    if closed:
        pts = np.vstack((pts, pts[0:1]))

    sp = _stroke_open_polyline(
        pts,
        width=width,
        cap=cap,
        join=join,
        miter_limit=miter_limit,
        taper_start=taper_start,
        taper_end=taper_end,
    )
    return [sp] if sp is not None else []


# ============================================================================
# 4. Shape Repeater
# ============================================================================

def _transform_poly(
    poly: np.ndarray,
    tx: float,
    ty: float,
    rot_deg: float,
    scale: float,
) -> np.ndarray:
    pts = _as_poly(poly)
    if len(pts) == 0:
        return pts
    rad = math.radians(rot_deg)
    c = math.cos(rad) * scale
    s = math.sin(rad) * scale
    x = pts[:, 0]
    y = pts[:, 1]
    nx = c * x - s * y + tx
    ny = s * x + c * y + ty
    return np.ascontiguousarray(np.column_stack((nx, ny)), dtype=np.float64)


def apply_repeater(
    polys: List[np.ndarray],
    count: int,
    mode: str = "linear",
    step_pos: Tuple[float, float] = (0.0, 0.0),
    step_rot_deg: float = 0.0,
    step_scale: float = 1.0,
    step_opacity: float = 1.0,
    radius: float = 0.0,
    cols: int = 4,
) -> List[Tuple[List[np.ndarray], float]]:
    """Duplicate shapes in linear, radial, or grid arrangements with opacity decay."""
    if mode not in ("linear", "radial", "grid"):
        raise ValueError(f"Unsupported repeater mode: {mode!r}")
    count = int(count)
    if count <= 0 or not polys:
        return []

    sx, sy = float(step_pos[0]), float(step_pos[1])
    step_rot = float(step_rot_deg)
    s_scale = float(step_scale)
    s_opacity = float(step_opacity)
    rad_val = float(radius)
    cols_eff = max(1, int(cols))

    base_polys = [_as_poly(p) for p in polys]
    out: List[Tuple[List[np.ndarray], float]] = []

    for i in range(count):
        scale = s_scale ** i
        opacity = max(0.0, min(1.0, s_opacity ** i))

        if mode == "linear":
            tx = i * sx
            ty = i * sy
            rot = i * step_rot
        elif mode == "radial":
            ang_deg = (360.0 * i) / float(count)
            ang_rad = math.radians(ang_deg)
            tx = rad_val * math.cos(ang_rad) + i * sx
            ty = rad_val * math.sin(ang_rad) + i * sy
            rot = (i * step_rot) if abs(step_rot) > _EPS else ang_deg
        else:  # grid
            col = i % cols_eff
            row = i // cols_eff
            tx = col * sx
            ty = row * sy
            rot = i * step_rot

        transformed = [_transform_poly(p, tx, ty, rot, scale) for p in base_polys]
        out.append((transformed, float(opacity)))

    return out


# ============================================================================
# 5. True 2D Polygon Boolean Operations
# ============================================================================

def _winding_number(px: float, py: float, polys: Sequence[np.ndarray]) -> int:
    """Exact Dan Sunday winding number for point (px, py) against closed polygons."""
    wn = 0
    for poly in polys:
        if len(poly) < 3:
            continue
        x0 = poly[:, 0]
        y0 = poly[:, 1]
        x1 = np.roll(x0, -1)
        y1 = np.roll(y0, -1)

        # Upward crossings: y0 <= py < y1
        up = (y0 <= py) & (y1 > py)
        if np.any(up):
            cross = (x1[up] - x0[up]) * (py - y0[up]) - (px - x0[up]) * (y1[up] - y0[up])
            wn += int(np.sum(cross > 0.0))

        # Downward crossings: y0 > py >= y1
        down = (y0 > py) & (y1 <= py)
        if np.any(down):
            cross = (x1[down] - x0[down]) * (py - y0[down]) - (px - x0[down]) * (y1[down] - y0[down])
            wn -= int(np.sum(cross < 0.0))
    return wn


def _extract_segments(polys: Sequence[np.ndarray]) -> List[Tuple[float, float, float, float]]:
    segs: List[Tuple[float, float, float, float]] = []
    for poly in polys:
        pts = _dedup_consecutive(_as_poly(poly), closed=True)
        n = len(pts)
        if n < 3:
            continue
        for i in range(n):
            j = (i + 1) % n
            x0, y0 = float(pts[i, 0]), float(pts[i, 1])
            x1, y1 = float(pts[j, 0]), float(pts[j, 1])
            if (x1 - x0) ** 2 + (y1 - y0) ** 2 > _EPS * _EPS:
                segs.append((x0, y0, x1, y1))
    return segs


def _build_planar_arrangement(
    segs: List[Tuple[float, float, float, float]],
) -> Tuple[List[Tuple[float, float]], List[Tuple[int, int]]]:
    """Subdivide all intersecting/collinear segments and weld vertices deterministically."""
    n = len(segs)
    if n == 0:
        return [], []

    arr = np.asarray(segs, dtype=np.float64)
    min_x = np.minimum(arr[:, 0], arr[:, 2])
    max_x = np.maximum(arr[:, 0], arr[:, 2])
    min_y = np.minimum(arr[:, 1], arr[:, 3])
    max_y = np.maximum(arr[:, 1], arr[:, 3])

    splits: List[List[float]] = [[0.0, 1.0] for _ in range(n)]
    tol = 1e-10

    for i in range(n):
        ax, ay, bx, by = segs[i]
        d1x, d1y = bx - ax, by - ay
        l1_sq = d1x * d1x + d1y * d1y
        if l1_sq <= _EPS * _EPS:
            continue
        mxi, Mxi, myi, Myi = min_x[i], max_x[i], min_y[i], max_y[i]

        for j in range(i + 1, n):
            if Mxi < min_x[j] - tol or max_x[j] < mxi - tol:
                continue
            if Myi < min_y[j] - tol or max_y[j] < myi - tol:
                continue

            cx, cy, dx, dy = segs[j]
            d2x, d2y = dx - cx, dy - cy
            l2_sq = d2x * d2x + d2y * d2y
            if l2_sq <= _EPS * _EPS:
                continue

            denom = d1x * d2y - d1y * d2x
            rx, ry = cx - ax, cy - ay

            if abs(denom) > 1e-12 * math.sqrt(l1_sq * l2_sq):
                t = (rx * d2y - ry * d2x) / denom
                u = (rx * d1y - ry * d1x) / denom
                if -tol <= t <= 1.0 + tol and -tol <= u <= 1.0 + tol:
                    tc = max(0.0, min(1.0, t))
                    uc = max(0.0, min(1.0, u))
                    if tol < tc < 1.0 - tol:
                        splits[i].append(tc)
                    if tol < uc < 1.0 - tol:
                        splits[j].append(uc)
            else:
                # Parallel / collinear check
                perp = abs(rx * d1y - ry * d1x)
                if perp <= 1e-9 * math.sqrt(l1_sq):
                    # Project j's endpoints onto i
                    t_c = ((cx - ax) * d1x + (cy - ay) * d1y) / l1_sq
                    t_d = ((dx - ax) * d1x + (dy - ay) * d1y) / l1_sq
                    if tol < t_c < 1.0 - tol:
                        splits[i].append(t_c)
                    if tol < t_d < 1.0 - tol:
                        splits[i].append(t_d)
                    # Project i's endpoints onto j
                    u_a = ((ax - cx) * d2x + (ay - cy) * d2y) / l2_sq
                    u_b = ((bx - cx) * d2x + (by - cy) * d2y) / l2_sq
                    if tol < u_a < 1.0 - tol:
                        splits[j].append(u_a)
                    if tol < u_b < 1.0 - tol:
                        splits[j].append(u_b)

    # Spatial-hash vertex welding (deterministic)
    cell = 1e-7
    snap_sq = _SNAP_EPS * _SNAP_EPS
    verts: List[Tuple[float, float]] = []
    grid: Dict[Tuple[int, int], List[int]] = {}

    def _weld(px: float, py: float) -> int:
        gx = int(math.floor(px / cell))
        gy = int(math.floor(py / cell))
        for ox in (-1, 0, 1):
            for oy in (-1, 0, 1):
                bucket = grid.get((gx + ox, gy + oy))
                if bucket:
                    for vid in bucket:
                        vx, vy = verts[vid]
                        if (px - vx) ** 2 + (py - vy) ** 2 <= snap_sq:
                            return vid
        vid = len(verts)
        verts.append((px, py))
        grid.setdefault((gx, gy), []).append(vid)
        return vid

    edge_set = set()
    undir_edges: List[Tuple[int, int]] = []

    for i in range(n):
        ax, ay, bx, by = segs[i]
        ts = sorted(splits[i])
        uniq_t = [ts[0]]
        for t in ts[1:]:
            if t - uniq_t[-1] > 1e-10:
                uniq_t.append(t)
        dx, dy = bx - ax, by - ay
        for k in range(len(uniq_t) - 1):
            t0, t1 = uniq_t[k], uniq_t[k + 1]
            u = _weld(ax + t0 * dx, ay + t0 * dy)
            v = _weld(ax + t1 * dx, ay + t1 * dy)
            if u == v:
                continue
            key = (u, v) if u < v else (v, u)
            if key not in edge_set:
                edge_set.add(key)
                undir_edges.append(key)

    return verts, undir_edges


def _adaptive_probe_dist(
    mx: float,
    my: float,
    elen: float,
    self_idx: int,
    edge_segs: np.ndarray,
) -> float:
    """Choose a probe offset guaranteed not to cross any other edge in the arrangement."""
    base = min(1e-5 * elen, 1e-4)
    # Vectorized distance from midpoint (mx, my) to all other segments
    p0x = edge_segs[:, 0]
    p0y = edge_segs[:, 1]
    ex = edge_segs[:, 2] - p0x
    ey = edge_segs[:, 3] - p0y
    len_sq = ex * ex + ey * ey
    safe_lsq = np.where(len_sq > _EPS, len_sq, 1.0)
    t = np.clip(((mx - p0x) * ex + (my - p0y) * ey) / safe_lsq, 0.0, 1.0)
    qx = p0x + t * ex
    qy = p0y + t * ey
    d2 = (mx - qx) ** 2 + (my - qy) ** 2
    d2[self_idx] = float("inf")
    min_d = math.sqrt(float(np.min(d2))) if len(d2) > 1 else base
    return max(1e-11, min(base, 0.25 * min_d))


def _remove_collinear(poly: np.ndarray, tol: float = 1e-10) -> np.ndarray:
    """Remove redundant collinear vertices along straight edges of a closed polygon."""
    pts = _dedup_consecutive(poly, closed=True)
    n = len(pts)
    if n < 3:
        return pts
    keep: List[np.ndarray] = []
    for i in range(n):
        p_prev = pts[(i - 1) % n]
        p_curr = pts[i]
        p_next = pts[(i + 1) % n]
        v1 = p_curr - p_prev
        v2 = p_next - p_curr
        l1 = math.hypot(v1[0], v1[1])
        l2 = math.hypot(v2[0], v2[1])
        if l1 <= _EPS or l2 <= _EPS:
            continue
        cross = abs(v1[0] * v2[1] - v1[1] * v2[0]) / (l1 * l2)
        dot = (v1[0] * v2[0] + v1[1] * v2[1]) / (l1 * l2)
        if cross <= tol and dot > 0.0:
            continue
        keep.append(p_curr)
    return np.asarray(keep, dtype=np.float64) if len(keep) >= 3 else np.empty((0, 2), dtype=np.float64)


def _extract_cycles_from_half_edges(
    verts: List[Tuple[float, float]],
    half_edges: List[Tuple[int, int]],
) -> List[np.ndarray]:
    """Trace simple non-crossing cycles from directed half-edges (interior on left)."""
    if not half_edges:
        return []

    outgoing: Dict[int, List[int]] = {}
    for idx, (u, v) in enumerate(half_edges):
        outgoing.setdefault(u, []).append(idx)

    used = [False] * len(half_edges)
    cycles: List[np.ndarray] = []

    for start_idx in range(len(half_edges)):
        if used[start_idx]:
            continue
        loop_vids: List[int] = []
        curr_idx = start_idx
        guard = 0
        max_steps = len(half_edges) + 2

        while not used[curr_idx] and guard < max_steps:
            guard += 1
            used[curr_idx] = True
            u, v = half_edges[curr_idx]
            loop_vids.append(u)

            cands = [eidx for eidx in outgoing.get(v, ()) if not used[eidx]]
            if not cands:
                break
            if len(cands) == 1:
                curr_idx = cands[0]
            else:
                # Choose sharpest left turn (largest CCW angle from incoming back-vector)
                # so the interior stays strictly on the left without crossing pinch vertices.
                ux, uy = verts[u]
                vx, vy = verts[v]
                back_ang = math.atan2(uy - vy, ux - vx)
                best_idx = cands[0]
                best_ang = -1.0
                for eidx in cands:
                    _, w = half_edges[eidx]
                    wx, wy = verts[w]
                    out_ang = math.atan2(wy - vy, wx - vx)
                    ccw = (out_ang - back_ang) % (2.0 * math.pi)
                    if ccw <= 1e-12:
                        ccw = 2.0 * math.pi
                    if ccw > best_ang:
                        best_ang = ccw
                        best_idx = eidx
                curr_idx = best_idx

        if len(loop_vids) >= 3:
            poly = np.array([verts[vid] for vid in loop_vids], dtype=np.float64)
            poly = _remove_collinear(poly)
            if len(poly) >= 3 and abs(polygon_signed_area(poly)) > 1e-9:
                cycles.append(np.ascontiguousarray(poly, dtype=np.float64))

    # Deterministic ordering: outer CCW contours first (descending area), then CW holes
    def _sort_key(p: np.ndarray) -> Tuple[int, float, float, float]:
        a = polygon_signed_area(p)
        is_hole = 1 if a < 0.0 else 0
        return (is_hole, -abs(a), float(np.min(p[:, 0])), float(np.min(p[:, 1])))

    cycles.sort(key=_sort_key)
    return cycles


def boolean_op(
    polys_a: List[np.ndarray],
    polys_b: List[np.ndarray],
    op: str = "union",
) -> List[np.ndarray]:
    """Exact 2D polygon boolean operations (union, subtract, intersect, xor).

    Uses planar subdivision, adaptive-probe winding classification, and
    non-crossing directed half-edge cycle extraction. Outer boundaries are
    oriented CCW (signed area > 0) and holes are oriented CW (signed area < 0).
    """
    if op not in ("union", "subtract", "intersect", "xor"):
        raise ValueError(f"Unsupported boolean operation: {op!r}")

    clean_a = [_dedup_consecutive(_as_poly(p), closed=True) for p in polys_a]
    clean_a = [p for p in clean_a if len(p) >= 3 and abs(polygon_signed_area(p)) > 1e-10]
    clean_b = [_dedup_consecutive(_as_poly(p), closed=True) for p in polys_b]
    clean_b = [p for p in clean_b if len(p) >= 3 and abs(polygon_signed_area(p)) > 1e-10]

    if not clean_a and not clean_b:
        return []
    if not clean_a:
        return [p.copy() for p in clean_b] if op in ("union", "xor") else []
    if not clean_b:
        return [p.copy() for p in clean_a] if op in ("union", "subtract", "xor") else []

    segs = _extract_segments(clean_a) + _extract_segments(clean_b)
    verts, undir_edges = _build_planar_arrangement(segs)
    if not undir_edges:
        return []

    edge_segs = np.array(
        [[verts[u][0], verts[u][1], verts[v][0], verts[v][1]] for u, v in undir_edges],
        dtype=np.float64,
    )

    def _pred(in_a: bool, in_b: bool) -> bool:
        if op == "union":
            return in_a or in_b
        if op == "intersect":
            return in_a and in_b
        if op == "subtract":
            return in_a and not in_b
        return in_a != in_b  # xor

    kept_half_edges: List[Tuple[int, int]] = []

    for idx, (u, v) in enumerate(undir_edges):
        pu = verts[u]
        pv = verts[v]
        mx = 0.5 * (pu[0] + pv[0])
        my = 0.5 * (pu[1] + pv[1])
        dx = pv[0] - pu[0]
        dy = pv[1] - pu[1]
        elen = math.hypot(dx, dy)
        if elen <= _EPS:
            continue

        # Left unit normal of directed edge u -> v
        nx = -dy / elen
        ny = dx / elen
        probe = _adaptive_probe_dist(mx, my, elen, idx, edge_segs)

        lx, ly = mx + probe * nx, my + probe * ny
        rx, ry = mx - probe * nx, my - probe * ny

        in_a_l = _winding_number(lx, ly, clean_a) != 0
        in_b_l = _winding_number(lx, ly, clean_b) != 0
        res_l = _pred(in_a_l, in_b_l)

        in_a_r = _winding_number(rx, ry, clean_a) != 0
        in_b_r = _winding_number(rx, ry, clean_b) != 0
        res_r = _pred(in_a_r, in_b_r)

        if res_l and not res_r:
            kept_half_edges.append((u, v))
        elif res_r and not res_l:
            kept_half_edges.append((v, u))

    return _extract_cycles_from_half_edges(verts, kept_half_edges)


# ============================================================================
# KINE Engine v9.0 — AbsentMotion / Alight Motion Vector Extensions
# (`Band()` Tapered Stroke, Parametric Shapes, Stroke Align, Keyed Points)
# ============================================================================

def band_tapered_stroke_poly(
    pts: Sequence[Tuple[float, float]],
    radii: Sequence[float],
    cap_segments: int = 10,
) -> List[Tuple[float, float]]:
    """Exact port of AbsentMotion `drawing.cpp::Band()` external-tangent capsule envelope.

    Given polyline `pts` and per-vertex `radii`, computes the smooth analytical
    variable-width outline polygon (left envelope + end cap + right envelope + start cap).
    """
    n = min(len(pts), len(radii))
    if n == 0:
        return []
    if n == 1:
        cx, cy = float(pts[0][0]), float(pts[0][1])
        r = max(0.25, float(radii[0]))
        return [
            (cx + r * math.cos(2.0 * math.pi * k / max(6, cap_segments)),
             cy + r * math.sin(2.0 * math.pi * k / max(6, cap_segments)))
            for k in range(max(6, cap_segments))
        ]

    left_side: List[Tuple[float, float]] = []
    right_side: List[Tuple[float, float]] = []
    for i in range(n - 1):
        ax, ay = float(pts[i][0]), float(pts[i][1])
        bx, by = float(pts[i + 1][0]), float(pts[i + 1][1])
        r0 = max(0.05, float(radii[i]))
        r1 = max(0.05, float(radii[i + 1]))
        dx, dy = bx - ax, by - ay
        d = math.hypot(dx, dy)
        if d <= 1e-5:
            continue
        ux, uy = dx / d, dy / d
        nx, ny = -uy, ux
        # External tangent normal components (AbsentMotion `drawing.cpp::Band`)
        k = max(-0.999, min(0.999, (r0 - r1) / d))
        h = math.sqrt(max(0.0, 1.0 - k * k))
        m1x, m1y = k * ux + h * nx, k * uy + h * ny
        m2x, m2y = k * ux - h * nx, k * uy - h * ny
        left_side.append((ax + r0 * m1x, ay + r0 * m1y))
        left_side.append((bx + r1 * m1x, by + r1 * m1y))
        right_side.append((ax + r0 * m2x, ay + r0 * m2y))
        right_side.append((bx + r1 * m2x, by + r1 * m2y))

    if not left_side:
        return []
    right_side.reverse()
    poly = left_side + right_side
    return poly


def make_tapered_stroke(
    pts: Sequence[Tuple[float, float]],
    width_start: float = 12.0,
    width_end: float = 1.0,
    taper_power: float = 1.0,
) -> List[Tuple[float, float]]:
    """Build an Alight Motion `stroketaper` variable-width stroke polygon along `pts`."""
    n = len(pts)
    if n < 2:
        return band_tapered_stroke_poly(pts, [max(0.5, width_start * 0.5)] * n)
    # Arc-length parameterization so taper follows physical length uniformly
    cum = [0.0]
    for i in range(1, n):
        cum.append(cum[-1] + math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]))
    total = max(1e-6, cum[-1])
    pw = max(0.1, min(8.0, float(taper_power)))
    r_start = max(0.1, float(width_start) * 0.5)
    r_end = max(0.1, float(width_end) * 0.5)
    radii = [r_start + (r_end - r_start) * ((c / total) ** pw) for c in cum]
    return band_tapered_stroke_poly(pts, radii)


def make_callout_poly(
    w: float = 240.0,
    h: float = 120.0,
    corner_radius: float = 24.0,
    tail_x: float = -40.0,
    tail_y: float = -100.0,
    tail_width: float = 36.0,
) -> List[Tuple[float, float]]:
    """Alight Motion `.callout.roundrect` parametric speech-bubble polygon (Y-up)."""
    hw, hh = max(4.0, float(w) * 0.5), max(4.0, float(h) * 0.5)
    cr = max(0.0, min(float(corner_radius), hw * 0.48, hh * 0.48))
    tw = max(4.0, min(float(tail_width), hw * 0.8))
    tx = max(-hw + cr + tw * 0.5, min(hw - cr - tw * 0.5, float(tail_x)))
    ty = float(tail_y)

    pts: List[Tuple[float, float]] = []
    # Top-right corner
    for k in range(5):
        a = 0.0 + (math.pi * 0.5) * (k / 4.0)
        pts.append((hw - cr + cr * math.cos(a), hh - cr + cr * math.sin(a)))
    # Top-left corner
    for k in range(5):
        a = math.pi * 0.5 + (math.pi * 0.5) * (k / 4.0)
        pts.append((-hw + cr + cr * math.cos(a), hh - cr + cr * math.sin(a)))
    # Bottom-left corner
    for k in range(5):
        a = math.pi + (math.pi * 0.5) * (k / 4.0)
        pts.append((-hw + cr + cr * math.cos(a), -hh + cr + cr * math.sin(a)))
    # Bottom edge with speech tail pointing to (tail_x, ty)
    pts.append((tx - tw * 0.5, -hh))
    pts.append((float(tail_x), ty))
    pts.append((tx + tw * 0.5, -hh))
    # Bottom-right corner
    for k in range(5):
        a = 1.5 * math.pi + (math.pi * 0.5) * (k / 4.0)
        pts.append((hw - cr + cr * math.cos(a), -hh + cr + cr * math.sin(a)))
    return pts


def make_arrow_poly(
    length: float = 200.0,
    shaft_w: float = 36.0,
    head_w: float = 90.0,
    head_len: float = 70.0,
) -> List[Tuple[float, float]]:
    """Alight Motion `.arrow` parametric arrow polygon pointing +X."""
    hl = max(4.0, float(length) * 0.5)
    hlen = max(4.0, min(float(head_len), float(length) * 0.9))
    sw = max(2.0, float(shaft_w) * 0.5)
    hw = max(sw, float(head_w) * 0.5)
    neck_x = hl - hlen
    return [
        (-hl, -sw),
        (neck_x, -sw),
        (neck_x, -hw),
        (hl, 0.0),
        (neck_x, hw),
        (neck_x, sw),
        (-hl, sw),
    ]


def make_pie_poly(
    radius: float = 100.0,
    start_deg: float = 0.0,
    end_deg: float = 270.0,
    segments: int = 48,
) -> List[Tuple[float, float]]:
    """Alight Motion `.pie` parametric wedge polygon."""
    r = max(1.0, float(radius))
    s0 = math.radians(float(start_deg))
    s1 = math.radians(float(end_deg))
    n = max(4, int(segments))
    pts: List[Tuple[float, float]] = [(0.0, 0.0)]
    for i in range(n + 1):
        a = s0 + (s1 - s0) * (i / float(n))
        pts.append((r * math.cos(a), r * math.sin(a)))
    return pts


def make_plus_poly(
    w: float = 160.0,
    h: float = 160.0,
    stem_size: float = 52.0,
) -> List[Tuple[float, float]]:
    """Alight Motion `.plus` parametric cross polygon."""
    hw, hh = max(4.0, float(w) * 0.5), max(4.0, float(h) * 0.5)
    hs = max(2.0, min(float(stem_size) * 0.5, hw * 0.95, hh * 0.95))
    return [
        (-hs, hh), (hs, hh), (hs, hs), (hw, hs),
        (hw, -hs), (hs, -hs), (hs, -hh), (-hs, -hh),
        (-hs, -hs), (-hw, -hs), (-hw, hs), (-hs, hs),
    ]


def make_moon_poly(radius: float = 100.0, phase: float = 0.55, segments: int = 48) -> List[Tuple[float, float]]:
    """Alight Motion `.moon` parametric crescent polygon."""
    r = max(2.0, float(radius))
    ph = max(-0.95, min(0.95, float(phase)))
    n = max(8, int(segments))
    pts: List[Tuple[float, float]] = []
    # Outer semicircle (-90 to +90 deg)
    for i in range(n + 1):
        a = -math.pi * 0.5 + math.pi * (i / float(n))
        pts.append((r * math.cos(a), r * math.sin(a)))
    # Inner terminator ellipse (+90 back to -90 deg)
    for i in range(n + 1):
        a = math.pi * 0.5 - math.pi * (i / float(n))
        pts.append((r * ph * math.cos(a), r * math.sin(a)))
    return pts


def make_teardrop_poly(w: float = 120.0, h: float = 160.0, segments: int = 48) -> List[Tuple[float, float]]:
    """Alight Motion `.teardrop` parametric droplet polygon."""
    rx, ry = max(2.0, float(w) * 0.5), max(2.0, float(h) * 0.5)
    n = max(12, int(segments))
    pts: List[Tuple[float, float]] = []
    for i in range(n):
        t = 2.0 * math.pi * (i / float(n))
        x = rx * math.sin(t) * (math.sin(t * 0.5) ** 2) * 1.45
        y = -ry * math.cos(t)
        pts.append((x, y))
    return pts


def offset_polygon_align(
    poly: Sequence[Tuple[float, float]],
    stroke_width: float,
    align: str = "centered",
) -> List[Tuple[float, float]]:
    """Offset a closed CCW polygon inward (`inside`) or outward (`outside`) by half stroke width."""
    mode = str(align).lower()
    if mode in ("centered", "center") or len(poly) < 3 or stroke_width <= 0.0:
        return list(poly)
    sign = -1.0 if mode == "inside" else 1.0
    delta = sign * float(stroke_width) * 0.5
    n = len(poly)
    out: List[Tuple[float, float]] = []
    # Ensure consistent winding sign
    area = sum(poly[i][0] * poly[(i + 1) % n][1] - poly[(i + 1) % n][0] * poly[i][1] for i in range(n))
    w_sign = 1.0 if area >= 0.0 else -1.0
    for i in range(n):
        px, py = poly[(i - 1) % n]
        cx, cy = poly[i]
        nx, ny = poly[(i + 1) % n]
        e1x, e1y = cx - px, cy - py
        e2x, e2y = nx - cx, ny - cy
        l1 = max(1e-6, math.hypot(e1x, e1y))
        l2 = max(1e-6, math.hypot(e2x, e2y))
        # Outward normals for CCW polygon
        n1x, n1y = w_sign * (e1y / l1), w_sign * (-e1x / l1)
        n2x, n2y = w_sign * (e2y / l2), w_sign * (-e2x / l2)
        bx, by = n1x + n2x, n1y + n2y
        bl = math.hypot(bx, by)
        if bl < 1e-6:
            out.append((cx + n1x * delta, cy + n1y * delta))
        else:
            bx, by = bx / bl, by / bl
            denom = max(0.35, bx * n1x + by * n1y)
            miter = delta / denom
            out.append((cx + bx * miter, cy + by * miter))
    return out


def eval_keyed_points(
    pts_a: Sequence[Tuple[float, float]],
    pts_b: Sequence[Tuple[float, float]],
    u: float,
) -> List[Tuple[float, float]]:
    """Interpolate per-vertex keyframed Bezier/polygon points (`keyedPoints` support)."""
    if not pts_a:
        return list(pts_b)
    if not pts_b:
        return list(pts_a)
    t = max(0.0, min(1.0, float(u)))
    n = min(len(pts_a), len(pts_b))
    return [
        (pts_a[i][0] + (pts_b[i][0] - pts_a[i][0]) * t,
         pts_a[i][1] + (pts_b[i][1] - pts_a[i][1]) * t)
        for i in range(n)
    ]


# ═══════════════════════════════════════════════════════════════════════════════
# KINE v10.0 — Complete 19 AbsentMotion Shapes + `Convert to Vector` Bezier Engine
# ═══════════════════════════════════════════════════════════════════════════════

def make_multifoil_poly(
    w: float,
    h: float,
    lobes: int = 5,
    inner_ratio: float = 0.58,
    samples_per_lobe: int = 16,
) -> List[Tuple[float, float]]:
    """AbsentMotion `Multifoil` (scalloped/clover petal) closed polygon."""
    n_lobes = max(3, int(lobes))
    rx = max(1e-3, float(w) * 0.5)
    ry = max(1e-3, float(h) * 0.5)
    ir = max(0.15, min(0.98, float(inner_ratio)))
    total = n_lobes * max(6, int(samples_per_lobe))
    pts: List[Tuple[float, float]] = []
    for i in range(total):
        th = (2.0 * math.pi * i) / float(total) - math.pi * 0.5
        # Smooth multifoil lobe radius modulation
        wave = abs(math.cos(0.5 * n_lobes * th))
        r = ir + (1.0 - ir) * (wave ** 0.65)
        pts.append((rx * r * math.cos(th), ry * r * math.sin(th)))
    return pts


def make_stamp_poly(
    w: float,
    h: float,
    notches_x: int = 8,
    notches_y: int = 6,
    notch_depth: float = 0.06,
) -> List[Tuple[float, float]]:
    """AbsentMotion `Stamp` (perforated postage-stamp border) closed polygon."""
    hw = max(1e-3, float(w) * 0.5)
    hh = max(1e-3, float(h) * 0.5)
    nx = max(2, int(notches_x))
    ny = max(2, int(notches_y))
    d = max(0.01, min(0.25, float(notch_depth))) * min(w, h)
    pts: List[Tuple[float, float]] = []
    sub = 6

    def _add_edge(x0: float, y0: float, x1: float, y1: float, count: int, nx_in: float, ny_in: float) -> None:
        for k in range(count):
            t0 = k / float(count)
            t1 = (k + 1) / float(count)
            for s in range(sub):
                u = s / float(sub)
                t = t0 + (t1 - t0) * u
                # Semicircular inward notch in middle 60% of each tooth
                indent = 0.0
                if 0.2 <= u <= 0.8:
                    v = (u - 0.5) / 0.3
                    indent = d * math.sqrt(max(0.0, 1.0 - v * v))
                px = x0 + (x1 - x0) * t + nx_in * indent
                py = y0 + (y1 - y0) * t + ny_in * indent
                pts.append((px, py))

    _add_edge(-hw, -hh, hw, -hh, nx, 0.0, 1.0)
    _add_edge(hw, -hh, hw, hh, ny, -1.0, 0.0)
    _add_edge(hw, hh, -hw, hh, nx, 0.0, -1.0)
    _add_edge(-hw, hh, -hw, -hh, ny, 1.0, 0.0)
    return pts


def make_wideline_poly(
    w: float,
    h: float,
    thickness: float = 0.22,
    cap_round: bool = True,
) -> List[Tuple[float, float]]:
    """AbsentMotion `WideLine` (thick line segment with optional rounded caps)."""
    hw = max(1e-3, float(w) * 0.5)
    hh = max(1e-3, float(h) * 0.5)
    half_t = max(1e-3, min(hh, float(thickness) * min(w, h) * 0.5))
    if not cap_round:
        return [(-hw, -half_t), (hw, -half_t), (hw, half_t), (-hw, half_t)]
    r = min(half_t, hw * 0.5)
    x_in = max(0.0, hw - r)
    pts: List[Tuple[float, float]] = []
    segs = 10
    # Right cap (-pi/2 to +pi/2)
    for i in range(segs + 1):
        th = -0.5 * math.pi + math.pi * (i / float(segs))
        pts.append((x_in + r * math.cos(th), r * math.sin(th)))
    # Left cap (+pi/2 to 3*pi/2)
    for i in range(segs + 1):
        th = 0.5 * math.pi + math.pi * (i / float(segs))
        pts.append((-x_in + r * math.cos(th), r * math.sin(th)))
    return pts


from dataclasses import dataclass
from typing import Any, Optional

@dataclass
class BezierNode:
    """Editable cubic Bezier anchor node (AbsentMotion `Edit Points` / `Convert to Vector`)."""
    x: float
    y: float
    in_dx: float = 0.0     # Relative incoming handle vector (cp_in = (x + in_dx, y + in_dy))
    in_dy: float = 0.0
    out_dx: float = 0.0    # Relative outgoing handle vector (cp_out = (x + out_dx, y + out_dy))
    out_dy: float = 0.0
    node_type: str = "corner"  # "corner" | "smooth" | "symmetric"


class EditableVectorPath:
    """Full editable cubic Bezier vector path with exact de Casteljau subdivision & morphing."""

    def __init__(self, nodes: Sequence[BezierNode], closed: bool = True) -> None:
        self.nodes: List[BezierNode] = [
            BezierNode(
                float(n.x), float(n.y),
                float(n.in_dx), float(n.in_dy),
                float(n.out_dx), float(n.out_dy),
                str(n.node_type),
            )
            for n in nodes
        ]
        self.closed: bool = bool(closed)

    def move_node(self, idx: int, new_x: float, new_y: float) -> None:
        """Translate anchor node `idx` (handles remain rigidly attached)."""
        n = self.nodes[int(idx) % len(self.nodes)]
        n.x = float(new_x)
        n.y = float(new_y)

    def set_handle(
        self,
        idx: int,
        which: str,
        dx: float,
        dy: float,
        node_type: Optional[str] = None,
    ) -> None:
        """Edit incoming or outgoing handle while enforcing smooth/symmetric constraints."""
        n = self.nodes[int(idx) % len(self.nodes)]
        if node_type is not None:
            n.node_type = str(node_type).lower()
        dx_f, dy_f = float(dx), float(dy)
        if which == "in":
            n.in_dx, n.in_dy = dx_f, dy_f
            if n.node_type == "symmetric":
                n.out_dx, n.out_dy = -dx_f, -dy_f
            elif n.node_type == "smooth":
                l_in = math.hypot(dx_f, dy_f)
                l_out = math.hypot(n.out_dx, n.out_dy)
                if l_in > 1e-8 and l_out > 1e-8:
                    n.out_dx = (-dx_f / l_in) * l_out
                    n.out_dy = (-dy_f / l_in) * l_out
        else:
            n.out_dx, n.out_dy = dx_f, dy_f
            if n.node_type == "symmetric":
                n.in_dx, n.in_dy = -dx_f, -dy_f
            elif n.node_type == "smooth":
                l_out = math.hypot(dx_f, dy_f)
                l_in = math.hypot(n.in_dx, n.in_dy)
                if l_out > 1e-8 and l_in > 1e-8:
                    n.in_dx = (-dx_f / l_out) * l_in
                    n.in_dy = (-dy_f / l_out) * l_in

    def insert_node(self, seg_idx: int, t: float = 0.5) -> int:
        """Exact de Casteljau cubic Bezier subdivision at parameter t in (0, 1).

        Preserves the geometric curve identically (0.0 numerical error up to float64).
        Returns the index of the newly inserted node.
        """
        n_count = len(self.nodes)
        if n_count < 2:
            raise ValueError("Need at least 2 nodes to subdivide a segment")
        max_seg = n_count if self.closed else (n_count - 1)
        si = int(seg_idx) % max_seg
        sj = (si + 1) % n_count
        u = max(1e-6, min(1.0 - 1e-6, float(t)))
        om = 1.0 - u

        a = self.nodes[si]
        b = self.nodes[sj]
        p0 = (a.x, a.y)
        p1 = (a.x + a.out_dx, a.y + a.out_dy)
        p2 = (b.x + b.in_dx, b.y + b.in_dy)
        p3 = (b.x, b.y)

        # Level 1
        q0 = (om * p0[0] + u * p1[0], om * p0[1] + u * p1[1])
        q1 = (om * p1[0] + u * p2[0], om * p1[1] + u * p2[1])
        q2 = (om * p2[0] + u * p3[0], om * p2[1] + u * p3[1])
        # Level 2
        r0 = (om * q0[0] + u * q1[0], om * q0[1] + u * q1[1])
        r1 = (om * q1[0] + u * q2[0], om * q1[1] + u * q2[1])
        # Level 3 (exact point on curve)
        s0 = (om * r0[0] + u * r1[0], om * r0[1] + u * r1[1])

        a.out_dx, a.out_dy = q0[0] - a.x, q0[1] - a.y
        b.in_dx, b.in_dy = q2[0] - b.x, q2[1] - b.y
        mid = BezierNode(
            x=s0[0],
            y=s0[1],
            in_dx=r0[0] - s0[0],
            in_dy=r0[1] - s0[1],
            out_dx=r1[0] - s0[0],
            out_dy=r1[1] - s0[1],
            node_type="smooth",
        )
        ins_pos = si + 1
        self.nodes.insert(ins_pos, mid)
        return ins_pos

    def delete_node(self, idx: int) -> None:
        """Delete anchor node `idx` (requires >= 3 nodes for closed, >= 2 for open)."""
        min_keep = 3 if self.closed else 2
        if len(self.nodes) <= min_keep:
            return
        self.nodes.pop(int(idx) % len(self.nodes))

    def eval_segment(self, seg_idx: int, t: float) -> Tuple[float, float]:
        """Evaluate cubic Bezier segment `seg_idx` at parameter t in [0, 1]."""
        n_count = len(self.nodes)
        si = int(seg_idx) % (n_count if self.closed else max(1, n_count - 1))
        sj = (si + 1) % n_count
        a = self.nodes[si]
        b = self.nodes[sj]
        u = max(0.0, min(1.0, float(t)))
        om = 1.0 - u
        p0x, p0y = a.x, a.y
        p1x, p1y = a.x + a.out_dx, a.y + a.out_dy
        p2x, p2y = b.x + b.in_dx, b.y + b.in_dy
        p3x, p3y = b.x, b.y
        x = (om ** 3) * p0x + 3.0 * (om ** 2) * u * p1x + 3.0 * om * (u ** 2) * p2x + (u ** 3) * p3x
        y = (om ** 3) * p0y + 3.0 * (om ** 2) * u * p1y + 3.0 * om * (u ** 2) * p2y + (u ** 3) * p3y
        return (x, y)

    def flatten(self, steps_per_seg: int = 16) -> np.ndarray:
        """Flatten editable cubic Bezier path into `(N, 2)` float64 polyline for rasterization."""
        n_count = len(self.nodes)
        if n_count == 0:
            return np.zeros((0, 2), dtype=np.float64)
        if n_count == 1:
            return np.array([[self.nodes[0].x, self.nodes[0].y]], dtype=np.float64)
        segs = n_count if self.closed else (n_count - 1)
        st = max(2, int(steps_per_seg))
        pts: List[Tuple[float, float]] = []
        for s in range(segs):
            for k in range(st):
                pts.append(self.eval_segment(s, k / float(st)))
        if not self.closed:
            pts.append((self.nodes[-1].x, self.nodes[-1].y))
        return np.asarray(pts, dtype=np.float64)

    def to_svg_d(self, precision: int = 3) -> str:
        """Export editable path to canonical SVG `d` string (`M ... C ... Z`)."""
        n_count = len(self.nodes)
        if n_count == 0:
            return ""
        fmt = f"{{:.{max(0, int(precision))}f}}"
        parts = [f"M {fmt.format(self.nodes[0].x)} {fmt.format(self.nodes[0].y)}"]
        segs = n_count if self.closed else (n_count - 1)
        for s in range(segs):
            a = self.nodes[s]
            b = self.nodes[(s + 1) % n_count]
            c1x, c1y = a.x + a.out_dx, a.y + a.out_dy
            c2x, c2y = b.x + b.in_dx, b.y + b.in_dy
            parts.append(
                f"C {fmt.format(c1x)} {fmt.format(c1y)} "
                f"{fmt.format(c2x)} {fmt.format(c2y)} "
                f"{fmt.format(b.x)} {fmt.format(b.y)}"
            )
        if self.closed:
            parts.append("Z")
        return " ".join(parts)

    def interpolate(self, other: "EditableVectorPath", u: float) -> "EditableVectorPath":
        """Interpolate node positions and Bezier handles between two vector shapes."""
        t = max(0.0, min(1.0, float(u)))
        n_a = len(self.nodes)
        n_b = len(other.nodes)
        if n_a == 0 or n_b == 0:
            return EditableVectorPath(self.nodes, self.closed)
        # Match node counts cleanly by subdividing the shorter path
        pa = EditableVectorPath(self.nodes, self.closed)
        pb = EditableVectorPath(other.nodes, other.closed)
        while len(pa.nodes) < len(pb.nodes):
            pa.insert_node(len(pa.nodes) - 1, 0.5)
        while len(pb.nodes) < len(pa.nodes):
            pb.insert_node(len(pb.nodes) - 1, 0.5)
        out_nodes: List[BezierNode] = []
        for a, b in zip(pa.nodes, pb.nodes):
            out_nodes.append(BezierNode(
                x=a.x + (b.x - a.x) * t,
                y=a.y + (b.y - a.y) * t,
                in_dx=a.in_dx + (b.in_dx - a.in_dx) * t,
                in_dy=a.in_dy + (b.in_dy - a.in_dy) * t,
                out_dx=a.out_dx + (b.out_dx - a.out_dx) * t,
                out_dy=a.out_dy + (b.out_dy - a.out_dy) * t,
                node_type=a.node_type,
            ))
        return EditableVectorPath(out_nodes, closed=self.closed)


def _polygon_to_editable_path(pts: Sequence[Tuple[float, float]], closed: bool = True) -> EditableVectorPath:
    """Convert a polygon vertex list into a corner-node EditableVectorPath."""
    nodes = [BezierNode(float(x), float(y), 0.0, 0.0, 0.0, 0.0, "corner") for (x, y) in pts]
    return EditableVectorPath(nodes, closed=closed)


def convert_shape_to_vector(
    kind: str,
    w: float = 200.0,
    h: float = 200.0,
    **params: Any,
) -> EditableVectorPath:
    """AbsentMotion `Convert to Vector` — converts any of the 19 parametric AM shapes into
    an `EditableVectorPath` with true cubic Bezier handles (exact 4-node kappa ellipse,
    exact rounded-rect arcs, or editable polygon vertices).
    """
    k = str(kind or "rect").strip().lower()
    hw = max(1e-3, float(w) * 0.5)
    hh = max(1e-3, float(h) * 0.5)
    rad = min(hw, hh)
    # Exact cubic Bezier kappa = 4*(sqrt(2)-1)/3 for circular/elliptical arcs
    kappa = 0.5522847498307936

    def _from_polys(polys_out: Any, closed: bool = True) -> EditableVectorPath:
        if isinstance(polys_out, tuple) and len(polys_out) == 2 and isinstance(polys_out[1], bool):
            polys_out, closed = polys_out
        if isinstance(polys_out, list) and polys_out:
            first = polys_out[0]
            if isinstance(first, np.ndarray):
                pts = [(float(pt[0]), float(pt[1])) for pt in first]
                return _polygon_to_editable_path(pts, closed=closed)
            if isinstance(first, (tuple, list)) and len(first) == 2 and isinstance(first[0], (int, float)):
                pts = [(float(pt[0]), float(pt[1])) for pt in polys_out]
                return _polygon_to_editable_path(pts, closed=closed)
        return _polygon_to_editable_path([(-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh)], closed=True)

    if k in ("ellipse", "circle", "oval"):
        kx, ky = hw * kappa, hh * kappa
        return EditableVectorPath([
            BezierNode(0.0, -hh, -kx, 0.0, kx, 0.0, "symmetric"),
            BezierNode(hw, 0.0, 0.0, -ky, 0.0, ky, "symmetric"),
            BezierNode(0.0, hh, kx, 0.0, -kx, 0.0, "symmetric"),
            BezierNode(-hw, 0.0, 0.0, ky, 0.0, -ky, "symmetric"),
        ], closed=True)

    if k in ("rect", "quad", "box"):
        r = max(0.0, min(hw, hh, float(params.get("radius", params.get("r", 0.0)))))
        if r <= 1e-4:
            return _polygon_to_editable_path([(-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh)], closed=True)
        kr = r * kappa
        return EditableVectorPath([
            BezierNode(-hw + r, -hh, -kr, 0.0, 0.0, 0.0, "corner"),
            BezierNode(hw - r, -hh, 0.0, 0.0, kr, 0.0, "corner"),
            BezierNode(hw, -hh + r, 0.0, -kr, 0.0, 0.0, "corner"),
            BezierNode(hw, hh - r, 0.0, 0.0, 0.0, kr, "corner"),
            BezierNode(hw - r, hh, kr, 0.0, 0.0, 0.0, "corner"),
            BezierNode(-hw + r, hh, 0.0, 0.0, -kr, 0.0, "corner"),
            BezierNode(-hw, hh - r, 0.0, kr, 0.0, 0.0, "corner"),
            BezierNode(-hw, -hh + r, 0.0, 0.0, 0.0, -kr, "corner"),
        ], closed=True)

    if k in ("roundrect", "pill", "capsule"):
        r = min(hw, hh) if k in ("pill", "capsule") else float(params.get("radius", min(hw, hh) * 0.25))
        return convert_shape_to_vector("rect", w, h, radius=r)

    if k == "triangle":
        return _from_polys(make_poly_regular(3, rad, corner_r=float(params.get("corner_r", 0.0))), closed=True)
    if k == "penta":
        return _from_polys(make_poly_regular(5, rad, corner_r=float(params.get("corner_r", 0.0))), closed=True)
    if k in ("poly", "polygon"):
        sides = int(params.get("sides", 6))
        return _from_polys(make_poly_regular(sides, rad, corner_r=float(params.get("corner_r", 0.0))), closed=True)
    if k == "star":
        return _from_polys(
            make_star_poly(
                points=int(params.get("points", 5)),
                r_outer=rad,
                r_inner=rad * float(params.get("inner_ratio", 0.45)),
                corner_r=float(params.get("corner_r", 0.0)),
            ),
            closed=True,
        )
    if k == "arrow":
        return _from_polys(
            make_arrow_poly(
                length=float(w),
                shaft_w=float(h) * float(params.get("shaft_ratio", 0.35)),
                head_w=float(h),
                head_len=float(w) * float(params.get("head_ratio", 0.35)),
            ),
            closed=True,
        )
    if k == "callout":
        return _from_polys(
            make_callout_poly(
                w, h,
                corner_radius=float(params.get("corner_r", 16.0)),
                tail_x=float(params.get("tail_x", 0.0)),
                tail_y=float(params.get("tail_y", -hh * 1.5)),
                tail_width=float(params.get("tail_w", 28.0)),
            ),
            closed=True,
        )
    if k in ("plus", "cross"):
        return _from_polys(
            make_plus_poly(w, h, stem_size=float(params.get("stem_size", min(w, h) * 0.32))),
            closed=True,
        )
    if k == "pie":
        return _from_polys(
            make_pie_poly(rad, start_deg=float(params.get("start_deg", 0.0)), end_deg=float(params.get("end_deg", 270.0))),
            closed=True,
        )
    if k in ("ring", "arc"):
        th = float(params.get("thickness", rad * 0.35 if k == "ring" else 0.0))
        return _from_polys(
            make_arc_poly(rad, start_deg=float(params.get("start_deg", 0.0)), end_deg=float(params.get("end_deg", 360.0 if k == "ring" else 180.0)), thickness=th),
        )
    if k == "moon":
        return _from_polys(make_moon_poly(rad, phase=float(params.get("phase", 0.45))), closed=True)
    if k == "teardrop":
        return _from_polys(make_teardrop_poly(w, h), closed=True)
    if k == "multifoil":
        return _from_polys(
            make_multifoil_poly(w, h, lobes=int(params.get("lobes", 5)), inner_ratio=float(params.get("inner_ratio", 0.58))),
            closed=True,
        )
    if k == "stamp":
        return _from_polys(
            make_stamp_poly(w, h, notches_x=int(params.get("notches_x", 8)), notches_y=int(params.get("notches_y", 6))),
            closed=True,
        )
    if k == "wideline":
        return _from_polys(
            make_wideline_poly(w, h, thickness=float(params.get("thickness", 0.22))),
            closed=True,
        )
    if k == "heart":
        # Exact parametric heart curve normalized to (w, h)
        pts = []
        n_s = max(24, int(params.get("samples", 48)))
        for i in range(n_s):
            th = 2.0 * math.pi * i / float(n_s)
            hx = 16.0 * (math.sin(th) ** 3)
            hy = -(13.0 * math.cos(th) - 5.0 * math.cos(2.0 * th) - 2.0 * math.cos(3.0 * th) - math.cos(4.0 * th))
            pts.append((hx / 16.0 * hw, hy / 17.0 * hh))
        return _polygon_to_editable_path(pts, closed=True)
    if k == "line":
        return _polygon_to_editable_path([(-hw, 0.0), (hw, 0.0)], closed=False)
    return convert_shape_to_vector("rect", w, h)
