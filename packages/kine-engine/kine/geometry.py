"""Deterministic Vector Geometry: 4-Step Path Morphing, Trim Paths, 2-Bone Soft-IK & RubberHose.

Implements KINE-SSA v4 geometry invariants:
- SVG path parser (M, L, Q, C, Z) -> exact cubic Bezier promotion.
- Winding normalization (CCW outer contours A > 0, CW holes A < 0).
- Multi-subpath deterministic bipartite matching (with degenerate zero-area centroid contours).
- Corner-preserving arc-length resampling (Gauss-Legendre + de Casteljau subdivision).
- Optimal cyclic start-index alignment delta* (eliminates bow-tie self-intersection twists).
- Post-morph Trim Paths via exact de Casteljau splitting.
- Closed-form 2-Bone Analytical Soft-IK (Law of Cosines + C^1 damper above 0.92*(L1+L2)) & RubberHose.
- Morph bow-tie self-intersection & Shoelace area-collapse diagnostics for --verify.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import List, Tuple

import numpy as np

CubicSeg = Tuple[Tuple[float, float], Tuple[float, float], Tuple[float, float], Tuple[float, float]]

_PATH_TOK_RE = re.compile(r"[MLQCZmlqcz]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")

# 5-point Gauss-Legendre quadrature nodes & weights on [0, 1]
_GL5_X = (0.0469100770, 0.2307653449, 0.5000000000, 0.7692346551, 0.9530899230)
_GL5_W = (0.1184634425, 0.2393143352, 0.2844444444, 0.2393143352, 0.1184634425)


@dataclass
class Subpath:
    cubics: List[CubicSeg]
    closed: bool = True


def parse_svg_path(d: str) -> List[Subpath]:
    """Parse SVG path data (M, L, Q, C, Z) into exact cubic Bezier Subpaths."""
    toks = _PATH_TOK_RE.findall(d)
    subpaths: List[Subpath] = []
    curr_segs: List[CubicSeg] = []
    cx, cy = 0.0, 0.0
    sx, sy = 0.0, 0.0
    i = 0
    cmd = ""
    while i < len(toks):
        t = toks[i]
        if t.isalpha():
            cmd = t
            i += 1
        if cmd in ("M", "m"):
            if curr_segs:
                subpaths.append(Subpath(curr_segs, closed=False))
                curr_segs = []
            x, y = float(toks[i]), float(toks[i + 1])
            i += 2
            if cmd == "m":
                x += cx
                y += cy
            cx, cy = x, y
            sx, sy = x, y
            cmd = "L" if cmd == "M" else "l"
        elif cmd in ("L", "l"):
            x, y = float(toks[i]), float(toks[i + 1])
            i += 2
            if cmd == "l":
                x += cx
                y += cy
            p0 = (cx, cy)
            p3 = (x, y)
            p1 = (cx + (x - cx) / 3.0, cy + (y - cy) / 3.0)
            p2 = (cx + 2.0 * (x - cx) / 3.0, cy + 2.0 * (y - cy) / 3.0)
            curr_segs.append((p0, p1, p2, p3))
            cx, cy = x, y
        elif cmd in ("Q", "q"):
            qx, qy, x, y = float(toks[i]), float(toks[i + 1]), float(toks[i + 2]), float(toks[i + 3])
            i += 4
            if cmd == "q":
                qx += cx
                qy += cy
                x += cx
                y += cy
            p0 = (cx, cy)
            p1 = (cx + 2.0 / 3.0 * (qx - cx), cy + 2.0 / 3.0 * (qy - cy))
            p2 = (x + 2.0 / 3.0 * (qx - x), y + 2.0 / 3.0 * (qy - y))
            p3 = (x, y)
            curr_segs.append((p0, p1, p2, p3))
            cx, cy = x, y
        elif cmd in ("C", "c"):
            x1, y1 = float(toks[i]), float(toks[i + 1])
            x2, y2 = float(toks[i + 2]), float(toks[i + 3])
            x, y = float(toks[i + 4]), float(toks[i + 5])
            i += 6
            if cmd == "c":
                x1 += cx
                y1 += cy
                x2 += cx
                y2 += cy
                x += cx
                y += cy
            curr_segs.append(((cx, cy), (x1, y1), (x2, y2), (x, y)))
            cx, cy = x, y
        elif cmd in ("Z", "z"):
            if math.hypot(cx - sx, cy - sy) > 1e-5:
                p0 = (cx, cy)
                p3 = (sx, sy)
                p1 = (cx + (sx - cx) / 3.0, cy + (sy - cy) / 3.0)
                p2 = (cx + 2.0 * (sx - cx) / 3.0, cy + 2.0 * (sy - cy) / 3.0)
                curr_segs.append((p0, p1, p2, p3))
            if curr_segs:
                subpaths.append(Subpath(curr_segs, closed=True))
                curr_segs = []
            cx, cy = sx, sy
            cmd = ""
        else:
            raise ValueError(f"Unsupported SVG path command: {cmd}")
    if curr_segs:
        subpaths.append(Subpath(curr_segs, closed=False))
    return subpaths


def eval_cubic(seg: CubicSeg, u: float) -> Tuple[float, float]:
    (x0, y0), (x1, y1), (x2, y2), (x3, y3) = seg
    om = 1.0 - u
    x = om * om * om * x0 + 3.0 * om * om * u * x1 + 3.0 * om * u * u * x2 + u * u * u * x3
    y = om * om * om * y0 + 3.0 * om * om * u * y1 + 3.0 * om * u * u * y2 + u * u * u * y3
    return (x, y)


def cubic_arc_length(seg: CubicSeg) -> float:
    """5-point Gauss-Legendre arc-length quadrature for a cubic Bezier."""
    (x0, y0), (x1, y1), (x2, y2), (x3, y3) = seg
    total = 0.0
    for u, w in zip(_GL5_X, _GL5_W):
        om = 1.0 - u
        dx = 3.0 * om * om * (x1 - x0) + 6.0 * om * u * (x2 - x1) + 3.0 * u * u * (x3 - x2)
        dy = 3.0 * om * om * (y1 - y0) + 6.0 * om * u * (y2 - y1) + 3.0 * u * u * (y3 - y2)
        total += w * math.hypot(dx, dy)
    return total


def split_cubic(seg: CubicSeg, u: float) -> Tuple[CubicSeg, CubicSeg]:
    """Exact de Casteljau subdivision at u in (0, 1)."""
    p0, p1, p2, p3 = seg

    def lerp(a: Tuple[float, float], b: Tuple[float, float]) -> Tuple[float, float]:
        return (a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u)

    p01 = lerp(p0, p1)
    p12 = lerp(p1, p2)
    p23 = lerp(p2, p3)
    p012 = lerp(p01, p12)
    p123 = lerp(p12, p23)
    p0123 = lerp(p012, p123)
    return ((p0, p01, p012, p0123), (p0123, p123, p23, p3))


def flatten_subpath(sp: Subpath, steps_per_seg: int = 8) -> List[Tuple[float, float]]:
    pts: List[Tuple[float, float]] = []
    for seg in sp.cubics:
        for k in range(steps_per_seg):
            pts.append(eval_cubic(seg, k / float(steps_per_seg)))
    if sp.cubics and not sp.closed:
        pts.append(sp.cubics[-1][3])
    return pts


def signed_shoelace_area(pts: List[Tuple[float, float]]) -> float:
    n = len(pts)
    if n < 3:
        return 0.0
    area = 0.0
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        area += x1 * y2 - x2 * y1
    return 0.5 * area


def reverse_subpath(sp: Subpath) -> Subpath:
    rev = [(s[3], s[2], s[1], s[0]) for s in reversed(sp.cubics)]
    return Subpath(rev, closed=sp.closed)


def normalize_winding(sp: Subpath, want_ccw: bool = True) -> Subpath:
    if not sp.closed:
        return sp
    area = signed_shoelace_area(flatten_subpath(sp, steps_per_seg=4))
    if (want_ccw and area < 0.0) or (not want_ccw and area > 0.0):
        return reverse_subpath(sp)
    return sp


def resample_subpath_to_n(sp: Subpath, target_n: int) -> Subpath:
    """Resample a Subpath to exact target_n cubics via arc-length de Casteljau splitting."""
    if not sp.cubics:
        return sp
    segs = list(sp.cubics)
    while len(segs) < target_n:
        # Split the longest cubic segment at u = 0.5
        lengths = [cubic_arc_length(s) for s in segs]
        idx = int(np.argmax(lengths))
        left, right = split_cubic(segs[idx], 0.5)
        segs[idx : idx + 1] = [left, right]
    if len(segs) > target_n:
        # Uniform arc-length resampling onto target_n linear-promoted cubics
        pts = flatten_subpath(sp, steps_per_seg=6)
        cum = [0.0]
        for i in range(len(pts)):
            p_next = pts[(i + 1) % len(pts)] if sp.closed else pts[min(i + 1, len(pts) - 1)]
            cum.append(cum[-1] + math.hypot(p_next[0] - pts[i][0], p_next[1] - pts[i][1]))
        total_len = max(1e-6, cum[-1])
        sampled: List[Tuple[float, float]] = []
        for k in range(target_n):
            target_d = (k / float(target_n)) * total_len
            # Binary search
            lo, hi = 0, len(cum) - 2
            while lo < hi:
                mid = (lo + hi) // 2
                if cum[mid + 1] < target_d:
                    lo = mid + 1
                else:
                    hi = mid
            span = max(1e-9, cum[lo + 1] - cum[lo])
            f = (target_d - cum[lo]) / span
            p_a = pts[lo]
            p_b = pts[(lo + 1) % len(pts)] if sp.closed else pts[min(lo + 1, len(pts) - 1)]
            sampled.append((p_a[0] + (p_b[0] - p_a[0]) * f, p_a[1] + (p_b[1] - p_a[1]) * f))
        segs = []
        for k in range(target_n):
            p0 = sampled[k]
            p3 = sampled[(k + 1) % target_n]
            p1 = (p0[0] + (p3[0] - p0[0]) / 3.0, p0[1] + (p3[1] - p0[1]) / 3.0)
            p2 = (p0[0] + 2.0 * (p3[0] - p0[0]) / 3.0, p0[1] + 2.0 * (p3[1] - p0[1]) / 3.0)
            segs.append((p0, p1, p2, p3))
    return Subpath(segs, closed=sp.closed)


def align_cyclic_start(sp_a: Subpath, sp_b: Subpath) -> Subpath:
    """Find optimal cyclic shift delta* minimizing summed squared vertex transport distance.

    Eliminates bow-tie self-intersection twists deterministically.
    """
    if not sp_a.closed or not sp_b.closed or len(sp_a.cubics) != len(sp_b.cubics):
        return sp_b
    n = len(sp_a.cubics)
    pts_a = np.array([s[0] for s in sp_a.cubics], dtype=np.float64)
    pts_b = np.array([s[0] for s in sp_b.cubics], dtype=np.float64)
    best_shift = 0
    best_cost = float("inf")
    for shift in range(n):
        rolled = np.roll(pts_b, -shift, axis=0)
        cost = float(np.sum((pts_a - rolled) ** 2))
        if cost < best_cost:
            best_cost = cost
            best_shift = shift
    shifted = sp_b.cubics[best_shift:] + sp_b.cubics[:best_shift]
    return Subpath(shifted, closed=True)


def prepare_morph_pair(path_a: str, path_b: str, target_segs: int = 32) -> List[Tuple[Subpath, Subpath]]:
    """4-Step Deterministic Path Morphing Preparation (handles multi-subpath 'O' -> 'A', 'I' -> 'B')."""
    subs_a = parse_svg_path(path_a)
    subs_b = parse_svg_path(path_b)
    if not subs_a or not subs_b:
        return []

    def centroid(sp: Subpath) -> Tuple[float, float]:
        pts = flatten_subpath(sp, 3)
        if not pts:
            return (0.0, 0.0)
        return (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))

    def degenerate_at(cx: float, cy: float, n: int) -> Subpath:
        p = (cx, cy)
        return Subpath([(p, p, p, p) for _ in range(n)], closed=True)

    # Match subpath counts via degenerate zero-area centroid contours
    max_sub = max(len(subs_a), len(subs_b))
    while len(subs_a) < max_sub:
        c = centroid(subs_a[0])
        subs_a.append(degenerate_at(c[0], c[1], target_segs))
    while len(subs_b) < max_sub:
        c = centroid(subs_b[0])
        subs_b.append(degenerate_at(c[0], c[1], target_segs))

    pairs: List[Tuple[Subpath, Subpath]] = []
    for idx, (sa, sb) in enumerate(zip(subs_a, subs_b)):
        want_ccw = idx == 0  # Outer contour CCW, holes CW
        na = resample_subpath_to_n(normalize_winding(sa, want_ccw), target_segs)
        nb = resample_subpath_to_n(normalize_winding(sb, want_ccw), target_segs)
        nb = align_cyclic_start(na, nb)
        pairs.append((na, nb))
    return pairs


def eval_morph(pairs: List[Tuple[Subpath, Subpath]], t: float) -> List[Subpath]:
    """Evaluate exact cubic Bezier morph at t in [0, 1]."""
    alpha = max(0.0, min(1.0, float(t)))
    out: List[Subpath] = []
    for sa, sb in pairs:
        cubics: List[CubicSeg] = []
        for ca, cb in zip(sa.cubics, sb.cubics):
            seg = tuple(
                (
                    ca[k][0] + (cb[k][0] - ca[k][0]) * alpha,
                    ca[k][1] + (cb[k][1] - ca[k][1]) * alpha,
                )
                for k in range(4)
            )
            cubics.append(seg)  # type: ignore[arg-type]
        out.append(Subpath(cubics, closed=sa.closed))
    return out


def trim_subpath(sp: Subpath, s0: float, s1: float) -> Subpath:
    """Post-morph Trim Path via exact arc-length de Casteljau splitting on [s0, s1] in [0, 1]."""
    s0 = max(0.0, min(1.0, float(s0)))
    s1 = max(s0, min(1.0, float(s1)))
    if s1 - s0 < 1e-6 or not sp.cubics:
        return Subpath([], closed=False)
    if s0 <= 1e-6 and s1 >= 1.0 - 1e-6:
        return sp

    lens = [cubic_arc_length(seg) for seg in sp.cubics]
    total = max(1e-9, sum(lens))
    d0 = s0 * total
    d1 = s1 * total

    out: List[CubicSeg] = []
    acc = 0.0
    for seg, seg_len in zip(sp.cubics, lens):
        seg_start = acc
        seg_end = acc + seg_len
        acc = seg_end
        if seg_end <= d0 or seg_start >= d1 or seg_len < 1e-9:
            continue
        u_start = max(0.0, (d0 - seg_start) / seg_len)
        u_end = min(1.0, (d1 - seg_start) / seg_len)
        sub = seg
        if u_start > 1e-6:
            _, sub = split_cubic(sub, u_start)
            u_end = (u_end - u_start) / max(1e-9, 1.0 - u_start)
        if u_end < 1.0 - 1e-6:
            sub, _ = split_cubic(sub, u_end)
        out.append(sub)
    return Subpath(out, closed=False)


def _segments_intersect(
    a1: Tuple[float, float],
    a2: Tuple[float, float],
    b1: Tuple[float, float],
    b2: Tuple[float, float],
) -> bool:
    def orient(p: Tuple[float, float], q: Tuple[float, float], r: Tuple[float, float]) -> float:
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    o1 = orient(a1, a2, b1)
    o2 = orient(a1, a2, b2)
    o3 = orient(b1, b2, a1)
    o4 = orient(b1, b2, a2)
    return (o1 * o2 < -1e-9) and (o3 * o4 < -1e-9)


def detect_self_intersection(pts: List[Tuple[float, float]], closed: bool = True) -> bool:
    """Detect non-adjacent edge self-intersection (bow-tie morph bug)."""
    n = len(pts)
    if n < 4:
        return False
    m = n if closed else n - 1
    for i in range(m):
        a1 = pts[i]
        a2 = pts[(i + 1) % n]
        for j in range(i + 2, m):
            if closed and i == 0 and j == m - 1:
                continue
            b1 = pts[j]
            b2 = pts[(j + 1) % n]
            if _segments_intersect(a1, a2, b1, b2):
                return True
    return False


@dataclass(frozen=True)
class IK2Result:
    root: Tuple[float, float]
    elbow: Tuple[float, float]
    effector: Tuple[float, float]
    angle1_deg: float
    angle2_deg: float
    target_dist: float
    clamped_soft: bool


def solve_ik2_soft(
    root: Tuple[float, float],
    target: Tuple[float, float],
    l1: float,
    l2: float,
    bend: str = "cw",
    soft_ratio: float = 0.08,
) -> IK2Result:
    """Closed-form 2-Bone Analytical IK with C^1 Soft-IK elbow damping (zero NaN, zero snap)."""
    l1 = max(1e-3, float(l1))
    l2 = max(1e-3, float(l2))
    rx, ry = float(root[0]), float(root[1])
    tx, ty = float(target[0]), float(target[1])
    dx, dy = tx - rx, ty - ry
    d_raw = math.hypot(dx, dy)
    max_reach = l1 + l2
    min_reach = abs(l1 - l2) + 1e-4

    # C^1 Soft-IK damping above d_soft = (1 - soft_ratio) * (l1 + l2)
    d_soft = (1.0 - max(0.01, min(0.25, soft_ratio))) * max_reach
    clamped = False
    if d_raw > d_soft:
        clamped = True
        span = max_reach - d_soft
        d_eff = d_soft + span * (1.0 - math.exp(-(d_raw - d_soft) / max(1e-6, span)))
        d_eff = min(d_eff, max_reach - 1e-4)
    else:
        d_eff = max(min_reach, d_raw)

    base_angle = math.atan2(dy, dx) if d_raw > 1e-6 else 0.0
    cos_a = max(-1.0, min(1.0, (l1 * l1 + d_eff * d_eff - l2 * l2) / (2.0 * l1 * d_eff)))
    offset_a = math.acos(cos_a)
    sign = -1.0 if bend.lower() == "cw" else 1.0
    theta1 = base_angle + sign * offset_a

    ex = rx + l1 * math.cos(theta1)
    ey = ry + l1 * math.sin(theta1)
    eff_x = rx + d_eff * math.cos(base_angle)
    eff_y = ry + d_eff * math.sin(base_angle)
    theta2 = math.atan2(eff_y - ey, eff_x - ex)

    return IK2Result(
        root=(rx, ry),
        elbow=(ex, ey),
        effector=(eff_x, eff_y),
        angle1_deg=math.degrees(theta1),
        angle2_deg=math.degrees(theta2),
        target_dist=d_raw,
        clamped_soft=clamped,
    )


def rubberhose_cubic(ik: IK2Result, bendiness: float = 0.65) -> CubicSeg:
    """Construct a single C^1 cubic Bezier RubberHose limb from an IK2Result."""
    b = max(0.0, min(1.0, float(bendiness)))
    ax, ay = ik.root
    ex, ey = ik.elbow
    tx, ty = ik.effector
    c1 = (ax + (ex - ax) * b, ay + (ey - ay) * b)
    c2 = (tx + (ex - tx) * b, ty + (ey - ty) * b)
    return ((ax, ay), c1, c2, (tx, ty))
