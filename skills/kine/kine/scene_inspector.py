"""KINE v5.6 Spatial-Temporal Vision, Lifespan Diagnostics, Dry-Run Patch Simulator & Set-of-Mark Overlay.

Zero-pixel analytical frame & time-range inspector giving LLMs complete, exact geometric and
temporal visibility over any user-chosen time window [t_start, t_end]:
  - Exact world->screen projection (cam2d pan/zoom/rot/parallax & cam3d perspective)
  - 5-State Kinematic Lifecycle State Machine (ENTERING, ACTIVE, ACTIVE_READING, WAITING_REUSE,
    EXITING, DORMANT, SUSPECT_LINGERING) + DAG dependency locks
  - True Z-Stack exact rotated-OBB polygon occlusion & viewport coverage (%)
  - 5x3 Spatial Occupancy Grid & Free-Space placement recommender
  - Swept-Path Motion Envelope (mid-flight collision detection at full FPS)
  - Camera-Frustum edge margins & Visual Center-of-Mass balance telemetry
  - Causality & Beat Event Timeline + Effective Text Readability Window
  - Transition Continuity Audit (pre-cut vs post-cut: removed / added / persisted / dead-frame)
  - Motion Density & Visual Stagnation sensor
  - Scoped Auditable Overrides (!allow t0..t1 KEEP:#id / OVERLAP:#a,#b reason="...") + Override Cap
  - Computed Mathematical Fix Hints & Declarative Intent Contracts (?at only_active, ?during no_overlap/on_screen)
  - Counterfactual Dry-Run Patch Simulator (simulate_patch)
  - Set-of-Mark Debug Overlay PNG strip renderer
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

import numpy as np
from PIL import Image, ImageDraw

from .coords import Camera3D, CanvasSpec
from .dag import (
    CompiledGraph,
    EvaluatedEntity,
    _entity_half_extents_anc,
    _sanitize_float,
    compile_graph,
    evaluate_cam2d_at,
    evaluate_camera_at,
    evaluate_scene_frame,
)
from .dsl import WaiverDecl, WitnessDecl, apply_surgical_patch, parse_kine

_EPS = 1e-6
_IMMUNE_ROLES = frozenset({"bg", "hud", "anchor", "fx"})
_NON_VISUAL_KINDS = frozenset({"null", "data", "audio.src", "audio.bus", "cam2d", "cam3d", "fx.grade", "fx.blur", "fx.bloom", "fx.vignette", "fx.expr"})
_CONTRACT_RE = re.compile(r"^([a-z_]+)\((.*)\)$")


def parse_time_range(spec: Optional[str], total_duration: float) -> Tuple[float, float]:
    """Parse '5s..9s', '5..9', '5-9', or None into clamped (t_start, t_end) in seconds."""
    dur = max(0.0, float(total_duration))
    if spec is None or not str(spec).strip():
        return (0.0, dur)
    s = str(spec).strip().lower()
    if ".." in s:
        p0, p1 = s.split("..", 1)
    elif "-" in s and not s.startswith("-"):
        p0, p1 = s.split("-", 1)
    else:
        v = _parse_sec(s)
        return (max(0.0, min(dur, v)), max(0.0, min(dur, v)))
    t0 = _parse_sec(p0)
    t1 = _parse_sec(p1)
    t0, t1 = min(t0, t1), max(t0, t1)
    t0 = max(0.0, min(dur, t0))
    t1 = max(t0, min(dur, t1))
    return (t0, t1)


def _parse_sec(tok: str) -> float:
    t = tok.strip().lower()
    if t.endswith("ms"):
        return float(t[:-2]) * 1e-3
    if t.endswith("s"):
        return float(t[:-1])
    return float(t)


def _quadrant_label(x_norm: float, y_norm: float) -> str:
    col = "left" if x_norm < 0.35 else ("right" if x_norm > 0.65 else "center")
    row = "top" if y_norm < 0.35 else ("bottom" if y_norm > 0.65 else "mid")
    if row == "mid" and col == "center":
        return "center"
    return f"{row}-{col}"


@dataclass
class ProjectedEntity:
    """Screen-space projected geometry and telemetry for a single entity at timestamp t."""

    id: str
    kind: str
    scene_id: str
    role: str
    z: float
    parent: str
    screen_x: float
    screen_y: float
    x_norm: float  # 0..1 (left..right)
    y_norm: float  # 0..1 (top..bottom)
    quadrant: str
    width_anc: float
    height_anc: float
    rot_deg: float
    scale_x: float
    scale_y: float
    opacity: float
    vel_x: float
    vel_y: float
    speed_anc_s: float
    smear_len_px: float
    obb_corners: List[Tuple[float, float]]  # 4 screen ANC-1000 corners
    bbox_anc: Tuple[float, float, float, float]  # (x0, y0, x1, y1) screen ANC-1000
    margin_left: float
    margin_right: float
    margin_top: float
    margin_bottom: float
    raw_area_pct: float = 0.0
    in_viewport_area_pct: float = 0.0
    visible_area_pct: float = 0.0
    occluded_pct: float = 0.0
    occluded_by: List[str] = field(default_factory=list)
    overlaps: List[Dict[str, Any]] = field(default_factory=list)
    vis_state: str = "VISIBLE"  # VISIBLE | PARTIAL_CLIP | OCCLUDED | OFF_SCREEN | INVISIBLE
    lifecycle_state: str = "ACTIVE"  # ENTERING | ACTIVE | ACTIVE_READING | WAITING_REUSE | EXITING | DORMANT | SUSPECT_LINGERING
    dependency_locked: bool = False
    persist: bool = False
    allow_overlap: bool = False
    raw_text: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind,
            "scene_id": self.scene_id,
            "role": self.role,
            "z": round(self.z, 2),
            "parent": self.parent,
            "screen_pos": [round(self.screen_x, 2), round(self.screen_y, 2)],
            "pos_pct": [round(self.x_norm * 100.0, 1), round(self.y_norm * 100.0, 1)],
            "quadrant": self.quadrant,
            "size_anc": [round(self.width_anc, 2), round(self.height_anc, 2)],
            "bbox_anc": [round(v, 2) for v in self.bbox_anc],
            "rot_deg": round(self.rot_deg, 2),
            "scale": [round(self.scale_x, 3), round(self.scale_y, 3)],
            "opacity": round(self.opacity, 3),
            "vel_anc_s": [round(self.vel_x, 2), round(self.vel_y, 2)],
            "smear_len_px": round(self.smear_len_px, 2),
            "margins_anc": {
                "left": round(self.margin_left, 1),
                "right": round(self.margin_right, 1),
                "top": round(self.margin_top, 1),
                "bottom": round(self.margin_bottom, 1),
            },
            "raw_area_pct": round(self.raw_area_pct, 2),
            "in_viewport_area_pct": round(self.in_viewport_area_pct, 2),
            "visible_area_pct": round(self.visible_area_pct, 2),
            "occluded_pct": round(self.occluded_pct, 2),
            "occluded_by": list(self.occluded_by),
            "overlaps": list(self.overlaps),
            "vis_state": self.vis_state,
            "lifecycle_state": self.lifecycle_state,
            "dependency_locked": self.dependency_locked,
        }


def project_entity_to_screen(
    ev: EvaluatedEntity,
    scene_id: str,
    role: str,
    canvas: CanvasSpec,
    cam2d: Optional[EvaluatedEntity],
    cam3d: Optional[Camera3D],
    fps: float,
    shutter_deg: float = 180.0,
    dependency_locked: bool = False,
    persist: bool = False,
    allow_overlap: bool = False,
) -> ProjectedEntity:
    """Project an EvaluatedEntity accurately into screen ANC-1000 space."""
    hw, hh = _entity_half_extents_anc(ev, canvas)
    # Local 4 corners around entity center in world space
    ang = math.radians(ev.rot_deg)
    ca, sa = math.cos(ang), math.sin(ang)
    local_corners = [(-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh)]
    world_corners = [
        (ev.pos_x + lx * ca - ly * sa, ev.pos_y + lx * sa + ly * ca)
        for lx, ly in local_corners
    ]
    sx_c, sy_c = ev.pos_x, ev.pos_y
    eff_rot = ev.rot_deg
    eff_vx, eff_vy = ev.vel_x, ev.vel_y

    is_fixed = bool(ev.props.get("fixed", False)) or role == "hud"

    if cam2d is not None and not is_fixed:
        parallax = _sanitize_float(ev.props.get("parallax", 1.0), 1.0)
        zoom = max(1e-4, _sanitize_float(cam2d.props.get("zoom", cam2d.scale_x), 1.0))
        cam_rot = math.radians(-cam2d.rot_deg)
        cc, cs = math.cos(cam_rot), math.sin(cam_rot)
        cx_cam = cam2d.pos_x * parallax
        cy_cam = cam2d.pos_y * parallax

        def _xform_pt(px: float, py: float) -> Tuple[float, float]:
            dx = (px - cx_cam) * zoom
            dy = (py - cy_cam) * zoom
            return (dx * cc - dy * cs, dx * cs + dy * cc)

        screen_corners = [_xform_pt(px, py) for px, py in world_corners]
        sx_c, sy_c = _xform_pt(ev.pos_x, ev.pos_y)
        eff_rot = ev.rot_deg - cam2d.rot_deg
        rvx = (ev.vel_x - cam2d.vel_x * parallax) * zoom
        rvy = (ev.vel_y - cam2d.vel_y * parallax) * zoom
        eff_vx = rvx * cc - rvy * cs
        eff_vy = rvx * cs + rvy * cc
    elif cam3d is not None and not is_fixed and abs(ev.pos_z) > 1e-4:
        pts3 = np.array([[px, py, ev.pos_z] for px, py in world_corners] + [[ev.pos_x, ev.pos_y, ev.pos_z]], dtype=np.float64)
        proj = cam3d.project_points(pts3)
        screen_corners = [(float(proj[i, 0]), float(proj[i, 1])) for i in range(4)]
        sx_c, sy_c = float(proj[4, 0]), float(proj[4, 1])
    else:
        screen_corners = world_corners

    xs = [p[0] for p in screen_corners]
    ys = [p[1] for p in screen_corners]
    bx0, bx1 = min(xs), max(xs)
    by0, by1 = min(ys), max(ys)

    w_anc = max(0.0, math.hypot(screen_corners[1][0] - screen_corners[0][0], screen_corners[1][1] - screen_corners[0][1]))
    h_anc = max(0.0, math.hypot(screen_corners[3][0] - screen_corners[0][0], screen_corners[3][1] - screen_corners[0][1]))

    cw = max(_EPS, canvas.anc_width)
    ch = max(_EPS, canvas.anc_height)
    x_norm = (sx_c - canvas.left) / cw
    y_norm = (canvas.top - sy_c) / ch  # 0=top (+500), 1=bottom (-500)

    margin_l = bx0 - canvas.left
    margin_r = canvas.right - bx1
    margin_t = canvas.top - by1
    margin_b = by0 - canvas.bottom

    speed_anc = math.hypot(eff_vx, eff_vy)
    px_per_anc = canvas.height / ch
    shutter_frac = max(0.0, min(1.0, float(shutter_deg) / 360.0))
    smear_px = (speed_anc / max(1.0, float(fps))) * px_per_anc * shutter_frac

    raw_area_pct = (w_anc * h_anc) / (cw * ch) * 100.0
    if not math.isfinite(raw_area_pct):
        raw_area_pct = 0.0

    # Initial viewport visibility state (refined after Z-stack occlusion)
    if ev.opacity <= 0.01 or w_anc <= 1e-3 or h_anc <= 1e-3:
        vis_state = "INVISIBLE"
    elif bx1 <= canvas.left or bx0 >= canvas.right or by1 <= canvas.bottom or by0 >= canvas.top:
        vis_state = "OFF_SCREEN"
    elif margin_l < 0.0 or margin_r < 0.0 or margin_t < 0.0 or margin_b < 0.0:
        vis_state = "PARTIAL_CLIP"
    else:
        vis_state = "VISIBLE"

    return ProjectedEntity(
        id=ev.id,
        kind=ev.kind,
        scene_id=scene_id,
        role=role,
        z=ev.z,
        parent=str(ev.props.get("parent", "")).lstrip("#"),
        screen_x=sx_c,
        screen_y=sy_c,
        x_norm=x_norm,
        y_norm=y_norm,
        quadrant=_quadrant_label(x_norm, y_norm),
        width_anc=w_anc,
        height_anc=h_anc,
        rot_deg=eff_rot,
        scale_x=ev.scale_x,
        scale_y=ev.scale_y,
        opacity=ev.opacity,
        vel_x=eff_vx,
        vel_y=eff_vy,
        speed_anc_s=speed_anc,
        smear_len_px=smear_px,
        obb_corners=screen_corners,
        bbox_anc=(bx0, by0, bx1, by1),
        margin_left=margin_l,
        margin_right=margin_r,
        margin_top=margin_t,
        margin_bottom=margin_b,
        raw_area_pct=raw_area_pct,
        vis_state=vis_state,
        dependency_locked=dependency_locked,
        persist=persist,
        allow_overlap=allow_overlap,
        raw_text=str(ev.props.get("txt", "")) if ev.kind in ("text", "counter") else "",
    )


def _rasterize_obb_mask(
    corners: Sequence[Tuple[float, float]],
    gx: np.ndarray,
    gy: np.ndarray,
) -> np.ndarray:
    """Exact vectorized half-space test for convex 4-gon (OBB) on grid (gx, gy)."""
    # Compute signed area to determine winding
    p0, p1, p2, p3 = corners[0], corners[1], corners[2], corners[3]
    area2 = (
        (p1[0] - p0[0]) * (p2[1] - p0[1]) - (p1[1] - p0[1]) * (p2[0] - p0[0])
    )
    if abs(area2) < 1e-9:
        return np.zeros(gx.shape, dtype=bool)
    sign = 1.0 if area2 > 0.0 else -1.0
    mask = np.ones(gx.shape, dtype=bool)
    pts = (p0, p1, p2, p3)
    for i in range(4):
        ax, ay = pts[i]
        bx, by = pts[(i + 1) & 3]
        cross = (bx - ax) * (gy - ay) - (by - ay) * (gx - ax)
        mask &= (cross * sign) >= -1e-6
    return mask


def compute_true_z_occlusion(
    items: List[ProjectedEntity],
    canvas: CanvasSpec,
    grid_w: int = 160,
    grid_h: int = 90,
) -> Tuple[np.ndarray, Dict[str, np.ndarray]]:
    """Compute exact Z-stack occlusion, viewport coverage %, and pairwise overlaps on a deterministic grid.

    Returns (fg_occupancy_grid[grid_h, grid_w], masks_by_id).
    """
    xs = np.linspace(canvas.left + 0.5 * canvas.anc_width / grid_w, canvas.right - 0.5 * canvas.anc_width / grid_w, grid_w, dtype=np.float64)
    ys = np.linspace(canvas.top - 0.5 * canvas.anc_height / grid_h, canvas.bottom + 0.5 * canvas.anc_height / grid_h, grid_h, dtype=np.float64)
    gx, gy = np.meshgrid(xs, ys)
    total_cells = float(grid_w * grid_h)

    # Sort back-to-front by z (stable by id)
    ordered = sorted(items, key=lambda it: (it.z, it.id))
    masks: Dict[str, np.ndarray] = {}
    fg_occ = np.zeros((grid_h, grid_w), dtype=np.float64)

    for it in ordered:
        if it.vis_state in ("INVISIBLE", "OFF_SCREEN"):
            masks[it.id] = np.zeros((grid_h, grid_w), dtype=bool)
            it.in_viewport_area_pct = 0.0
            it.visible_area_pct = 0.0
            it.occluded_pct = 0.0
            continue
        m = _rasterize_obb_mask(it.obb_corners, gx, gy)
        masks[it.id] = m
        n_in = int(np.count_nonzero(m))
        it.in_viewport_area_pct = (n_in / total_cells) * 100.0
        if it.role != "bg" and it.opacity > 0.05:
            fg_occ = np.minimum(1.0, fg_occ + m.astype(np.float64) * it.opacity)

    # Traverse front-to-back to compute exact occlusion by higher-Z items
    transmittance = np.ones((grid_h, grid_w), dtype=np.float64)
    top_id_grid = np.full((grid_h, grid_w), -1, dtype=np.int32)

    for idx in range(len(ordered) - 1, -1, -1):
        it = ordered[idx]
        m = masks[it.id]
        n_in = int(np.count_nonzero(m))
        if n_in == 0:
            if it.vis_state != "INVISIBLE":
                it.vis_state = "OFF_SCREEN"
            continue
        eff_vis_cells = float(np.sum(transmittance[m]))
        it.visible_area_pct = (eff_vis_cells / total_cells) * 100.0
        occluded_ratio = max(0.0, min(1.0, 1.0 - (eff_vis_cells / max(1.0, float(n_in)))))
        it.occluded_pct = occluded_ratio * 100.0

        if occluded_ratio > 0.05:
            occ_indices = np.unique(top_id_grid[m])
            it.occluded_by = [ordered[j].id for j in occ_indices if j >= 0 and ordered[j].id != it.id]
        if occluded_ratio >= 0.92:
            it.vis_state = "OCCLUDED"

        # Update transmittance & top_id_grid for items behind this one
        if it.opacity > 0.05:
            transmittance[m] *= max(0.0, 1.0 - it.opacity)
            if it.opacity >= 0.5:
                top_id_grid[m] = idx

    # Pairwise non-bg overlap ratios
    non_bg = [it for it in ordered if it.role != "bg" and it.vis_state != "INVISIBLE" and np.any(masks[it.id])]
    for i in range(len(non_bg)):
        a = non_bg[i]
        ma = masks[a.id]
        na = float(np.count_nonzero(ma))
        for j in range(i + 1, len(non_bg)):
            b = non_bg[j]
            mb = masks[b.id]
            nb = float(np.count_nonzero(mb))
            inter = float(np.count_nonzero(ma & mb))
            if inter <= 0.0:
                continue
            ov_a = (inter / max(1.0, na)) * 100.0
            ov_b = (inter / max(1.0, nb)) * 100.0
            if ov_a >= 5.0:
                a.overlaps.append({"id": b.id, "overlap_pct": round(ov_a, 1)})
            if ov_b >= 5.0:
                b.overlaps.append({"id": a.id, "overlap_pct": round(ov_b, 1)})

    return fg_occ, masks


def compute_occupancy_grid(
    fg_occ: np.ndarray,
    canvas: CanvasSpec,
    cols: int = 5,
    rows: int = 3,
) -> Dict[str, Any]:
    """Quantize foreground occupancy into a cols x rows grid and recommend the clearest free zone."""
    gh, gw = fg_occ.shape
    row_names = ["top", "mid", "bottom"] if rows == 3 else [f"r{r}" for r in range(rows)]
    col_names = ["far-left", "left", "center", "right", "far-right"] if cols == 5 else [f"c{c}" for c in range(cols)]
    cells: List[Dict[str, Any]] = []
    best_cell: Optional[Dict[str, Any]] = None

    for r in range(rows):
        y0 = int(round(r * gh / rows))
        y1 = max(y0 + 1, int(round((r + 1) * gh / rows)))
        for c in range(cols):
            x0 = int(round(c * gw / cols))
            x1 = max(x0 + 1, int(round((c + 1) * gw / cols)))
            patch = fg_occ[y0:y1, x0:x1]
            occ_pct = float(np.mean(patch)) * 100.0 if patch.size > 0 else 0.0
            status = "FREE" if occ_pct < 12.0 else ("PARTIAL" if occ_pct < 40.0 else ("CROWDED" if occ_pct < 75.0 else "FULL"))
            cx_anc = canvas.left + ((c + 0.5) / cols) * canvas.anc_width
            cy_anc = canvas.top - ((r + 0.5) / rows) * canvas.anc_height
            cell = {
                "zone": f"{row_names[r]}-{col_names[c]}",
                "row": r,
                "col": c,
                "occupancy_pct": round(occ_pct, 1),
                "status": status,
                "center_anc": [round(cx_anc, 1), round(cy_anc, 1)],
            }
            cells.append(cell)
            if best_cell is None or occ_pct < best_cell["occupancy_pct"]:
                best_cell = cell

    return {
        "cols": cols,
        "rows": rows,
        "cells": cells,
        "best_free_zone": best_cell,
    }


def compute_visual_balance(items: List[ProjectedEntity]) -> Dict[str, Any]:
    """Compute visual center-of-mass weighted by visible_area * opacity for non-bg entities."""
    w_sum = 0.0
    wx = 0.0
    wy = 0.0
    for it in items:
        if it.role == "bg" or it.vis_state in ("INVISIBLE", "OFF_SCREEN", "OCCLUDED"):
            continue
        w = max(0.0, it.visible_area_pct) * max(0.0, it.opacity)
        if w <= 1e-6:
            continue
        w_sum += w
        wx += w * it.x_norm
        wy += w * it.y_norm
    if w_sum <= 1e-6:
        return {"center_of_mass_pct": [50.0, 50.0], "skew": "EMPTY", "foreground_coverage_pct": 0.0}
    cx = (wx / w_sum) * 100.0
    cy = (wy / w_sum) * 100.0
    skews: List[str] = []
    if cx < 38.0:
        skews.append("LEFT_HEAVY")
    elif cx > 62.0:
        skews.append("RIGHT_HEAVY")
    if cy < 38.0:
        skews.append("TOP_HEAVY")
    elif cy > 62.0:
        skews.append("BOTTOM_HEAVY")
    return {
        "center_of_mass_pct": [round(cx, 1), round(cy, 1)],
        "skew": "+".join(skews) if skews else "BALANCED",
        "foreground_coverage_pct": round(min(100.0, sum(it.visible_area_pct for it in items if it.role != "bg")), 2),
    }


def _match_entity_override(
    code: str,
    target_ids: Sequence[str],
    t: float,
    waivers: Sequence[WaiverDecl],
) -> Optional[WaiverDecl]:
    """Match an explicit auditable !allow t0..t1 KEEP:#id or OVERLAP:#a,#b override."""
    code_u = code.upper()
    tset = set(target_ids)
    for w in waivers:
        if not (w.t0 - 1e-4 <= t <= w.t1 + 1e-4):
            continue
        if w.code == "ALL":
            return w
        if w.code == code_u:
            if not w.targets:
                return w
            if code_u == "KEEP" and any(tid in w.targets for tid in tset):
                return w
            if code_u == "OVERLAP" and tset.issubset(set(w.targets)):
                return w
    return None


def _entity_track_time_stats(graph: CompiledGraph) -> Dict[str, Dict[str, Any]]:
    """Precompute per-entity track intervals and peak-velocity timestamps."""
    stats: Dict[str, Dict[str, Any]] = {}
    for tr in graph.program.tracks:
        st = stats.setdefault(tr.target_id, {"intervals": [], "first_t0": float("inf"), "last_t1": -1.0})
        st["intervals"].append((tr.t0, tr.t1, tr.prop))
        if tr.t0 < st["first_t0"]:
            st["first_t0"] = tr.t0
        if tr.t1 > st["last_t1"]:
            st["last_t1"] = tr.t1
    return stats


def _is_exiting_to_edge(it: ProjectedEntity, canvas: CanvasSpec, horizon_s: float = 0.5) -> bool:
    """True if entity velocity vector projects its bbox across the viewport boundary within horizon_s."""
    if it.speed_anc_s < 40.0:
        return False
    bx0, by0, bx1, by1 = it.bbox_anc
    nx0 = bx0 + it.vel_x * horizon_s
    nx1 = bx1 + it.vel_x * horizon_s
    ny0 = by0 + it.vel_y * horizon_s
    ny1 = by1 + it.vel_y * horizon_s
    if it.vel_x > 20.0 and nx0 >= canvas.right - 20.0:
        return True
    if it.vel_x < -20.0 and nx1 <= canvas.left + 20.0:
        return True
    if it.vel_y > 20.0 and ny0 >= canvas.top - 20.0:
        return True
    if it.vel_y < -20.0 and ny1 <= canvas.bottom + 20.0:
        return True
    return False


def _evaluate_frame_projected(
    graph: CompiledGraph,
    t: float,
    audio_track: Any = None,
    grid_w: int = 160,
    grid_h: int = 90,
) -> Tuple[str, Optional[EvaluatedEntity], List[ProjectedEntity], np.ndarray]:
    """Evaluate a single frame at time t with full screen projection and exact Z-stack occlusion."""
    sid, evals = evaluate_scene_frame(graph, t, audio_track=audio_track, include_global=True)
    cam2d = evaluate_cam2d_at(graph, sid, t, audio_track=audio_track)
    cam3d = evaluate_camera_at(graph, sid, t, audio_track=audio_track)
    prog = graph.program
    fps = float(prog.fps)
    shutter = float(getattr(prog, "shutter_angle", 180.0))

    proj_items: List[ProjectedEntity] = []
    for ev in evals:
        if ev.kind in _NON_VISUAL_KINDS:
            continue
        ent_decl = prog.entities.get(ev.id)
        ent_sid = ent_decl.scene_id if ent_decl else sid
        role = ent_decl.role if ent_decl else "content"
        dep_locked = bool(graph.dependency_locked.get(ev.id))
        persist = ent_decl.persist if ent_decl else False
        allow_ov = ent_decl.allow_overlap if ent_decl else False
        proj_items.append(
            project_entity_to_screen(
                ev=ev,
                scene_id=ent_sid,
                role=role,
                canvas=graph.canvas,
                cam2d=cam2d,
                cam3d=cam3d,
                fps=fps,
                shutter_deg=shutter,
                dependency_locked=dep_locked,
                persist=persist,
                allow_overlap=allow_ov,
            )
        )

    fg_occ, _masks = compute_true_z_occlusion(proj_items, graph.canvas, grid_w=grid_w, grid_h=grid_h)
    return sid, cam2d, proj_items, fg_occ


def evaluate_intent_contracts(
    graph: CompiledGraph,
    audio_track: Any = None,
    t_range: Optional[Tuple[float, float]] = None,
) -> List[Dict[str, Any]]:
    """Evaluate high-level declarative intent contracts (?at only_active, ?during no_overlap/on_screen)."""
    prog = graph.program
    fps = max(1.0, float(prog.fps))
    dt = 1.0 / fps
    results: List[Dict[str, Any]] = []

    for wit in prog.witnesses:
        pred_str = " ".join(wit.predicates).strip()
        m = _CONTRACT_RE.match(pred_str)
        if not m:
            continue
        fn = m.group(1).strip().lower()
        if fn not in ("only_active", "no_overlap", "on_screen"):
            continue
        raw_args = [a.strip().lstrip("#") for a in m.group(2).split(",") if a.strip()]

        if wit.contract_mode == "during" and wit.t_end_sec is not None:
            t0, t1 = wit.time_sec, wit.t_end_sec
            if t_range is not None and (t1 < t_range[0] or t0 > t_range[1]):
                continue
            n_steps = max(2, int(math.ceil((t1 - t0) / max(dt, 0.1))) + 1)
            sample_ts = np.linspace(t0, t1, min(n_steps, 120)).tolist()
        else:
            if t_range is not None and not (t_range[0] - 1e-4 <= wit.time_sec <= t_range[1] + 1e-4):
                continue
            sample_ts = [wit.time_sec]

        failed_detail = ""
        failed_t = None

        for ts in sample_ts:
            _sid, _c2, items, _occ = _evaluate_frame_projected(graph, ts, audio_track=audio_track, grid_w=120, grid_h=68)
            visible_items = [it for it in items if it.vis_state not in ("INVISIBLE", "OFF_SCREEN")]
            vis_ids = {it.id for it in visible_items}
            by_id = {it.id: it for it in items}

            if fn == "only_active":
                allowed = set(raw_args)
                extra = sorted(vis_ids - allowed)
                missing = sorted(allowed - vis_ids)
                if extra or missing:
                    failed_t = ts
                    failed_detail = f"extra_active={extra}, missing={missing}"
                    break
            elif fn == "no_overlap":
                if len(raw_args) < 2:
                    continue
                target_a, target_b = raw_args[0], raw_args[1]
                it_a = by_id.get(target_a)
                if it_a is None or it_a.vis_state in ("INVISIBLE", "OFF_SCREEN"):
                    continue
                for ov in it_a.overlaps:
                    if ov["overlap_pct"] < 5.0:
                        continue
                    if target_b == "*" or ov["id"] == target_b:
                        failed_t = ts
                        failed_detail = f"#{target_a} overlaps #{ov['id']} by {ov['overlap_pct']}%"
                        break
                if failed_detail:
                    break
            elif fn == "on_screen":
                for tid in raw_args:
                    it_t = by_id.get(tid)
                    if it_t is None or it_t.vis_state in ("INVISIBLE", "OFF_SCREEN", "PARTIAL_CLIP"):
                        failed_t = ts
                        st = it_t.vis_state if it_t else "ABSENT"
                        failed_detail = f"#{tid} state={st} (expected fully on_screen)"
                        break
                if failed_detail:
                    break

        results.append({
            "line": wit.line_no,
            "contract": pred_str,
            "mode": wit.contract_mode,
            "time_expr": wit.time_expr,
            "passed": not bool(failed_detail),
            "failed_at_s": round(failed_t, 4) if failed_t is not None else None,
            "detail": failed_detail or "OK",
        })

    return results


def inspect_time_range(
    graph: CompiledGraph,
    t_start: Optional[float] = None,
    t_end: Optional[float] = None,
    step_sec: float = 0.5,
    audio_track: Any = None,
    max_overrides_per_scene: int = 3,
    include_offscreen: bool = False,
    categories: Optional[Any] = None,
    deactive: Optional[Any] = None,
) -> Dict[str, Any]:
    """Run comprehensive spatial-temporal vision analysis over [t_start, t_end].

    Returns a deterministic, complete JSON-serializable report containing:
      - lifecycle_ledger (every entity: active, entered_at, exited_at, exit_reason, peak_coverage)
      - snapshots (per-timestamp screen projection, exact Z-occlusion, 5x3 occupancy grid, balance)
      - swept_collisions (mid-flight collisions detected at full FPS)
      - transitions (pre-cut vs post-cut diff: removed, added, persisted, dead_frame)
      - event_timeline (chronological ENTER / EXIT / PEAK_VEL / SCENE_CUT / BEAT ledger)
      - readability_windows (effective readable duration vs required WPM for every text entity)
      - issues & fix_hints (computed exact mathematical fixes)
      - active_overrides & override_budget_audit
      - intent_contracts (?at only_active, ?during no_overlap/on_screen)
    """
    prog = graph.program
    from .deactive import is_module_deactivated
    deact = is_module_deactivated("inspect", prog=prog, cli_deactive=deactive)
    if deact is not None:
        return {
            "status": "DEACTIVATED",
            "deactivated": True,
            "active_deactivations": deact,
            "summary": {"errors": 0, "warnings": 0, "suspects": 0, "status": "DEACTIVATED"},
            "lifecycle_ledger": [],
            "snapshots": [],
            "swept_collisions": [],
            "transitions": [],
            "event_timeline": [],
            "readability_windows": [],
            "issues": [],
            "active_overrides": [],
            "intent_contracts": [],
        }
    from .qa_engine import resolve_verify_categories
    active_cats, is_explicit_cats = resolve_verify_categories(graph, categories)
    is_cinematic_or_dataviz = (
        is_explicit_cats
        and ("mograph_cam" not in active_cats)
        and bool({"editorial_cinematic", "data_viz"} & set(active_cats))
    )
    dur = max(0.0, float(prog.duration))
    fps = max(1.0, float(prog.fps))
    dt = 1.0 / fps

    ts0 = 0.0 if t_start is None else max(0.0, min(dur, float(t_start)))
    ts1 = dur if t_end is None else max(ts0, min(dur, float(t_end)))
    step = max(dt, float(step_sec))

    track_stats = _entity_track_time_stats(graph)

    # 1. Full-FPS scan from 0 to ts1 for exact lifecycle enter/exit timestamps & swept collisions
    n_total_frames = max(1, int(math.floor(ts1 * fps)) + 1)
    # Track lifecycle state across [0, ts1]
    lifecycle: Dict[str, Dict[str, Any]] = {}
    for eid, ent in prog.entities.items():
        if ent.kind in _NON_VISUAL_KINDS:
            continue
        lifecycle[eid] = {
            "id": eid,
            "kind": ent.kind,
            "scene_id": ent.scene_id,
            "role": ent.role,
            "first_visible_s": None,
            "last_visible_s": None,
            "entered_in_range_s": None,
            "exited_s": None,
            "exit_reason": "STILL_ACTIVE",
            "active_at_start": False,
            "active_at_end": False,
            "peak_visible_area_pct": 0.0,
            "peak_raw_area_pct": 0.0,
            "readable_sec_in_range": 0.0,
            "word_count": len(str(ent.props.get("txt", "")).split()) if ent.kind == "text" else 0,
            "prev_visible": False,
            "prev_opacity": 0.0,
            "prev_scale": 1.0,
            "prev_scene_present": False,
            "swept_bbox": None,
            "peak_vel": 0.0,
            "peak_vel_t": None,
            "lingering_detected_s": None,
            "first_vis_sample": None,
            "second_vis_sample": None,
            "prev_last_vis_sample": None,
            "last_vis_sample": None,
        }

    # Build frame-by-frame scan timestamps (0..ts1 at fps; subsample pre-range to <=60 steps for speed while keeping [ts0, ts1] full-FPS)
    pre_times: List[float] = []
    if ts0 > dt:
        n_pre = min(60, max(2, int(math.ceil(ts0 * min(fps, 15.0)))))
        pre_times = np.linspace(0.0, max(0.0, ts0 - dt), n_pre).tolist()
    n_range_frames = max(2, int(math.ceil((ts1 - ts0) * fps)) + 1)
    range_times = np.linspace(ts0, ts1, min(n_range_frames, 3600)).tolist()
    range_dt = (ts1 - ts0) / max(1, len(range_times) - 1) if len(range_times) > 1 else dt

    all_scan_times = pre_times + range_times
    swept_collisions: Dict[Tuple[str, str], Dict[str, Any]] = {}
    stagnation_run_s = 0.0
    max_stagnation_s = 0.0
    stagnation_span: Optional[Tuple[float, float]] = None
    stagnation_start_t: Optional[float] = None
    motion_overload_events: List[Dict[str, Any]] = []
    active_overrides_used: List[Dict[str, Any]] = []
    used_override_keys: Set[Tuple[int, str]] = set()
    issues: List[Dict[str, Any]] = []
    issue_dedup: Set[Tuple[str, str]] = set()

    def _record_override(w: WaiverDecl, eid: str, t_hit: float) -> None:
        key = (w.line_no, eid)
        if key not in used_override_keys:
            used_override_keys.add(key)
            active_overrides_used.append({
                "line": w.line_no,
                "code": w.code,
                "targets": w.targets or [eid],
                "range": [round(w.t0, 3), round(w.t1, 3)],
                "reason": w.reason,
                "triggered_at_s": round(t_hit, 3),
            })

    def _add_issue(code: str, severity: str, eid: str, t_hit: float, message: str, fix_hint: str) -> None:
        dk = (code, eid)
        if dk in issue_dedup:
            return
        issue_dedup.add(dk)
        issues.append({
            "code": code,
            "severity": severity,
            "entity_id": eid,
            "at_s": round(t_hit, 3),
            "message": message,
            "fix_hint": fix_hint,
        })

    # Audit waiver quality & per-scene override budget
    overrides_by_scene: Dict[str, int] = {}
    for w in prog.waivers:
        if w.code in ("KEEP", "OVERLAP"):
            if not w.reason.strip():
                _add_issue(
                    "ERR_OVERRIDE_MISSING_REASON",
                    "ERROR",
                    ",".join(w.targets) or "global",
                    w.t0,
                    f"!allow {w.code} at line {w.line_no} is missing a mandatory non-empty reason=\"...\"",
                    f'Add reason="<why this override is intentional>" to line {w.line_no}',
                )
            sc_k = w.scene_id or "main"
            overrides_by_scene[sc_k] = overrides_by_scene.get(sc_k, 0) + 1
    for sc_k, cnt in overrides_by_scene.items():
        if cnt > max_overrides_per_scene:
            _add_issue(
                "ERR_OVERRIDE_BUDGET_EXCEEDED",
                "ERROR",
                sc_k,
                ts0,
                f"Scene '{sc_k}' uses {cnt} entity overrides (cap={max_overrides_per_scene}); fix layout/lifespans instead of suppressing warnings.",
                f"Reduce !allow KEEP/OVERLAP directives in scene '{sc_k}' to <= {max_overrides_per_scene} by adding span=/out= or fixing z/positions.",
            )

    prev_proj_map: Dict[str, ProjectedEntity] = {}
    for step_idx, t_cur in enumerate(all_scan_times):
        in_target_range = t_cur >= ts0 - 1e-6
        sid, _c2, items, _occ = _evaluate_frame_projected(graph, t_cur, audio_track=audio_track, grid_w=120, grid_h=68)
        cur_map = {it.id: it for it in items}

        moving_fg_count = 0
        any_fg_moving = False
        any_reading = False

        for eid, lc in lifecycle.items():
            it = cur_map.get(eid)
            is_vis = it is not None and it.vis_state not in ("INVISIBLE", "OFF_SCREEN")
            if is_vis:
                if lc["first_visible_s"] is None:
                    lc["first_visible_s"] = t_cur
                if lc["first_vis_sample"] is None:
                    lc["first_vis_sample"] = (t_cur, it)
                elif lc["second_vis_sample"] is None and t_cur > lc["first_vis_sample"][0] + 1e-6:
                    lc["second_vis_sample"] = (t_cur, it)
                if lc["last_vis_sample"] is not None and t_cur > lc["last_vis_sample"][0] + 1e-6:
                    lc["prev_last_vis_sample"] = lc["last_vis_sample"]
                lc["last_vis_sample"] = (t_cur, it)
                if in_target_range and not lc["prev_visible"] and lc["entered_in_range_s"] is None:
                    lc["entered_in_range_s"] = t_cur
                lc["last_visible_s"] = t_cur
                lc["exited_s"] = None
                lc["exit_reason"] = "STILL_ACTIVE"
                if in_target_range:
                    lc["peak_visible_area_pct"] = max(lc["peak_visible_area_pct"], it.visible_area_pct)
                    lc["peak_raw_area_pct"] = max(lc["peak_raw_area_pct"], it.raw_area_pct)
                    if it.speed_anc_s > lc["peak_vel"]:
                        lc["peak_vel"] = it.speed_anc_s
                        lc["peak_vel_t"] = t_cur
                    # Update swept bbox in range
                    bx0, by0, bx1, by1 = it.bbox_anc
                    if lc["swept_bbox"] is None:
                        lc["swept_bbox"] = [bx0, by0, bx1, by1]
                    else:
                        sb = lc["swept_bbox"]
                        sb[0] = min(sb[0], bx0)
                        sb[1] = min(sb[1], by0)
                        sb[2] = max(sb[2], bx1)
                        sb[3] = max(sb[3], by1)
                    # Effective readability window for text
                    if it.kind == "text":
                        vis_ratio = (it.visible_area_pct / max(1e-4, it.in_viewport_area_pct)) if it.in_viewport_area_pct > 1e-4 else 0.0
                        if it.opacity >= 0.7 and vis_ratio >= 0.90 and it.smear_len_px <= 6.0:
                            lc["readable_sec_in_range"] += range_dt
                            any_reading = True
                    if it.role != "bg":
                        if it.speed_anc_s > 15.0:
                            any_fg_moving = True
                            moving_fg_count += 1
            else:
                if lc["prev_visible"]:
                    lc["exited_s"] = t_cur
                    if it is None:
                        ent_decl = prog.entities.get(eid)
                        if eid in graph.explicit_lifespan_ids:
                            ls_in, ls_out = graph.resolved_lifespans.get(eid, (0.0, dur))
                            lc["exit_reason"] = "EXPLICIT_SPAN_OUT" if t_cur >= ls_out - 1e-4 else "SCENE_CUT"
                        else:
                            lc["exit_reason"] = "SCENE_CUT"
                    elif it.opacity <= 0.01:
                        lc["exit_reason"] = "OPACITY_ZERO"
                    elif it.width_anc <= 1e-3 or it.height_anc <= 1e-3:
                        lc["exit_reason"] = "SCALE_ZERO"
                    else:
                        lc["exit_reason"] = "OFF_SCREEN"

            if abs(t_cur - ts0) <= max(range_dt * 0.6, dt):
                lc["active_at_start"] = is_vis
            if step_idx == len(all_scan_times) - 1:
                lc["active_at_end"] = is_vis

            lc["prev_visible"] = is_vis
            lc["prev_scene_present"] = it is not None
            if it is not None:
                lc["prev_opacity"] = it.opacity
                lc["prev_scale"] = 0.5 * (it.scale_x + it.scale_y)

        # In-range frame checks: swept collisions, Z-occlusion, lingering, stagnation, motion overload
        if in_target_range:
            if not any_fg_moving and not any_reading and any(it.role != "bg" and it.vis_state == "VISIBLE" for it in items):
                if stagnation_start_t is None:
                    stagnation_start_t = t_cur
                stagnation_run_s += range_dt
                if stagnation_run_s > max_stagnation_s:
                    max_stagnation_s = stagnation_run_s
                    stagnation_span = (stagnation_start_t, t_cur)
            else:
                stagnation_run_s = 0.0
                stagnation_start_t = None

            if moving_fg_count >= 5 and (not motion_overload_events or t_cur - motion_overload_events[-1]["at_s"] >= 0.5):
                motion_overload_events.append({"at_s": round(t_cur, 3), "moving_entities": moving_fg_count})

            for it in items:
                if it.vis_state == "INVISIBLE":
                    continue
                # Classify 5-state lifecycle
                ts_ent = track_stats.get(it.id, {"intervals": [], "first_t0": float("inf"), "last_t1": -1.0})
                prev_it = prev_proj_map.get(it.id)
                d_alpha = (it.opacity - prev_it.opacity) / max(1e-4, range_dt) if prev_it is not None else 0.0
                d_scale = (it.scale_x - prev_it.scale_x) / max(1e-4, range_dt) if prev_it is not None else 0.0
                has_future_track = any(t0 > t_cur + 1e-4 for t0, _t1, _p in ts_ent["intervals"])
                in_active_track = any(t0 - 1e-4 <= t_cur <= t1 + 1e-4 for t0, t1, _p in ts_ent["intervals"])

                if it.vis_state == "OFF_SCREEN":
                    it.lifecycle_state = "DORMANT"
                elif d_alpha < -0.15 or d_scale < -0.15 or _is_exiting_to_edge(it, graph.canvas):
                    it.lifecycle_state = "EXITING"
                elif d_alpha > 0.15 or d_scale > 0.15 or (prev_it is not None and prev_it.vis_state == "OFF_SCREEN" and it.vis_state != "OFF_SCREEN"):
                    it.lifecycle_state = "ENTERING"
                elif not in_active_track and has_future_track:
                    it.lifecycle_state = "WAITING_REUSE"
                else:
                    # Check 4-condition SUSPECT_LINGERING
                    idle_since = ts_ent["last_t1"]
                    is_idle = (not in_active_track) and (not has_future_track) and (it.speed_anc_s < 5.0) and (idle_since >= 0.0 and (t_cur - idle_since) >= 0.35)
                    is_immune = (it.role in _IMMUNE_ROLES) or it.persist or it.dependency_locked or it.allow_overlap
                    # Reading time shield for text
                    lc_i = lifecycle[it.id]
                    req_read_s = (lc_i["word_count"] / 220.0) * 60.0 if it.kind == "text" and lc_i["word_count"] > 0 else 0.0
                    still_reading = it.kind == "text" and lc_i["readable_sec_in_range"] < max(0.8, req_read_s)
                    # Spatial supersession: overlapped > 20% by a younger non-bg entity
                    superseding_id = ""
                    superseding_pct = 0.0
                    my_birth = lc_i["first_visible_s"] if lc_i["first_visible_s"] is not None else 0.0
                    for ov in it.overlaps:
                        oid = ov["id"]
                        o_lc = lifecycle.get(oid)
                        o_it = cur_map.get(oid)
                        if o_lc is None or o_it is None or o_it.role == "bg":
                            continue
                        o_birth = o_lc["first_visible_s"] if o_lc["first_visible_s"] is not None else 0.0
                        if o_birth > my_birth + 0.15 and ov["overlap_pct"] >= 20.0:
                            superseding_id = oid
                            superseding_pct = ov["overlap_pct"]
                            break

                    if is_idle and (not is_immune) and superseding_id:
                        w_keep = _match_entity_override("KEEP", [it.id], t_cur, prog.waivers)
                        w_ov = _match_entity_override("OVERLAP", [it.id, superseding_id], t_cur, prog.waivers)
                        if w_keep is not None:
                            _record_override(w_keep, it.id, t_cur)
                            it.lifecycle_state = "ACTIVE"
                        elif w_ov is not None:
                            _record_override(w_ov, it.id, t_cur)
                            it.lifecycle_state = "ACTIVE"
                        else:
                            it.lifecycle_state = "SUSPECT_LINGERING"
                            if lc_i["lingering_detected_s"] is None:
                                lc_i["lingering_detected_s"] = t_cur
                            _add_issue(
                                "ERR_LINGERING_ENTITY",
                                "ERROR",
                                it.id,
                                t_cur,
                                f"#{it.id} has been idle since {idle_since:.2f}s and is superseded/overlapped ({superseding_pct:.0f}%) by younger #{superseding_id} at t={t_cur:.2f}s.",
                                f"Add `out={max(idle_since, t_cur - 0.1):.2f}s` (or opacity fade-out) to #{it.id}, OR add `!allow {ts0:.1f}s..{ts1:.1f}s KEEP:#{it.id} reason=\"...\"` if intentional.",
                            )
                    elif still_reading:
                        it.lifecycle_state = "ACTIVE_READING"
                    else:
                        it.lifecycle_state = "ACTIVE"

                # True Z-Stack complete occlusion check for non-bg content
                if it.role not in ("bg", "fx") and it.vis_state == "OCCLUDED" and it.occluded_by and not it.allow_overlap:
                    w_ov = _match_entity_override("OVERLAP", [it.id, it.occluded_by[0]], t_cur, prog.waivers)
                    if w_ov is not None:
                        _record_override(w_ov, it.id, t_cur)
                    else:
                        top_occ_z = max((cur_map[oid].z for oid in it.occluded_by if oid in cur_map), default=it.z)
                        _add_issue(
                            "ERR_Z_OCCLUDED_CONTENT",
                            "ERROR",
                            it.id,
                            t_cur,
                            f"#{it.id} (z={it.z:g}) is {it.occluded_pct:.0f}% hidden behind {it.occluded_by} at t={t_cur:.2f}s.",
                            f"Raise #{it.id} z-order to `z={int(math.ceil(top_occ_z)) + 1}` or move it out of {it.occluded_by}'s area.",
                        )

                # Swept mid-flight collision tracking
                if it.role not in _IMMUNE_ROLES and not it.allow_overlap:
                    for ov in it.overlaps:
                        oid = ov["id"]
                        o_it = cur_map.get(oid)
                        if o_it is None or o_it.role in _IMMUNE_ROLES or o_it.allow_overlap:
                            continue
                        if it.parent == oid or o_it.parent == it.id:
                            continue
                        if ov["overlap_pct"] < 15.0:
                            continue
                        pair = (min(it.id, oid), max(it.id, oid))
                        w_ov = _match_entity_override("OVERLAP", list(pair), t_cur, prog.waivers)
                        if w_ov is not None:
                            _record_override(w_ov, f"{pair[0]},{pair[1]}", t_cur)
                            continue
                        rec = swept_collisions.get(pair)
                        if rec is None:
                            swept_collisions[pair] = {
                                "entities": list(pair),
                                "first_t_s": round(t_cur, 3),
                                "last_t_s": round(t_cur, 3),
                                "peak_overlap_pct": ov["overlap_pct"],
                                "peak_at_s": round(t_cur, 3),
                                "mid_flight": (it.speed_anc_s > 20.0 or o_it.speed_anc_s > 20.0),
                            }
                        else:
                            rec["last_t_s"] = round(t_cur, 3)
                            if ov["overlap_pct"] > rec["peak_overlap_pct"]:
                                rec["peak_overlap_pct"] = ov["overlap_pct"]
                                rec["peak_at_s"] = round(t_cur, 3)
                            if it.speed_anc_s > 20.0 or o_it.speed_anc_s > 20.0:
                                rec["mid_flight"] = True

                # Camera-frustum clipping check on foreground content
                if it.role not in ("bg", "fx") and it.vis_state == "PARTIAL_CLIP":
                    shift_hints: List[str] = []
                    if it.margin_left < -2.0:
                        shift_hints.append(f"pos.x += {math.ceil(-it.margin_left + 16)}")
                    if it.margin_right < -2.0:
                        shift_hints.append(f"pos.x -= {math.ceil(-it.margin_right + 16)}")
                    if it.margin_top < -2.0:
                        shift_hints.append(f"pos.y += {math.ceil(-it.margin_top + 16)}")
                    if it.margin_bottom < -2.0:
                        shift_hints.append(f"pos.y -= {math.ceil(-it.margin_bottom + 16)}")
                    cam_spd_cur = math.hypot(float(_c2.vel_x), float(_c2.vel_y)) if _c2 is not None else 0.0
                    is_fast_transit = (it.speed_anc_s > 120.0) or (cam_spd_cur > 150.0 and it.kind not in ("text", "counter"))
                    if shift_hints and it.lifecycle_state not in ("ENTERING", "EXITING") and not is_fast_transit:
                        _add_issue(
                            "WARN_FRUSTUM_CLIP",
                            "WARN",
                            it.id,
                            t_cur,
                            f"#{it.id} is clipped at viewport edge (margins L={it.margin_left:.0f} R={it.margin_right:.0f} T={it.margin_top:.0f} B={it.margin_bottom:.0f}) at t={t_cur:.2f}s.",
                            f"Adjust #{it.id}: {', '.join(shift_hints)} (or reduce scale).",
                        )

        prev_proj_map = cur_map

    # v5.8 Dual-Scene Overlap Ghosting Audit: detect double-exposure on `!scene ... overlap=` seams
    scenes_list = list(prog.scenes.values())
    for idx_sc in range(1, len(scenes_list)):
        sc_prev = scenes_list[idx_sc - 1]
        sc_next = scenes_list[idx_sc]
        ov_sec = float(sc_next.props.get("overlap", getattr(sc_next, "overlap_sec", 0.0)) or 0.0)
        if ov_sec <= 1e-4:
            continue
        if is_explicit_cats and ("editorial_cinematic" in active_cats) and ("mograph_cam" not in active_cats) and ov_sec >= 0.40:
            continue
        seam_t0 = float(sc_next.start_time)
        seam_t1 = seam_t0 + ov_sec
        if seam_t1 < ts0 or seam_t0 > ts1:
            continue
        t_out_probe = max(float(sc_prev.start_time), seam_t0 - min(0.02, dt))
        t_in_probe = min(ts1, seam_t0 + 0.5 * ov_sec)
        _, _, items_prev, _ = _evaluate_frame_projected(graph, t_out_probe, audio_track=audio_track, grid_w=80, grid_h=45)
        _, _, items_next, _ = _evaluate_frame_projected(graph, t_in_probe, audio_track=audio_track, grid_w=80, grid_h=45)
        fg_prev = [x for x in items_prev if x.role not in ("bg", "fx") and x.vis_state not in ("INVISIBLE", "OFF_SCREEN")]
        fg_next = [x for x in items_next if x.role not in ("bg", "fx") and x.vis_state not in ("INVISIBLE", "OFF_SCREEN") and x.id not in {y.id for y in fg_prev}]
        ghost_pairs: List[str] = []
        for a in fg_prev:
            ax0, ay0, ax1, ay1 = a.bbox_anc
            a_area = max(_EPS, (ax1 - ax0) * (ay1 - ay0))
            for b in fg_next:
                bx0, by0, bx1, by1 = b.bbox_anc
                ix0, iy0 = max(ax0, bx0), max(ay0, by0)
                ix1, iy1 = min(ax1, bx1), min(ay1, by1)
                if ix1 > ix0 and iy1 > iy0:
                    inter = (ix1 - ix0) * (iy1 - iy0)
                    b_area = max(_EPS, (bx1 - bx0) * (by1 - by0))
                    ov_ratio = inter / max(_EPS, min(a_area, b_area))
                    if ov_ratio >= 0.12:
                        w_ov = _match_entity_override("OVERLAP", [a.id, b.id], seam_t0, prog.waivers)
                        if w_ov is not None:
                            _record_override(w_ov, f"{a.id},{b.id}", seam_t0)
                        else:
                            ghost_pairs.append(f"#{a.id}x#{b.id} ({ov_ratio*100:.0f}%)")
        if ghost_pairs:
            _add_issue(
                "ERR_OVERLAP_GHOSTING",
                "ERROR",
                sc_next.id,
                seam_t0,
                f"Scene overlap={ov_sec:.2f}s at {seam_t0:.2f}s ({sc_prev.id} -> {sc_next.id}) causes double-exposure ghosting between {', '.join(ghost_pairs[:4])}.",
                f"Merge continuous camera whip-pan into a single !scene OR remove overlap={ov_sec:.2f}s on !scene {sc_next.id} and use an opaque wipe.",
            )

    # v5.8 Exact Image Aspect-Ratio Crop-Loss Audit (native `img`/`image` & HTML `v_img` with cover)
    for eid, edecl in prog.entities.items():
        if edecl.kind not in ("img", "image", "html"):
            continue
        props = edecl.props
        fit_mode = str(props.get("fit", "contain")).strip().lower()
        img_ref = props.get("src", props.get("v_img", ""))
        is_cover = (edecl.kind in ("img", "image") and fit_mode == "cover")
        if edecl.kind == "html" and img_ref:
            tpl_name = str(props.get("template", "")).lstrip("#")
            tpl_html = prog.html_templates.get(tpl_name, "") if hasattr(prog, "html_templates") else ""
            if "img-cover" in tpl_html or "object-fit: cover" in tpl_html or "object-fit:cover" in tpl_html:
                is_cover = True
        if not is_cover or not img_ref:
            continue
        raw_s = str(img_ref).strip()
        if raw_s.startswith("file://"):
            raw_s = raw_s[7:]
        img_p = Path(raw_s)
        if not img_p.is_absolute() and getattr(graph, "base_dir", None) is not None:
            cand_p = Path(graph.base_dir) / img_p
            if cand_p.exists():
                img_p = cand_p
        if not img_p.exists():
            continue
        box = props.get("box", None)
        if not (isinstance(box, (tuple, list)) and len(box) >= 2):
            continue
        bw, bh = float(box[0]), float(box[1])
        if bw <= 1.0 or bh <= 1.0:
            continue
        try:
            with Image.open(img_p) as im_hdr:
                iw, ih = im_hdr.size
            if iw > 0 and ih > 0:
                ar_src = iw / float(ih)
                ar_box = bw / float(bh)
                crop_loss = 1.0 - min(ar_src / max(_EPS, ar_box), ar_box / max(_EPS, ar_src))
                if crop_loss > 0.22:
                    _add_issue(
                        "WARN_IMAGE_CROP_LOSS",
                        "WARN",
                        eid,
                        float(ts0),
                        f"#{eid} slices off {crop_loss*100:.1f}% of source image ({iw}x{ih}, AR {ar_src:.2f}) inside cover box ({bw:.0f}x{bh:.0f}, AR {ar_box:.2f}).",
                        f"Match #{eid} box aspect ratio (~{bw:.0f}x{bw/ar_src:.0f}) or switch to `fit=contain`.",
                    )
        except Exception:
            pass

    # v5.9 Analytical Birth/Death Continuity Detector (WARN_ABRUPT_POP_IN / WARN_ABRUPT_POP_OUT)
    for eid, lc in lifecycle.items():
        edecl = prog.entities.get(eid)
        if edecl is None:
            continue
        role_s = str(lc.get("role", "content"))
        if role_s in ("bg", "fx") or edecl.persist:
            continue
        props = edecl.props
        if props.get("snap") in (True, "true", "True", 1) or props.get("posterize_fps"):
            continue
        sc_obj = prog.scenes.get(edecl.scene_id) if edecl.scene_id else None
        sc_start = float(sc_obj.start_time) if sc_obj is not None else 0.0
        sc_end = sc_start + float(sc_obj.duration) if sc_obj is not None else float(graph.canvas.duration)

        def _is_smooth_edge(sample_a, sample_b) -> bool:
            _, ita = sample_a
            min_m = min(ita.margin_left, ita.margin_right, ita.margin_top, ita.margin_bottom)
            if (ita.vis_state == "PARTIAL_CLIP" or min_m < 24.0) and ita.speed_anc_s > 40.0:
                return True
            if ita.opacity < 0.28:
                return True
            if sample_b is not None and abs(sample_b[1].opacity - ita.opacity) >= 0.15:
                return True
            if min(abs(ita.scale_x), abs(ita.scale_y)) < 0.40:
                return True
            rev_raw = props.get("reveal", 1.0)
            try:
                if float(rev_raw) < 0.35:
                    return True
            except (TypeError, ValueError):
                pass
            if sample_b is not None:
                if max(abs(sample_b[1].scale_x - ita.scale_x), abs(sample_b[1].scale_y - ita.scale_y)) >= 0.08:
                    return True
            if ita.occluded_pct >= 80.0:
                return True
            for tr in prog.tracks:
                if tr.target_id == eid and tr.prop in ("opacity", "scale", "scale.x", "scale.y", "reveal", "trim.end", "trim.start"):
                    if abs(float(tr.t0) - sample_a[0]) <= 0.15 or abs(float(tr.t1) - sample_a[0]) <= 0.15:
                        return True
            return False

        f_vis = lc.get("first_vis_sample")
        s_vis = lc.get("second_vis_sample")
        if f_vis is not None:
            t_ent = float(f_vis[0])
            if (t_ent > sc_start + max(0.15, 2.0 * dt)) and (ts0 <= t_ent <= ts1):
                if not _is_smooth_edge(f_vis, s_vis):
                    w_ok = _match_entity_override("POP_IN", [eid], t_ent, prog.waivers) or _match_entity_override("KEEP", [eid], t_ent, prog.waivers)
                    if w_ok is not None:
                        _record_override(w_ok, eid, t_ent)
                    else:
                        _add_issue(
                            "WARN_ABRUPT_POP_IN",
                            "WARN",
                            eid,
                            t_ent,
                            f"#{eid} pops in abruptly mid-scene at t={t_ent:.2f}s (opacity={f_vis[1].opacity:.2f}, scale={f_vis[1].scale_x:.2f}, occluded={f_vis[1].occluded_pct:.0f}%).",
                            f"Add an opacity/scale/reveal entrance track or off-screen slide on #{eid}, OR add `snap=true` if 1-frame pop-in is intentional.",
                        )

        l_vis = lc.get("last_vis_sample")
        pl_vis = lc.get("prev_last_vis_sample")
        if l_vis is not None:
            t_ex = float(l_vis[0])
            if (t_ex < sc_end - max(0.25, 2.0 * dt)) and (t_ex < ts1 - max(0.25, 2.0 * dt)) and (ts0 <= t_ex <= ts1):
                if not _is_smooth_edge(l_vis, pl_vis):
                    w_ok = _match_entity_override("POP_OUT", [eid], t_ex, prog.waivers) or _match_entity_override("KEEP", [eid], t_ex, prog.waivers)
                    if w_ok is not None:
                        _record_override(w_ok, eid, t_ex)
                    else:
                        _add_issue(
                            "WARN_ABRUPT_POP_OUT",
                            "WARN",
                            eid,
                            t_ex,
                            f"#{eid} disappears abruptly mid-scene at t={t_ex:.2f}s without fade, scale-out, wipe occlusion, or edge exit.",
                            f"Add an opacity/scale exit track or slide off-screen on #{eid}, OR add `snap=true` if 1-frame pop-out is intentional.",
                        )

    if max_stagnation_s >= 1.5 and stagnation_span is not None and not is_cinematic_or_dataviz:
        _add_issue(
            "WARN_VISUAL_STAGNATION",
            "WARN",
            "scene",
            stagnation_span[0],
            f"All foreground elements are completely static for {max_stagnation_s:.2f}s ({stagnation_span[0]:.2f}s..{stagnation_span[1]:.2f}s) outside reading windows.",
            "Add subtle camera drift (`cam2d zoom/pos`) or secondary micro-motion.",
        )

    # 2. Build key inspection snapshot timestamps in [ts0, ts1]
    snap_ts_set: Set[float] = {round(ts0, 4), round(ts1, 4)}
    t_walk = ts0
    while t_walk < ts1 - 1e-4:
        snap_ts_set.add(round(t_walk, 4))
        t_walk += step
    # Inject scene boundaries (pre-cut & post-cut)
    transitions_report: List[Dict[str, Any]] = []
    for idx_s in range(1, len(graph.schedule)):
        prev_sid, _ps0, cut_t = graph.schedule[idx_s - 1]
        next_sid, _ns0, _ns1 = graph.schedule[idx_s]
        if ts0 - dt <= cut_t <= ts1 + dt:
            pre_t = max(0.0, cut_t - dt)
            post_t = min(dur, cut_t + 1e-4)
            snap_ts_set.add(round(pre_t, 4))
            snap_ts_set.add(round(post_t, 4))
            _, _, pre_items, _ = _evaluate_frame_projected(graph, pre_t, audio_track=audio_track, grid_w=120, grid_h=68)
            _, _, post_items, _ = _evaluate_frame_projected(graph, post_t, audio_track=audio_track, grid_w=120, grid_h=68)
            pre_vis = {it.id for it in pre_items if it.vis_state not in ("INVISIBLE", "OFF_SCREEN")}
            post_vis = {it.id for it in post_items if it.vis_state not in ("INVISIBLE", "OFF_SCREEN")}
            persisted = sorted(pre_vis & post_vis)
            dead_pre = len([it for it in pre_items if it.role != "bg" and it.vis_state not in ("INVISIBLE", "OFF_SCREEN")]) == 0
            dead_post = len([it for it in post_items if it.role != "bg" and it.vis_state not in ("INVISIBLE", "OFF_SCREEN")]) == 0
            transitions_report.append({
                "cut_at_s": round(cut_t, 4),
                "from_scene": prev_sid,
                "to_scene": next_sid,
                "removed": sorted(pre_vis - post_vis),
                "added": sorted(post_vis - pre_vis),
                "persisted": persisted,
                "dead_frame_pre_cut": dead_pre,
                "dead_frame_post_cut": dead_post,
            })
            # Check non-HUD global leak across cut
            for pid in persisted:
                ent_d = prog.entities.get(pid)
                if ent_d is not None and ent_d.role not in ("hud", "bg") and not ent_d.persist:
                    w_k = _match_entity_override("KEEP", [pid], cut_t, prog.waivers)
                    if w_k is not None:
                        _record_override(w_k, pid, cut_t)
                    else:
                        _add_issue(
                            "WARN_TRANSITION_PERSIST_LEAK",
                            "WARN",
                            pid,
                            cut_t,
                            f"Non-HUD entity #{pid} persisted across scene cut {prev_sid}->{next_sid} at t={cut_t:.2f}s.",
                            f"Move #{pid} inside '!scene {prev_sid}', set `out={cut_t:.2f}s`, or mark `role=hud` / `!allow`.",
                        )

    # 3. Render full-resolution analytical snapshots at chosen timestamps
    snapshots: List[Dict[str, Any]] = []
    for st_t in sorted(snap_ts_set):
        sid, cam2d, items, fg_occ = _evaluate_frame_projected(graph, st_t, audio_track=audio_track, grid_w=160, grid_h=90)
        occ_grid = compute_occupancy_grid(fg_occ, graph.canvas, cols=5, rows=3)
        balance = compute_visual_balance(items)
        filtered = items if include_offscreen else [it for it in items if it.vis_state not in ("INVISIBLE", "OFF_SCREEN")]
        cam_info = None
        if cam2d is not None:
            cam_info = {
                "pos": [round(cam2d.pos_x, 2), round(cam2d.pos_y, 2)],
                "zoom": round(_sanitize_float(cam2d.props.get("zoom", cam2d.scale_x), 1.0), 3),
                "rot_deg": round(cam2d.rot_deg, 2),
            }
        snapshots.append({
            "t_s": round(st_t, 4),
            "frame": int(round(st_t * fps)),
            "scene_id": sid,
            "cam2d": cam_info,
            "active_visible_count": sum(1 for it in items if it.vis_state not in ("INVISIBLE", "OFF_SCREEN")),
            "visual_balance": balance,
            "occupancy_grid": occ_grid,
            "entities": [it.to_dict() for it in sorted(filtered, key=lambda x: (x.z, x.id))],
        })

    # 4. Finalize Lifecycle Ledger & Readability Windows
    lifecycle_out: List[Dict[str, Any]] = []
    readability_out: List[Dict[str, Any]] = []
    events: List[Dict[str, Any]] = []

    for eid, lc in sorted(lifecycle.items()):
        if lc["first_visible_s"] is None:
            status = "NEVER_VISIBLE_UP_TO_END"
        elif lc["active_at_start"] and lc["active_at_end"]:
            status = "ACTIVE_ENTIRE_RANGE"
        elif (not lc["active_at_start"]) and lc["active_at_end"]:
            status = "ENTERED_AND_ACTIVE"
        elif lc["active_at_start"] and (not lc["active_at_end"]):
            status = "EXITED_IN_RANGE"
        elif lc["entered_in_range_s"] is not None and lc["exited_s"] is not None and lc["exited_s"] >= ts0 - 1e-4:
            status = "ENTERED_AND_EXITED"
        elif lc["exited_s"] is not None and lc["exited_s"] < ts0:
            status = "EXITED_BEFORE_RANGE"
        else:
            status = "INACTIVE_IN_RANGE"

        entry = {
            "id": eid,
            "kind": lc["kind"],
            "scene_id": lc["scene_id"],
            "role": lc["role"],
            "status_in_range": status,
            "first_visible_s": round(lc["first_visible_s"], 3) if lc["first_visible_s"] is not None else None,
            "entered_in_range_s": round(lc["entered_in_range_s"], 3) if lc["entered_in_range_s"] is not None else None,
            "exited_at_s": round(lc["exited_s"], 3) if lc["exited_s"] is not None else None,
            "exit_reason": lc["exit_reason"] if lc["exited_s"] is not None else "STILL_ACTIVE",
            "peak_visible_area_pct": round(lc["peak_visible_area_pct"], 2),
            "peak_raw_area_pct": round(lc["peak_raw_area_pct"], 2),
            "swept_bbox_anc": [round(v, 1) for v in lc["swept_bbox"]] if lc["swept_bbox"] is not None else None,
            "lingering_detected_s": round(lc["lingering_detected_s"], 3) if lc["lingering_detected_s"] is not None else None,
        }
        lifecycle_out.append(entry)

        if lc["entered_in_range_s"] is not None:
            events.append({"t_s": round(lc["entered_in_range_s"], 3), "type": "ENTER", "entity": eid})
        if lc["exited_s"] is not None and ts0 - 1e-4 <= lc["exited_s"] <= ts1 + 1e-4:
            events.append({"t_s": round(lc["exited_s"], 3), "type": f"EXIT({lc['exit_reason']})", "entity": eid})
        if lc["peak_vel_t"] is not None and lc["peak_vel"] > 40.0:
            events.append({"t_s": round(lc["peak_vel_t"], 3), "type": "PEAK_VEL", "entity": eid, "speed_anc_s": round(lc["peak_vel"], 1)})

        if lc["kind"] == "text" and lc["word_count"] > 0 and status in ("ACTIVE_ENTIRE_RANGE", "ENTERED_AND_ACTIVE", "EXITED_IN_RANGE", "ENTERED_AND_EXITED"):
            req_s = max(0.6, (lc["word_count"] / 220.0) * 60.0)
            read_s = lc["readable_sec_in_range"]
            readability_out.append({
                "id": eid,
                "word_count": lc["word_count"],
                "effective_readable_s": round(read_s, 2),
                "recommended_min_s": round(req_s, 2),
                "readable_ok": read_s >= req_s * 0.85,
            })

    for tr_r in transitions_report:
        events.append({"t_s": tr_r["cut_at_s"], "type": "SCENE_CUT", "entity": f"{tr_r['from_scene']}->{tr_r['to_scene']}"})
    if audio_track is not None and getattr(audio_track, "beat_times", None) is not None:
        for b_idx, bt in enumerate(audio_track.beat_times):
            if ts0 <= float(bt) <= ts1:
                events.append({"t_s": round(float(bt), 3), "type": "BEAT", "entity": f"@bgm.beat[{b_idx}]"})
    events.sort(key=lambda e: (e["t_s"], e["type"], e["entity"]))

    # 5. Evaluate declarative intent contracts
    contracts = evaluate_intent_contracts(graph, audio_track=audio_track, t_range=(ts0, ts1))
    for c_res in contracts:
        if not c_res["passed"]:
            _add_issue(
                "ERR_INTENT_CONTRACT_FAILED",
                "ERROR",
                c_res["contract"],
                float(c_res["failed_at_s"] or ts0),
                f"Contract `{c_res['contract']}` failed at t={c_res['failed_at_s']}s: {c_res['detail']}",
                "Adjust entity lifespans (`span=`/`out=`) or layout positions to satisfy the contract.",
            )

    errors_n = sum(1 for iss in issues if iss["severity"] == "ERROR")
    warns_n = sum(1 for iss in issues if iss["severity"] == "WARN")

    return {
        "kine_version": "7.0.0",
        "categories": list(active_cats),
        "range_s": [round(ts0, 4), round(ts1, 4)],
        "canvas": {
            "width_px": graph.canvas.width,
            "height_px": graph.canvas.height,
            "anc_width": round(graph.canvas.anc_width, 2),
            "anc_height": round(graph.canvas.anc_height, 2),
            "fps": prog.fps,
            "duration_s": round(dur, 4),
        },
        "summary": {
            "status": "FAIL" if errors_n > 0 else ("WARN" if warns_n > 0 else "PASS"),
            "errors": errors_n,
            "warnings": warns_n,
            "active_overrides": len(active_overrides_used),
            "swept_collisions": len(swept_collisions),
            "transitions_in_range": len(transitions_report),
            "motion_overload_events": len(motion_overload_events),
        },
        "lifecycle_ledger": lifecycle_out,
        "transitions": transitions_report,
        "swept_collisions": list(swept_collisions.values()),
        "event_timeline": events,
        "readability_windows": readability_out,
        "motion_overload_events": motion_overload_events,
        "active_overrides": active_overrides_used,
        "intent_contracts": contracts,
        "issues": issues,
        "snapshots": snapshots,
    }


def format_inspection_report_text(report: Dict[str, Any]) -> str:
    """Format inspection report into a concise, high-density LLM-ready spatial-temporal report."""
    r0, r1 = report["range_s"]
    sm = report["summary"]
    cv = report["canvas"]
    lines: List[str] = [
        f"=== KINE v5.7 SPATIAL-TEMPORAL VISION REPORT [{r0:.2f}s .. {r1:.2f}s] ===",
        f"Canvas: {cv['width_px']}x{cv['height_px']}@{cv['fps']}fps (ANC {cv['anc_width']}x{cv['anc_height']}) | "
        f"Status: {sm['status']} (errors={sm['errors']}, warnings={sm['warnings']}, overrides={sm['active_overrides']})",
        "",
        "[1] LIFECYCLE LEDGER (Active vs Exited & Peak Frame Coverage):",
    ]
    for lc in report["lifecycle_ledger"]:
        ent_s = f"in={lc['first_visible_s']}s" if lc["first_visible_s"] is not None else "never"
        ext_s = f"out={lc['exited_at_s']}s({lc['exit_reason']})" if lc["exited_at_s"] is not None else "STILL_ACTIVE"
        ling = f" [!]LINGERING@{lc['lingering_detected_s']}s" if lc["lingering_detected_s"] is not None else ""
        lines.append(
            f"  #{lc['id']:<14} {lc['kind']:<8} role={lc['role']:<7} {lc['status_in_range']:<21} "
            f"{ent_s:<11} {ext_s:<26} peak_vis={lc['peak_visible_area_pct']:5.1f}%{ling}"
        )

    if report["transitions"]:
        lines.append("")
        lines.append("[2] TRANSITION AUDIT (Pre-Cut vs Post-Cut):")
        for tr in report["transitions"]:
            lines.append(
                f"  @{tr['cut_at_s']:.3f}s {tr['from_scene']}->{tr['to_scene']} | "
                f"removed={tr['removed']} added={tr['added']} persisted={tr['persisted']} "
                f"dead_pre={tr['dead_frame_pre_cut']} dead_post={tr['dead_frame_post_cut']}"
            )

    if report["swept_collisions"]:
        lines.append("")
        lines.append("[3] SWEPT-PATH COLLISIONS (Full-FPS Motion Envelopes):")
        for sc in report["swept_collisions"]:
            mf = "MID-FLIGHT" if sc["mid_flight"] else "STATIC"
            lines.append(
                f"  #{sc['entities'][0]} <-> #{sc['entities'][1]} [{mf}] "
                f"t={sc['first_t_s']}s..{sc['last_t_s']}s peak_overlap={sc['peak_overlap_pct']}% @{sc['peak_at_s']}s"
            )

    if report["issues"]:
        lines.append("")
        lines.append("[4] ISSUES & COMPUTED FIX HINTS:")
        for iss in report["issues"]:
            lines.append(f"  [{iss['severity']}] {iss['code']} (#{iss['entity_id']} @{iss['at_s']}s): {iss['message']}")
            lines.append(f"      -> FIX: {iss['fix_hint']}")

    if report["active_overrides"]:
        lines.append("")
        lines.append("[5] ACTIVE OVERRIDES (Audited !allow):")
        for ov in report["active_overrides"]:
            lines.append(f"  L{ov['line']} {ov['code']}:{','.join(ov['targets'])} [{ov['range'][0]}s..{ov['range'][1]}s] reason=\"{ov['reason']}\"")

    lines.append("")
    lines.append("[6] FRAME SNAPSHOTS (Screen-Projected BBox, Z-Occlusion & Free-Space Grid):")
    for sn in report["snapshots"]:
        bal = sn["visual_balance"]
        best = sn["occupancy_grid"]["best_free_zone"]
        best_s = f"{best['zone']}({best['occupancy_pct']}%)" if best else "none"
        cam_s = f"cam2d={sn['cam2d']}" if sn["cam2d"] else "cam2d=none"
        lines.append(
            f"  @t={sn['t_s']:.3f}s (F{sn['frame']}, {sn['scene_id']}) | {cam_s} | "
            f"vis={sn['active_visible_count']} fg_cov={bal['foreground_coverage_pct']}% skew={bal['skew']} free={best_s}"
        )
        for e in sn["entities"]:
            occ_s = f" OCC={e['occluded_pct']}%({','.join(e['occluded_by'])})" if e["occluded_pct"] >= 5.0 else ""
            lines.append(
                f"    #{e['id']:<12} {e['kind']:<7} z={e['z']:<4g} pos=({e['screen_pos'][0]:6.1f},{e['screen_pos'][1]:6.1f}) "
                f"[{e['quadrant']:<13}] sz={e['size_anc'][0]:.0f}x{e['size_anc'][1]:.0f} "
                f"vis_area={e['visible_area_pct']:4.1f}% op={e['opacity']:.2f} {e['vis_state']}/{e['lifecycle_state']}{occ_s}"
            )

    return "\n".join(lines)


def simulate_patch(
    base_source: str,
    patch_source: str,
    base_dir: Optional[Path] = None,
    t_start: Optional[float] = None,
    t_end: Optional[float] = None,
    step_sec: float = 0.5,
) -> Dict[str, Any]:
    """Counterfactual dry-run simulator: apply !patch in memory and return exact spatial delta."""
    prog_before = parse_kine(base_source, base_dir=base_dir)
    graph_before = compile_graph(prog_before, base_dir=base_dir)
    rep_before = inspect_time_range(graph_before, t_start=t_start, t_end=t_end, step_sec=step_sec)

    patched_source, patch_meta = apply_surgical_patch(base_source, patch_source)
    prog_after = parse_kine(patched_source, base_dir=base_dir)
    graph_after = compile_graph(prog_after, base_dir=base_dir)
    rep_after = inspect_time_range(graph_after, t_start=t_start, t_end=t_end, step_sec=step_sec)

    b_keys = {(i["code"], i["entity_id"]): i for i in rep_before["issues"]}
    a_keys = {(i["code"], i["entity_id"]): i for i in rep_after["issues"]}

    resolved = [b_keys[k] for k in sorted(set(b_keys) - set(a_keys))]
    introduced = [a_keys[k] for k in sorted(set(a_keys) - set(b_keys))]
    persisting = [a_keys[k] for k in sorted(set(a_keys) & set(b_keys))]

    return {
        "patch_meta": patch_meta,
        "range_s": rep_after["range_s"],
        "before_status": rep_before["summary"]["status"],
        "after_status": rep_after["summary"]["status"],
        "delta_errors": rep_after["summary"]["errors"] - rep_before["summary"]["errors"],
        "delta_warnings": rep_after["summary"]["warnings"] - rep_before["summary"]["warnings"],
        "resolved_issues": resolved,
        "new_issues": introduced,
        "remaining_issues": persisting,
        "safe_to_apply": len(introduced) == 0 and rep_after["summary"]["errors"] <= rep_before["summary"]["errors"],
    }


def render_debug_overlay_strip(
    graph: CompiledGraph,
    t_start: float,
    t_end: float,
    out_path: Path,
    max_frames: int = 6,
    scale: float = 0.5,
    audio_track: Any = None,
) -> Path:
    """Render a Set-of-Mark debug overlay PNG strip over [t_start, t_end] (auto-including cut±1f)."""
    from .rasterizer import render_frame_srgb8

    fps = max(1.0, float(graph.program.fps))
    dt = 1.0 / fps
    ts_set: Set[float] = {round(t_start, 4), round(t_end, 4)}
    for idx_s in range(1, len(graph.schedule)):
        cut_t = graph.schedule[idx_s - 1][2]
        if t_start <= cut_t <= t_end:
            ts_set.add(round(max(0.0, cut_t - dt), 4))
            ts_set.add(round(min(graph.program.duration, cut_t + 1e-4), 4))
    if len(ts_set) < max_frames:
        extras = np.linspace(t_start, t_end, max_frames).tolist()
        for e in extras:
            ts_set.add(round(e, 4))
            if len(ts_set) >= max_frames:
                break
    sample_ts = sorted(ts_set)[:max_frames]

    palette = [
        (56, 189, 248),
        (250, 204, 21),
        (52, 211, 153),
        (244, 114, 182),
        (167, 139, 250),
        (251, 146, 60),
    ]

    tiles: List[Image.Image] = []
    for t_cur in sample_ts:
        rgb = render_frame_srgb8(graph, t_cur, scale=scale, audio_track=audio_track)
        im = Image.fromarray(rgb, mode="RGB")
        draw = ImageDraw.Draw(im)
        w_px, h_px = im.size
        sid, _c2, items, _occ = _evaluate_frame_projected(graph, t_cur, audio_track=audio_track, grid_w=120, grid_h=68)

        # Header banner
        draw.rectangle([0, 0, w_px, 22], fill=(10, 14, 24))
        draw.text((6, 4), f"t={t_cur:.3f}s | {sid} | vis={sum(1 for it in items if it.vis_state not in ('INVISIBLE','OFF_SCREEN'))}", fill=(248, 250, 252))

        for idx_i, it in enumerate(items):
            if it.vis_state in ("INVISIBLE", "OFF_SCREEN") or it.role == "bg":
                continue
            bx0, by0, bx1, by1 = it.bbox_anc
            px0 = int(round((bx0 - graph.canvas.left) / max(_EPS, graph.canvas.anc_width) * w_px))
            px1 = int(round((bx1 - graph.canvas.left) / max(_EPS, graph.canvas.anc_width) * w_px))
            py0 = int(round((graph.canvas.top - by1) / max(_EPS, graph.canvas.anc_height) * h_px))
            py1 = int(round((graph.canvas.top - by0) / max(_EPS, graph.canvas.anc_height) * h_px))
            col = (239, 68, 68) if it.vis_state == "OCCLUDED" else palette[idx_i % len(palette)]
            draw.rectangle([px0, py0, px1, py1], outline=col, width=2)
            lbl = f"#{it.id} z={it.z:g} {it.visible_area_pct:.0f}%"
            ly = max(24, min(h_px - 16, py0 + 2))
            lx = max(2, min(w_px - 110, px0 + 3))
            draw.rectangle([lx - 2, ly - 1, lx + len(lbl) * 6 + 4, ly + 12], fill=(10, 14, 24))
            draw.text((lx, ly), lbl, fill=col)

        tiles.append(im)

    cols_n = min(3, len(tiles))
    rows_n = (len(tiles) + cols_n - 1) // cols_n
    tw, th = tiles[0].size
    sheet = Image.new("RGB", (tw * cols_n, th * rows_n), (15, 23, 42))
    for i, tile in enumerate(tiles):
        sheet.paste(tile, ((i % cols_n) * tw, (i // cols_n) * th))
    out_p = Path(out_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_p)
    return out_p


def render_error_closeup_strip(
    graph: CompiledGraph,
    report: Dict[str, Any],
    out_path: Path,
    max_crops: int = 4,
    crop_size_px: int = 320,
    pad_ratio: float = 0.38,
    scale: float = 1.0,
    audio_track: Any = None,
) -> Optional[Path]:
    """Auto-crop 1:1 zoomed close-ups centered on top spatial errors/collisions for VLM pixel inspection."""
    from .rasterizer import render_frame_srgb8

    targets: List[Tuple[float, str, str]] = []
    for iss in report.get("issues", []):
        eid = str(iss.get("entity_id", "")).split(",")[0].strip().lstrip("#")
        if eid and eid not in ("scene", "global") and eid in graph.program.entities:
            targets.append((float(iss.get("at_s", 0.0)), eid, str(iss.get("code", "ISSUE"))))
    for sc in report.get("swept_collisions", []):
        ents = sc.get("entities", [])
        if ents:
            targets.append((float(sc.get("peak_at_s", 0.0)), str(ents[0]), "SWEPT_COLLISION"))

    if not targets:
        # Fallback: crop center of first snapshot if no errors exist
        r0, r1 = report.get("range_s", [0.0, 0.0])
        targets = [(0.5 * (float(r0) + float(r1)), "", "CLEAN_CHECK")]

    tiles: List[Image.Image] = []
    for t_cur, eid, label_code in targets[:max_crops]:
        rgb = render_frame_srgb8(graph, t_cur, scale=scale, audio_track=audio_track)
        im = Image.fromarray(rgb, mode="RGB")
        w_px, h_px = im.size
        _sid, _c2, items, _occ = _evaluate_frame_projected(graph, t_cur, audio_track=audio_track, grid_w=120, grid_h=68)
        by_id = {it.id: it for it in items}
        it_t = by_id.get(eid)

        if it_t is not None:
            bx0, by0, bx1, by1 = it_t.bbox_anc
            px0 = (bx0 - graph.canvas.left) / max(_EPS, graph.canvas.anc_width) * w_px
            px1 = (bx1 - graph.canvas.left) / max(_EPS, graph.canvas.anc_width) * w_px
            py0 = (graph.canvas.top - by1) / max(_EPS, graph.canvas.anc_height) * h_px
            py1 = (graph.canvas.top - by0) / max(_EPS, graph.canvas.anc_height) * h_px
            bw = max(48.0, px1 - px0)
            bh = max(48.0, py1 - py0)
            cx = 0.5 * (px0 + px1)
            cy = 0.5 * (py0 + py1)
            half_side = 0.5 * max(bw, bh) * (1.0 + 2.0 * pad_ratio)
        else:
            cx, cy = 0.5 * w_px, 0.5 * h_px
            half_side = 0.25 * min(w_px, h_px)

        c_x0 = int(max(0, min(w_px - 32, math.floor(cx - half_side))))
        c_y0 = int(max(0, min(h_px - 32, math.floor(cy - half_side))))
        c_x1 = int(max(c_x0 + 32, min(w_px, math.ceil(cx + half_side))))
        c_y1 = int(max(c_y0 + 32, min(h_px, math.ceil(cy + half_side))))

        crop = im.crop((c_x0, c_y0, c_x1, c_y1)).resize((crop_size_px, crop_size_px), Image.Resampling.BILINEAR)
        draw = ImageDraw.Draw(crop)
        sx = crop_size_px / max(1.0, float(c_x1 - c_x0))
        sy = crop_size_px / max(1.0, float(c_y1 - c_y0))

        # Draw Set-of-Mark boxes for all visible entities intersecting the crop
        for it in items:
            if it.vis_state in ("INVISIBLE", "OFF_SCREEN") or it.role == "bg":
                continue
            bx0, by0, bx1, by1 = it.bbox_anc
            ix0 = (bx0 - graph.canvas.left) / max(_EPS, graph.canvas.anc_width) * w_px
            ix1 = (bx1 - graph.canvas.left) / max(_EPS, graph.canvas.anc_width) * w_px
            iy0 = (graph.canvas.top - by1) / max(_EPS, graph.canvas.anc_height) * h_px
            iy1 = (graph.canvas.top - by0) / max(_EPS, graph.canvas.anc_height) * h_px
            if ix1 < c_x0 or ix0 > c_x1 or iy1 < c_y0 or iy0 > c_y1:
                continue
            rx0 = int(round((ix0 - c_x0) * sx))
            ry0 = int(round((iy0 - c_y0) * sy))
            rx1 = int(round((ix1 - c_x0) * sx))
            ry1 = int(round((iy1 - c_y0) * sy))
            col = (239, 68, 68) if it.id == eid else (56, 189, 248)
            draw.rectangle([rx0, ry0, rx1, ry1], outline=col, width=2)
            draw.text((max(4, rx0 + 3), max(24, ry0 + 3)), f"#{it.id} z={it.z:g}", fill=col)

        draw.rectangle([0, 0, crop_size_px, 22], fill=(10, 14, 24))
        hdr = f"{label_code} #{eid or 'frame'} @{t_cur:.2f}s"
        draw.text((6, 4), hdr[:46], fill=(250, 204, 21))
        tiles.append(crop)

    sheet = Image.new("RGB", (crop_size_px * len(tiles), crop_size_px), (15, 23, 42))
    for idx_t, tile in enumerate(tiles):
        sheet.paste(tile, (idx_t * crop_size_px, 0))
    out_p = Path(out_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_p)
    return out_p


# =========================================================================
# KINE v8.0 Scene Inspector Extensions: Frustum OBB Coverage & Live Activity
# =========================================================================

def audit_frustum_coverage(
    cam_samples: Sequence[Tuple[float, float, float, float, float]],
    world_w: float,
    world_h: float,
    view_w: float = 1920.0,
    view_h: float = 1080.0,
    tol_px: float = 2.0,
) -> Dict[str, Any]:
    """Audit whether rotated/zoomed camera frustums remain inside world bounds."""
    from .visual_hunter import detect_camera_frustum_void_leaks

    leaks = detect_camera_frustum_void_leaks(
        cam_samples, world_w=world_w, world_h=world_h, view_w=view_w, view_h=view_h, tol_px=tol_px
    )
    max_ov = max((l["overflow_px"] for l in leaks), default=0.0)
    return {
        "world_w": float(world_w),
        "world_h": float(world_h),
        "samples_checked": len(cam_samples),
        "leak_count": len(leaks),
        "max_overflow_px": round(float(max_ov), 2),
        "coverage_ok": len(leaks) == 0,
        "leaks": leaks,
    }


def audit_foreground_activity(
    entities_by_frame: Sequence[Dict[str, Any]],
    fps: float = 30.0,
    cam_motion_threshold_px: float = 1.0,
) -> Dict[str, Any]:
    """Compute foreground native-entity activity ratio while camera is moving.

    Flags `passive_plate_tour=True` when the camera moves over >= 1.5s while zero
    non-image/non-camera foreground entities change position, scale, opacity, or text.
    """
    n = len(entities_by_frame)
    if n < 2:
        return {
            "frames_checked": n,
            "cam_active_frames": 0,
            "fg_active_frames": 0,
            "fg_activity_ratio": 1.0,
            "passive_plate_tour": False,
        }
    cam_active = 0
    fg_active = 0
    for i in range(1, n):
        prev = entities_by_frame[i - 1]
        cur = entities_by_frame[i]
        # Check camera motion
        pcam = prev.get("cam") or prev.get("camera")
        ccam = cur.get("cam") or cur.get("camera")
        cam_moved = False
        if pcam is not None and ccam is not None:
            dx = abs(float(getattr(ccam, "pos_x", 0.0)) - float(getattr(pcam, "pos_x", 0.0)))
            dy = abs(float(getattr(ccam, "pos_y", 0.0)) - float(getattr(pcam, "pos_y", 0.0)))
            ds = abs(float(getattr(ccam, "scale_x", 1.0)) - float(getattr(pcam, "scale_x", 1.0)))
            dr = abs(float(getattr(ccam, "rot_deg", 0.0)) - float(getattr(pcam, "rot_deg", 0.0)))
            if dx >= cam_motion_threshold_px or dy >= cam_motion_threshold_px or ds >= 0.005 or dr >= 0.15:
                cam_moved = True
        if cam_moved:
            cam_active += 1
        # Check non-img, non-cam foreground changes
        fg_moved = False
        for eid, ce in cur.items():
            kind = str(getattr(ce, "kind", "")).lower()
            if kind in ("cam2d", "camera", "img", "image", "bg"):
                continue
            pe = prev.get(eid)
            if pe is None:
                fg_moved = True
                break
            if (
                abs(float(getattr(ce, "pos_x", 0.0)) - float(getattr(pe, "pos_x", 0.0))) > 0.25
                or abs(float(getattr(ce, "pos_y", 0.0)) - float(getattr(pe, "pos_y", 0.0))) > 0.25
                or abs(float(getattr(ce, "scale_x", 1.0)) - float(getattr(pe, "scale_x", 1.0))) > 1e-3
                or abs(float(getattr(ce, "opacity", 1.0)) - float(getattr(pe, "opacity", 1.0))) > 1e-3
                or str(getattr(ce, "props", {}).get("text", "")) != str(getattr(pe, "props", {}).get("text", ""))
            ):
                fg_moved = True
                break
        if fg_moved:
            fg_active += 1

    ratio = float(fg_active) / float(max(1, cam_active)) if cam_active > 0 else 1.0
    passive = bool((cam_active / max(1.0, float(fps))) >= 1.5 and fg_active == 0)
    return {
        "frames_checked": n,
        "cam_active_frames": cam_active,
        "fg_active_frames": fg_active,
        "fg_activity_ratio": round(ratio, 4),
        "passive_plate_tour": passive,
    }
