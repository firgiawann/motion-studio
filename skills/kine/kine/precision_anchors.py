"""KINE v5.7 Pure-Math Precision Anchor Solver & Endpoint-to-Endpoint Connector Geometry.

Implements exact Y-up ANC-1000 geometric solvers:
  1. 9 Canonical Anchors (nw, n, ne, w, c, e, sw, s, se) with rotation-aware world transforms:
       A_R(k) = p_R_eff + R(theta_R) * (u_k * hw_R, v_k * hh_R)
     and exact self-pivot alignment:
       p_E = A_R(k) + (dx, dy) - R(theta_E) * (u_q * hw_E, v_q * hh_E)
     Guarantees zero placement error (< 1e-9 ANC-1000) under arbitrary rotation and scaling,
     with zero double-pivot shift in the rasterizer.
  2. Endpoint-to-Endpoint Connector Geometry (`from=#a.e to=#b.w [pad_start=0] [pad_end=0] [sag=0]`):
     Solves exact chord length, orientation atan2(dy, dx), midpoint, line endpoints (p1, p2),
     or curved quadratic Bezier SVG path `d` with perpendicular sag deflection—guarded against
     degenerate zero-length segments (eps = 1e-6).
"""
from __future__ import annotations

import math
from typing import Any, Callable, Dict, Optional, Set, Tuple

from .coords import CanvasSpec

_EPS = 1e-6

# Canonical 9-anchor unit coordinates in Y-Up ANC-1000 (+Y is North / Up, +X is East / Right)
CANONICAL_ANCHORS: Dict[str, Tuple[float, float]] = {
    "nw": (-1.0, 1.0),
    "n": (0.0, 1.0),
    "ne": (1.0, 1.0),
    "w": (-1.0, 0.0),
    "c": (0.0, 0.0),
    "center": (0.0, 0.0),
    "e": (1.0, 0.0),
    "sw": (-1.0, -1.0),
    "s": (0.0, -1.0),
    "se": (1.0, -1.0),
}


def _safe_float(val: Any, default: float = 0.0) -> float:
    try:
        f = float(val)
        return f if math.isfinite(f) else default
    except (TypeError, ValueError):
        return default


def rotate_vec2(x: float, y: float, deg: float) -> Tuple[float, float]:
    """Rotate 2D vector (x, y) CCW by `deg` degrees in Y-up coordinates."""
    if abs(deg) < 1e-12:
        return (x, y)
    rad = math.radians(deg)
    c = math.cos(rad)
    s = math.sin(rad)
    return (x * c - y * s, x * s + y * c)


def effective_entity_center(ev: Any) -> Tuple[float, float]:
    """Match rasterizer._apply_pivot exactly to get the rendered center in ANC-1000."""
    px, py = float(ev.pos_x), float(ev.pos_y)
    pvx, pvy = float(getattr(ev, "piv_x", 0.0)), float(getattr(ev, "piv_y", 0.0))
    if abs(pvx) < 1e-6 and abs(pvy) < 1e-6:
        return (px, py)
    sx = float(getattr(ev, "scale_x", 1.0))
    sy = float(getattr(ev, "scale_y", 1.0))
    rx, ry = rotate_vec2(-pvx * sx, -pvy * sy, float(getattr(ev, "rot_deg", 0.0)))
    return (px + pvx + rx, py + pvy + ry)


def parse_anchor_ref(ref_raw: Any) -> Tuple[str, str]:
    """Parse '#card.ne', 'card.sw', 'canvas.nw', 'safe.se', or '#card' -> (target_id, anchor_key)."""
    s = str(ref_raw).strip()
    if not s:
        return ("", "c")
    s_clean = s.lstrip("#")
    if "." in s_clean:
        head, tail = s_clean.rsplit(".", 1)
        tail_l = tail.strip().lower()
        if tail_l in CANONICAL_ANCHORS:
            return (head.strip(), tail_l)
    return (s_clean, "c")


def resolve_anchor_point(
    ref_raw: Any,
    eval_map: Dict[str, Any],
    canvas: CanvasSpec,
    half_extents_fn: Callable[[Any, CanvasSpec], Tuple[float, float]],
) -> Optional[Tuple[float, float, float, float]]:
    """Resolve an anchor reference to exact world (x, y, vx, vy) in Y-up ANC-1000.

    Supports:
      - `#entity.nw..se` (or `#entity` defaulting to `.c`)
      - `canvas.nw..se`
      - `safe.nw..se`
      - explicit tuple/list `(x, y)`
    """
    if isinstance(ref_raw, (tuple, list)) and len(ref_raw) >= 2:
        return (_safe_float(ref_raw[0]), _safe_float(ref_raw[1]), 0.0, 0.0)

    target_id, anchor_key = parse_anchor_ref(ref_raw)
    if not target_id:
        return None
    u, v = CANONICAL_ANCHORS.get(anchor_key, (0.0, 0.0))

    if target_id.lower() == "canvas":
        cx = 0.5 * (canvas.left + canvas.right)
        cy = 0.5 * (canvas.bottom + canvas.top)
        hw = 0.5 * (canvas.right - canvas.left)
        hh = 0.5 * (canvas.top - canvas.bottom)
        return (cx + u * hw, cy + v * hh, 0.0, 0.0)

    if target_id.lower() == "safe":
        sl, sb, sr, st = canvas.safe_area()
        cx = 0.5 * (sl + sr)
        cy = 0.5 * (sb + st)
        hw = 0.5 * (sr - sl)
        hh = 0.5 * (st - sb)
        return (cx + u * hw, cy + v * hh, 0.0, 0.0)

    ref_ev = eval_map.get(target_id)
    if ref_ev is None:
        return None
    rhw, rhh = half_extents_fn(ref_ev, canvas)
    ecx, ecy = effective_entity_center(ref_ev)
    rx, ry = rotate_vec2(u * rhw, v * rhh, ref_ev.rot_deg)
    return (ecx + rx, ecy + ry, ref_ev.vel_x, ref_ev.vel_y)


def apply_precision_anchors_and_connectors(
    eval_map: Dict[str, Any],
    canvas: CanvasSpec,
    half_extents_fn: Callable[[Any, CanvasSpec], Tuple[float, float]],
) -> None:
    """Topologically resolve `at=#ref.nw..se` + `piv=nw..se` and `from=#a.e to=#b.w` connectors.

    Cycle-safe topological evaluation ensures multi-hop chains
    (`#a -> #b at=#a.ne -> #conn from=#a.e to=#b.w`) converge in a single deterministic pass.
    """
    resolved: Set[str] = set()
    visiting: Set[str] = set()

    def _resolve_entity(eid: str) -> None:
        if eid in resolved or eid in visiting:
            return
        visiting.add(eid)
        ev = eval_map[eid]
        props = ev.props

        # Parse canonical string piv=nw..se
        piv_raw = props.get("piv", None)
        piv_key = "c"
        has_named_piv = False
        if isinstance(piv_raw, str) and piv_raw.strip().lower() in CANONICAL_ANCHORS:
            piv_key = piv_raw.strip().lower()
            has_named_piv = True

        # 1. Precision Anchor Placement: `at=#target.ne [piv=sw] [dx=0] [dy=0]`
        has_at = "at" in props and props["at"] is not None
        if has_at:
            ref_id, _ = parse_anchor_ref(props["at"])
            if ref_id in eval_map and ref_id != eid:
                _resolve_entity(ref_id)
            pt = resolve_anchor_point(props["at"], eval_map, canvas, half_extents_fn)
            if pt is not None:
                tx, ty, tvx, tvy = pt
                dx = _safe_float(props.get("dx", 0.0), 0.0)
                dy = _safe_float(props.get("dy", 0.0), 0.0)
                pu, pv = CANONICAL_ANCHORS.get(piv_key, (0.0, 0.0))
                ehw, ehh = half_extents_fn(ev, canvas)
                ox, oy = rotate_vec2(pu * ehw, pv * ehh, ev.rot_deg)
                ev.pos_x = tx + dx - ox
                ev.pos_y = ty + dy - oy
                # Center is already exact after rotation & scale; zero piv_x/piv_y to prevent double-shift
                ev.piv_x = 0.0
                ev.piv_y = 0.0
                # Inherit target velocity cleanly if entity itself has no independent translational track
                if abs(ev.vel_x) < 1e-6 and abs(ev.vel_y) < 1e-6:
                    ev.vel_x = tvx
                    ev.vel_y = tvy
        elif has_named_piv:
            # Standalone named pivot without `at=`: set unscaled local pivot so rasterizer._apply_pivot
            # rotates/scales cleanly around the requested canonical corner.
            pu, pv = CANONICAL_ANCHORS[piv_key]
            ehw, ehh = half_extents_fn(ev, canvas)
            sx = max(1e-4, abs(float(getattr(ev, "scale_x", 1.0))))
            sy = max(1e-4, abs(float(getattr(ev, "scale_y", 1.0))))
            ev.piv_x = pu * (ehw / sx)
            ev.piv_y = pv * (ehh / sy)

        # 2. Endpoint-to-Endpoint Connector Geometry: `from=#a.e to=#b.w [pad_start=0] [pad_end=0] [sag=0]`
        if "from" in props and "to" in props and props["from"] is not None and props["to"] is not None:
            f_id, _ = parse_anchor_ref(props["from"])
            t_id, _ = parse_anchor_ref(props["to"])
            if f_id in eval_map and f_id != eid:
                _resolve_entity(f_id)
            if t_id in eval_map and t_id != eid:
                _resolve_entity(t_id)
            p0 = resolve_anchor_point(props["from"], eval_map, canvas, half_extents_fn)
            p1 = resolve_anchor_point(props["to"], eval_map, canvas, half_extents_fn)
            if p0 is not None and p1 is not None:
                x0, y0, vx0, vy0 = p0
                x1, y1, vx1, vy1 = p1
                ddx = x1 - x0
                ddy = y1 - y0
                raw_len = math.hypot(ddx, ddy)
                pad_s = max(0.0, _safe_float(props.get("pad_start", 0.0), 0.0))
                pad_e = max(0.0, _safe_float(props.get("pad_end", 0.0), 0.0))
                if raw_len > _EPS:
                    ux = ddx / raw_len
                    uy = ddy / raw_len
                    # Clamp padding so endpoints never invert past midpoint
                    max_pad = max(0.0, raw_len - _EPS)
                    if pad_s + pad_e > max_pad and (pad_s + pad_e) > _EPS:
                        ratio = max_pad / (pad_s + pad_e)
                        pad_s *= ratio
                        pad_e *= ratio
                    x0 += ux * pad_s
                    y0 += uy * pad_s
                    x1 -= ux * pad_e
                    y1 -= uy * pad_e
                    ddx = x1 - x0
                    ddy = y1 - y0
                    eff_len = max(_EPS, math.hypot(ddx, ddy))
                    angle_deg = math.degrees(math.atan2(ddy, ddx))
                else:
                    eff_len = _EPS
                    ux, uy = 1.0, 0.0
                    angle_deg = 0.0

                mid_x = 0.5 * (x0 + x1)
                mid_y = 0.5 * (y0 + y1)
                ev.pos_x = mid_x
                ev.pos_y = mid_y
                ev.piv_x = 0.0
                ev.piv_y = 0.0
                ev.vel_x = 0.5 * (vx0 + vx1)
                ev.vel_y = 0.5 * (vy0 + vy1)

                sag = _safe_float(props.get("sag", 0.0), 0.0)
                if ev.kind == "line":
                    ev.props["p1"] = (x0, y0)
                    ev.props["p2"] = (x1, y1)
                    ev.box_w = eff_len
                    ev.rot_deg = angle_deg
                elif ev.kind == "path":
                    # Local-space SVG path centered at (mid_x, mid_y) with optional quadratic sag
                    lx0, ly0 = x0 - mid_x, y0 - mid_y
                    lx1, ly1 = x1 - mid_x, y1 - mid_y
                    if abs(sag) > 1e-4:
                        # Perpendicular normal (-uy, ux)
                        ctrl_x = -uy * sag
                        ctrl_y = ux * sag
                        ev.props["d"] = f"M {lx0:.3f} {ly0:.3f} Q {ctrl_x:.3f} {ctrl_y:.3f} {lx1:.3f} {ly1:.3f}"
                    else:
                        ev.props["d"] = f"M {lx0:.3f} {ly0:.3f} L {lx1:.3f} {ly1:.3f}"
                    ev.box_w = max(eff_len, abs(sag) * 2.0 + 4.0)
                    ev.box_h = max(abs(y1 - y0), abs(sag) * 2.0 + 4.0)
                    ev.rot_deg = 0.0
                else:
                    # rect / capsule / bar connector aligned along chord
                    ev.box_w = eff_len
                    ev.rot_deg = angle_deg
                    h_prop = _safe_float(props.get("h", 0.0), 0.0)
                    th_prop = _safe_float(props.get("thickness", 0.0), 0.0)
                    if h_prop > 0.0:
                        ev.box_h = max(1.0, h_prop)
                    elif th_prop > 0.0:
                        ev.box_h = max(1.0, th_prop)

        visiting.discard(eid)
        resolved.add(eid)

    for eid in list(eval_map.keys()):
        _resolve_entity(eid)
