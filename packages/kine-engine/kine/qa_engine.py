"""Autonomous Verification & Self-Correction Engine (--verify & --verify --incremental).

Implements KINE-SSA v4.0 quality auditing & autonomous self-healing invariants:
- Compact (< 1,200-token) exception-driven JSON manifest.
- BPE-native 1D quantized speed profile `v_profile` and 1-char/sec `energy_1s` sparkline.
- Role-scoped 5-metric curve linter (`lint_program_roles`).
- Quarter-Scale Micro-ROI CPU Raster Probing (< 1 ms): Halo APCA Lc, Sobel clutter, exposure clip.
- Real `?@t` Witness Predicate Evaluator (`evaluate_witness_predicate`) supporting APCA, visibility,
  SAT/AABB non-overlap, title-safe bounds, velocity, area, and compound `and` expressions.
- Micro-Slop Alignment Detector (`detect_micro_slop`) for near-aligned 2.0..15.0 ANC-1000 edges.
- 4-Channel Prominence Vector (`compute_prominence_vector`): [area, contrast, velocity, centrality].
- Multi-Frame Particle Swarm Occlusion Tracker (`WARN_PARTICLE_TEXT_OCCLUSION`).
- Morph bow-tie self-intersection and Shoelace area-collapse audit.
- IK NaN / unreachable target & angular-velocity snap (`ERR_IK_ANGLE_SNAP` > 720 deg/s) audit.
- Camera Optical-Flow Transition Continuity Audit (`WARN_OPTICAL_FLOW_DISCONTINUITY`).
- Chart linear scale distortion (<= 2%) audit.
- Anti-oscillation `violation_set_hash`, scalar penalty energy `E_k`, and 3-Iteration Autonomous
  Self-Healing Driver (`self_heal_program`) using surgical `!patch` edits.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import numpy as np

from .audio import AudioFeatureTrack
from .charts import layout_bar_chart
from .color import apca_contrast_lc, parse_color
from .curves import CURVE_PRESETS, classify_curve_feel, compute_curve_telemetry, eval_curve, lint_curve_for_role
from .dag import MAX_PARTICLES_CAP, CompiledGraph, EvaluatedEntity, compile_graph, evaluate_scene_frame
from .dsl import KineProgram, WitnessDecl, apply_surgical_patch, parse_kine
from .geometry import (
    detect_self_intersection,
    eval_morph,
    flatten_subpath,
    signed_shoelace_area,
    solve_ik2_soft,
)
from .particles import ParticleEmitterSpec, eval_stateless_particles
from .rasterizer import render_frame_linear
from .typography import measure_text

_SPARK_CHARS = "\u2581\u2582\u2583\u2584\u2585\u2586\u2587\u2588"

_NON_LAYOUT_KINDS = frozenset(
    {
        "fx.glow",
        "fx.blur",
        "fx.vignette",
        "fx.chroma",
        "fx.grade",
        "fx.expr",
        "sim.particle",
        "data",
        "audio.src",
        "audio.bus",
        "rig.ik2",
    }
)


@dataclass
class Violation:
    """Structured QA verification violation."""

    code: str
    severity: str = "error"  # "error" | "warn"
    t: Tuple[float, float] = (0.0, 0.0)
    nodes: List[str] = field(default_factory=list)
    detail: str = ""
    patch: Dict[str, Any] = field(default_factory=dict)
    extra: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        d: Dict[str, Any] = {
            "severity": "ERROR" if self.severity.lower() == "error" else "WARN",
            "code": self.code,
            "t": [round(float(self.t[0]), 4), round(float(self.t[1]), 4)],
            "nodes": list(self.nodes),
        }
        if self.detail:
            d["detail"] = self.detail
        if self.patch:
            d["patch"] = dict(self.patch)
        for k, v in self.extra.items():
            if k not in d:
                d[k] = v
        return d


@dataclass
class VerificationManifest:
    """Structured wrapper for the compact (<1,200-token) verification manifest."""

    verify: Dict[str, Any]
    curves: Dict[str, Any] = field(default_factory=dict)
    top_violations: List[Dict[str, Any]] = field(default_factory=list)
    prominence: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {
            "verify": self.verify,
            "curves": self.curves,
            "top_violations": self.top_violations,
        }
        if self.prominence:
            out["prominence"] = self.prominence
        return out


def _bbox_anc(ent: EvaluatedEntity, graph: CompiledGraph) -> Tuple[float, float, float, float]:
    if ent.kind in ("text", "counter"):
        txt = str(ent.props.get("txt", "000"))
        size_anc = float(ent.props.get("size", ent.box_h * 0.65)) * ent.scale_y
        m = measure_text(
            txt,
            str(ent.props.get("font", "sans-bold")),
            size_anc,
            graph.canvas,
            box_anc=(ent.box_w, ent.box_h),
            fit=str(ent.props.get("fit", "none")),
        )
        hw, hh = 0.5 * m.ink_w_anc, 0.5 * m.ink_h_anc
    elif ent.kind == "circle":
        r = float(ent.props.get("r", 50.0)) * ent.scale_x
        hw, hh = r, r
    else:
        hw, hh = 0.5 * ent.box_w * ent.scale_x, 0.5 * ent.box_h * ent.scale_y
    return (ent.pos_x - hw, ent.pos_y - hh, ent.pos_x + hw, ent.pos_y + hh)


def _boxes_overlap(a: Tuple[float, float, float, float], b: Tuple[float, float, float, float]) -> bool:
    return (a[0] < b[2]) and (a[2] > b[0]) and (a[1] < b[3]) and (a[3] > b[1])


def _obb_corners(ent: EvaluatedEntity, graph: CompiledGraph) -> List[Tuple[float, float]]:
    x0, y0, x1, y1 = _bbox_anc(ent, graph)
    cx, cy = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
    hw, hh = 0.5 * (x1 - x0), 0.5 * (y1 - y0)
    rad = math.radians(ent.rot_deg)
    ca, sa = math.cos(rad), math.sin(rad)
    local = ((-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh))
    return [(cx + lx * ca - ly * sa, cy + lx * sa + ly * ca) for lx, ly in local]


def _entities_overlap_sat(a: EvaluatedEntity, b: EvaluatedEntity, graph: CompiledGraph) -> bool:
    """Exact 2D SAT intersection for oriented bounding boxes (fast-path AABB when unrotated)."""
    if abs(a.rot_deg) < 1e-3 and abs(b.rot_deg) < 1e-3:
        return _boxes_overlap(_bbox_anc(a, graph), _bbox_anc(b, graph))
    pa = _obb_corners(a, graph)
    pb = _obb_corners(b, graph)
    for poly in (pa, pb):
        for i in range(4):
            p1 = poly[i]
            p2 = poly[(i + 1) % 4]
            ex, ey = p2[0] - p1[0], p2[1] - p1[1]
            nx, ny = -ey, ex
            if abs(nx) < 1e-9 and abs(ny) < 1e-9:
                continue
            proj_a = [p[0] * nx + p[1] * ny for p in pa]
            proj_b = [p[0] * nx + p[1] * ny for p in pb]
            if max(proj_a) <= min(proj_b) or max(proj_b) <= min(proj_a):
                return False
    return True


def _zone_3x3(x_anc: float, y_anc: float, canvas_w_anc: float) -> str:
    col = "L" if x_anc < -canvas_w_anc / 6.0 else ("R" if x_anc > canvas_w_anc / 6.0 else "C")
    row = "T" if y_anc > 166.0 else ("B" if y_anc < -166.0 else "M")
    return f"{row}{col}"


def _micro_roi_probe(
    fb_quarter: np.ndarray,
    ent: EvaluatedEntity,
    graph: CompiledGraph,
    entity_map: Optional[Dict[str, EvaluatedEntity]] = None,
) -> Dict[str, float]:
    fh, fw, _ = fb_quarter.shape
    scale = fh / float(graph.canvas.height)
    x0, y0, x1, y1 = _bbox_anc(ent, graph)

    def to_qpx(ax: float, ay: float) -> Tuple[int, int]:
        px, py = graph.canvas.anc_to_px(ax, ay)
        return (int(round(px * scale)), int(round(py * scale)))

    px0, py1 = to_qpx(x0, y0)
    px1, py0 = to_qpx(x1, y1)
    pad = 4
    rx0, rx1 = max(0, px0 - pad), min(fw, px1 + pad)
    ry0, ry1 = max(0, py0 - pad), min(fh, py1 + pad)
    if rx1 - rx0 < 4 or ry1 - ry0 < 4:
        return {"apca_lc": 100.0, "sobel_clutter": 0.0, "clip_ratio": 0.0}

    roi = fb_quarter[ry0:ry1, rx0:rx1, :3]
    top_strip = roi[:2, :, :]
    bot_strip = roi[-2:, :, :]
    halo = np.concatenate([top_strip.reshape(-1, 3), bot_strip.reshape(-1, 3)], axis=0)
    bg_med = tuple(float(v) for v in np.median(halo, axis=0))
    fg = (ent.fill_lin[0], ent.fill_lin[1], ent.fill_lin[2])
    lc = abs(apca_contrast_lc(fg, bg_med))

    # Avoid false positives when text is parented inside a tight colored bubble/pill whose
    # exterior halo spills onto the outer canvas background.
    if entity_map is not None:
        pid = str(ent.props.get("_parent_id", ent.props.get("parent", ""))).strip().lstrip("#")
        parent = entity_map.get(pid) if pid else None
        if parent is not None and parent.opacity > 0.5 and parent.fill_lin[3] > 0.5 and parent.kind not in ("null", "group", "cam2d", "cam3d"):
            pbx0, pby0, pbx1, pby1 = _bbox_anc(parent, graph)
            if pbx0 <= ent.pos_x <= pbx1 and pby0 <= ent.pos_y <= pby1:
                p_bg = (parent.fill_lin[0], parent.fill_lin[1], parent.fill_lin[2])
                lc = max(lc, abs(apca_contrast_lc(fg, p_bg)))

    lum = 0.2126 * roi[..., 0] + 0.7152 * roi[..., 1] + 0.0722 * roi[..., 2]
    gx = np.abs(np.diff(lum, axis=1))
    gy = np.abs(np.diff(lum, axis=0))
    clutter = float(0.5 * (np.mean(gx) + np.mean(gy)))
    clip_ratio = float(np.mean(np.max(roi, axis=-1) > 1.05))
    return {"apca_lc": round(lc, 1), "sobel_clutter": round(clutter, 4), "clip_ratio": round(clip_ratio, 4)}


def lint_program_roles(
    graph: CompiledGraph,
    target_scenes: Optional[Set[str]] = None,
) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """Run role-scoped 5-metric curve linting across program tracks."""
    prog = graph.program
    scenes = target_scenes if target_scenes is not None else set(prog.scene_order)
    curve_summary: Dict[str, Any] = {}
    violations: List[Dict[str, Any]] = []

    for tr in prog.tracks:
        if tr.scene_id not in scenes:
            continue
        spec = prog.curves.get(tr.curve_name, CURVE_PRESETS["snap"])
        role = str(tr.props.get("role", "kinetic" if tr.prop.startswith("pos") else "editorial"))
        tel = compute_curve_telemetry(spec)
        feel_tel = classify_curve_feel(
            spec,
            max(1e-3, tr.t1 - tr.t0),
            fps=graph.canvas.fps,
            overhang_sec=float(tr.props.get("overhang_sec", 0.0)),
            pre_roll_sec=float(tr.props.get("pre_roll_sec", 0.0)),
        )
        curve_summary[f"{tr.target_id}.{tr.prop}"] = {
            "feel": feel_tel["feel"],
            "accel_f": feel_tel["accel_frames"],
            "onset_v": feel_tel["onset_v"],
            "peak_v": feel_tel["peak_v"],
            "cut_v": feel_tel["cut_v"],
            "gamma": tel.gamma,
            "v_profile": tel.v_profile,
        }
        for warn in lint_curve_for_role(spec, role):
            violations.append(
                {
                    "severity": "WARN",
                    "code": warn.split(":", 1)[0],
                    "t": [round(tr.t0, 3), round(tr.t1, 3)],
                    "nodes": [f"#{tr.target_id}"],
                    "detail": warn,
                    "patch": {"ssa": f"> #{tr.target_id} {tr.prop}", "suggest_curve": "~snap"},
                }
            )
    return curve_summary, violations


# ---------------------------------------------------------------------------
# 1. Real ?@t Witness Predicate Evaluator
# ---------------------------------------------------------------------------

def _split_and_top_level(expr: str) -> List[str]:
    """Split a compound witness expression on top-level `and` keywords (outside parentheses)."""
    parts: List[str] = []
    buf: List[str] = []
    depth = 0
    i = 0
    n = len(expr)
    while i < n:
        ch = expr[i]
        if ch == "(":
            depth += 1
            buf.append(ch)
            i += 1
        elif ch == ")":
            depth = max(0, depth - 1)
            buf.append(ch)
            i += 1
        elif depth == 0 and expr[i : i + 3].lower() == "and":
            prev_ok = (i == 0) or expr[i - 1].isspace()
            next_ok = (i + 3 == n) or expr[i + 3].isspace()
            if prev_ok and next_ok:
                part = "".join(buf).strip()
                if part:
                    parts.append(part)
                buf = []
                i += 3
                continue
            buf.append(ch)
            i += 1
        else:
            buf.append(ch)
            i += 1
    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    return parts


def _compare_num(lhs: float, op: str, rhs: float, tol: float = 1e-3) -> bool:
    if op == ">=":
        return lhs >= rhs - tol
    if op == "<=":
        return lhs <= rhs + tol
    if op == ">":
        return lhs > rhs
    if op == "<":
        return lhs < rhs
    if op in ("==", "="):
        return abs(lhs - rhs) <= max(tol, 1.0 if rhs == 0.0 else 1e-2)
    return False


def _eval_atomic_predicate(
    pred: str,
    graph: CompiledGraph,
    t: float,
    ents_by_id: Dict[str, EvaluatedEntity],
    ents: List[EvaluatedEntity],
    fb_quarter: Optional[np.ndarray],
    audio_track: Optional[AudioFeatureTrack],
) -> Tuple[bool, str]:
    s = pred.strip()
    if not s:
        return (True, "empty")

    # 1. visible(#id)
    m = re.fullmatch(r"visible\(\s*#?([A-Za-z0-9_.\-]+)\s*\)", s)
    if m:
        eid = m.group(1)
        ent = ents_by_id.get(eid)
        if ent is None:
            return (False, f"#{eid} not present in active scene")
        if ent.opacity <= 0.1:
            return (False, f"#{eid} opacity={ent.opacity:.3f} <= 0.1")
        bx = _bbox_anc(ent, graph)
        vp = (graph.canvas.left, graph.canvas.bottom, graph.canvas.right, graph.canvas.top)
        if not _boxes_overlap(bx, vp):
            return (False, f"#{eid} bbox outside viewport")
        return (True, "ok")

    # 2. no_overlap(#a, #b)
    m = re.fullmatch(r"no_overlap\(\s*#?([A-Za-z0-9_.\-]+)\s*,\s*#?([A-Za-z0-9_.\-]+)\s*\)", s)
    if m:
        id_a, id_b = m.group(1), m.group(2)
        ea, eb = ents_by_id.get(id_a), ents_by_id.get(id_b)
        if ea is None or eb is None:
            missing = f"#{id_a}" if ea is None else f"#{id_b}"
            return (False, f"entity {missing} not found")
        if _entities_overlap_sat(ea, eb, graph):
            return (False, f"#{id_a} overlaps #{id_b}")
        return (True, "ok")

    # 3. within_safe(#id[, profile])
    m = re.fullmatch(r"within_safe\(\s*#?([A-Za-z0-9_.\-]+)(?:\s*,\s*([A-Za-z0-9_]+))?\s*\)", s)
    if m:
        eid = m.group(1)
        prof = m.group(2) or ("shorts" if graph.canvas.aspect < 1.0 else "title")
        ent = ents_by_id.get(eid)
        if ent is None:
            return (False, f"#{eid} not found")
        bx0, by0, bx1, by1 = _bbox_anc(ent, graph)
        sl, sb, sr, st = graph.canvas.safe_area(prof)
        if bx0 < sl or bx1 > sr or by0 < sb or by1 > st:
            return (False, f"#{eid} bbox outside {prof} safe area")
        return (True, "ok")

    # 4. apca(#id)>=<val> or apca>=<val>
    m = re.fullmatch(r"(?:apca|contrast)(?:\(\s*#?([A-Za-z0-9_.\-]+)\s*\))?\s*(>=|<=|==|>|<|=)\s*([-+]?\d*\.?\d+)", s)
    if m:
        eid, op, val_s = m.group(1), m.group(2), m.group(3)
        target_val = float(val_s)
        fb_q = fb_quarter if fb_quarter is not None else render_frame_linear(graph, t, scale=0.25, audio_track=audio_track)
        if eid is not None:
            ent = ents_by_id.get(eid)
            if ent is None:
                return (False, f"#{eid} not found")
            lc = _micro_roi_probe(fb_q, ent, graph)["apca_lc"]
            ok = _compare_num(lc, op, target_val, tol=1e-2)
            return (ok, "ok" if ok else f"#{eid} apca_lc={lc:.1f} failed {op}{target_val}")
        candidates = [e for e in ents if e.kind in ("text", "counter") and e.opacity > 0.1]
        if not candidates:
            candidates = [e for e in ents if e.kind not in _NON_LAYOUT_KINDS and e.opacity > 0.1]
        if not candidates:
            return (False, "no visible entities to measure APCA contrast")
        lcs = [_micro_roi_probe(fb_q, e, graph)["apca_lc"] for e in candidates]
        min_lc = min(lcs)
        ok = _compare_num(min_lc, op, target_val, tol=1e-2)
        return (ok, "ok" if ok else f"min apca_lc={min_lc:.1f} failed {op}{target_val}")

    # 5. vel(#id)<=<val> or vel<=<val>
    m = re.fullmatch(r"vel(?:\(\s*#?([A-Za-z0-9_.\-]+)\s*\))?\s*(>=|<=|==|>|<|=)\s*([-+]?\d*\.?\d+)", s)
    if m:
        eid, op, val_s = m.group(1), m.group(2), m.group(3)
        target_val = float(val_s)
        if eid is not None:
            ent = ents_by_id.get(eid)
            if ent is None:
                return (False, f"#{eid} not found")
            spd = math.hypot(ent.vel_x, ent.vel_y)
            ok = _compare_num(spd, op, target_val)
            return (ok, "ok" if ok else f"#{eid} vel={spd:.2f} failed {op}{target_val}")
        vis = [e for e in ents if e.kind not in _NON_LAYOUT_KINDS and e.opacity > 0.1]
        max_spd = max((math.hypot(e.vel_x, e.vel_y) for e in vis), default=0.0)
        ok = _compare_num(max_spd, op, target_val)
        return (ok, "ok" if ok else f"max vel={max_spd:.2f} failed {op}{target_val}")

    # 6. area(#id)><val>
    m = re.fullmatch(r"area\(\s*#?([A-Za-z0-9_.\-]+)\s*\)\s*(>=|<=|==|>|<|=)\s*([-+]?\d*\.?\d+)", s)
    if m:
        eid, op, val_s = m.group(1), m.group(2), m.group(3)
        target_val = float(val_s)
        ent = ents_by_id.get(eid)
        if ent is None:
            return (False, f"#{eid} not found")
        bx0, by0, bx1, by1 = _bbox_anc(ent, graph)
        area_val = max(0.0, bx1 - bx0) * max(0.0, by1 - by0)
        if ent.opacity <= 0.0:
            area_val = 0.0
        ok = _compare_num(area_val, op, target_val, tol=1e-4)
        return (ok, "ok" if ok else f"#{eid} area={area_val:.2f} failed {op}{target_val}")

    # 7. Legacy property witness syntax: #id.in_safe=title, #id.vel=0, #id.apca>=60
    m = re.fullmatch(r"#?([A-Za-z0-9_.\-]+)\.in_safe\s*=\s*([A-Za-z0-9_]+)", s)
    if m:
        return _eval_atomic_predicate(
            f"within_safe(#{m.group(1)},{m.group(2)})", graph, t, ents_by_id, ents, fb_quarter, audio_track
        )
    m = re.fullmatch(r"#?([A-Za-z0-9_.\-]+)\.vel\s*(>=|<=|==|>|<|=)\s*([-+]?\d*\.?\d+)", s)
    if m:
        return _eval_atomic_predicate(
            f"vel(#{m.group(1)}){m.group(2)}{m.group(3)}", graph, t, ents_by_id, ents, fb_quarter, audio_track
        )
    m = re.fullmatch(r"#?([A-Za-z0-9_.\-]+)\.apca\s*(>=|<=|==|>|<|=)\s*([-+]?\d*\.?\d+)", s)
    if m:
        return _eval_atomic_predicate(
            f"apca(#{m.group(1)}){m.group(2)}{m.group(3)}", graph, t, ents_by_id, ents, fb_quarter, audio_track
        )

    return (False, f"unsupported witness predicate '{s}'")


def evaluate_witness_predicate(
    predicate: str,
    graph: CompiledGraph,
    t: float,
    ents: Optional[List[EvaluatedEntity]] = None,
    fb_quarter: Optional[np.ndarray] = None,
    audio_track: Optional[AudioFeatureTrack] = None,
) -> Tuple[bool, str]:
    """Parse and evaluate a `?@t` witness predicate string (including compound `and`) at time `t`."""
    if ents is None:
        _, ents = evaluate_scene_frame(graph, t)
    ents_by_id = {e.id: e for e in ents}
    clauses = _split_and_top_level(predicate)
    if not clauses:
        return (True, "ok")
    for clause in clauses:
        ok, reason = _eval_atomic_predicate(clause, graph, t, ents_by_id, ents, fb_quarter, audio_track)
        if not ok:
            return (False, reason)
    return (True, "ok")


def _extract_witness_nodes(expr: str) -> List[str]:
    found = re.findall(r"#([A-Za-z0-9_.\-]+)", expr)
    seen: List[str] = []
    for f in found:
        tag = f"#{f}"
        if tag not in seen:
            seen.append(tag)
    return seen


# ---------------------------------------------------------------------------
# 2. Micro-Slop Alignment Detector
# ---------------------------------------------------------------------------

def detect_micro_slop(
    ents: List[EvaluatedEntity],
    graph: CompiledGraph,
    t: float = 0.0,
    min_delta: float = 2.0,
    max_delta: float = 15.0,
) -> List[Violation]:
    """Flag pairs of visible layout entities with near-aligned edges (2.0 <= delta <= 15.0 ANC-1000)."""
    layout_ents = [
        e for e in ents
        if e.opacity > 0.1
        and e.kind not in _NON_LAYOUT_KINDS
        and not e.props.get("_pinned_to")
    ]
    if len(layout_ents) < 2:
        return []

    bboxes = [_bbox_anc(e, graph) for e in layout_ents]
    out: List[Violation] = []

    def _is_container(outer_ent: EvaluatedEntity, outer_b: Tuple[float, float, float, float], inner_ent: EvaluatedEntity, inner_b: Tuple[float, float, float, float]) -> bool:
        if outer_ent.kind != "rect" or outer_ent.z >= inner_ent.z:
            return False
        return (
            outer_b[0] <= inner_b[0] + 1e-3
            and outer_b[2] >= inner_b[2] - 1e-3
            and outer_b[1] <= inner_b[1] + 1e-3
            and outer_b[3] >= inner_b[3] - 1e-3
        )

    for i in range(len(layout_ents)):
        ea, ba = layout_ents[i], bboxes[i]
        cxa, cya = 0.5 * (ba[0] + ba[2]), 0.5 * (ba[1] + ba[3])
        for j in range(i + 1, len(layout_ents)):
            eb, bb = layout_ents[j], bboxes[j]
            if _is_container(ea, ba, eb, bb) or _is_container(eb, bb, ea, ba):
                continue
            if ea.props.get("_pinned_to") == eb.id or eb.props.get("_pinned_to") == ea.id:
                continue
            cxb, cyb = 0.5 * (bb[0] + bb[2]), 0.5 * (bb[1] + bb[3])

            x_pairs = [
                ("left", abs(ba[0] - bb[0])),
                ("center", abs(cxa - cxb)),
                ("right", abs(ba[2] - bb[2])),
            ]
            y_pairs = [
                ("bottom", abs(ba[1] - bb[1])),
                ("center", abs(cya - cyb)),
                ("top", abs(ba[3] - bb[3])),
            ]

            candidates: List[Tuple[float, str, str]] = []
            if min(d for _, d in x_pairs) >= min_delta:
                for edge_name, d in x_pairs:
                    if min_delta <= d <= max_delta:
                        candidates.append((d, "x", edge_name))
            if min(d for _, d in y_pairs) >= min_delta:
                for edge_name, d in y_pairs:
                    if min_delta <= d <= max_delta:
                        candidates.append((d, "y", edge_name))

            if candidates:
                candidates.sort(key=lambda item: item[0])
                best_d, axis, edge_name = candidates[0]
                out.append(
                    Violation(
                        code="WARN_MICRO_SLOP",
                        severity="warn",
                        t=(t, t),
                        nodes=[f"#{ea.id}", f"#{eb.id}"],
                        detail=f"Near-aligned {axis}.{edge_name} delta={best_d:.2f} ANC-1000",
                        patch={"align_axis": axis, "edge": edge_name, "snap_target": f"#{ea.id}"},
                        extra={"axis": axis, "edge": edge_name, "delta": round(best_d, 2)},
                    )
                )
    return out


# ---------------------------------------------------------------------------
# 3. 4-Channel Prominence Vector
# ---------------------------------------------------------------------------

def compute_prominence_vector(
    ents: List[EvaluatedEntity],
    graph: CompiledGraph,
    fb_quarter: Optional[np.ndarray] = None,
) -> Dict[str, Dict[str, Any]]:
    """Compute normalized 4-channel [area, contrast, velocity, centrality] prominence per visible entity."""
    vp_area = max(1.0, graph.canvas.anc_width * graph.canvas.anc_height)
    half_w = max(1.0, 0.5 * graph.canvas.anc_width)
    half_h = max(1.0, 0.5 * graph.canvas.anc_height)
    try:
        bg_lin = parse_color(graph.program.bg_color)
    except ValueError:
        bg_lin = (0.01, 0.02, 0.04, 1.0)

    result: Dict[str, Dict[str, Any]] = {}
    for e in ents:
        if e.opacity <= 0.1 or e.kind in _NON_LAYOUT_KINDS:
            continue
        x0, y0, x1, y1 = _bbox_anc(e, graph)
        area_norm = max(0.0, min(1.0, ((x1 - x0) * (y1 - y0)) / vp_area))
        if fb_quarter is not None:
            lc = _micro_roi_probe(fb_quarter, e, graph)["apca_lc"]
        else:
            lc = abs(apca_contrast_lc(e.fill_lin[:3], bg_lin[:3]))
        contrast_norm = max(0.0, min(1.0, lc / 106.0))
        vel_norm = max(0.0, min(1.0, math.hypot(e.vel_x, e.vel_y) / 1000.0))
        dist_norm = math.hypot(e.pos_x / half_w, e.pos_y / half_h) / math.sqrt(2.0)
        centrality_norm = max(0.0, min(1.0, 1.0 - dist_norm))

        vec = [
            round(area_norm, 3),
            round(contrast_norm, 3),
            round(vel_norm, 3),
            round(centrality_norm, 3),
        ]
        score = round(
            0.30 * area_norm + 0.30 * contrast_norm + 0.20 * vel_norm + 0.20 * centrality_norm,
            3,
        )
        result[e.id] = {"vec": vec, "score": score}
    return result


# ---------------------------------------------------------------------------
# 4. Multi-Frame Particle Swarm Occlusion Tracker
# ---------------------------------------------------------------------------

def _particle_spec_from_entity(ent: EvaluatedEntity) -> ParticleEmitterSpec:
    vel = ent.props.get("vel", (0.0, 350.0))
    vx, vy = (float(vel[0]), float(vel[1])) if isinstance(vel, (tuple, list)) and len(vel) >= 2 else (0.0, 350.0)
    return ParticleEmitterSpec(
        pos_x=ent.pos_x,
        pos_y=ent.pos_y,
        pos_z=ent.pos_z,
        count=min(MAX_PARTICLES_CAP, int(ent.props.get("count", 200))),
        seed=int(ent.props.get("seed", 42)),
        life=float(ent.props.get("life", 1.2)),
        emit_start=float(ent.props.get("emit_start", 0.0)),
        emit_dur=float(ent.props.get("emit_dur", 0.6)),
        vel_x=vx,
        vel_y=vy,
        spread_deg=float(ent.props.get("spread", 45.0)),
        grav_y=float(ent.props.get("grav", -450.0)),
        drag=float(ent.props.get("drag", 0.35)),
        radius=float(ent.props.get("r", 6.0)),
        z_spread=float(ent.props.get("z_spread", 0.0)),
        color_lin=ent.fill_lin,
    )


def check_particle_text_occlusion(
    graph: CompiledGraph,
    target_scenes: Set[str],
    audio_track: Optional[AudioFeatureTrack] = None,
    min_consecutive_frames: int = 4,
    min_overlapping_particles: int = 10,
) -> List[Violation]:
    """Flag WARN_PARTICLE_TEXT_OCCLUSION if dense foreground particles overlap text for >= 4 consecutive frames."""
    prog = graph.program
    has_particles = any(
        e.kind == "sim.particle" and e.scene_id in target_scenes for e in prog.entities.values()
    )
    if not has_particles:
        return []

    ai1 = audio_track.force_i1 if audio_track is not None else None
    ai2 = audio_track.force_i2 if audio_track is not None else None
    dt = 1.0 / max(1, graph.canvas.fps)
    out: List[Violation] = []

    for sid, s0, s1 in graph.schedule:
        if sid not in target_scenes:
            continue
        chunk = graph.chunks.get(sid)
        if chunk is None:
            continue
        p_ids = [eid for eid in chunk.entity_ids if prog.entities[eid].kind == "sim.particle"]
        t_ids = [eid for eid in chunk.entity_ids if prog.entities[eid].kind in ("text", "counter")]
        if not p_ids or not t_ids:
            continue

        # Determine active time span for particles in this scene
        win_start = s0
        win_end = s1
        n_frames = min(90, max(1, int(math.floor((win_end - win_start) / dt))))
        streaks: Dict[Tuple[str, str], int] = {}
        streak_start: Dict[Tuple[str, str], float] = {}
        flagged: Dict[Tuple[str, str], Tuple[float, float, int]] = {}

        for f_idx in range(n_frames):
            tf = win_start + f_idx * dt
            _, ents = evaluate_scene_frame(graph, tf, scene_id=sid)
            p_ents = [e for e in ents if e.kind == "sim.particle" and e.opacity > 0.1]
            t_ents = [e for e in ents if e.kind in ("text", "counter") and e.opacity > 0.2]
            if not p_ents or not t_ents:
                streaks.clear()
                continue

            t_boxes = [(te, _bbox_anc(te, graph)) for te in t_ents]
            for pe in p_ents:
                spec = _particle_spec_from_entity(pe)
                ev = eval_stateless_particles(
                    spec,
                    tf,
                    audio_i1=ai1,
                    audio_i2=ai2,
                    audio_force_y=float(pe.props.get("audio_force", 0.0)),
                )
                if len(ev.x) == 0:
                    for te, _ in t_boxes:
                        streaks[(pe.id, te.id)] = 0
                    continue
                vis_mask = (ev.alpha * pe.opacity) > 0.12
                px = ev.x[vis_mask]
                py = ev.y[vis_mask]
                pr = ev.r[vis_mask]

                for te, (x0, y0, x1, y1) in t_boxes:
                    key = (pe.id, te.id)
                    # Only foreground/co-planar particles (z >= text.z) occlude text
                    if pe.z < te.z or len(px) == 0:
                        streaks[key] = 0
                        continue
                    inside = (px + pr >= x0) & (px - pr <= x1) & (py + pr >= y0) & (py - pr <= y1)
                    n_hit = int(np.count_nonzero(inside))
                    if n_hit >= min_overlapping_particles:
                        cur = streaks.get(key, 0) + 1
                        streaks[key] = cur
                        if cur == 1:
                            streak_start[key] = tf
                        if cur >= min_consecutive_frames:
                            prev_f = flagged.get(key)
                            st0 = streak_start[key]
                            if prev_f is None or cur > prev_f[2]:
                                flagged[key] = (st0, tf, cur)
                    else:
                        streaks[key] = 0

        for (pid, tid), (ft0, ft1, max_run) in flagged.items():
            out.append(
                Violation(
                    code="WARN_PARTICLE_TEXT_OCCLUSION",
                    severity="warn",
                    t=(ft0, ft1),
                    nodes=[f"#{pid}", f"#{tid}"],
                    detail=f"Dense particle swarm #{pid} overlaps #{tid} for {max_run} consecutive frames",
                    patch={"ssa": f"#{pid}", "hint": "set z below text layer or redirect particle vel"},
                    extra={"consecutive_frames": max_run},
                )
            )
    return out


# ---------------------------------------------------------------------------
# 5. IK Angular-Velocity Snap Check
# ---------------------------------------------------------------------------

def _angle_diff_deg(a_deg: float, b_deg: float) -> float:
    return ((b_deg - a_deg + 180.0) % 360.0) - 180.0


def check_ik_angular_velocity(
    graph: CompiledGraph,
    target_scenes: Set[str],
    max_deg_per_sec: float = 720.0,
) -> List[Violation]:
    """Sample adjacent frames (dt=1/fps) for rig.ik2 entities and flag ERR_IK_ANGLE_SNAP > 720 deg/s."""
    prog = graph.program
    has_ik = any(e.kind == "rig.ik2" and e.scene_id in target_scenes for e in prog.entities.values())
    if not has_ik:
        return []

    dt = 1.0 / max(1, graph.canvas.fps)
    out: List[Violation] = []

    for sid, s0, s1 in graph.schedule:
        if sid not in target_scenes:
            continue
        chunk = graph.chunks.get(sid)
        if chunk is None:
            continue
        ik_ids = [eid for eid in chunk.entity_ids if prog.entities[eid].kind == "rig.ik2"]
        if not ik_ids:
            continue

        dur = max(dt, s1 - s0)
        n_steps = min(180, max(1, int(math.floor(dur / dt))))
        stride = max(1, int(math.ceil((dur / dt) / n_steps)))
        prev_angles: Dict[str, Tuple[float, float]] = {}
        prev_t = s0

        for step in range(n_steps + 1):
            tf = min(s1, s0 + step * stride * dt)
            # Always probe an exact 1-frame neighbor (tf + dt) to measure true instantaneous deg/s
            _, ents_a = evaluate_scene_frame(graph, tf, scene_id=sid)
            tf_next = min(s1, tf + dt)
            if tf_next - tf <= 1e-6:
                continue
            _, ents_b = evaluate_scene_frame(graph, tf_next, scene_id=sid)
            map_b = {e.id: e for e in ents_b if e.kind == "rig.ik2"}

            for ea in ents_a:
                if ea.kind != "rig.ik2" or ea.id not in map_b:
                    continue
                eb = map_b[ea.id]
                root_a = ea.props.get("root", (ea.pos_x, ea.pos_y))
                tgt_a = ea.props.get("target", (ea.pos_x + 100.0, ea.pos_y))
                root_b = eb.props.get("root", (eb.pos_x, eb.pos_y))
                tgt_b = eb.props.get("target", (eb.pos_x + 100.0, eb.pos_y))
                l1 = float(ea.props.get("l1", 150.0))
                l2 = float(ea.props.get("l2", 140.0))
                bend = str(ea.props.get("bend", "cw"))
                ik_a = solve_ik2_soft(root_a, tgt_a, l1, l2, bend=bend)
                ik_b = solve_ik2_soft(root_b, tgt_b, l1, l2, bend=bend)
                actual_dt = tf_next - tf
                w1 = abs(_angle_diff_deg(ik_a.angle1_deg, ik_b.angle1_deg)) / actual_dt
                w2 = abs(_angle_diff_deg(ik_a.angle2_deg, ik_b.angle2_deg)) / actual_dt
                peak_w = max(w1, w2)
                if peak_w > max_deg_per_sec:
                    out.append(
                        Violation(
                            code="ERR_IK_ANGLE_SNAP",
                            severity="error",
                            t=(tf, tf_next),
                            nodes=[f"#{ea.id}"],
                            detail=f"IK angular velocity {peak_w:.1f} deg/s exceeds {max_deg_per_sec:.0f} deg/s",
                            patch={"ssa": f"#{ea.id}", "hint": "smooth target trajectory or extend duration"},
                            extra={"peak_deg_s": round(peak_w, 1)},
                        )
                    )
            prev_t = tf
            _ = (prev_angles, prev_t)
    return out


# ---------------------------------------------------------------------------
# 6. Camera Optical-Flow Transition Continuity Audit
# ---------------------------------------------------------------------------

def _scene_dominant_velocity(graph: CompiledGraph, scene_id: str, t: float) -> Tuple[float, float]:
    _, ents = evaluate_scene_frame(graph, t, scene_id=scene_id)
    cam_ents = [e for e in ents if e.kind == "camera" or e.id in ("cam", "camera")]
    if cam_ents:
        return (sum(e.vel_x for e in cam_ents), sum(e.vel_y for e in cam_ents))
    vx, vy = 0.0, 0.0
    for e in ents:
        if e.opacity > 0.1 and e.kind not in _NON_LAYOUT_KINDS:
            vx += e.vel_x
            vy += e.vel_y
    return (vx, vy)


def check_transition_optical_flow(
    graph: CompiledGraph,
    target_scenes: Set[str],
    min_speed: float = 50.0,
) -> List[Violation]:
    """Audit velocity vector continuity across trans.whip and trans.dissolve boundaries."""
    prog = graph.program
    if not prog.transitions:
        return []

    dt = 1.0 / max(1, graph.canvas.fps)
    dir_vecs = {"L": (-1.0, 0.0), "R": (1.0, 0.0), "U": (0.0, 1.0), "D": (0.0, -1.0)}
    out: List[Violation] = []

    for tr in prog.transitions:
        if tr.kind not in ("trans.whip", "trans.dissolve"):
            continue
        if tr.from_scene not in target_scenes and tr.to_scene not in target_scenes:
            continue

        # Sample outgoing velocity just before/at transition start, and incoming just at/after transition end
        t_out_samples = [max(0.0, tr.t0 - dt), tr.t0, 0.5 * (tr.t0 + tr.t1)]
        t_in_samples = [0.5 * (tr.t0 + tr.t1), tr.t1, min(prog.duration, tr.t1 + dt)]

        v_out = max(
            (_scene_dominant_velocity(graph, tr.from_scene, ts) for ts in t_out_samples),
            key=lambda v: math.hypot(v[0], v[1]),
        )
        v_in = max(
            (_scene_dominant_velocity(graph, tr.to_scene, ts) for ts in t_in_samples),
            key=lambda v: math.hypot(v[0], v[1]),
        )
        s_out = math.hypot(v_out[0], v_out[1])
        s_in = math.hypot(v_in[0], v_in[1])

        reason = ""
        if s_out > min_speed and s_in > min_speed:
            cos_sim = (v_out[0] * v_in[0] + v_out[1] * v_in[1]) / (s_out * s_in)
            if cos_sim < -0.3:
                reason = (
                    f"Sudden velocity reversal across {tr.kind} "
                    f"(#{tr.from_scene}->#{tr.to_scene}, cos={cos_sim:.2f})"
                )

        if not reason and tr.kind == "trans.whip":
            wdir = dir_vecs.get(str(tr.props.get("dir", "L")).upper(), (-1.0, 0.0))
            if s_out > min_speed:
                c_out = (v_out[0] * wdir[0] + v_out[1] * wdir[1]) / s_out
                if c_out < -0.5:
                    reason = (
                        f"Outgoing velocity opposes trans.whip dir={tr.props.get('dir', 'L')} "
                        f"(cos={c_out:.2f})"
                    )
            if not reason and s_in > min_speed:
                c_in = (v_in[0] * wdir[0] + v_in[1] * wdir[1]) / s_in
                if c_in < -0.5:
                    reason = (
                        f"Incoming velocity opposes trans.whip dir={tr.props.get('dir', 'L')} "
                        f"(cos={c_in:.2f})"
                    )

        if reason:
            out.append(
                Violation(
                    code="WARN_OPTICAL_FLOW_DISCONTINUITY",
                    severity="warn",
                    t=(tr.t0, tr.t1),
                    nodes=[f"#{tr.from_scene}", f"#{tr.to_scene}"],
                    detail=reason,
                    patch={"transition": tr.kind, "hint": "align motion vectors or flip whip dir"},
                )
            )
    return out


# ---------------------------------------------------------------------------
# 6b. Commercial Kinesthetic Audits (v5): Dead Stop, Teleport Jerk, Hard Turn Hitch
# ---------------------------------------------------------------------------

_KINESTHETIC_CAM_KINDS = frozenset({"cam3d", "cam2d", "camera", "null"})


def check_velocity_dead_stop(
    graph: CompiledGraph,
    target_scenes: Set[str],
    max_dead_gap: float = 0.30,
) -> List[Violation]:
    """Flag WARN_VELOCITY_DEAD_STOP when a kinetic/camera/null entity stops > 0.30s before scene end."""
    prog = graph.program
    scene_bounds: Dict[str, Tuple[float, float]] = {
        sid: (float(s0), float(s1))
        for sid, s0, s1 in graph.schedule
        if sid in target_scenes
    }
    if not scene_bounds:
        return []

    qualifying_entities: Set[Tuple[str, str]] = set()
    max_end_by_entity: Dict[Tuple[str, str], float] = {}

    for tr in prog.tracks:
        if tr.scene_id not in scene_bounds:
            continue
        if tr.t1 <= tr.t0 + 1e-6:
            continue
        s0, s1 = scene_bounds[tr.scene_id]
        if tr.t0 >= s1 - 1e-6:
            continue

        key = (tr.scene_id, tr.target_id)
        prev_end = max_end_by_entity.get(key, -1e9)
        if tr.t1 > prev_end:
            max_end_by_entity[key] = float(tr.t1)

        ent = prog.entities.get(tr.target_id)
        ent_kind = ent.kind if ent is not None else ""
        ent_role = str(ent.props.get("role", "")).lower() if ent is not None else ""
        tr_role = str(tr.props.get("role", "")).lower()
        if ent_kind in _KINESTHETIC_CAM_KINDS or ent_role == "kinetic" or tr_role == "kinetic":
            qualifying_entities.add(key)

    out: List[Violation] = []
    for sid, eid in sorted(qualifying_entities):
        _, s1 = scene_bounds[sid]
        last_t1 = max_end_by_entity.get((sid, eid), s1)
        gap = s1 - last_t1
        if gap > max_dead_gap + 1e-6:
            out.append(
                Violation(
                    code="WARN_VELOCITY_DEAD_STOP",
                    severity="warn",
                    t=(last_t1, s1),
                    nodes=[f"#{eid}"],
                    detail=(
                        f"Entity #{eid} reaches |v(t)| == 0 for {gap:.2f}s (> {max_dead_gap:.2f}s) "
                        f"before scene '{sid}' ends; extend track to ..@end or use ~longtail"
                    ),
                    patch={"ssa": f"#{eid}", "hint": "extend track to ..@end or use ~longtail"},
                    extra={"dead_stop_sec": round(gap, 3), "scene_end": round(s1, 3)},
                )
            )
    return out


def check_teleport_jerk(
    graph: CompiledGraph,
    target_scenes: Set[str],
    max_first_frame_jump: float = 0.45,
) -> List[Violation]:
    """Flag WARN_TELEPORT_JERK when a non-step/hold track jumps > 45% of its distance on frame 1."""
    prog = graph.program
    dt = 1.0 / max(1, graph.canvas.fps)
    out: List[Violation] = []

    for tr in prog.tracks:
        if tr.scene_id not in target_scenes:
            continue
        dur = float(tr.t1 - tr.t0)
        if dur <= 1e-6:
            continue

        spec = prog.curves.get(
            tr.curve_name,
            CURVE_PRESETS.get(tr.curve_name, CURVE_PRESETS["snap"]),
        )
        if spec.kind in ("step", "hold", "step_end") or tr.curve_name.lower() in ("step", "hold", "step_end"):
            continue

        tau = min(1.0, dt / dur)
        jet = eval_curve(spec, tau)
        jump = abs(float(jet.p))
        if jump > max_first_frame_jump:
            out.append(
                Violation(
                    code="WARN_TELEPORT_JERK",
                    severity="warn",
                    t=(tr.t0, min(tr.t1, tr.t0 + dt)),
                    nodes=[f"#{tr.target_id}"],
                    detail=(
                        f"Track #{tr.target_id}.{tr.prop} (~{tr.curve_name}) jumps {jump * 100.0:.1f}% "
                        f"on frame 1 (E(dt/dur)={jet.p:.3f} > {max_first_frame_jump:.2f}); "
                        f"use smoother onset like ~longtail(0.82, 0.08) or bezier(0.12, 0.90, 0.10, 1.0)"
                    ),
                    patch={
                        "ssa": f"> #{tr.target_id} {tr.prop}",
                        "suggest_curve": "~longtail(0.82, 0.08)",
                    },
                    extra={"first_frame_jump": round(jump, 4), "curve": tr.curve_name},
                )
            )
    return out


def check_hard_turn_hitch(
    graph: CompiledGraph,
    target_scenes: Set[str],
    max_hitch_gap: float = 0.15,
) -> List[Violation]:
    """Flag WARN_HARD_TURN_HITCH when consecutive kinetic tracks have zero overlap (0 <= gap <= 0.15s)."""
    prog = graph.program
    by_entity: Dict[Tuple[str, str], List[Any]] = {}

    for tr in prog.tracks:
        if tr.scene_id not in target_scenes:
            continue
        if tr.t1 <= tr.t0 + 1e-6:
            continue
        ent = prog.entities.get(tr.target_id)
        ent_kind = ent.kind if ent is not None else ""
        tr_role = str(
            tr.props.get("role", "kinetic" if tr.prop.startswith("pos") else "editorial")
        ).lower()
        if tr_role == "kinetic" or ent_kind in _KINESTHETIC_CAM_KINDS:
            by_entity.setdefault((tr.scene_id, tr.target_id), []).append(tr)

    out: List[Violation] = []
    seen_pairs: Set[Tuple[str, str, float, float, str, str]] = set()

    for (sid, eid), tracks in sorted(by_entity.items()):
        # 1. Same entity & same property
        by_prop: Dict[str, List[Any]] = {}
        for tr in tracks:
            by_prop.setdefault(tr.prop, []).append(tr)

        for prop, ptracks in by_prop.items():
            ptracks.sort(key=lambda t_item: (t_item.t0, t_item.t1))
            for i in range(len(ptracks) - 1):
                t1, t2 = ptracks[i], ptracks[i + 1]
                gap = float(t2.t0 - t1.t1)
                if -1e-6 <= gap <= max_hitch_gap + 1e-6:
                    sig = (sid, eid, round(t1.t1, 4), round(t2.t0, 4), t1.prop, t2.prop)
                    if sig in seen_pairs:
                        continue
                    seen_pairs.add(sig)
                    out.append(
                        Violation(
                            code="WARN_HARD_TURN_HITCH",
                            severity="warn",
                            t=(t1.t1, t2.t0),
                            nodes=[f"#{eid}"],
                            detail=(
                                f"Zero-overlap turn hitch on #{eid}.{prop} (gap={max(0.0, gap):.3f}s <= {max_hitch_gap:.2f}s); "
                                f"use additive overlapping +[...] starting at 65-75% of track 1"
                            ),
                            patch={
                                "ssa": f"> #{eid} {prop}",
                                "hint": "use additive overlapping +[...] starting at 65-75% of track 1",
                            },
                            extra={"prop_from": t1.prop, "prop_to": t2.prop, "gap_sec": round(max(0.0, gap), 4)},
                        )
                    )

        # 2. Same entity & perpendicular pos.x <-> pos.y turn
        pos_xy = [tr for tr in tracks if tr.prop in ("pos.x", "pos.y")]
        pos_xy.sort(key=lambda t_item: (t_item.t0, t_item.t1))
        for i in range(len(pos_xy) - 1):
            t1, t2 = pos_xy[i], pos_xy[i + 1]
            if t1.prop == t2.prop:
                continue
            gap = float(t2.t0 - t1.t1)
            if -1e-6 <= gap <= max_hitch_gap + 1e-6:
                sig = (sid, eid, round(t1.t1, 4), round(t2.t0, 4), t1.prop, t2.prop)
                if sig in seen_pairs:
                    continue
                seen_pairs.add(sig)
                out.append(
                    Violation(
                        code="WARN_HARD_TURN_HITCH",
                        severity="warn",
                        t=(t1.t1, t2.t0),
                        nodes=[f"#{eid}"],
                        detail=(
                            f"Zero-overlap turn hitch on #{eid} ({t1.prop} -> {t2.prop}, gap={max(0.0, gap):.3f}s <= {max_hitch_gap:.2f}s); "
                            f"use additive overlapping +[...] starting at 65-75% of track 1"
                        ),
                        patch={
                            "ssa": f"> #{eid} {t2.prop}",
                            "hint": "use additive overlapping +[...] starting at 65-75% of track 1",
                        },
                        extra={"prop_from": t1.prop, "prop_to": t2.prop, "gap_sec": round(max(0.0, gap), 4)},
                    )
                )

    return out


# ---------------------------------------------------------------------------
# 6b. KINE v5.2 Categorized Verification Engine (Layer 0 Universal + 5 Categories)
# ---------------------------------------------------------------------------

VERIFY_CATEGORIES = (
    "mograph_cam",
    "typography_explainer",
    "data_viz",
    "editorial_cinematic",
    "character_vector",
)


def resolve_verify_categories(
    graph: CompiledGraph,
    categories: Optional[Any] = None,
) -> Tuple[List[str], bool]:
    """Resolve active verification categories from explicit CLI/API arg or `!canvas profile=...`.

    Returns (active_categories, is_explicit_category_mode).
    When no explicit v5.2 category is named (legacy `auto`/`default`/`commercial`),
    returns legacy compatibility set so all v4/v5 scripts behave identically.
    """
    raw_tokens: List[str] = []
    if categories is not None:
        if isinstance(categories, str):
            raw_tokens = [tok.strip().lower() for tok in re.split(r"[+,\s]+", categories) if tok.strip()]
        elif isinstance(categories, (list, tuple, set)):
            for item in categories:
                raw_tokens.extend(tok.strip().lower() for tok in re.split(r"[+,\s]+", str(item)) if tok.strip())
    else:
        prof = str(getattr(graph.program, "composition_profile", "auto") or "auto").strip().lower()
        if prof and prof not in ("auto", "default", "commercial", "editorial", "universal"):
            raw_tokens = [tok.strip().lower() for tok in re.split(r"[+,\s]+", prof) if tok.strip()]

    valid = [c for c in raw_tokens if c in VERIFY_CATEGORIES]
    if valid:
        # Preserve order, deduplicate
        seen: List[str] = []
        for c in valid:
            if c not in seen:
                seen.append(c)
        return (seen, True)
    if "universal" in raw_tokens or str(getattr(graph.program, "composition_profile", "")).strip().lower() == "universal":
        return (["universal"], True)
    # Legacy v4/v5 default compatibility
    return (["legacy_default"], False)


def check_border_seam_leak(
    graph: CompiledGraph,
    target_scenes: set,
    frame_cache: Dict[float, Tuple[List[EvaluatedEntity], np.ndarray]],
) -> List[Violation]:
    """Layer 0 Universal: Detect unintended edge/seam leaks when cam2d or full-bleed layers expose raw bg strips."""
    out: List[Violation] = []
    prog = graph.program
    anc_w = graph.canvas.anc_width
    anc_h = 1000.0

    for sid, s0, s1 in graph.schedule:
        if sid not in target_scenes:
            continue
        chunk = graph.chunks.get(sid)
        if chunk is None:
            continue
        has_cam2d = any(prog.entities[eid].kind == "cam2d" for eid in chunk.entity_ids if eid in prog.entities)
        sc_decl = prog.scenes.get(sid)
        bg_hex = str(sc_decl.props.get("bg", prog.bg_color)) if sc_decl else prog.bg_color
        try:
            bg_lin = np.array(parse_color(bg_hex)[:3], dtype=np.float32)
        except ValueError:
            bg_lin = np.array([0.0, 0.0, 0.0], dtype=np.float32)

        for tp, (ents, fb_q) in frame_cache.items():
            if not (s0 <= tp <= s1):
                continue
            if fb_q.ndim != 3 or fb_q.shape[0] < 24 or fb_q.shape[1] < 24:
                continue
            has_large_layer = any(
                (e.box_w * abs(e.scale_x) >= 0.85 * anc_w and e.box_h * abs(e.scale_y) >= 0.85 * anc_h)
                for e in ents
                if e.opacity > 0.4 and e.kind not in ("text", "counter")
            )
            if not (has_cam2d or has_large_layer):
                continue

            rgb = fb_q[..., :3]
            h, w, _ = rgb.shape
            edges = {
                "top": (rgb[0:2, :, :], rgb[6:10, :, :]),
                "bottom": (rgb[h - 2:h, :, :], rgb[h - 10:h - 6, :, :]),
                "left": (rgb[:, 0:2, :], rgb[:, 6:10, :]),
                "right": (rgb[:, w - 2:w, :], rgb[:, w - 10:w - 6, :]),
            }
            leaked_edges: List[str] = []
            for ename, (strip, inner) in edges.items():
                dist_strip = np.linalg.norm(strip - bg_lin[None, None, :], axis=-1)
                dist_inner = np.linalg.norm(inner - bg_lin[None, None, :], axis=-1)
                strip_is_bg = float(np.mean(dist_strip < 0.035))
                inner_is_content = float(np.mean(dist_inner > 0.12))
                if strip_is_bg > 0.70 and inner_is_content > 0.65:
                    leaked_edges.append(ename)
            if leaked_edges:
                out.append(
                    Violation(
                        code="WARN_BORDER_LEAK",
                        severity="warn",
                        t=(tp, tp),
                        nodes=[f"!scene:{sid}"],
                        detail=f"Exposed raw bg border seam on {','.join(leaked_edges)} at t={tp:.2f}s",
                        patch={"scene": sid, "edges": leaked_edges, "hint": "increase background/bleed scale >= 1.35 or cover viewport"},
                    )
                )
                break
    return out


def check_mid_scene_velocity_floor(graph: CompiledGraph, target_scenes: set) -> List[Violation]:
    """Category `mograph_cam`: Catch tracks that move fast in 0-20% then freeze (<0.25 px/f) across 20-80%."""
    out: List[Violation] = []
    prog = graph.program
    fps = max(1.0, float(graph.canvas.fps))
    px_per_anc = graph.canvas.height / 1000.0

    for sid, s0, s1 in graph.schedule:
        if sid not in target_scenes:
            continue
        dur = s1 - s0
        if dur < 1.5:
            continue
        chunk = graph.chunks.get(sid)
        if chunk is None:
            continue
        cam2d_ids = [eid for eid in chunk.entity_ids if eid in prog.entities and prog.entities[eid].kind == "cam2d"]
        if not cam2d_ids:
            continue
        from .dag import evaluate_cam2d_at
        early_speeds: List[float] = []
        mid_speeds: List[float] = []
        for frac in (0.04, 0.10, 0.16):
            c = evaluate_cam2d_at(graph, sid, s0 + dur * frac)
            if c is not None:
                early_speeds.append(math.hypot(c.vel_x, c.vel_y) * px_per_anc / fps)
        for k in range(8):
            frac = 0.22 + (0.56 * k / 7.0)
            c = evaluate_cam2d_at(graph, sid, s0 + dur * frac)
            if c is not None:
                mid_speeds.append(math.hypot(c.vel_x, c.vel_y) * px_per_anc / fps)
        if early_speeds and mid_speeds:
            peak_early = max(early_speeds)
            dead_frac = sum(1 for v in mid_speeds if v < 0.25) / float(len(mid_speeds))
            if peak_early >= 1.5 and dead_frac >= 0.60:
                out.append(
                    Violation(
                        code="WARN_MID_SCENE_DEAD_STOP",
                        severity="warn",
                        t=(round(s0 + 0.2 * dur, 3), round(s0 + 0.8 * dur, 3)),
                        nodes=[f"#{cam2d_ids[0]}"],
                        detail=f"cam2d #{cam2d_ids[0]} stalls (<0.25 px/f for {int(dead_frac*100)}% of mid-scene) after early burst ({peak_early:.1f} px/f)",
                        patch={"ssa": f"#{cam2d_ids[0]}", "hint": "extend drift travel, add waypoints, or raise longtail tail_ratio >= 0.25"},
                    )
                )
    return out


def check_parallax_depth_separation(graph: CompiledGraph, target_scenes: set) -> List[Violation]:
    """Category `mograph_cam`: Flag flat scenes where camera moves significantly but >=3 world layers share 0 parallax."""
    out: List[Violation] = []
    prog = graph.program
    from .dag import evaluate_cam2d_at

    for sid, s0, s1 in graph.schedule:
        if sid not in target_scenes:
            continue
        chunk = graph.chunks.get(sid)
        if chunk is None:
            continue
        c0 = evaluate_cam2d_at(graph, sid, s0 + 0.05 * max(0.1, s1 - s0))
        c1 = evaluate_cam2d_at(graph, sid, s0 + 0.85 * max(0.1, s1 - s0))
        if c0 is None or c1 is None:
            continue
        travel = math.hypot(c1.pos_x - c0.pos_x, c1.pos_y - c0.pos_y)
        if travel < 60.0:
            continue
        _, ents = evaluate_scene_frame(graph, s0 + 0.5 * (s1 - s0), scene_id=sid, include_global=False)
        world_layers = [
            e for e in ents
            if e.opacity > 0.2 and e.props.get("fixed") not in (True, "true", "True", 1)
            and e.kind not in ("text", "counter")
        ]
        if len(world_layers) >= 3:
            depths = {round(float(e.props.get("parallax", 1.0)), 2) for e in world_layers}
            z_vals = {round(float(e.pos_z), 1) for e in world_layers}
            if len(depths) <= 1 and len(z_vals) <= 1:
                out.append(
                    Violation(
                        code="WARN_FLAT_PARALLAX",
                        severity="warn",
                        t=(round(s0, 3), round(s1, 3)),
                        nodes=[f"!scene:{sid}"],
                        detail=f"Moving camera ({travel:.0f} anc) over {len(world_layers)} world layers with zero parallax/depth separation",
                        patch={"scene": sid, "hint": "assign parallax=0.3 / 0.6 / 1.0 or distinct pos.z across layers"},
                    )
                )
    return out


def check_typography_explainer_rules(
    graph: CompiledGraph,
    target_scenes: set,
    frame_cache: Dict[float, Tuple[List[EvaluatedEntity], np.ndarray]],
) -> List[Violation]:
    """Category `typography_explainer`: WPM reading speed, 9:16 social safe zones, HTML/silhouette text occlusion, anti-PowerPoint stagger."""
    out: List[Violation] = []
    prog = graph.program
    is_vertical = graph.canvas.height > graph.canvas.width

    for sid, s0, s1 in graph.schedule:
        if sid not in target_scenes:
            continue
        dur = max(0.1, s1 - s0)
        chunk = graph.chunks.get(sid)
        if chunk is None:
            continue

        # 1. WPM reading speed
        for eid in chunk.entity_ids:
            ent = prog.entities.get(eid)
            if ent is None or ent.kind != "text":
                continue
            txt = str(ent.props.get("txt", ent.props.get("text", ""))).strip()
            words = [w for w in txt.split() if w]
            if len(words) >= 4:
                wpm = len(words) / (dur / 60.0)
                if wpm > 260.0:
                    out.append(
                        Violation(
                            code="WARN_FAST_READING_SPEED",
                            severity="warn",
                            t=(round(s0, 3), round(s1, 3)),
                            nodes=[f"#{eid}"],
                            detail=f"Text #{eid} requires {wpm:.0f} WPM ({len(words)} words in {dur:.2f}s > 260 WPM)",
                            patch={"ssa": f"#{eid}", "min_scene_dur_s": round(len(words) / (220.0 / 60.0), 2)},
                        )
                    )

        # 2. Anti-PowerPoint monotonous uniform linear stagger
        ent_starts: List[float] = []
        all_linear = True
        for ti in chunk.track_indices:
            tr = prog.tracks[ti]
            ed = prog.entities.get(tr.target_id)
            if ed is not None and ed.kind in ("text", "card", "html") and tr.prop in ("opacity", "pos.y", "pos.x", "scale"):
                ent_starts.append(tr.t0)
                if str(tr.curve_name).lower() not in ("linear", "lin"):
                    all_linear = False
        if len(ent_starts) >= 3 and all_linear:
            s_sorted = sorted(ent_starts)
            gaps = [s_sorted[i + 1] - s_sorted[i] for i in range(len(s_sorted) - 1)]
            if gaps and max(gaps) > 0.05 and (max(gaps) - min(gaps)) < 0.015:
                out.append(
                    Violation(
                        code="WARN_MONOTONOUS_TIMING",
                        severity="warn",
                        t=(round(s0, 3), round(s1, 3)),
                        nodes=[f"!scene:{sid}"],
                        detail="Uniform linear stagger detected across >=3 text/card entrances (slide-deck feel)",
                        patch={"scene": sid, "hint": "use ~longtail / ~punch easing with overlapping cadence"},
                    )
                )

    # 3. Frame-level: 9:16 Social Safe Zone + Text-Over-HTML/Silhouette Occlusion
    for tp, (ents, _fb_q) in frame_cache.items():
        text_ents = [e for e in ents if e.kind in ("text", "counter") and e.opacity > 0.25]
        fg_occluders = [e for e in ents if e.kind in ("html", "path", "img") and e.opacity > 0.45]
        for te in text_ents:
            bx0, by0, bx1, by1 = _bbox_anc(te, graph)
            if is_vertical:
                if by0 < -360.0 or (bx1 > 195.0 and by0 < 120.0):
                    out.append(
                        Violation(
                            code="WARN_SOCIAL_SAFE_ZONE",
                            severity="warn",
                            t=(tp, tp),
                            nodes=[f"#{te.id}"],
                            detail=f"Text #{te.id} enters 9:16 TikTok/Reels UI overlay zone",
                            patch={"ssa": f"#{te.id}", "hint": "keep text above y=-360 and left of x=195"},
                        )
                    )
            t_area = max(1.0, (bx1 - bx0) * (by1 - by0))
            for occ in fg_occluders:
                if occ.z <= te.z:
                    continue
                ox0, oy0, ox1, oy1 = _bbox_anc(occ, graph)
                iw = max(0.0, min(bx1, ox1) - max(bx0, ox0))
                ih = max(0.0, min(by1, oy1) - max(by0, oy0))
                if (iw * ih) / t_area > 0.18:
                    out.append(
                        Violation(
                            code="WARN_TEXT_OCCLUSION",
                            severity="warn",
                            t=(tp, tp),
                            nodes=[f"#{te.id}", f"#{occ.id}"],
                            detail=f"Foreground {occ.kind} #{occ.id} (z={occ.z}) occludes text #{te.id} (z={te.z})",
                            patch={"ssa": f"#{te.id}", "set_z_above": round(occ.z + 1.0, 1)},
                        )
                    )
    return out



def check_short_extreme_curve(graph: CompiledGraph, target_scenes: set) -> List[Violation]:
    """Category `mograph_cam`: Catch extreme curves (peak_v >= 2.8) on short durations (< 8 accel frames) without overhang."""
    out: List[Violation] = []
    prog = graph.program
    fps = max(1.0, float(graph.canvas.fps))
    for tr in prog.tracks:
        if tr.scene_id not in target_scenes or tr.op == "driver":
            continue
        if tr.prop not in ("pos.x", "pos.y", "pos.z", "scale", "scale.x", "scale.y", "rot", "zoom", "waypoints_t"):
            continue
        dur = tr.t1 - tr.t0
        if dur <= 1e-3:
            continue
        spec = prog.curves.get(tr.curve_name, CURVE_PRESETS["snap"])
        over_s = float(tr.props.get("overhang_sec", 0.0))
        pre_s = float(tr.props.get("pre_roll_sec", 0.0))
        tel = classify_curve_feel(spec, dur, fps=fps, overhang_sec=over_s, pre_roll_sec=pre_s)
        if tel["peak_v"] >= 2.8 and tel["accel_frames"] < 8 and over_s <= 0.05:
            out.append(
                Violation(
                    code="WARN_SHORT_EXTREME_CURVE",
                    severity="warn",
                    t=(round(tr.t0, 3), round(tr.t1, 3)),
                    nodes=[f"#{tr.target_id}"],
                    detail=(
                        f"Extreme curve ~{tr.curve_name} (peak {tel['peak_v']}x) on {dur:.2f}s has only "
                        f"{tel['accel_frames']} accel frames (harsh snap -> dead tail)"
                    ),
                    patch={"ssa": f"> #{tr.target_id} {tr.prop}", "add_overhang": "1.2s", "or_min_dur_s": 1.4},
                )
            )
    return out


def check_data_viz_unsettled(graph: CompiledGraph, target_scenes: set) -> List[Violation]:
    """Category `data_viz`: Warn if chart/counter motion is still moving fast (cut_v > 0.25) when the scene ends."""
    out: List[Violation] = []
    prog = graph.program
    fps = max(1.0, float(graph.canvas.fps))
    for tr in prog.tracks:
        if tr.scene_id not in target_scenes or tr.op == "driver":
            continue
        ed = prog.entities.get(tr.target_id)
        if ed is None or ed.kind not in ("counter", "chart.bar", "chart.line", "text"):
            continue
        dur = tr.t1 - tr.t0
        if dur <= 1e-3:
            continue
        spec = prog.curves.get(tr.curve_name, CURVE_PRESETS["snap"])
        tel = classify_curve_feel(
            spec, dur, fps=fps,
            overhang_sec=float(tr.props.get("overhang_sec", 0.0)),
            pre_roll_sec=float(tr.props.get("pre_roll_sec", 0.0)),
        )
        if tel["cut_v"] > 0.25:
            out.append(
                Violation(
                    code="WARN_DATA_VIZ_UNSETTLED",
                    severity="warn",
                    t=(round(tr.t0, 3), round(tr.t1, 3)),
                    nodes=[f"#{tr.target_id}"],
                    detail=f"Data element #{tr.target_id}.{tr.prop} still moving at cut (cut_v={tel['cut_v']}x > 0.25x)",
                    patch={"ssa": f"> #{tr.target_id} {tr.prop}", "suggest_curve": "~ui_crisp", "remove_overhang": True},
                )
            )
    return out


def check_editorial_exposure_and_flash(
    graph: CompiledGraph,
    target_scenes: set,
    frame_cache: Dict[float, Tuple[List[EvaluatedEntity], np.ndarray]],
) -> List[Violation]:
    """Category `editorial_cinematic`: Detect harsh white flash wash-out and extreme cut-to-cut exposure jumps."""
    out: List[Violation] = []
    times = sorted(frame_cache.keys())
    prev_luma: Optional[float] = None
    prev_t: float = 0.0
    for tp in times:
        _ents, fb_q = frame_cache[tp]
        if fb_q.ndim != 3 or fb_q.size == 0:
            continue
        luma = 0.2126 * fb_q[..., 0] + 0.7152 * fb_q[..., 1] + 0.0722 * fb_q[..., 2]
        white_frac = float(np.mean(luma > 0.92))
        mean_l = float(np.mean(luma))
        if white_frac > 0.65:
            out.append(
                Violation(
                    code="WARN_FLASH_WASH_OUT",
                    severity="warn",
                    t=(tp, tp),
                    nodes=[f"@t={tp:.2f}s"],
                    detail=f"Frame at t={tp:.2f}s has {int(white_frac*100)}% clipped white pixels washing out silhouettes",
                    patch={"hint": "cap flash opacity <= 0.65 or lower exposure"},
                )
            )
        if prev_luma is not None and abs(mean_l - prev_luma) > 0.55:
            # Ignore if inside an explicit dissolve transition
            in_dissolve = any(
                tr.kind == "trans.dissolve" and tr.t0 <= tp <= tr.t1
                for tr in graph.program.transitions
            )
            if not in_dissolve:
                out.append(
                    Violation(
                        code="WARN_EXPOSURE_JUMP",
                        severity="warn",
                        t=(prev_t, tp),
                        nodes=[f"@t={tp:.2f}s"],
                        detail=f"Abrupt luminance jump ({prev_luma:.2f} -> {mean_l:.2f}) between t={prev_t:.2f}s and t={tp:.2f}s",
                        patch={"hint": "balance scene exposure or add trans.dissolve"},
                    )
                )
        prev_luma = mean_l
        prev_t = tp
    return out


def check_part_seam_continuity(
    graph: CompiledGraph,
    target_scenes: set,
    frame_cache: Dict[float, Tuple[List[EvaluatedEntity], np.ndarray]],
) -> List[Violation]:
    """Category `character_vector`: Detect discontinuous limb/part detachment relative to parent anchor."""
    out: List[Violation] = []
    prev_dists: Dict[str, Tuple[float, float]] = {}
    for tp in sorted(frame_cache.keys()):
        ents, _ = frame_cache[tp]
        by_id = {e.id: e for e in ents}
        for e in ents:
            pid = str(e.props.get("_parent_id", "")).strip()
            if not pid or pid not in by_id:
                continue
            p = by_id[pid]
            dist = math.hypot(e.pos_x - p.pos_x, e.pos_y - p.pos_y)
            if e.id in prev_dists:
                pt, pd = prev_dists[e.id]
                if (tp - pt) <= 1.0 and abs(dist - pd) > 250.0:
                    out.append(
                        Violation(
                            code="WARN_PART_SEAM_GAP",
                            severity="warn",
                            t=(pt, tp),
                            nodes=[f"#{e.id}", f"#{pid}"],
                            detail=f"Parented part #{e.id} jumped {abs(dist - pd):.0f} anc relative to #{pid}",
                            patch={"ssa": f"#{e.id}", "hint": "verify joint pivot / pin=#target@u continuity"},
                        )
                    )
            prev_dists[e.id] = (tp, dist)
    return out


# ---------------------------------------------------------------------------
# Core Verification Pipeline
# ---------------------------------------------------------------------------

def _verify_program_internal(
    graph: CompiledGraph,
    dirty_scenes: Optional[List[str]] = None,
    prev_violation_hashes: Optional[List[str]] = None,
    audio_track: Optional[AudioFeatureTrack] = None,
    categories: Optional[Any] = None,
) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    t_start = time.perf_counter()
    prog = graph.program
    target_scenes = set(dirty_scenes) if dirty_scenes else set(prog.scene_order)
    mode = "incremental" if dirty_scenes else "full"
    active_categories, explicit_cat_mode = resolve_verify_categories(graph, categories)
    cat_set = set(active_categories)

    curve_summary, violations = lint_program_roles(graph, target_scenes)

    safe_l, safe_b, safe_r, safe_t = graph.canvas.safe_area("shorts" if graph.canvas.aspect < 1.0 else "title")
    probe_times: List[float] = []
    for sid, s0, s1 in graph.schedule:
        if sid not in target_scenes:
            continue
        dur = max(0.05, s1 - s0)
        for frac in (0.15, 0.50, 0.85):
            probe_times.append(round(s0 + dur * frac, 4))
    for w in prog.witnesses:
        w_scene, _ = graph.scene_at(w.time_sec)
        if w_scene in target_scenes:
            probe_times.append(round(w.time_sec, 4))
    probe_times = sorted(set(probe_times))[:24]

    n_sec = max(1, int(math.ceil(prog.duration)))
    sec_energies: List[float] = []
    for s_idx in range(n_sec):
        ts = min(prog.duration - 1e-3, s_idx + 0.5)
        _, ents = evaluate_scene_frame(graph, ts)
        sec_energies.append(sum(math.hypot(e.vel_x, e.vel_y) for e in ents))
    max_e = max(max(sec_energies), 1e-6)
    sparkline = "".join(_SPARK_CHARS[min(7, int(round(7.0 * ev / max_e)))] for ev in sec_energies)

    frame_cache: Dict[float, Tuple[List[EvaluatedEntity], np.ndarray]] = {}
    peak_prominence: Dict[str, Dict[str, Any]] = {}

    for tp in probe_times:
        _, ents = evaluate_scene_frame(graph, tp)
        fb_q = render_frame_linear(graph, tp, scale=0.25, audio_track=audio_track)
        frame_cache[tp] = (ents, fb_q)

        # 4-Channel Prominence Vector accumulation
        prom = compute_prominence_vector(ents, graph, fb_quarter=fb_q)
        for eid, pdata in prom.items():
            prev_p = peak_prominence.get(eid)
            if prev_p is None or pdata["score"] > prev_p["score"]:
                peak_prominence[eid] = pdata

        # Micro-Slop Alignment Detection
        for ms_v in detect_micro_slop(ents, graph, t=tp):
            violations.append(ms_v.to_dict())

        entity_map = {e.id: e for e in ents}
        text_ents = [e for e in ents if e.kind in ("text", "counter") and e.opacity > 0.2]

        for te in text_ents:
            bx0, by0, bx1, by1 = _bbox_anc(te, graph)
            if bx0 < safe_l or bx1 > safe_r or by0 < safe_b or by1 > safe_t:
                violations.append(
                    {
                        "severity": "ERROR",
                        "code": "ERR_SAFE_AREA_CLIP",
                        "t": [tp, tp],
                        "nodes": [f"#{te.id}"],
                        "zone": _zone_3x3(te.pos_x, te.pos_y, graph.canvas.anc_width),
                        "patch": {"ssa": f"#{te.id}", "clamp_to": "safe_area"},
                    }
                )
            roi_stats = _micro_roi_probe(fb_q, te, graph, entity_map=entity_map)
            if roi_stats["apca_lc"] < 55.0:
                violations.append(
                    {
                        "severity": "ERROR",
                        "code": "ERR_LOW_APCA_CONTRAST",
                        "t": [tp, tp],
                        "nodes": [f"#{te.id}"],
                        "apca_lc": roi_stats["apca_lc"],
                        "patch": {"ssa": f"#{te.id}", "increase_contrast_or_backdrop": True},
                    }
                )
            if roi_stats["clip_ratio"] > 0.15:
                violations.append(
                    {
                        "severity": "WARN",
                        "code": "WARN_EXPOSURE_CLIPPING",
                        "t": [tp, tp],
                        "nodes": [f"#{te.id}"],
                        "clip_ratio": roi_stats["clip_ratio"],
                        "patch": {"hint": "reduce fx.glow intensity or thresh"},
                    }
                )

        for i in range(len(text_ents)):
            for j in range(i + 1, len(text_ents)):
                if _entities_overlap_sat(text_ents[i], text_ents[j], graph):
                    violations.append(
                        {
                            "severity": "ERROR",
                            "code": "ERR_TEXT_COLLISION",
                            "t": [tp, tp],
                            "nodes": [f"#{text_ents[i].id}", f"#{text_ents[j].id}"],
                            "patch": {"hint": "separate pos.y by >= 40 ANC-1000"},
                        }
                    )

        for ent in ents:
            if ent.kind == "morph" and ent.id in graph.morph_cache:
                pairs = graph.morph_cache[ent.id]
                a0 = abs(signed_shoelace_area(flatten_subpath(pairs[0][0], 4)))
                a1 = abs(signed_shoelace_area(flatten_subpath(pairs[0][1], 4)))
                min_end = min(a0, a1)
                if min_end > 1.0:
                    for tm in (0.25, 0.50, 0.75):
                        mid_sp = eval_morph(pairs, tm)[0]
                        pts = flatten_subpath(mid_sp, 4)
                        am = abs(signed_shoelace_area(pts))
                        if am < 0.15 * min_end:
                            violations.append(
                                {
                                    "severity": "ERROR",
                                    "code": "ERR_MORPH_AREA_COLLAPSE",
                                    "t": [tp, tp],
                                    "nodes": [f"#{ent.id}"],
                                    "min_area_ratio": round(am / min_end, 3),
                                    "patch": {"ssa": f"#{ent.id}", "reverse_winding": True},
                                }
                            )
                            break
                        if detect_self_intersection(pts, closed=mid_sp.closed):
                            violations.append(
                                {
                                    "severity": "ERROR",
                                    "code": "ERR_MORPH_SELF_INTERSECT",
                                    "t": [tp, tp],
                                    "nodes": [f"#{ent.id}"],
                                    "patch": {"ssa": f"#{ent.id}", "rotate_vertex_index": True},
                                }
                            )
                            break

            if ent.kind == "rig.ik2":
                root = ent.props.get("root", (ent.pos_x, ent.pos_y))
                target = ent.props.get("target", (ent.pos_x + 100.0, ent.pos_y))
                l1 = float(ent.props.get("l1", 150.0))
                l2 = float(ent.props.get("l2", 140.0))
                ik = solve_ik2_soft(root, target, l1, l2, bend=str(ent.props.get("bend", "cw")))
                if not (math.isfinite(ik.elbow[0]) and math.isfinite(ik.elbow[1])):
                    violations.append(
                        {
                            "severity": "ERROR",
                            "code": "ERR_IK_NAN",
                            "t": [tp, tp],
                            "nodes": [f"#{ent.id}"],
                            "patch": {"ssa": f"#{ent.id}", "check_bone_lengths": True},
                        }
                    )
                elif ik.target_dist > 1.05 * (l1 + l2):
                    violations.append(
                        {
                            "severity": "WARN",
                            "code": "WARN_IK_UNREACHABLE",
                            "t": [tp, tp],
                            "nodes": [f"#{ent.id}"],
                            "patch": {"ssa": f"#{ent.id}", "clamp_target_radius": round(0.98 * (l1 + l2), 1)},
                        }
                    )

            if ent.kind == "chart.bar":
                data_ref = str(ent.props.get("data", "")).lstrip("#")
                tbl = graph.data_tables.get(data_ref)
                if tbl and tbl.rows:
                    x_col = str(ent.props.get("x", "label"))
                    y_col = str(ent.props.get("y", "value"))
                    ch = layout_bar_chart(
                        [str(r.get(x_col, "")) for r in tbl.rows],
                        [float(r.get(y_col, 0.0)) for r in tbl.rows],
                        ent.pos_x,
                        ent.pos_y,
                        ent.box_w,
                        ent.box_h,
                        graph.canvas,
                    )
                    if ch.max_scale_distortion > 0.02:
                        violations.append(
                            {
                                "severity": "ERROR",
                                "code": "ERR_CHART_SCALE_DISTORTION",
                                "t": [tp, tp],
                                "nodes": [f"#{ent.id}"],
                                "max_rel_err": ch.max_scale_distortion,
                                "patch": {"ssa": f"#{ent.id}", "y_axis_min": 0.0},
                            }
                        )

    # Evaluate all ?@t Witness Declarations + v5.6 Declarative Intent Contracts
    from .scene_inspector import evaluate_intent_contracts as _eval_contracts
    _intent_prefixes = ("only_active(", "no_overlap(", "on_screen(")
    for c_res in _eval_contracts(graph, audio_track=audio_track):
        if not c_res["passed"]:
            ft = float(c_res["failed_at_s"] or 0.0)
            cv = Violation(
                code="ERR_INTENT_CONTRACT_FAILED",
                severity="error",
                t=(ft, ft),
                nodes=[c_res["contract"]],
                detail=f"Intent contract '{c_res['contract']}' failed at t={ft:.3f}s: {c_res['detail']}",
                extra={
                    "fix_hint": "Adjust entity lifespans (span=/out=), z-order, or layout positions to satisfy contract.",
                    "scene_id": graph.scene_at(ft)[0],
                },
            )
            violations.append(cv.to_dict())

    for w in prog.witnesses:
        joined_p = " ".join(w.predicates).strip().lower()
        if any(joined_p.startswith(pfx) for pfx in _intent_prefixes):
            continue
        w_scene, _ = graph.scene_at(w.time_sec)
        if w_scene not in target_scenes:
            continue
        wt = round(w.time_sec, 4)
        cached = frame_cache.get(wt)
        if cached is not None:
            w_ents, w_fb = cached
        else:
            _, w_ents = evaluate_scene_frame(graph, w.time_sec)
            w_fb = render_frame_linear(graph, w.time_sec, scale=0.25, audio_track=audio_track)
            frame_cache[wt] = (w_ents, w_fb)

        has_join = any(tok.lower() in ("and", ">=", "<=", "==", "!=", ">", "<") for tok in w.predicates)
        expr_list = [" ".join(w.predicates)] if has_join else list(w.predicates)
        for expr in expr_list:
            ok, reason = evaluate_witness_predicate(
                expr, graph, w.time_sec, ents=w_ents, fb_quarter=w_fb, audio_track=audio_track
            )
            if not ok:
                wv = Violation(
                    code="ERR_WITNESS_FAILED",
                    severity="error",
                    t=(w.time_sec, w.time_sec),
                    nodes=_extract_witness_nodes(expr) or [f"@{w.time_expr}"],
                    detail=f"Witness '{expr}' failed at t={w.time_sec:.3f}s: {reason}",
                    patch={"witness": expr, "time": w.time_expr},
                )
                violations.append(wv.to_dict())

    # Multi-Frame Particle Swarm Occlusion Tracker
    for pv in check_particle_text_occlusion(graph, target_scenes, audio_track=audio_track):
        violations.append(pv.to_dict())

    # IK Angular-Velocity Snap Check
    for ikv in check_ik_angular_velocity(graph, target_scenes):
        violations.append(ikv.to_dict())

    # Camera Optical-Flow Transition Continuity Audit
    for tfv in check_transition_optical_flow(graph, target_scenes):
        violations.append(tfv.to_dict())

    # Layer 0 Universal: HTML template integrity & Border/Seam Leak detector
    for sid in target_scenes:
        chunk = graph.chunks.get(sid)
        if chunk is None:
            continue
        for eid in chunk.entity_ids:
            ed = prog.entities.get(eid)
            if ed is not None and ed.kind == "html":
                tpl_ref = str(ed.props.get("template", ed.props.get("tpl", ""))).strip().lstrip("#")
                if tpl_ref and tpl_ref not in prog.html_templates:
                    violations.append(
                        Violation(
                            code="ERR_HTML_TEMPLATE_MISSING",
                            severity="error",
                            t=(chunk.start_time, chunk.start_time),
                            nodes=[f"#{eid}"],
                            detail=f"HTML entity #{eid} references unknown template #{tpl_ref}",
                            patch={"ssa": f"#{eid}", "define_template": tpl_ref},
                        ).to_dict()
                    )
    for blv in check_border_seam_leak(graph, target_scenes, frame_cache):
        violations.append(blv.to_dict())

    # Category-gated Kinesthetic & Domain Audits (v5.2)
    run_mograph_cam = (not explicit_cat_mode) or ("mograph_cam" in cat_set)
    # editorial_cinematic relaxes mograph_cam dead-stop/jerk/hitch unless mograph_cam is also explicitly enabled
    if explicit_cat_mode and "editorial_cinematic" in cat_set and "mograph_cam" not in cat_set:
        run_mograph_cam = False

    if run_mograph_cam:
        for dsv in check_velocity_dead_stop(graph, target_scenes):
            violations.append(dsv.to_dict())
        for tjv in check_teleport_jerk(graph, target_scenes):
            violations.append(tjv.to_dict())
        for htv in check_hard_turn_hitch(graph, target_scenes):
            violations.append(htv.to_dict())
        if explicit_cat_mode and "mograph_cam" in cat_set:
            for msv in check_mid_scene_velocity_floor(graph, target_scenes):
                violations.append(msv.to_dict())
            for fpv in check_parallax_depth_separation(graph, target_scenes):
                violations.append(fpv.to_dict())
            for sev in check_short_extreme_curve(graph, target_scenes):
                violations.append(sev.to_dict())

    if explicit_cat_mode and "typography_explainer" in cat_set:
        for tv in check_typography_explainer_rules(graph, target_scenes, frame_cache):
            violations.append(tv.to_dict())

    if explicit_cat_mode and "data_viz" in cat_set:
        for dvu in check_data_viz_unsettled(graph, target_scenes):
            violations.append(dvu.to_dict())
        for sid in target_scenes:
            chunk = graph.chunks.get(sid)
            if chunk is None:
                continue
            for eid in chunk.entity_ids:
                ed = prog.entities.get(eid)
                if ed is not None and ed.kind == "counter":
                    fn = str(ed.props.get("font", "mono-bold")).lower()
                    if "mono" not in fn:
                        violations.append(
                            Violation(
                                code="WARN_NON_TABULAR_COUNTER",
                                severity="warn",
                                t=(chunk.start_time, chunk.start_time + chunk.duration),
                                nodes=[f"#{eid}"],
                                detail=f"Counter #{eid} uses proportional font '{fn}' (causes horizontal jitter)",
                                patch={"ssa": f"#{eid}", "font": "mono-bold"},
                            ).to_dict()
                        )

    if explicit_cat_mode and "editorial_cinematic" in cat_set:
        for ev in check_editorial_exposure_and_flash(graph, target_scenes, frame_cache):
            violations.append(ev.to_dict())

    if explicit_cat_mode and "character_vector" in cat_set:
        for pv in check_part_seam_continuity(graph, target_scenes, frame_cache):
            violations.append(pv.to_dict())

    merged: Dict[Tuple[str, Tuple[str, ...]], Dict[str, Any]] = {}
    for v in violations:
        key = (str(v["code"]), tuple(v.get("nodes", [])))
        if key not in merged:
            merged[key] = dict(v)
        else:
            prev = merged[key]
            prev["t"] = [min(prev["t"][0], v["t"][0]), max(prev["t"][1], v["t"][1])]

    ranked = sorted(merged.values(), key=lambda x: (0 if x["severity"] == "ERROR" else 1, x["code"]))
    top_violations = ranked[:5]
    n_errors = sum(1 for v in merged.values() if v["severity"] == "ERROR")
    n_warns = sum(1 for v in merged.values() if v["severity"] != "ERROR")

    v_hash = hashlib.blake2b(
        json.dumps(sorted(merged.keys()), default=str).encode("utf-8"), digest_size=8
    ).hexdigest()
    energy_ek = round(n_errors * 10.0 + n_warns * 2.0, 2)
    oscillation_detected = bool(prev_violation_hashes and v_hash in prev_violation_hashes)

    # Top-4 prominence summary (compact to stay strictly < 1,200 tokens)
    top_prom = [
        {"id": f"#{eid}", "vec": pdata["vec"], "score": pdata["score"]}
        for eid, pdata in sorted(peak_prominence.items(), key=lambda kv: kv[1]["score"], reverse=True)[:4]
    ]

    elapsed_ms = round((time.perf_counter() - t_start) * 1000.0, 2)

    manifest = VerificationManifest(
        verify={
            "mode": mode,
            "categories_active": active_categories,
            "scenes_checked": sorted(target_scenes),
            "status": "FAIL" if n_errors > 0 else ("WARN" if n_warns > 0 else "PASS"),
            "errors": n_errors,
            "warnings": n_warns,
            "elapsed_ms": elapsed_ms,
            "energy_1s": sparkline,
            "violation_set_hash": v_hash,
            "energy_ek": energy_ek,
            "oscillation_halt": oscillation_detected,
        },
        curves=dict(list(curve_summary.items())[:6]),
        top_violations=top_violations,
        prominence=top_prom,
    )
    return manifest.to_dict(), ranked


def verify_program(
    graph: CompiledGraph,
    dirty_scenes: Optional[List[str]] = None,
    prev_violation_hashes: Optional[List[str]] = None,
    audio_track: Optional[AudioFeatureTrack] = None,
    categories: Optional[Any] = None,
    deactive: Optional[Any] = None,
) -> Dict[str, Any]:
    """Run Tier 0-2 categorized verification and return a compact (< 1,200 token) exception-driven manifest."""
    from .deactive import is_module_deactivated
    deact = is_module_deactivated("verify", prog=graph.program, cli_deactive=deactive)
    if deact is not None:
        return {
            "verify": {
                "mode": "deactivated",
                "categories_active": [],
                "scenes_checked": [],
                "status": "DEACTIVATED",
                "errors": 0,
                "warnings": 0,
                "elapsed_ms": 0.0,
                "energy_1s": "",
                "violation_set_hash": "",
                "energy_ek": 0.0,
                "oscillation_halt": False,
                "deactivated": True,
                "deactivated_modules": deact["deactivated_modules"],
                "reason": deact["reason"],
                "authorized_by": deact["authorized_by"],
            },
            "curves": {},
            "top_violations": [],
            "active_deactivations": deact,
        }
    manifest, _ = _verify_program_internal(
        graph,
        dirty_scenes=dirty_scenes,
        prev_violation_hashes=prev_violation_hashes,
        audio_track=audio_track,
        categories=categories,
    )
    return manifest


# ---------------------------------------------------------------------------
# 7. 3-Iteration Autonomous Self-Healing Driver
# ---------------------------------------------------------------------------

_FIXABLE_APCA = frozenset({"ERR_LOW_APCA_CONTRAST", "ERR_APCA_LOW_CONTRAST"})
_FIXABLE_SAFE = frozenset({"ERR_SAFE_AREA_CLIP", "ERR_SAFE_MARGIN"})
_FIXABLE_OVERLAP = frozenset({"ERR_TEXT_COLLISION", "ERR_TEXT_OVERLAP"})
_FIXABLE_SLOP = frozenset({"WARN_MICRO_SLOP"})


def _replace_or_add_prop(line: str, key: str, value_str: str) -> str:
    """Deterministically update or append a `key=value` token on a KINE-SSA entity line."""
    pattern = re.compile(rf"(?<!\S){re.escape(key)}=(?:\([^)]*\)|\"[^\"]*\"|\S+)")
    if pattern.search(line):
        return pattern.sub(f"{key}={value_str}", line, count=1)
    return f"{line.rstrip()} {key}={value_str}"


def _find_entity_line(source: str, eid: str) -> Optional[str]:
    prefix = f"#{eid}"
    for raw in source.splitlines():
        s = raw.strip()
        if not s or s.startswith(";"):
            continue
        parts = s.split(None, 1)
        if parts and parts[0] == prefix:
            return s
    return None


def _synthesize_healing_patch(
    source: str,
    prog: KineProgram,
    graph: CompiledGraph,
    violations: List[Dict[str, Any]],
) -> str:
    """Synthesize a deterministic content-addressed `!patch` for fixable violations."""
    safe_l, safe_b, safe_r, safe_t = graph.canvas.safe_area("shorts" if graph.canvas.aspect < 1.0 else "title")
    try:
        bg_lin = parse_color(prog.bg_color)
    except ValueError:
        bg_lin = (0.01, 0.02, 0.04, 1.0)
    bg_lum = 0.2126 * bg_lin[0] + 0.7152 * bg_lin[1] + 0.0722 * bg_lin[2]
    high_contrast_hex = "#F8FAFC" if bg_lum < 0.35 else "#0F172A"

    # Track pending line edits per entity ID so multiple fixes to the same entity compose cleanly
    edited_lines: Dict[str, str] = {}
    edited_positions: Dict[str, Tuple[float, float]] = {}

    def get_line(eid: str) -> Optional[str]:
        if eid in edited_lines:
            return edited_lines[eid]
        ln = _find_entity_line(source, eid)
        if ln is not None:
            edited_lines[eid] = ln
        return ln

    for v in violations:
        code = str(v.get("code", ""))
        nodes = [str(n).lstrip("#") for n in v.get("nodes", [])]
        vt = float(v.get("t", [0.0, 0.0])[0])

        if code in _FIXABLE_APCA and nodes:
            eid = nodes[0]
            ln = get_line(eid)
            if ln is not None:
                edited_lines[eid] = _replace_or_add_prop(ln, "fill", high_contrast_hex)

        elif code in _FIXABLE_SAFE and nodes:
            eid = nodes[0]
            ln = get_line(eid)
            if ln is None:
                continue
            _, ents = evaluate_scene_frame(graph, vt)
            ent = next((e for e in ents if e.id == eid), None)
            if ent is None:
                continue
            bx0, by0, bx1, by1 = _bbox_anc(ent, graph)
            hw = 0.5 * (bx1 - bx0)
            hh = 0.5 * (by1 - by0)
            margin = 12.0
            cur_x, cur_y = edited_positions.get(eid, (ent.pos_x, ent.pos_y))
            if bx1 - bx0 > (safe_r - safe_l - 2.0 * margin):
                new_x = 0.5 * (safe_l + safe_r)
                avail_w = max(80.0, round(safe_r - safe_l - 2.0 * margin, 1))
                ln = _replace_or_add_prop(ln, "box", f"({avail_w},{round(ent.box_h, 1)})")
                if "size" in ent.props:
                    scale_f = avail_w / max(1.0, bx1 - bx0)
                    new_sz = max(16.0, round(float(ent.props["size"]) * scale_f * 0.9, 1))
                    ln = _replace_or_add_prop(ln, "size", f"{new_sz}")
            else:
                new_x = max(safe_l + hw + margin, min(safe_r - hw - margin, cur_x))

            if by1 - by0 > (safe_t - safe_b - 2.0 * margin):
                new_y = 0.5 * (safe_b + safe_t)
            else:
                new_y = max(safe_b + hh + margin, min(safe_t - hh - margin, cur_y))

            edited_positions[eid] = (new_x, new_y)
            edited_lines[eid] = _replace_or_add_prop(ln, "pos", f"({round(new_x, 1)},{round(new_y, 1)})")

        elif code in _FIXABLE_OVERLAP and len(nodes) >= 2:
            id_a, id_b = nodes[0], nodes[1]
            ln_b = get_line(id_b)
            if ln_b is None:
                continue
            _, ents = evaluate_scene_frame(graph, vt)
            ea = next((e for e in ents if e.id == id_a), None)
            eb = next((e for e in ents if e.id == id_b), None)
            if ea is None or eb is None:
                continue
            ba = _bbox_anc(ea, graph)
            bb = _bbox_anc(eb, graph)
            ha = ba[3] - ba[1]
            hb = bb[3] - bb[1]
            ax, ay = edited_positions.get(id_a, (ea.pos_x, ea.pos_y))
            bx, by = edited_positions.get(id_b, (eb.pos_x, eb.pos_y))
            sep = 0.5 * (ha + hb) + 32.0
            cand_down = ay - sep
            cand_up = ay + sep
            if cand_down - 0.5 * hb >= safe_b + 8.0:
                new_by = cand_down
            elif cand_up + 0.5 * hb <= safe_t - 8.0:
                new_by = cand_up
            else:
                new_by = max(safe_b + 0.5 * hb + 8.0, min(safe_t - 0.5 * hb - 8.0, cand_down))
            edited_positions[id_b] = (bx, new_by)
            edited_lines[id_b] = _replace_or_add_prop(ln_b, "pos", f"({round(bx, 1)},{round(new_by, 1)})")

        elif code in _FIXABLE_SLOP and len(nodes) >= 2:
            id_a, id_b = nodes[0], nodes[1]
            ln_b = get_line(id_b)
            if ln_b is None:
                continue
            _, ents = evaluate_scene_frame(graph, vt)
            ea = next((e for e in ents if e.id == id_a), None)
            eb = next((e for e in ents if e.id == id_b), None)
            if ea is None or eb is None:
                continue
            ba = _bbox_anc(ea, graph)
            bb = _bbox_anc(eb, graph)
            axis = str(v.get("axis", v.get("patch", {}).get("align_axis", "x")))
            edge = str(v.get("edge", v.get("patch", {}).get("edge", "center")))
            bx, by = edited_positions.get(id_b, (eb.pos_x, eb.pos_y))
            if axis == "x":
                if edge == "left":
                    shift = ba[0] - bb[0]
                elif edge == "right":
                    shift = ba[2] - bb[2]
                else:
                    shift = 0.5 * (ba[0] + ba[2]) - 0.5 * (bb[0] + bb[2])
                bx = bx + shift
            else:
                if edge == "bottom":
                    shift = ba[1] - bb[1]
                elif edge == "top":
                    shift = ba[3] - bb[3]
                else:
                    shift = 0.5 * (ba[1] + ba[3]) - 0.5 * (bb[1] + bb[3])
                by = by + shift
            edited_positions[id_b] = (bx, by)
            edited_lines[id_b] = _replace_or_add_prop(ln_b, "pos", f"({round(bx, 1)},{round(by, 1)})")

    if not edited_lines:
        return ""

    patch_lines = [f'!patch target="auto_heal.kine" base_sha="{prog.source_sha256}"']
    for eid in sorted(edited_lines.keys()):
        patch_lines.append(edited_lines[eid])
    return "\n".join(patch_lines) + "\n"


def self_heal_program(
    source_text: str,
    max_iters: int = 3,
    base_dir: Optional[Path] = None,
    audio_track: Optional[AudioFeatureTrack] = None,
) -> Dict[str, Any]:
    """3-Iteration Autonomous Self-Healing Driver using deterministic surgical `!patch` edits.

    Runs `verify_program`, detects fixable violations (`ERR_LOW_APCA_CONTRAST`/`ERR_APCA_LOW_CONTRAST`,
    `ERR_TEXT_COLLISION`/`ERR_TEXT_OVERLAP`, `ERR_SAFE_AREA_CLIP`/`ERR_SAFE_MARGIN`, `WARN_MICRO_SLOP`),
    synthesizes surgical `!patch` deltas, re-verifies up to `max_iters`, tracks `violation_set_hash`
    history, and halts cleanly with status `"ERR_COUPLED_CONFLICT"` if a hash repeats or violations
    remain after `max_iters`.
    """
    current_source = source_text
    hash_history: List[str] = []
    patches_applied: List[str] = []
    iterations = 0

    for it in range(max_iters + 1):
        prog = parse_kine(current_source, base_dir=base_dir)
        graph = compile_graph(prog, base_dir=base_dir)
        manifest, all_violations = _verify_program_internal(
            graph,
            prev_violation_hashes=hash_history,
            audio_track=audio_track,
        )
        v_hash = str(manifest["verify"]["violation_set_hash"])
        status = str(manifest["verify"]["status"])

        if status == "PASS":
            return {
                "status": "PASS",
                "iterations": iterations,
                "source": current_source,
                "manifest": manifest,
                "patches": patches_applied,
                "violation_hash_history": hash_history + [v_hash],
            }

        if v_hash in hash_history:
            return {
                "status": "ERR_COUPLED_CONFLICT",
                "reason": "oscillation_detected",
                "iterations": iterations,
                "source": current_source,
                "manifest": manifest,
                "patches": patches_applied,
                "violation_hash_history": hash_history + [v_hash],
            }

        hash_history.append(v_hash)

        if it >= max_iters:
            return {
                "status": "ERR_COUPLED_CONFLICT",
                "reason": "max_iters_exceeded",
                "iterations": iterations,
                "source": current_source,
                "manifest": manifest,
                "patches": patches_applied,
                "violation_hash_history": hash_history,
            }

        patch_str = _synthesize_healing_patch(current_source, prog, graph, all_violations)
        if not patch_str:
            return {
                "status": "ERR_COUPLED_CONFLICT",
                "reason": "no_fixable_violations",
                "iterations": iterations,
                "source": current_source,
                "manifest": manifest,
                "patches": patches_applied,
                "violation_hash_history": hash_history,
            }

        patched_source, _ = apply_surgical_patch(current_source, patch_str)
        if patched_source == current_source:
            return {
                "status": "ERR_COUPLED_CONFLICT",
                "reason": "no_effective_change",
                "iterations": iterations,
                "source": current_source,
                "manifest": manifest,
                "patches": patches_applied,
                "violation_hash_history": hash_history,
            }

        current_source = patched_source
        patches_applied.append(patch_str)
        iterations += 1

    # Unreachable fallback
    return {
        "status": "ERR_COUPLED_CONFLICT",
        "reason": "max_iters_exceeded",
        "iterations": iterations,
        "source": current_source,
        "manifest": {},
        "patches": patches_applied,
        "violation_hash_history": hash_history,
    }
