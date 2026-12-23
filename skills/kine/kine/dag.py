"""Scene-Chunked DAG, Content-Addressed Hashing, Frame Evaluator, Camera3D Evaluator & Security Sandbox.

Implements KINE-SSA v4 DAG & Security invariants:
- Scene-Chunked relocatable arenas evaluated in scene-local time tau (RIPPLE_TIME preserves 100% cache hits).
- Deterministic content-addressed scene_hash & frame_hash (BLAKE2b-128).
- Full v4 entity evaluation: pivot offsets (piv=), 3D rotations (rot.x/rot.y/rot), Philox C^2 wiggle,
  volume-preserving squash & stretch, follow-through, stagger/cascade tracks, cam3d camera, and .kbin traj playback.
- Hard sandbox caps: MAX_PARTICLES <= 250,000, NaN/Inf sanitization, capability-jailed asset paths.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from .charts import DataTableAsset, load_data_table
from .color import lerp_oklab, parse_color
from .coords import Camera3D, CanvasSpec, so3_compose_additive, so3_log
from .curves import (
    CURVE_PRESETS,
    CurveSpec,
    Jet,
    compute_squash_stretch,
    eval_additive_tracks,
    eval_catmull_rom_2d,
    eval_curve,
    eval_looped_curve,
    eval_tracks_v5,
    eval_follow_through,
    eval_wiggle_c2,
)
from .dsl import EntityDecl, KineProgram, SceneDecl, TrackDecl
from .geometry import CubicSeg, Subpath, prepare_morph_pair
from .motion_modifiers import apply_move_modifiers_dict, eval_time_quant
from .typography import extract_glyph_outlines
from .particles import PhysicsCheckpointPool, RigidBodyInit, load_kbin_track

MAX_PARTICLES_CAP = 250_000
MAX_PARTICLE_AREA_MULT = 32.0


@dataclass
class SceneChunk:
    scene_id: str
    start_time: float
    duration: float
    entity_ids: List[str]
    track_indices: List[int]
    scene_hash: str
    global_time_tainted: bool = False


@dataclass
class CompiledGraph:
    program: KineProgram
    canvas: CanvasSpec
    chunks: Dict[str, SceneChunk]
    schedule: List[Tuple[str, float, float]]  # (scene_id, start, end)
    data_tables: Dict[str, DataTableAsset] = field(default_factory=dict)
    morph_cache: Dict[str, List[Tuple[Subpath, Subpath]]] = field(default_factory=dict)
    kbin_tracks: Dict[str, Tuple[int, np.ndarray]] = field(default_factory=dict)
    physics_pools: Dict[str, PhysicsCheckpointPool] = field(default_factory=dict)
    base_dir: Optional[Path] = None
    resolved_lifespans: Dict[str, Tuple[float, float]] = field(default_factory=dict)
    explicit_lifespan_ids: set = field(default_factory=set)
    dependency_locked: Dict[str, List[str]] = field(default_factory=dict)

    def scene_at(self, t: float) -> Tuple[str, float]:
        for sid, s0, s1 in self.schedule:
            if s0 <= t < s1:
                return (sid, t - s0)
        if self.schedule:
            sid, s0, s1 = self.schedule[-1]
            return (sid, max(0.0, min(s1 - s0, t - s0)))
        return ("main", max(0.0, t))


def _sanitize_float(val: Any, default: float = 0.0) -> float:
    try:
        f = float(val)
        return f if math.isfinite(f) else default
    except (TypeError, ValueError):
        return default


def resolve_jailed_path(rel_path: str, base_dir: Optional[Path]) -> Path:
    p = Path(rel_path)
    if base_dir is None:
        return p.resolve()
    root = base_dir.resolve()
    resolved = (root / p).resolve()
    if root not in resolved.parents and resolved != root:
        raise PermissionError(f"Security violation: asset path '{rel_path}' escapes project_root '{root}'")
    return resolved


def compile_graph(prog: KineProgram, base_dir: Optional[Path] = None) -> CompiledGraph:
    """Compile KineProgram into Scene-Chunked DAG with content-addressed hashes and pre-cached assets."""
    canvas = CanvasSpec(width=prog.width, height=prog.height, fps=prog.fps)

    data_tables: Dict[str, DataTableAsset] = {}
    kbin_tracks: Dict[str, Tuple[int, np.ndarray]] = {}
    physics_pools: Dict[str, PhysicsCheckpointPool] = {}
    for eid, ent in prog.entities.items():
        if ent.kind == "data" and "src" in ent.props:
            p = resolve_jailed_path(str(ent.props["src"]), base_dir)
            if p.exists():
                data_tables[eid] = load_data_table(p)
        elif ent.kind == "traj":
            loaded_kbin = False
            if "src" in ent.props:
                p = resolve_jailed_path(str(ent.props["src"]), base_dir)
                if p.exists():
                    kbin_tracks[eid] = load_kbin_track(p)
                    loaded_kbin = True
            # Also initialize PhysicsCheckpointPool for interactive 1s-checkpoint scrubbing
            # (either from .kbin t=0 snapshot or procedural rigid body spec)
            bodies: List[RigidBodyInit] = []
            grav_y = _sanitize_float(ent.props.get("gravity", -980.0), -980.0)
            floor_y = _sanitize_float(ent.props.get("floor_y", -420.0), -420.0)
            bounce = _sanitize_float(ent.props.get("bounce", 0.65), 0.65)
            rad = _sanitize_float(ent.props.get("radius", 24.0), 24.0)
            if loaded_kbin:
                _, arr = kbin_tracks[eid]
                if arr.ndim == 3 and arr.shape[0] > 0 and arr.shape[2] >= 4:
                    for bi in range(arr.shape[1]):
                        bodies.append(
                            RigidBodyInit(
                                body_id=bi,
                                x=float(arr[0, bi, 0]),
                                y=float(arr[0, bi, 1]),
                                vx=float(arr[0, bi, 2]),
                                vy=float(arr[0, bi, 3]),
                                radius=rad,
                                mass=1.0,
                                bounce=bounce,
                            )
                        )
            elif "count" in ent.props or ent.props.get("checkpoint_pool") in (True, "true", 1):
                cnt = max(1, min(64, int(_sanitize_float(ent.props.get("count", 6), 6))))
                pos = ent.props.get("pos", (0.0, 200.0))
                cx0 = _sanitize_float(pos[0], 0.0) if isinstance(pos, (tuple, list)) and len(pos) >= 2 else 0.0
                cy0 = _sanitize_float(pos[1], 200.0) if isinstance(pos, (tuple, list)) and len(pos) >= 2 else 200.0
                for bi in range(cnt):
                    ox = (bi - 0.5 * (cnt - 1)) * (rad * 2.4)
                    oy = cy0 + (bi % 3) * 35.0
                    bodies.append(
                        RigidBodyInit(
                            body_id=bi,
                            x=cx0 + ox,
                            y=oy,
                            vx=float(((bi * 37) % 120) - 60),
                            vy=float(((bi * 53) % 80) - 20),
                            radius=rad,
                            mass=1.0,
                            bounce=bounce,
                        )
                    )
            if bodies:
                physics_pools[eid] = PhysicsCheckpointPool(bodies, gravity_y=grav_y, floor_y=floor_y)

    def _entity_to_svg_d(ent_obj: EntityDecl) -> str:
        if ent_obj.kind == "path":
            return str(ent_obj.props.get("d", ""))
        if ent_obj.kind == "text":
            txt_s = str(ent_obj.props.get("txt", ""))
            if not txt_s:
                return ""
            fn = str(ent_obj.props.get("font", "sans-bold"))
            sz = _sanitize_float(ent_obj.props.get("size", 120.0), 120.0)
            glyphs = extract_glyph_outlines(txt_s, font_name=fn, scale=sz, samples_per_curve=6)
            total_adv = sum(g.advance_em for g in glyphs)
            ox = -0.5 * total_adv
            oy = -0.35 * sz
            parts: List[str] = []
            for g in glyphs:
                for poly in g.contours_polylines:
                    if len(poly) < 3:
                        continue
                    p0 = poly[0]
                    parts.append(f"M {p0[0] + ox:.2f} {p0[1] + oy:.2f}")
                    for pt in poly[1:]:
                        parts.append(f"L {pt[0] + ox:.2f} {pt[1] + oy:.2f}")
                    parts.append("Z")
            return " ".join(parts)
        if ent_obj.kind in ("circle", "ellipse", "arc", "ring", "poly", "star", "capsule", "rect"):
            from .vector_engine import (
                make_arc_poly,
                make_capsule_poly,
                make_circle_poly,
                make_ellipse_poly,
                make_poly_regular,
                make_rect_poly,
                make_star_poly,
                polys_to_svg_d,
            )
            p = ent_obj.props
            polys = []
            closed = True
            if ent_obj.kind == "circle":
                r = _sanitize_float(p.get("r", p.get("radius", 60.0)), 60.0)
                polys = make_circle_poly(r, steps=48)
            elif ent_obj.kind == "ellipse":
                box = p.get("box", (160.0, 100.0))
                rx = _sanitize_float(p.get("rx", box[0] * 0.5 if isinstance(box, (tuple, list)) else 80.0), 80.0)
                ry = _sanitize_float(p.get("ry", box[1] * 0.5 if isinstance(box, (tuple, list)) else 50.0), 50.0)
                polys = make_ellipse_poly(rx, ry, steps=48)
            elif ent_obj.kind in ("arc", "ring"):
                r = _sanitize_float(p.get("r", p.get("radius", 80.0)), 80.0)
                sd = _sanitize_float(p.get("start_deg", 0.0), 0.0)
                ed = _sanitize_float(p.get("end_deg", 270.0), 270.0)
                th = _sanitize_float(p.get("thickness", 16.0 if ent_obj.kind == "ring" else 0.0), 0.0)
                polys, closed = make_arc_poly(r, sd, ed, thickness=th, steps=48)
            elif ent_obj.kind == "poly":
                sides = max(3, int(_sanitize_float(p.get("sides", 6), 6)))
                r = _sanitize_float(p.get("r", p.get("radius", 80.0)), 80.0)
                cr = _sanitize_float(p.get("corner_r", p.get("round_corners", 0.0)), 0.0)
                polys = make_poly_regular(sides, r, corner_r=cr)
            elif ent_obj.kind == "star":
                pts = max(3, int(_sanitize_float(p.get("points", 5), 5)))
                ro = _sanitize_float(p.get("r_outer", p.get("r", 90.0)), 90.0)
                ri = _sanitize_float(p.get("r_inner", ro * 0.45), ro * 0.45)
                cr = _sanitize_float(p.get("corner_r", p.get("round_corners", 0.0)), 0.0)
                polys = make_star_poly(pts, ro, ri, corner_r=cr)
            elif ent_obj.kind == "capsule":
                box = p.get("box", (200.0, 64.0))
                bw = _sanitize_float(box[0] if isinstance(box, (tuple, list)) else 200.0, 200.0)
                bh = _sanitize_float(box[1] if isinstance(box, (tuple, list)) else 64.0, 64.0)
                polys = make_capsule_poly(bw, bh)
            elif ent_obj.kind == "rect":
                box = p.get("box", (160.0, 100.0))
                bw = _sanitize_float(box[0] if isinstance(box, (tuple, list)) else 160.0, 160.0)
                bh = _sanitize_float(box[1] if isinstance(box, (tuple, list)) else 100.0, 100.0)
                rr = _sanitize_float(p.get("r", p.get("rad", 0.0)), 0.0)
                polys = make_rect_poly(bw, bh, r=rr)
            if polys:
                return polys_to_svg_d(polys, closed=closed)
        return ""

    morph_cache: Dict[str, List[Tuple[Subpath, Subpath]]] = {}
    for eid, ent in prog.entities.items():
        if ent.kind == "morph":
            a_ref = str(ent.props.get("a", "")).lstrip("#")
            b_ref = str(ent.props.get("b", "")).lstrip("#")
            if a_ref in prog.entities and b_ref in prog.entities:
                da = _entity_to_svg_d(prog.entities[a_ref])
                db = _entity_to_svg_d(prog.entities[b_ref])
                if da and db:
                    morph_cache[eid] = prepare_morph_pair(da, db, target_segs=int(ent.props.get("segs", 32)))

    chunks: Dict[str, SceneChunk] = {}
    schedule: List[Tuple[str, float, float]] = []
    cursor = 0.0
    for sid in prog.scene_order:
        sc: SceneDecl = prog.scenes[sid]
        start_t = sc.start_time if sc.start_time > 0.0 or sid == prog.scene_order[0] else cursor
        dur = sc.duration if sc.duration > 0.0 else prog.duration
        eids = [eid for eid, e in prog.entities.items() if e.scene_id == sid]
        t_idxs = [i for i, tr in enumerate(prog.tracks) if tr.scene_id == sid]

        hash_payload = {
            "canvas": (prog.width, prog.height, prog.fps, prog.bg_color),
            "dur": round(dur, 6),
            "entities": [(eid, prog.entities[eid].kind, prog.entities[eid].props) for eid in eids],
            "tracks": [
                (
                    prog.tracks[i].target_id,
                    prog.tracks[i].prop,
                    round(prog.tracks[i].t0 - start_t, 6),
                    round(prog.tracks[i].t1 - start_t, 6),
                    prog.tracks[i].v_from,
                    prog.tracks[i].v_to,
                    prog.tracks[i].curve_name,
                    prog.tracks[i].is_additive,
                    prog.tracks[i].props,
                )
                for i in t_idxs
            ],
            "tables": {k: v.table_hash for k, v in data_tables.items()},
            "bg": sc.props.get("bg", prog.bg_color),
            "html_css": prog.html_css,
            "html_templates": prog.html_templates,
        }
        sh = hashlib.blake2b(
            json.dumps(hash_payload, sort_keys=True, default=str).encode("utf-8"),
            digest_size=16,
        ).hexdigest()

        tainted = any("global_t" in str(prog.entities[eid].props) for eid in eids)
        chunks[sid] = SceneChunk(
            scene_id=sid,
            start_time=start_t,
            duration=dur,
            entity_ids=eids,
            track_indices=t_idxs,
            scene_hash=sh,
            global_time_tainted=tainted,
        )
        schedule.append((sid, start_t, start_t + dur))
        cursor = start_t + dur

    # Compile !global and !comp chunks (not added to main timeline schedule)
    extra_sids: List[str] = []
    if "__global__" in prog.scenes:
        extra_sids.append("__global__")
    for cid in prog.comps:
        if cid not in chunks:
            extra_sids.append(cid)
    for xsid in extra_sids:
        sc = prog.scenes[xsid]
        ent_ids = [eid for eid, e in prog.entities.items() if e.scene_id == xsid]
        tr_idx = [i for i, tr in enumerate(prog.tracks) if tr.scene_id == xsid]
        dur = sc.duration if sc.duration > 0 else prog.duration
        chunks[xsid] = SceneChunk(
            scene_id=xsid,
            start_time=0.0,
            duration=dur,
            entity_ids=ent_ids,
            track_indices=tr_idx,
            scene_hash=hashlib.sha256((xsid + ":" + "|".join(sc.source_lines)).encode("utf-8")).hexdigest()[:16],
            global_time_tainted=False,
        )

    # Validate parent=#id DAG acyclicity (ERR_PARENT_CYCLE)
    for eid, ent in prog.entities.items():
        seen = {eid}
        cur = str(ent.props.get("parent", "")).lstrip("#")
        while cur:
            if cur in seen:
                raise ValueError(f"ERR_PARENT_CYCLE: Cyclic parent chain detected involving '#{eid}' and '#{cur}'")
            seen.add(cur)
            p_ent = prog.entities.get(cur)
            cur = str(p_ent.props.get("parent", "")).lstrip("#") if p_ent else ""

    resolved_lifespans, explicit_lifespan_ids, dependency_locked = _resolve_entity_lifespans_and_deps(prog, schedule)

    return CompiledGraph(
        program=prog,
        canvas=canvas,
        chunks=chunks,
        schedule=schedule,
        data_tables=data_tables,
        morph_cache=morph_cache,
        kbin_tracks=kbin_tracks,
        physics_pools=physics_pools,
        base_dir=base_dir,
        resolved_lifespans=resolved_lifespans,
        explicit_lifespan_ids=explicit_lifespan_ids,
        dependency_locked=dependency_locked,
    )




def _resolve_entity_lifespans_and_deps(
    prog: KineProgram,
    schedule: List[Tuple[str, float, float]],
) -> Tuple[Dict[str, Tuple[float, float]], set, Dict[str, List[str]]]:
    """Compute exact DAG-propagated entity lifespans [t_in, t_out] and dependency locks."""
    scene_bounds: Dict[str, Tuple[float, float]] = {sid: (s0, s1) for sid, s0, s1 in schedule}
    total_dur = max(0.0, float(prog.duration))

    lifespans: Dict[str, Tuple[float, float]] = {}
    explicit_ids: set = set()
    deps: Dict[str, List[str]] = {}

    def _add_dep(provider: str, consumer: str) -> None:
        if provider and provider != consumer and provider in prog.entities:
            lst = deps.setdefault(provider, [])
            if consumer not in lst:
                lst.append(consumer)

    for eid, ent in prog.entities.items():
        if ent.scene_id == "__global__":
            s0, s1 = 0.0, total_dur
        elif ent.scene_id in scene_bounds:
            s0, s1 = scene_bounds[ent.scene_id]
        else:
            sc_obj = prog.scenes.get(ent.scene_id) or prog.comps.get(ent.scene_id)
            s0 = sc_obj.start_time if sc_obj else 0.0
            s1 = (sc_obj.start_time + sc_obj.duration) if sc_obj else total_dur

        t_in = s0
        t_out = s1
        has_explicit = False
        if ent.t_in is not None:
            t_in = float(ent.t_in)
            has_explicit = True
        if ent.t_out is not None:
            t_out = float(ent.t_out)
            has_explicit = True
        if has_explicit:
            explicit_ids.add(eid)
        lifespans[eid] = (t_in, max(t_in, t_out))

        # Dependency links: parent, pin, mask, matte, target
        p_ref = str(ent.props.get("parent", "")).lstrip("#")
        if p_ref:
            _add_dep(p_ref, eid)
        pin_ref = str(ent.props.get("pin", "")).lstrip("#")
        if pin_ref:
            _add_dep(pin_ref.split("@", 1)[0], eid)
        for dep_key in ("mask", "matte", "target", "below", "above", "right_of", "left_of", "at", "from", "to"):
            d_ref = str(ent.props.get(dep_key, "")).lstrip("#").split(".", 1)[0]
            if d_ref:
                _add_dep(d_ref, eid)

    # Track follow= dependencies
    for tr in prog.tracks:
        if tr.op == "driver" and "follow" in tr.props:
            f_ref = str(tr.props["follow"]).lstrip("#").split(".", 1)[0]
            _add_dep(f_ref, tr.target_id)

    # Propagate clip=true parent lifespan bounds downward and null/parent bounds upward
    for _ in range(len(prog.entities) + 1):
        changed = False
        for eid, ent in prog.entities.items():
            p_ref = str(ent.props.get("parent", "")).lstrip("#")
            if not p_ref or p_ref not in prog.entities:
                continue
            p_ent = prog.entities[p_ref]
            c_in, c_out = lifespans[eid]
            p_in, p_out = lifespans[p_ref]
            if bool(p_ent.props.get("clip", False)) and p_ref in explicit_ids:
                new_in = max(c_in, p_in)
                new_out = min(c_out, p_out)
                if new_out < new_in:
                    new_out = new_in
                if (new_in, new_out) != (c_in, c_out) or eid not in explicit_ids:
                    lifespans[eid] = (new_in, new_out)
                    explicit_ids.add(eid)
                    changed = True
            elif p_ent.kind == "null":
                # Keep null rig alive as long as any child is alive
                new_p_in = min(p_in, c_in)
                new_p_out = max(p_out, c_out)
                if (new_p_in, new_p_out) != (p_in, p_out):
                    lifespans[p_ref] = (new_p_in, new_p_out)
                    changed = True
        if not changed:
            break

    return lifespans, explicit_ids, deps


def _entity_half_extents_anc(ev: "EvaluatedEntity", canvas: CanvasSpec) -> Tuple[float, float]:
    """Compute exact half-width and half-height in ANC-1000 for layout and inspection."""
    if ev.kind in ("text", "counter"):
        from .typography import measure_text
        txt = str(ev.props.get("txt", "000"))
        size_anc = _sanitize_float(ev.props.get("size", ev.box_h * 0.65), 48.0) * abs(ev.scale_y)
        m = measure_text(
            txt,
            str(ev.props.get("font", "sans-bold")),
            max(1.0, size_anc),
            canvas,
            box_anc=(ev.box_w, ev.box_h),
            fit=str(ev.props.get("fit", "none")),
        )
        return (max(0.5, 0.5 * m.ink_w_anc), max(0.5, 0.5 * m.ink_h_anc))
    if ev.kind == "circle":
        r = _sanitize_float(ev.props.get("r", ev.props.get("radius", 50.0)), 50.0)
        return (max(0.5, r * abs(ev.scale_x)), max(0.5, r * abs(ev.scale_y)))
    if ev.kind == "ellipse":
        rx = _sanitize_float(ev.props.get("rx", 0.5 * ev.box_w), 0.5 * ev.box_w)
        ry = _sanitize_float(ev.props.get("ry", 0.5 * ev.box_h), 0.5 * ev.box_h)
        return (max(0.5, rx * abs(ev.scale_x)), max(0.5, ry * abs(ev.scale_y)))
    return (max(0.5, 0.5 * ev.box_w * abs(ev.scale_x)), max(0.5, 0.5 * ev.box_h * abs(ev.scale_y)))


def _apply_auto_reflow_containers(eval_map: Dict[str, "EvaluatedEntity"], graph: CompiledGraph) -> None:
    """Resolve `layout=row|col|grid [gap=24] [cols=2] [fit=safe]` on parent containers."""
    canvas = graph.canvas
    safe_l, safe_b, safe_r, safe_t = canvas.safe_area()
    safe_w = max(1.0, safe_r - safe_l)
    safe_h = max(1.0, safe_t - safe_b)

    children_by_parent: Dict[str, List[str]] = {}
    for eid, ev in eval_map.items():
        p_id = str(ev.props.get("parent", "")).lstrip("#")
        if p_id and p_id in eval_map:
            children_by_parent.setdefault(p_id, []).append(eid)

    for p_id, child_ids in children_by_parent.items():
        p_ev = eval_map[p_id]
        mode = str(p_ev.props.get("layout", "")).strip().lower()
        if mode not in ("row", "col", "grid") or not child_ids:
            continue
        gap = max(0.0, _sanitize_float(p_ev.props.get("gap", 24.0), 24.0))
        fit_mode = str(p_ev.props.get("fit", "")).strip().lower()
        extents = [_entity_half_extents_anc(eval_map[cid], canvas) for cid in child_ids]

        if mode == "row":
            total_w = sum(2.0 * hw for hw, _ in extents) + gap * max(0, len(child_ids) - 1)
            max_h = max((2.0 * hh for _, hh in extents), default=1.0)
            scale_f = 1.0
            if fit_mode == "safe" and (total_w > safe_w or max_h > safe_h):
                scale_f = min(safe_w / max(1e-6, total_w), safe_h / max(1e-6, max_h))
                for cid in child_ids:
                    eval_map[cid].scale_x *= scale_f
                    eval_map[cid].scale_y *= scale_f
                extents = [(hw * scale_f, hh * scale_f) for hw, hh in extents]
                gap *= scale_f
                total_w = sum(2.0 * hw for hw, _ in extents) + gap * max(0, len(child_ids) - 1)
            cursor_x = p_ev.pos_x - 0.5 * total_w
            for cid, (hw, _hh) in zip(child_ids, extents):
                eval_map[cid].pos_x = cursor_x + hw
                eval_map[cid].pos_y = p_ev.pos_y
                cursor_x += 2.0 * hw + gap

        elif mode == "col":
            total_h = sum(2.0 * hh for _, hh in extents) + gap * max(0, len(child_ids) - 1)
            max_w = max((2.0 * hw for hw, _ in extents), default=1.0)
            scale_f = 1.0
            if fit_mode == "safe" and (total_h > safe_h or max_w > safe_w):
                scale_f = min(safe_w / max(1e-6, max_w), safe_h / max(1e-6, total_h))
                for cid in child_ids:
                    eval_map[cid].scale_x *= scale_f
                    eval_map[cid].scale_y *= scale_f
                extents = [(hw * scale_f, hh * scale_f) for hw, hh in extents]
                gap *= scale_f
                total_h = sum(2.0 * hh for _, hh in extents) + gap * max(0, len(child_ids) - 1)
            cursor_y = p_ev.pos_y + 0.5 * total_h
            for cid, (_hw, hh) in zip(child_ids, extents):
                eval_map[cid].pos_x = p_ev.pos_x
                eval_map[cid].pos_y = cursor_y - hh
                cursor_y -= 2.0 * hh + gap

        elif mode == "grid":
            cols = max(1, int(_sanitize_float(p_ev.props.get("cols", 2), 2)))
            rows = (len(child_ids) + cols - 1) // cols
            cell_w = max((2.0 * hw for hw, _ in extents), default=1.0)
            cell_h = max((2.0 * hh for _, hh in extents), default=1.0)
            total_w = cols * cell_w + gap * max(0, cols - 1)
            total_h = rows * cell_h + gap * max(0, rows - 1)
            if fit_mode == "safe" and (total_w > safe_w or total_h > safe_h):
                scale_f = min(safe_w / max(1e-6, total_w), safe_h / max(1e-6, total_h))
                for cid in child_ids:
                    eval_map[cid].scale_x *= scale_f
                    eval_map[cid].scale_y *= scale_f
                cell_w *= scale_f
                cell_h *= scale_f
                gap *= scale_f
                total_w = cols * cell_w + gap * max(0, cols - 1)
                total_h = rows * cell_h + gap * max(0, rows - 1)
            x0 = p_ev.pos_x - 0.5 * total_w
            y0 = p_ev.pos_y + 0.5 * total_h
            for idx, cid in enumerate(child_ids):
                r_i = idx // cols
                c_i = idx % cols
                eval_map[cid].pos_x = x0 + c_i * (cell_w + gap) + 0.5 * cell_w
                eval_map[cid].pos_y = y0 - r_i * (cell_h + gap) - 0.5 * cell_h


def _apply_relational_layout(eval_map: Dict[str, "EvaluatedEntity"], graph: CompiledGraph) -> None:
    """Resolve deterministic `slot=` and relational anchors (`below=`, `above=`, `right_of=`, `left_of=`)."""
    canvas = graph.canvas
    safe_l, safe_b, safe_r, safe_t = canvas.safe_area()

    # Pass 1: slot= positioning (top_left, top_center, top_right, mid_left, center, mid_right, bottom_left, bottom_center, bottom_right)
    for eid, ev in eval_map.items():
        slot = str(ev.props.get("slot", "")).strip().lower()
        if not slot:
            continue
        pad = _sanitize_float(ev.props.get("pad", 0.0), 0.0)
        hw, hh = _entity_half_extents_anc(ev, canvas)
        if slot == "center":
            ev.pos_x, ev.pos_y = 0.0, 0.0
        elif slot == "top_left":
            ev.pos_x, ev.pos_y = safe_l + pad + hw, safe_t - pad - hh
        elif slot == "top_center":
            ev.pos_x, ev.pos_y = 0.0, safe_t - pad - hh
        elif slot == "top_right":
            ev.pos_x, ev.pos_y = safe_r - pad - hw, safe_t - pad - hh
        elif slot == "mid_left":
            ev.pos_x, ev.pos_y = safe_l + pad + hw, 0.0
        elif slot == "mid_right":
            ev.pos_x, ev.pos_y = safe_r - pad - hw, 0.0
        elif slot == "bottom_left":
            ev.pos_x, ev.pos_y = safe_l + pad + hw, safe_b + pad + hh
        elif slot == "bottom_center":
            ev.pos_x, ev.pos_y = 0.0, safe_b + pad + hh
        elif slot == "bottom_right":
            ev.pos_x, ev.pos_y = safe_r - pad - hw, safe_b + pad + hh

    # Pass 2: Topological resolution of below=#id / above=#id / right_of=#id / left_of=#id
    rel_keys = ("below", "above", "right_of", "left_of")
    resolved: set = set()
    visiting: set = set()

    def _resolve_one(eid: str) -> None:
        if eid in resolved or eid in visiting:
            return
        visiting.add(eid)
        ev = eval_map[eid]
        gap = _sanitize_float(ev.props.get("gap", 24.0), 24.0)
        align = str(ev.props.get("align", "center")).strip().lower()
        hw, hh = _entity_half_extents_anc(ev, canvas)

        for rk in rel_keys:
            if rk not in ev.props:
                continue
            ref_id = str(ev.props[rk]).lstrip("#")
            if ref_id not in eval_map or ref_id == eid:
                continue
            _resolve_one(ref_id)
            ref_ev = eval_map[ref_id]
            rhw, rhh = _entity_half_extents_anc(ref_ev, canvas)
            if rk == "below":
                ev.pos_y = ref_ev.pos_y - rhh - gap - hh
                if align == "left":
                    ev.pos_x = (ref_ev.pos_x - rhw) + hw
                elif align == "right":
                    ev.pos_x = (ref_ev.pos_x + rhw) - hw
                else:
                    ev.pos_x = ref_ev.pos_x
            elif rk == "above":
                ev.pos_y = ref_ev.pos_y + rhh + gap + hh
                if align == "left":
                    ev.pos_x = (ref_ev.pos_x - rhw) + hw
                elif align == "right":
                    ev.pos_x = (ref_ev.pos_x + rhw) - hw
                else:
                    ev.pos_x = ref_ev.pos_x
            elif rk == "right_of":
                ev.pos_x = ref_ev.pos_x + rhw + gap + hw
                if align == "top":
                    ev.pos_y = (ref_ev.pos_y + rhh) - hh
                elif align == "bottom":
                    ev.pos_y = (ref_ev.pos_y - rhh) + hh
                else:
                    ev.pos_y = ref_ev.pos_y
            elif rk == "left_of":
                ev.pos_x = ref_ev.pos_x - rhw - gap - hw
                if align == "top":
                    ev.pos_y = (ref_ev.pos_y + rhh) - hh
                elif align == "bottom":
                    ev.pos_y = (ref_ev.pos_y - rhh) + hh
                else:
                    ev.pos_y = ref_ev.pos_y

        visiting.discard(eid)
        resolved.add(eid)

    for eid in list(eval_map.keys()):
        _resolve_one(eid)


@dataclass
class EvaluatedEntity:
    id: str
    kind: str
    z: float
    pos_x: float
    pos_y: float
    pos_z: float
    vel_x: float
    vel_y: float
    box_w: float
    box_h: float
    scale_x: float
    scale_y: float
    rot_deg: float
    opacity: float
    fill_lin: Tuple[float, float, float, float]
    props: Dict[str, Any]
    rot_x: float = 0.0
    rot_y: float = 0.0
    piv_x: float = 0.0
    piv_y: float = 0.0
    stagger_tracks: List[TrackDecl] = field(default_factory=list)


def _eval_color_tracks(
    base_rgba: Tuple[float, float, float, float],
    color_tracks: List[Tuple[float, float, Tuple[float, float, float, float], Tuple[float, float, float, float], CurveSpec, str]],
    t: float,
) -> Tuple[float, float, float, float]:
    """Evaluate animated color tracks in perceptual OkLab linear-light space."""
    cur = base_rgba
    for t0, t1, c0, c1, spec, loop_mode in sorted(color_tracks, key=lambda x: x[0]):
        if t < t0:
            continue
        j = eval_looped_curve(spec, t, t0, t1, 0.0, 1.0, loop_mode)
        u = max(0.0, min(1.0, j.p))
        cur = lerp_oklab(c0, c1, u)
    return cur


def _sample_audio_channel(audio_track: Any, channel: str, t: float) -> float:
    """Sample 240Hz AudioFeatureTrack envelope (bass, mid, high, rms, flux) at time t in O(1)."""
    if audio_track is None:
        return 0.0
    hz = float(getattr(audio_track, "sample_rate_hz", 240.0))
    idx = max(0, int(round(t * hz)))
    ch = channel.lower().strip()
    arr = None
    if ch in ("bass", "low", "kick", "sub"):
        arr = getattr(audio_track, "bass_energy", None)
    elif ch in ("flux", "onset", "high", "perc"):
        arr = getattr(audio_track, "onset_flux", None)
    else:
        arr = getattr(audio_track, "rms_energy", None)
    if arr is None or len(arr) == 0:
        return 0.0
    i = min(len(arr) - 1, idx)
    return float(arr[i])


def evaluate_entity_at(
    ent: EntityDecl,
    tracks: List[TrackDecl],
    curves: Dict[str, CurveSpec],
    t: float,
    audio_track: Any = None,
) -> EvaluatedEntity:
    """Evaluate an entity's exact transform, velocity jet, 3D rotation, pivot, color/box/blur tracks,
    posterize_fps, multiplicative log-space scale, wiggle, squash-stretch, audio modulation, and stagger tracks."""
    p = dict(ent.props)

    # Posterize Time (e.g. posterize_fps=12 for animated on twos/threes)
    pfps = _sanitize_float(p.get("posterize_fps", 0.0), 0.0)
    t_eval = (math.floor(t * pfps) / pfps) if pfps > 0.0 else t

    pos = p.get("pos", (0.0, 0.0))
    if isinstance(pos, (tuple, list)) and len(pos) >= 2:
        bx, by = _sanitize_float(pos[0]), _sanitize_float(pos[1])
        bz = _sanitize_float(pos[2]) if len(pos) >= 3 else 0.0
    else:
        bx, by, bz = 0.0, 0.0, 0.0

    piv = p.get("piv", (0.0, 0.0))
    if isinstance(piv, (tuple, list)) and len(piv) >= 2:
        piv_x, piv_y = _sanitize_float(piv[0]), _sanitize_float(piv[1])
    else:
        piv_x, piv_y = 0.0, 0.0

    box = p.get("box", (200.0, 100.0))
    if isinstance(box, (tuple, list)) and len(box) >= 2:
        bw, bh = max(1.0, _sanitize_float(box[0], 200.0)), max(1.0, _sanitize_float(box[1], 100.0))
    else:
        bw, bh = 200.0, 100.0

    base_scalars: Dict[str, float] = {
        "pos.x": bx,
        "pos.y": by,
        "pos.z": bz,
        "box.w": bw,
        "box.h": bh,
        "r": _sanitize_float(p.get("r", 0.0), 0.0),
        "blur": _sanitize_float(p.get("blur", 0.0), 0.0),
        "scale": _sanitize_float(p.get("scale")[0] if isinstance(p.get("scale"), (tuple, list)) and len(p.get("scale")) >= 2 else p.get("scale", 1.0), 1.0),
        "scale.x": _sanitize_float(p.get("scale.x", p.get("scale")[0] if isinstance(p.get("scale"), (tuple, list)) and len(p.get("scale")) >= 2 else p.get("scale", 1.0)), 1.0),
        "scale.y": _sanitize_float(p.get("scale.y", p.get("scale")[1] if isinstance(p.get("scale"), (tuple, list)) and len(p.get("scale")) >= 2 else p.get("scale", 1.0)), 1.0),
        "zoom": _sanitize_float(p.get("zoom", 1.0), 1.0),
        "rot": _sanitize_float(p.get("rot", p.get("rot.z", 0.0)), 0.0),
        "rot.x": _sanitize_float(p.get("rot.x", 0.0), 0.0),
        "rot.y": _sanitize_float(p.get("rot.y", 0.0), 0.0),
        "opacity": _sanitize_float(p.get("opacity", 1.0), 1.0),
        "t": _sanitize_float(p.get("t", 0.0), 0.0),
        "trim.end": _sanitize_float(p.get("trim.end", 1.0), 1.0),
        "trim.start": _sanitize_float(p.get("trim.start", 0.0), 0.0),
        "dash_offset": _sanitize_float(p.get("dash_offset", 0.0), 0.0),
        "path_offset": _sanitize_float(p.get("path_offset", 0.0), 0.0),
        "reveal": _sanitize_float(p.get("reveal", 1.0), 1.0),
        "tracking": _sanitize_float(p.get("tracking", 0.0), 0.0),
        "line_height": _sanitize_float(p.get("line_height", 1.25), 1.25),
        "start_deg": _sanitize_float(p.get("start_deg", 0.0), 0.0),
        "end_deg": _sanitize_float(p.get("end_deg", 360.0), 360.0),
        "radius": _sanitize_float(p.get("radius", 100.0), 100.0),
        "thickness": _sanitize_float(p.get("thickness", 0.0), 0.0),
        "stroke_w": _sanitize_float(p.get("stroke_w", 0.0), 0.0),
        "mask_feather": _sanitize_float(p.get("mask_feather", 0.0), 0.0),
        "mask_expand": _sanitize_float(p.get("mask_expand", 0.0), 0.0),
        "time_remap": _sanitize_float(p.get("time_remap", t_eval), t_eval),
        "value": _sanitize_float(p.get("value", 0.0), 0.0),
        "path_t": _sanitize_float(p.get("path_t", 0.0), 0.0),
        "target.x": _sanitize_float(p.get("target", (0.0, 0.0))[0] if isinstance(p.get("target"), tuple) else 0.0),
        "target.y": _sanitize_float(p.get("target", (0.0, 0.0))[1] if isinstance(p.get("target"), tuple) else 0.0),
        "yaw": _sanitize_float(p.get("yaw", 0.0), 0.0),
        "pitch": _sanitize_float(p.get("pitch", 0.0), 0.0),
        "roll": _sanitize_float(p.get("roll", 0.0), 0.0),
        "fov_y": _sanitize_float(p.get("fov_y", 45.24), 45.24),
        "ortho_gamma": _sanitize_float(p.get("ortho_gamma", 1.0), 1.0),
        "focus_dist": _sanitize_float(p.get("focus_dist", 1200.0), 1200.0),
        "aperture": _sanitize_float(p.get("aperture", 0.0), 0.0),
    }

    by_prop: Dict[str, List[Tuple[float, float, float, float, CurveSpec, str, str]]] = {}
    fill_color_tracks: List[Tuple[float, float, Tuple[float, float, float, float], Tuple[float, float, float, float], CurveSpec, str]] = []
    stroke_color_tracks: List[Tuple[float, float, Tuple[float, float, float, float], Tuple[float, float, float, float], CurveSpec, str]] = []
    audio_drivers: List[TrackDecl] = []
    stagger_tracks: List[TrackDecl] = []

    for tr in tracks:
        if tr.target_id != ent.id:
            continue
        if tr.op == "driver":
            if "audio" in tr.props:
                audio_drivers.append(tr)
            continue
        if (
            tr.prop.startswith("glyph.")
            or tr.prop.startswith("word.")
            or tr.prop.startswith("line.")
            or "stag" in tr.props
        ):
            stagger_tracks.append(tr)
            if tr.prop.startswith(("glyph.", "word.", "line.")):
                continue
        spec = curves.get(tr.curve_name, CURVE_PRESETS["snap"])
        loop_mode = str(tr.props.get("loop", ""))
        prop_norm = {
            "rot_x": "rot.x",
            "rot_y": "rot.y",
            "rot_z": "rot",
            "rot.z": "rot",
            "fov": "fov_y",
            "val": "value",
        }.get(tr.prop, tr.prop)

        if prop_norm in ("fill", "color", "stroke") and isinstance(tr.v_from, str) and isinstance(tr.v_to, str):
            try:
                c0 = parse_color(tr.v_from)
                c1 = parse_color(tr.v_to)
                if prop_norm == "stroke":
                    stroke_color_tracks.append((tr.t0, tr.t1, c0, c1, spec, loop_mode))
                else:
                    fill_color_tracks.append((tr.t0, tr.t1, c0, c1, spec, loop_mode))
                continue
            except ValueError:
                pass

        op_str = tr.op if tr.op in ("", "+", "*") else ("+" if tr.is_additive else "")
        pre_s = max(0.0, _sanitize_float(tr.props.get("pre_roll_sec", 0.0), 0.0))
        over_s = max(0.0, _sanitize_float(tr.props.get("overhang_sec", 0.0), 0.0))
        by_prop.setdefault(prop_norm, []).append(
            (
                tr.t0 - pre_s,
                tr.t1 + over_s,
                _sanitize_float(tr.v_from),
                _sanitize_float(tr.v_to),
                spec,
                op_str,
                loop_mode,
            )
        )

    use_exp_scale = p.get("exp_scale") in (True, "true", "True", 1) or ent.kind == "cam2d"
    jets: Dict[str, Jet] = {}
    for prop_name, base_v in base_scalars.items():
        if prop_name in by_prop:
            exp_flag = use_exp_scale and prop_name in ("scale", "scale.x", "scale.y", "zoom")
            jets[prop_name] = eval_tracks_v5(base_v, by_prop[prop_name], t_eval, exp_scale=exp_flag)
        else:
            jets[prop_name] = Jet(base_v, 0.0, 0.0)

    for prop_name, tr_list in by_prop.items():
        if prop_name not in jets:
            base_v = _sanitize_float(p.get(prop_name, 0.0), 0.0)
            jets[prop_name] = eval_tracks_v5(base_v, tr_list, t_eval)
            p[prop_name] = jets[prop_name].p

    # Apply continuous 240Hz audio-to-property drivers
    for drv in audio_drivers:
        src_ref = str(drv.props.get("audio", ""))
        ch = src_ref.split(".")[-1] if "." in src_ref else "rms"
        env = _sample_audio_channel(audio_track, ch, t_eval)
        gain = _sanitize_float(drv.props.get("gain", 0.2), 0.2)
        base_override = drv.props.get("base")
        pn = drv.prop
        cur_j = jets.get(pn, Jet(_sanitize_float(p.get(pn, 0.0), 0.0), 0.0, 0.0))
        b_val = _sanitize_float(base_override, cur_j.p) if base_override is not None else cur_j.p
        jets[pn] = Jet(b_val + gain * env, cur_j.v, cur_j.a)
        p[pn] = jets[pn].p

    px = jets["pos.x"].p
    py = jets["pos.y"].p
    pz = jets["pos.z"].p
    vx = jets["pos.x"].v
    vy = jets["pos.y"].v

    # True SO(3) Lie-group additive 3D rotation composition
    rot_x_deg = jets["rot.x"].p
    rot_y_deg = jets["rot.y"].p
    rot_z_deg = jets["rot"].p
    has_add_rot = any(
        any(item[5] == "+" for item in by_prop.get(k, ()))
        for k in ("rot.x", "rot.y", "rot")
    )
    if has_add_rot:
        base_rx = eval_tracks_v5(
            base_scalars["rot.x"], [it for it in by_prop.get("rot.x", ()) if it[5] != "+"], t_eval
        ).p
        base_ry = eval_tracks_v5(
            base_scalars["rot.y"], [it for it in by_prop.get("rot.y", ()) if it[5] != "+"], t_eval
        ).p
        base_rz = eval_tracks_v5(
            base_scalars["rot"], [it for it in by_prop.get("rot", ()) if it[5] != "+"], t_eval
        ).p
        deltas_deg: List[Tuple[float, float, float]] = []
        for it in by_prop.get("rot.x", ()):
            if it[5] == "+":
                deltas_deg.append((eval_tracks_v5(0.0, [it], t_eval).p, 0.0, 0.0))
        for it in by_prop.get("rot.y", ()):
            if it[5] == "+":
                deltas_deg.append((0.0, eval_tracks_v5(0.0, [it], t_eval).p, 0.0))
        for it in by_prop.get("rot", ()):
            if it[5] == "+":
                deltas_deg.append((0.0, 0.0, eval_tracks_v5(0.0, [it], t_eval).p))
        if deltas_deg:
            R_so3 = so3_compose_additive((base_rx, base_ry, base_rz), deltas_deg)
            lx, ly, lz = so3_log(R_so3)
            rot_x_deg = math.degrees(lx)
            rot_y_deg = math.degrees(ly)
            rot_z_deg = math.degrees(lz)
            p["_so3_composed"] = True

    # Centripetal Catmull-Rom 2D motion path
    if "motion_path" in p:
        raw_mp = p["motion_path"]
        mp_pts: List[Tuple[float, float]] = []
        if isinstance(raw_mp, (list, tuple)):
            if raw_mp and isinstance(raw_mp[0], (list, tuple)):
                for pt in raw_mp:
                    if len(pt) >= 2:
                        mp_pts.append((_sanitize_float(pt[0]), _sanitize_float(pt[1])))
            elif len(raw_mp) >= 4 and len(raw_mp) % 2 == 0:
                for i in range(0, len(raw_mp), 2):
                    mp_pts.append((_sanitize_float(raw_mp[i]), _sanitize_float(raw_mp[i + 1])))
        if len(mp_pts) >= 2:
            path_u = max(0.0, min(1.0, jets["path_t"].p))
            mpx, mpy, mvx, mvy = eval_catmull_rom_2d(mp_pts, path_u)
            px += mpx
            py += mpy
            vx += mvx * jets["path_t"].v
            vy += mvy * jets["path_t"].v
            if p.get("auto_orient") in (True, "true", "True", 1) and (mvx * mvx + mvy * mvy) > 1e-8:
                rot_z_deg += math.degrees(math.atan2(mvy, mvx))

    # Deterministic Philox C^2 wiggle
    if "wiggle" in p and isinstance(p["wiggle"], (tuple, list)) and len(p["wiggle"]) >= 2:
        w_freq = _sanitize_float(p["wiggle"][0], 2.0)
        w_amp = _sanitize_float(p["wiggle"][1], 10.0)
        w_seed = int(p["wiggle"][2]) if len(p["wiggle"]) >= 3 else (hash(ent.id) & 0xFFFF)
        wx = eval_wiggle_c2(t_eval, w_freq, w_amp, seed=w_seed)
        wy = eval_wiggle_c2(t_eval, w_freq, w_amp, seed=w_seed + 7919)
        px += wx.p
        py += wy.p
        vx += wx.v
        vy += wy.v

    # Follow-through secondary trailing offset
    if "follow_through" in p:
        lag = _sanitize_float(p["follow_through"], 0.0)
        px += eval_follow_through(vx, lag)
        py += eval_follow_through(vy, lag)

    sx = jets["scale.x"].p
    sy = jets["scale.y"].p
    if "scale" in by_prop or any(d.prop == "scale" for d in audio_drivers):
        sx = jets["scale"].p
        sy = jets["scale"].p

    if "squash_stretch" in p:
        ss_str = _sanitize_float(p["squash_stretch"], 0.0)
        if ss_str > 0.0:
            ssx, ssy, _ = compute_squash_stretch(vx, vy, strength=ss_str)
            if abs(vx) >= abs(vy):
                sx *= ssx
                sy *= ssy
            else:
                sx *= ssy
                sy *= ssx

    # Store all evaluated v5 dynamic properties into p
    for dyn_k in (
        "t", "trim.start", "trim.end", "reveal", "value", "r", "blur",
        "dash_offset", "path_offset", "tracking", "line_height",
        "start_deg", "end_deg", "radius", "thickness", "stroke_w",
        "mask_feather", "mask_expand", "zoom",
        "yaw", "pitch", "roll", "fov_y", "ortho_gamma", "focus_dist", "aperture",
    ):
        p[dyn_k] = jets[dyn_k].p
    if "time_remap" in by_prop:
        p["time_remap"] = jets["time_remap"].p
        p["_time_remap_vel"] = jets["time_remap"].v
    if ent.kind == "rig.ik2" or isinstance(ent.props.get("target"), (tuple, list)):
        p["target"] = (jets["target.x"].p, jets["target.y"].p)

    # Color evaluation (OkLab linear interpolation!)
    fill_str = str(p.get("fill", p.get("color", "#F8FAFC")))
    if fill_str.strip().lower() in ("none", "transparent"):
        fill_lin = (0.0, 0.0, 0.0, 0.0)
    else:
        try:
            fill_lin = parse_color(fill_str)
        except ValueError:
            fill_lin = (0.95, 0.96, 0.98, 1.0)
    if fill_color_tracks:
        fill_lin = _eval_color_tracks(fill_lin, fill_color_tracks, t_eval)

    if stroke_color_tracks:
        try:
            st_base = parse_color(str(p.get("stroke", "#FFFFFF")))
        except ValueError:
            st_base = (1.0, 1.0, 1.0, 1.0)
        p["_stroke_lin"] = _eval_color_tracks(st_base, stroke_color_tracks, t_eval)

    p["_rot_vel"] = jets["rot"].v
    p["_scale_vel"] = jets["scale"].v if "scale" in by_prop else 0.5 * (jets["scale.x"].v + jets["scale.y"].v)
    p["_t_eval"] = t_eval
    if "waypoints_t" in jets:
        p["_waypoints_t_vel"] = jets["waypoints_t"].v
    if "pin_u" in jets:
        p["_pin_u_vel"] = jets["pin_u"].v

    # v5.2 Multi-Waypoint Centripetal Catmull-Rom Exploration Path
    if "waypoints" in p and p["waypoints"]:
        wp_pts = _parse_waypoints_list(p["waypoints"])
        if len(wp_pts) >= 2:
            wt = max(0.0, min(1.0, _sanitize_float(p.get("waypoints_t", 0.0), 0.0)))
            wt_v = _sanitize_float(p.get("_waypoints_t_vel", 0.0), 0.0)
            wx, wy, wz, wtx, wty, wlen = _eval_waypoints_arc(wp_pts, wt)
            px = wx
            py = wy
            if wz is not None:
                pz = wz
            vx = wtx * wlen * wt_v
            vy = wty * wlen * wt_v
            if p.get("waypoints_orient") in (True, "true", "True", 1):
                rot_z_deg += math.degrees(math.atan2(wty, wtx))

    # v9.0 AbsentMotion Move/Transform Procedural Stack (Simpson Phase-Continuous)
    tq_fps = _sanitize_float(p.get("time_quant_fps", p.get("posterize_fps", 0.0)), 0.0)
    t_mod = eval_time_quant(t_eval, target_fps=tq_fps) if tq_fps > 0.0 else t_eval
    _mm = apply_move_modifiers_dict(p, t_mod)
    mdx = float(_mm.get("dx", 0.0))
    mdy = float(_mm.get("dy", 0.0))
    mdz = float(_mm.get("dz", 0.0))
    mdrot = float(_mm.get("drot", 0.0))
    msx = float(_mm.get("sx", 1.0))
    msy = float(_mm.get("sy", 1.0))
    if mdx != 0.0 or mdy != 0.0 or mdz != 0.0 or mdrot != 0.0 or msx != 1.0 or msy != 1.0:
        px += mdx
        py += mdy
        pz += mdz
        rot_z_deg += mdrot
        sx *= msx
        sy *= msy
        # Finite-difference modifier velocity for downstream motion blur
        _dt_m = 1e-3
        _mm2 = apply_move_modifiers_dict(p, t_mod + _dt_m)
        vx += (float(_mm2.get("dx", 0.0)) - mdx) / _dt_m
        vy += (float(_mm2.get("dy", 0.0)) - mdy) / _dt_m
        p["_rot_vel"] = _sanitize_float(p.get("_rot_vel", 0.0), 0.0) + (float(_mm2.get("drot", 0.0)) - mdrot) / _dt_m

    return EvaluatedEntity(
        id=ent.id,
        kind=ent.kind,
        z=_sanitize_float(p.get("z", 0.0), 0.0),
        pos_x=px,
        pos_y=py,
        pos_z=pz,
        vel_x=vx,
        vel_y=vy,
        box_w=max(1.0, jets["box.w"].p),
        box_h=max(1.0, jets["box.h"].p),
        scale_x=max(1e-4, sx),
        scale_y=max(1e-4, sy),
        rot_deg=rot_z_deg,
        opacity=max(0.0, min(1.0, jets["opacity"].p)),
        fill_lin=fill_lin,
        props=p,
        rot_x=rot_x_deg,
        rot_y=rot_y_deg,
        piv_x=piv_x,
        piv_y=piv_y,
        stagger_tracks=stagger_tracks,
    )


def _mat3_trs(px: float, py: float, rot_deg: float, sx: float, sy: float, piv_x: float, piv_y: float) -> Tuple[float, ...]:
    """2D homogeneous 3x3 affine matrix T(pos) * R(rot) * S(scale) * T(-piv) returned as 6-tuple (a, b, tx, c, d, ty)."""
    rad = math.radians(rot_deg)
    ca = math.cos(rad)
    sa = math.sin(rad)
    a = ca * sx
    b = -sa * sy
    c = sa * sx
    d = ca * sy
    tx = px - (a * piv_x + b * piv_y)
    ty = py - (c * piv_x + d * piv_y)
    return (a, b, tx, c, d, ty)


def _mat3_mul(m1: Tuple[float, ...], m2: Tuple[float, ...]) -> Tuple[float, ...]:
    a1, b1, tx1, c1, d1, ty1 = m1
    a2, b2, tx2, c2, d2, ty2 = m2
    return (
        a1 * a2 + b1 * c2,
        a1 * b2 + b1 * d2,
        a1 * tx2 + b1 * ty2 + tx1,
        c1 * a2 + d1 * c2,
        c1 * b2 + d1 * d2,
        c1 * tx2 + d1 * ty2 + ty1,
    )



def _parse_waypoints_list(raw: Any) -> List[Tuple[float, float, Optional[float]]]:
    """Parse waypoints from list of tuples/lists or semicolon-separated string 'x0,y0; x1,y1; ...'."""
    pts: List[Tuple[float, float, Optional[float]]] = []
    if isinstance(raw, str):
        for seg in raw.split(";"):
            seg = seg.strip().strip("()[]")
            if not seg:
                continue
            parts = [c.strip() for c in seg.split(",") if c.strip()]
            if len(parts) >= 2:
                try:
                    x = float(parts[0])
                    y = float(parts[1])
                    z = float(parts[2]) if len(parts) >= 3 else None
                    pts.append((x, y, z))
                except ValueError:
                    continue
        return pts
    if isinstance(raw, (list, tuple)):
        for item in raw:
            if isinstance(item, (list, tuple)) and len(item) >= 2:
                x = _sanitize_float(item[0], 0.0)
                y = _sanitize_float(item[1], 0.0)
                z = _sanitize_float(item[2], 0.0) if len(item) >= 3 else None
                pts.append((x, y, z))
    return pts


def _catmull_rom_centripetal_seg(
    p0: Tuple[float, float, float],
    p1: Tuple[float, float, float],
    p2: Tuple[float, float, float],
    p3: Tuple[float, float, float],
    u: float,
) -> Tuple[float, float, float]:
    """Evaluate 3D centripetal Catmull-Rom spline (alpha=0.5) on segment p1..p2 at u in [0,1]."""
    def _dist_a(a: Tuple[float, float, float], b: Tuple[float, float, float]) -> float:
        d = math.sqrt((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2 + (b[2] - a[2]) ** 2)
        return max(1e-4, d ** 0.5)

    t0 = 0.0
    t1 = t0 + _dist_a(p0, p1)
    t2 = t1 + _dist_a(p1, p2)
    t3 = t2 + _dist_a(p2, p3)
    t = t1 + max(0.0, min(1.0, u)) * (t2 - t1)

    def _lerp(a: Tuple[float, float, float], b: Tuple[float, float, float], ta: float, tb: float) -> Tuple[float, float, float]:
        denom = max(1e-6, tb - ta)
        w1 = (tb - t) / denom
        w2 = (t - ta) / denom
        return (a[0] * w1 + b[0] * w2, a[1] * w1 + b[1] * w2, a[2] * w1 + b[2] * w2)

    a1 = _lerp(p0, p1, t0, t1)
    a2 = _lerp(p1, p2, t1, t2)
    a3 = _lerp(p2, p3, t2, t3)
    b1 = _lerp(a1, a2, t0, t2)
    b2 = _lerp(a2, a3, t1, t3)
    return _lerp(b1, b2, t1, t2)


def _eval_waypoints_arc(
    pts: List[Tuple[float, float, Optional[float]]],
    u_arc: float,
    samples_per_seg: int = 24,
) -> Tuple[float, float, Optional[float], float, float, float]:
    """Evaluate arc-length parameterized Centripetal Catmull-Rom path through waypoints.
    Returns (x, y, z_or_None, unit_tx, unit_ty, total_arc_len)."""
    has_z = any(p[2] is not None for p in pts)
    p3 = [(p[0], p[1], p[2] if p[2] is not None else 0.0) for p in pts]
    n = len(p3)
    if n == 1:
        return (p3[0][0], p3[0][1], p3[0][2] if has_z else None, 1.0, 0.0, 0.0)

    p_start = (2.0 * p3[0][0] - p3[1][0], 2.0 * p3[0][1] - p3[1][1], 2.0 * p3[0][2] - p3[1][2])
    p_end = (2.0 * p3[-1][0] - p3[-2][0], 2.0 * p3[-1][1] - p3[-2][1], 2.0 * p3[-1][2] - p3[-2][2])
    padded = [p_start] + p3 + [p_end]

    poly: List[Tuple[float, float, float]] = [p3[0]]
    for seg_i in range(n - 1):
        q0, q1, q2, q3 = padded[seg_i], padded[seg_i + 1], padded[seg_i + 2], padded[seg_i + 3]
        for s in range(1, samples_per_seg + 1):
            poly.append(_catmull_rom_centripetal_seg(q0, q1, q2, q3, s / float(samples_per_seg)))

    cum = [0.0]
    for i in range(1, len(poly)):
        dx = poly[i][0] - poly[i - 1][0]
        dy = poly[i][1] - poly[i - 1][1]
        dz = poly[i][2] - poly[i - 1][2]
        cum.append(cum[-1] + math.sqrt(dx * dx + dy * dy + dz * dz))
    total_len = cum[-1]
    if total_len < 1e-6:
        return (p3[0][0], p3[0][1], p3[0][2] if has_z else None, 1.0, 0.0, 0.0)

    target_d = max(0.0, min(1.0, u_arc)) * total_len
    lo, hi = 0, len(cum) - 1
    while lo < hi - 1:
        mid = (lo + hi) // 2
        if cum[mid] <= target_d:
            lo = mid
        else:
            hi = mid
    seg_len = max(1e-6, cum[hi] - cum[lo])
    frac = (target_d - cum[lo]) / seg_len
    a, b = poly[lo], poly[hi]
    x = a[0] + (b[0] - a[0]) * frac
    y = a[1] + (b[1] - a[1]) * frac
    z = (a[2] + (b[2] - a[2]) * frac) if has_z else None
    tx_raw = b[0] - a[0]
    ty_raw = b[1] - a[1]
    tnorm = max(1e-6, math.hypot(tx_raw, ty_raw))
    return (x, y, z, tx_raw / tnorm, ty_raw / tnorm, total_len)


def _sample_entity_local_curve(target_ev: EvaluatedEntity) -> List[Tuple[float, float]]:
    """Return local-space polyline [(x, y), ...] for geometric path pinning."""
    kind = target_ev.kind
    p = target_ev.props
    if kind == "path":
        d_str = str(p.get("d", ""))
        if not d_str:
            return []
        from .geometry import parse_svg_path
        sps = parse_svg_path(d_str)
        if not sps:
            return []
        sp = sps[0]
        pts: List[Tuple[float, float]] = []
        steps = 24
        for seg in sp.cubics:
            for k in range(steps + 1):
                if k == 0 and pts:
                    continue
                t = k / float(steps)
                mt = 1.0 - t
                p0, p1, p2, p3 = seg[0], seg[1], seg[2], seg[3]
                x = (mt**3) * p0[0] + 3 * (mt**2) * t * p1[0] + 3 * mt * (t**2) * p2[0] + (t**3) * p3[0]
                y = (mt**3) * p0[1] + 3 * (mt**2) * t * p1[1] + 3 * mt * (t**2) * p2[1] + (t**3) * p3[1]
                pts.append((float(x), float(y)))
        return pts
    if kind == "line":
        x1 = _sanitize_float(p.get("x1", -target_ev.box_w * 0.5))
        y1 = _sanitize_float(p.get("y1", 0.0))
        x2 = _sanitize_float(p.get("x2", target_ev.box_w * 0.5))
        y2 = _sanitize_float(p.get("y2", 0.0))
        return [(x1, y1), (x2, y2)]
    if kind in ("arc", "ring", "circle", "ellipse", "rect", "poly", "star", "capsule"):
        from .vector_engine import (
            make_arc_poly, make_capsule_poly, make_circle_poly, make_ellipse_poly,
            make_poly_regular, make_rect_poly, make_star_poly,
        )
        if kind in ("arc", "ring"):
            r = _sanitize_float(p.get("radius", p.get("r", target_ev.box_w * 0.5)), 120.0)
            sd = _sanitize_float(p.get("start_deg", 0.0), 0.0)
            ed = _sanitize_float(p.get("end_deg", 360.0 if kind == "ring" else 270.0), 270.0)
            arr = make_arc_poly(r, sd, ed, closed=(kind == "ring"))
        elif kind == "circle":
            arr = make_circle_poly(_sanitize_float(p.get("radius", p.get("r", target_ev.box_w * 0.5)), 100.0))
        elif kind == "ellipse":
            arr = make_ellipse_poly(target_ev.box_w * 0.5, target_ev.box_h * 0.5)
        elif kind == "rect":
            arr = make_rect_poly(target_ev.box_w, target_ev.box_h, _sanitize_float(p.get("r", 0.0), 0.0))
        elif kind == "poly":
            arr = make_poly_regular(int(p.get("sides", 6)), _sanitize_float(p.get("radius", target_ev.box_w * 0.5), 100.0))
        elif kind == "star":
            arr = make_star_poly(
                int(p.get("points", 5)),
                _sanitize_float(p.get("outer_r", target_ev.box_w * 0.5), 100.0),
                _sanitize_float(p.get("inner_r", target_ev.box_w * 0.22), 45.0),
            )
        else:
            arr = make_capsule_poly(target_ev.box_w, target_ev.box_h)
        if arr is not None and len(arr) >= 2:
            return [(float(pt[0]), float(pt[1])) for pt in arr]
    return []


def _eval_polyline_at_u(pts: List[Tuple[float, float]], u: float) -> Tuple[float, float, float, float, float]:
    """Return (x, y, unit_tx, unit_ty, total_len) at arc-length fraction u in [0, 1]."""
    cum = [0.0]
    for i in range(1, len(pts)):
        cum.append(cum[-1] + math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]))
    total_len = cum[-1]
    if total_len < 1e-6:
        return (pts[0][0], pts[0][1], 1.0, 0.0, 0.0)
    target_d = max(0.0, min(1.0, u)) * total_len
    lo, hi = 0, len(cum) - 1
    while lo < hi - 1:
        mid = (lo + hi) // 2
        if cum[mid] <= target_d:
            lo = mid
        else:
            hi = mid
    seg_len = max(1e-6, cum[hi] - cum[lo])
    frac = (target_d - cum[lo]) / seg_len
    ax, ay = pts[lo]
    bx, by = pts[hi]
    x = ax + (bx - ax) * frac
    y = ay + (by - ay) * frac
    tx = (bx - ax) / seg_len
    ty = (by - ay) / seg_len
    return (x, y, tx, ty, total_len)


def _apply_path_pinning(eval_map: Dict[str, EvaluatedEntity]) -> None:
    """Resolve geometric path-pinning constraints (`pin=#path_id@0.35` or `pin=#path_id pin_u=0.35`)."""
    dt_eps = 1e-4
    for eid, ev in eval_map.items():
        pin_raw = ev.props.get("pin")
        if not pin_raw:
            continue
        pin_s = str(pin_raw).strip()
        if "@" in pin_s:
            tgt_part, u_part = pin_s.split("@", 1)
            target_id = tgt_part.strip().lstrip("#")
            try:
                u_default = float(u_part.strip())
            except ValueError:
                u_default = 0.5
        else:
            target_id = pin_s.lstrip("#")
            u_default = 0.5
        if not target_id or target_id not in eval_map or target_id == eid:
            continue
        target_ev = eval_map[target_id]
        pts = _sample_entity_local_curve(target_ev)
        if len(pts) < 2:
            continue
        u_val = _sanitize_float(ev.props.get("pin_u", u_default), u_default)
        u_vel = _sanitize_float(ev.props.get("_pin_u_vel", 0.0), 0.0)
        lx, ly, ltx, lty, _total_len = _eval_polyline_at_u(pts, u_val)

        m = _mat3_trs(
            target_ev.pos_x, target_ev.pos_y, target_ev.rot_deg,
            target_ev.scale_x, target_ev.scale_y, target_ev.piv_x, target_ev.piv_y,
        )
        wx = m[0] * lx + m[1] * ly + m[2]
        wy = m[3] * lx + m[4] * ly + m[5]
        wtx_raw = m[0] * ltx + m[1] * lty
        wty_raw = m[3] * ltx + m[4] * lty
        wnorm = max(1e-6, math.hypot(wtx_raw, wty_raw))
        wtx, wty = wtx_raw / wnorm, wty_raw / wnorm

        ox, oy = 0.0, 0.0
        pin_off = ev.props.get("pin_offset")
        if isinstance(pin_off, (tuple, list)) and len(pin_off) >= 2:
            ox = _sanitize_float(pin_off[0], 0.0)
            oy = _sanitize_float(pin_off[1], 0.0)
        pin_inset = _sanitize_float(ev.props.get("pin_inset", 0.0), 0.0)
        pin_angle = _sanitize_float(ev.props.get("pin_angle", 0.0), 0.0)
        if abs(pin_inset) > 1e-6:
            # AbsentMotion FollowPath normal offset: out = {tangent.y, -tangent.x}
            wx += wty * pin_inset
            wy -= wtx * pin_inset
        orient = ev.props.get("pin_orient") in (True, "true", "True", 1)
        _ang1 = math.degrees(math.atan2(wty, wtx))
        if orient:
            wx += ox * wtx - oy * wty
            wy += ox * wty + oy * wtx
            ev.rot_deg += _ang1 + pin_angle
        else:
            wx += ox
            wy += oy

        trv = _sanitize_float(target_ev.props.get("_rot_vel", 0.0), 0.0)
        tsv = _sanitize_float(target_ev.props.get("_scale_vel", 0.0), 0.0)
        m_dt = _mat3_trs(
            target_ev.pos_x + target_ev.vel_x * dt_eps,
            target_ev.pos_y + target_ev.vel_y * dt_eps,
            target_ev.rot_deg + trv * dt_eps,
            max(1e-4, target_ev.scale_x + tsv * dt_eps),
            max(1e-4, target_ev.scale_y + tsv * dt_eps),
            target_ev.piv_x,
            target_ev.piv_y,
        )
        lx2, ly2, ltx2, lty2, _ = _eval_polyline_at_u(pts, max(0.0, min(1.0, u_val + u_vel * dt_eps)))
        wx2 = m_dt[0] * lx2 + m_dt[1] * ly2 + m_dt[2]
        wy2 = m_dt[3] * lx2 + m_dt[4] * ly2 + m_dt[5]
        wtx2 = m_dt[0] * ltx2 + m_dt[1] * lty2
        wty2 = m_dt[3] * ltx2 + m_dt[4] * lty2
        if orient:
            if abs(u_vel) > 1e-6:
                _du = 0.02
                _ua = max(0.0, u_val - _du)
                _ub = min(1.0, u_val + _du)
                _dspan = max(1e-5, _ub - _ua)
                _, _, _ltxa, _ltya, _ = _eval_polyline_at_u(pts, _ua)
                _, _, _ltxb, _ltyb, _ = _eval_polyline_at_u(pts, _ub)
                _wtxa = m_dt[0] * _ltxa + m_dt[1] * _ltya
                _wtya = m_dt[3] * _ltxa + m_dt[4] * _ltya
                _wtxb = m_dt[0] * _ltxb + m_dt[1] * _ltyb
                _wtyb = m_dt[3] * _ltxb + m_dt[4] * _ltyb
                _anga = math.degrees(math.atan2(_wtya, _wtxa))
                _angb = math.degrees(math.atan2(_wtyb, _wtxb))
                _dang_u = (_angb - _anga + 180.0) % 360.0 - 180.0
                _rot_rate = (_dang_u / _dspan) * u_vel + trv
            else:
                _ang2 = math.degrees(math.atan2(wty2, wtx2))
                _dang = (_ang2 - _ang1 + 180.0) % 360.0 - 180.0
                _rot_rate = _dang / dt_eps
            ev.props["_rot_vel"] = _sanitize_float(ev.props.get("_rot_vel", 0.0), 0.0) + _rot_rate
        ev.pos_x = wx
        ev.pos_y = wy
        ev.vel_x = (wx2 - wx) / dt_eps
        ev.vel_y = (wy2 - wy) / dt_eps
        ev.props["_pinned_to"] = target_id
        ev.props["_pin_u_resolved"] = u_val


def _apply_parent_hierarchy(eval_map: Dict[str, EvaluatedEntity], dt_eps: float = 1.0 / 240.0) -> None:
    """Resolve recursive parent=#id homogeneous transforms + world-space velocity propagation in place."""
    world_mats: Dict[str, Tuple[float, ...]] = {}
    world_mats_dt: Dict[str, Tuple[float, ...]] = {}
    world_z_off: Dict[str, float] = {}
    world_op: Dict[str, float] = {}
    world_rot: Dict[str, float] = {}
    world_scale: Dict[str, Tuple[float, float]] = {}

    def _resolve(eid: str) -> None:
        if eid in world_mats:
            return
        ev = eval_map[eid]
        m_loc = _mat3_trs(ev.pos_x, ev.pos_y, ev.rot_deg, ev.scale_x, ev.scale_y, ev.piv_x, ev.piv_y)
        # Forward Jet step for analytical world-space velocity propagation
        rv = float(ev.props.get("_rot_vel", 0.0))
        sv = float(ev.props.get("_scale_vel", 0.0))
        m_loc_dt = _mat3_trs(
            ev.pos_x + ev.vel_x * dt_eps,
            ev.pos_y + ev.vel_y * dt_eps,
            ev.rot_deg + rv * dt_eps,
            max(1e-4, ev.scale_x + sv * dt_eps),
            max(1e-4, ev.scale_y + sv * dt_eps),
            ev.piv_x,
            ev.piv_y,
        )
        parent_id = str(ev.props.get("parent", "")).lstrip("#")
        if parent_id and parent_id in eval_map:
            _resolve(parent_id)
            pm = world_mats[parent_id]
            pm_dt = world_mats_dt[parent_id]
            wm = _mat3_mul(pm, m_loc)
            wm_dt = _mat3_mul(pm_dt, m_loc_dt)
            world_mats[eid] = wm
            world_mats_dt[eid] = wm_dt
            world_z_off[eid] = world_z_off[parent_id] + ev.pos_z
            inh_op = ev.props.get("inherit_opacity", True) not in (False, "false", "False", 0)
            world_op[eid] = (world_op[parent_id] * ev.opacity) if inh_op else ev.opacity
            world_rot[eid] = world_rot[parent_id] + ev.rot_deg
            psx, psy = world_scale[parent_id]
            world_scale[eid] = (psx * ev.scale_x, psy * ev.scale_y)
        else:
            world_mats[eid] = m_loc
            world_mats_dt[eid] = m_loc_dt
            world_z_off[eid] = ev.pos_z
            world_op[eid] = ev.opacity
            world_rot[eid] = ev.rot_deg
            world_scale[eid] = (ev.scale_x, ev.scale_y)

    for eid in list(eval_map.keys()):
        _resolve(eid)

    for eid, ev in eval_map.items():
        parent_id = str(ev.props.get("parent", "")).lstrip("#")
        if parent_id and parent_id in eval_map:
            wm = world_mats[eid]
            wm_dt = world_mats_dt[eid]
            # Origin (0,0) in local coords maps to (tx, ty) in world coords
            wx, wy = wm[2], wm[5]
            wx_dt, wy_dt = wm_dt[2], wm_dt[5]
            ev.pos_x = wx
            ev.pos_y = wy
            ev.pos_z = world_z_off[eid]
            ev.vel_x = (wx_dt - wx) / dt_eps
            ev.vel_y = (wy_dt - wy) / dt_eps
            ev.rot_deg = world_rot[eid]
            ev.scale_x, ev.scale_y = world_scale[eid]
            ev.opacity = max(0.0, min(1.0, world_op[eid]))
            ev.piv_x = 0.0
            ev.piv_y = 0.0
            ev.props["_parent_id"] = parent_id


def evaluate_camera_at(graph: CompiledGraph, scene_id: str, t: float, audio_track: Any = None) -> Optional[Camera3D]:
    """Return active Camera3D for the scene (with optional parent=#null and LookAt target=#id/(x,y,z))."""
    chunk = graph.chunks.get(scene_id)
    if chunk is None:
        return None
    prog = graph.program
    scene_tracks = [prog.tracks[i] for i in chunk.track_indices]
    if "__global__" in graph.chunks:
        scene_tracks = scene_tracks + [prog.tracks[i] for i in graph.chunks["__global__"].track_indices]

    cam_ent: Optional[EntityDecl] = None
    for eid in chunk.entity_ids:
        ent = prog.entities[eid]
        if ent.kind == "cam3d":
            cam_ent = ent
            break
    if cam_ent is None:
        return None

    # Evaluate all entities needed for parent/target resolution
    eval_map: Dict[str, EvaluatedEntity] = {}
    for eid in chunk.entity_ids:
        ent = prog.entities[eid]
        if ent.kind in ("data", "audio.src", "audio.bus"):
            continue
        eval_map[eid] = evaluate_entity_at(ent, scene_tracks, prog.curves, t, audio_track=audio_track)
    _apply_parent_hierarchy(eval_map)
    _apply_path_pinning(eval_map)
    ev = eval_map[cam_ent.id]

    pos_z = ev.pos_z if abs(ev.pos_z) > 1e-3 else 1200.0
    yaw = float(ev.props.get("yaw", 0.0))
    pitch = float(ev.props.get("pitch", 0.0))
    roll = float(ev.props.get("roll", ev.rot_deg))

    # LookAt Point-of-Interest target=#id or target=(tx, ty, tz)
    tgt = cam_ent.props.get("target")
    if tgt is not None:
        tx, ty, tz = 0.0, 0.0, 0.0
        has_tgt = False
        if isinstance(tgt, str) and tgt.lstrip("#") in eval_map:
            te = eval_map[tgt.lstrip("#")]
            tx, ty, tz = te.pos_x, te.pos_y, te.pos_z
            has_tgt = True
        elif isinstance(tgt, (tuple, list)) and len(tgt) >= 2:
            tx = _sanitize_float(tgt[0])
            ty = _sanitize_float(tgt[1])
            tz = _sanitize_float(tgt[2]) if len(tgt) >= 3 else 0.0
            has_tgt = True
        if has_tgt:
            dx = tx - ev.pos_x
            dy = ty - ev.pos_y
            dz = pos_z - tz  # camera looks along -Z
            if abs(dz) > 1e-5 or abs(dx) > 1e-5 or abs(dy) > 1e-5:
                yaw = math.degrees(math.atan2(dx, max(1e-5, dz)))
                horiz = math.hypot(dx, max(1e-5, dz))
                pitch = math.degrees(math.atan2(dy, max(1e-5, horiz)))

    return Camera3D(
        pos_x=ev.pos_x,
        pos_y=ev.pos_y,
        pos_z=pos_z,
        yaw_deg=yaw,
        pitch_deg=pitch,
        roll_deg=roll,
        fov_y_deg=float(ev.props.get("fov_y", 45.24)),
        focus_dist=float(ev.props.get("focus_dist", 1200.0)),
        aperture_fstop=float(ev.props.get("aperture", 0.0)),
        ortho_gamma=float(ev.props.get("ortho_gamma", 1.0)),
    )


def evaluate_cam2d_at(graph: CompiledGraph, scene_id: str, t: float, audio_track: Any = None) -> Optional[EvaluatedEntity]:
    """Return active 2D orthographic camera (`cam2d`) for the scene if declared, else None."""
    chunk = graph.chunks.get(scene_id)
    if chunk is None:
        return None
    prog = graph.program
    scene_tracks = [prog.tracks[i] for i in chunk.track_indices]
    has_cam2d = any(prog.entities[eid].kind == "cam2d" for eid in chunk.entity_ids)
    if not has_cam2d:
        return None
    eval_map: Dict[str, EvaluatedEntity] = {}
    for eid in chunk.entity_ids:
        ent = prog.entities[eid]
        if ent.kind in ("data", "audio.src", "audio.bus", "cam3d"):
            continue
        eval_map[eid] = evaluate_entity_at(ent, scene_tracks, prog.curves, t, audio_track=audio_track)
    _apply_parent_hierarchy(eval_map)
    _apply_path_pinning(eval_map)
    for eid in chunk.entity_ids:
        if prog.entities[eid].kind == "cam2d":
            return eval_map[eid]
    return None


def evaluate_scene_frame(
    graph: CompiledGraph,
    t: float,
    scene_id: Optional[str] = None,
    audio_track: Any = None,
    include_global: bool = True,
) -> Tuple[str, List[EvaluatedEntity]]:
    """Evaluate all entities in the active scene (+ optional !global layers), resolving
    follow= drivers and recursive parent=#id transform/velocity chains."""
    if scene_id is None:
        scene_id, _ = graph.scene_at(t)
    chunk = graph.chunks.get(scene_id)
    if chunk is None:
        return (scene_id, [])

    prog = graph.program
    scene_tracks = [prog.tracks[i] for i in chunk.track_indices]
    ent_ids = list(chunk.entity_ids)

    if include_global and scene_id != "__global__" and scene_id not in prog.comps and "__global__" in graph.chunks:
        gchunk = graph.chunks["__global__"]
        scene_tracks = scene_tracks + [prog.tracks[i] for i in gchunk.track_indices]
        ent_ids = ent_ids + list(gchunk.entity_ids)

    eval_map: Dict[str, EvaluatedEntity] = {}
    for eid in ent_ids:
        ent = prog.entities[eid]
        if ent.kind in ("data", "audio.src", "audio.bus", "cam3d", "cam2d"):
            continue
        # Hard lifespan culling for explicit span=/in=/out= (or clip=true parent bounds)
        if eid in graph.explicit_lifespan_ids:
            ls_in, ls_out = graph.resolved_lifespans.get(eid, (0.0, float("inf")))
            if t < ls_in - 1e-6 or t > ls_out + 1e-6:
                continue
        eval_map[eid] = evaluate_entity_at(ent, scene_tracks, prog.curves, t, audio_track=audio_track)

    # Resolve follow=#target.prop lag=60ms drivers in O(1)
    for tr in scene_tracks:
        if tr.op != "driver" or "follow" not in tr.props:
            continue
        if tr.target_id not in eval_map:
            continue
        f_ref = str(tr.props["follow"]).lstrip("#")
        if "." not in f_ref:
            continue
        src_id, src_prop = f_ref.split(".", 1)
        if src_id not in prog.entities or src_id == tr.target_id:
            continue
        lag = _sanitize_float(tr.props.get("lag", 0.0), 0.0)
        mult = _sanitize_float(tr.props.get("mult", 1.0), 1.0)
        offset = _sanitize_float(tr.props.get("offset", 0.0), 0.0)
        t_src = max(0.0, t - lag)
        src_ev = evaluate_entity_at(prog.entities[src_id], scene_tracks, prog.curves, t_src, audio_track=audio_track)
        prop_map = {
            "pos.x": src_ev.pos_x,
            "pos.y": src_ev.pos_y,
            "pos.z": src_ev.pos_z,
            "scale.x": src_ev.scale_x,
            "scale.y": src_ev.scale_y,
            "scale": src_ev.scale_x,
            "rot": src_ev.rot_deg,
            "opacity": src_ev.opacity,
        }
        val = prop_map.get(src_prop, _sanitize_float(src_ev.props.get(src_prop, 0.0), 0.0)) * mult + offset
        dst_ev = eval_map[tr.target_id]
        if tr.prop == "pos.x":
            dst_ev.pos_x = val
        elif tr.prop == "pos.y":
            dst_ev.pos_y = val
        elif tr.prop == "pos.z":
            dst_ev.pos_z = val
        elif tr.prop == "scale":
            dst_ev.scale_x = max(1e-4, val)
            dst_ev.scale_y = max(1e-4, val)
        elif tr.prop == "scale.x":
            dst_ev.scale_x = max(1e-4, val)
        elif tr.prop == "scale.y":
            dst_ev.scale_y = max(1e-4, val)
        elif tr.prop in ("rot", "rot.z"):
            dst_ev.rot_deg = val
        elif tr.prop == "opacity":
            dst_ev.opacity = max(0.0, min(1.0, val))
        else:
            dst_ev.props[tr.prop] = val

    # Resolve recursive parent=#id homogeneous matrix & velocity chains
    _apply_parent_hierarchy(eval_map)
    _apply_path_pinning(eval_map)
    _apply_auto_reflow_containers(eval_map, graph)
    _apply_relational_layout(eval_map, graph)
    from .precision_anchors import apply_precision_anchors_and_connectors
    apply_precision_anchors_and_connectors(eval_map, graph.canvas, _entity_half_extents_anc)

    evals = [e for e in eval_map.values() if e.kind != "null"]
    evals.sort(key=lambda e: e.z)
    return (scene_id, evals)
