"""KINE-TP v1.0 Runtime: Sub-Frame Interpolator, Causal Consistency Validator,
Occlusion/Tunneling & Shutter-180 Motion Blur Analyzer, Sign-Aware Ephemeral Sidecar Generator,
and Temporal Anomaly Detector.

All runtime evaluations remain strictly O(1) random-access seek (zero stateful integration),
fully compatible with KINE Engine v5.4's `CompiledGraph`, `eval_tracks_v5`, `kine_motion_blur_directional_f32`,
and `qa_engine.py` (`_entities_overlap_sat`, `WitnessDecl`).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from ..curves import CurveSpec, Jet, compute_curve_telemetry, eval_curve, eval_tracks_v5
from ..dag import CompiledGraph, EvaluatedEntity, evaluate_scene_frame
from ..qa_engine import _bbox_anc, _entities_overlap_sat
from .dsl import (
    SO3_ROT_CHANS,
    KineTPProgram,
    TPCheckpoint,
    TPOpticalEvent,
    TPSidecar,
    TPTrack,
    dms_to_sec,
    sec_to_dms,
)


@dataclass(frozen=True)
class SubFrameState:
    """Exact O(1) sub-frame physical + optical shutter state for an entity at arbitrary t."""

    id: str
    kind: str
    t_sec: float
    t_dms: int
    z: float
    pos_x: float
    pos_y: float
    pos_z: float
    vel_x: float
    vel_y: float
    acc_x: float
    acc_y: float
    scale_x: float
    scale_y: float
    rot_deg: float
    rot_x: float
    rot_y: float
    opacity: float
    # Optical / Shutter-180 projection (matching kine_motion_blur_directional_f32 half_span=0.25)
    vx_px_per_frame: float
    vy_px_per_frame: float
    speed_px_per_frame: float
    smear_len_px: float
    shutter_samples: int
    vis_state: str  # VISIBLE, PARTIAL, OCCLUDED, OFF_VP
    occluder_id: str = ""
    occlusion_ratio: float = 0.0


@dataclass
class ValidationIssue:
    code: str
    severity: str  # "ERROR" | "WARN"
    line_no: int = 0
    entity_id: str = ""
    t_dms: int = 0
    detail: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "code": self.code,
            "severity": self.severity,
            "line_no": self.line_no,
            "entity_id": self.entity_id,
            "t_dms": self.t_dms,
            "detail": self.detail,
        }


@dataclass
class TemporalAnomaly:
    code: str  # DROPPED_FRAME, DUPLICATE_FRAME, TELEPORT_SPIKE, FLASH_SPIKE, VELOCITY_DISCONTINUITY
    severity: str
    frame_idx: int
    t_dms: int
    magnitude: float
    detail: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "code": self.code,
            "severity": self.severity,
            "frame_idx": self.frame_idx,
            "t_dms": self.t_dms,
            "magnitude": round(self.magnitude, 4),
            "detail": self.detail,
        }


def compute_sign_aware_kinesthetic_profile(spec: CurveSpec, n_samples: int = 128) -> Tuple[str, int, str]:
    """Compute BPE-native 10-digit v_profile, gamma*10, and morphology suffix ('-' / '+M').

    Fixes the abs(j.v) sign-blindness bug in raw CurveTelemetry:
    - '-' suffix: anticipation detected (min(p) < -0.01 or negative velocity v < -0.05)
    - '+M' suffix: overshoot detected (max(p) > 1.01, M = round((max_p - 1.0)*100))
    """
    if spec.kind in ("step", "hold", "step_end"):
        return ("0000000000", 0, "")

    tel = compute_curve_telemetry(spec, n_samples=n_samples)
    vp_str = "".join(str(max(0, min(9, int(d)))) for d in tel.v_profile)
    gamma_x10 = int(round(tel.gamma * 10.0))

    min_p = 1e9
    max_p = -1e9
    has_neg_v = False
    for i in range(n_samples + 1):
        j = eval_curve(spec, i / float(n_samples))
        min_p = min(min_p, j.p)
        max_p = max(max_p, j.p)
        if j.v < -0.05:
            has_neg_v = True

    suffix = ""
    if max_p > 1.01:
        ov_pct = int(round((max_p - 1.0) * 100.0))
        suffix = f"+{ov_pct}"
    elif min_p < -0.01 or has_neg_v:
        suffix = "-"
    return (vp_str, gamma_x10, suffix)


def _shutter_metrics_from_vel(
    vel_x_anc: float,
    vel_y_anc: float,
    fps: float,
    px_per_anc: float,
) -> Tuple[float, float, float, float, int]:
    """Exact 1:1 coupling to kine/rasterizer.py `kine_motion_blur_directional_f32` (half_span=0.25)."""
    fps_safe = max(1.0, float(fps))
    vx_px = (vel_x_anc / fps_safe) * px_per_anc
    vy_px = (vel_y_anc / fps_safe) * px_per_anc
    spd_px = math.hypot(vx_px, vy_px)
    if spd_px < 1.5:
        return (vx_px, vy_px, spd_px, 0.0, 1)
    # Shutter 180 deg -> half_span = 0.25 -> full smear length = 0.5 * spd_px
    smear_len = 0.5 * spd_px
    samples = min(13, max(5, int(round(spd_px * 0.6)) | 1))
    return (vx_px, vy_px, spd_px, smear_len, samples)


def _compute_occlusion_ratio(
    ent: EvaluatedEntity,
    all_ents: Sequence[EvaluatedEntity],
    graph: CompiledGraph,
) -> Tuple[str, str, float]:
    """Compute Z-order occlusion state using KINE v5.4 `_entities_overlap_sat` + AABB overlap ratio."""
    hw_c = 0.5 * graph.canvas.anc_width
    hh_c = 0.5 * graph.canvas.anc_height
    bx0, by0, bx1, by1 = _bbox_anc(ent, graph)
    if ent.opacity <= 0.01 or bx1 < -hw_c or bx0 > hw_c or by1 < -hh_c or by0 > hh_c:
        return ("OFF_VP", "", 0.0)

    area = max(1e-6, (bx1 - bx0) * (by1 - by0))
    best_ratio = 0.0
    best_occ = ""
    for other in all_ents:
        if other.id == ent.id or other.z <= ent.z or other.opacity < 0.5:
            continue
        if other.kind in ("cam2d", "cam3d", "null") or other.kind.startswith("fx."):
            continue
        if not _entities_overlap_sat(ent, other, graph):
            continue
        ox0, oy0, ox1, oy1 = _bbox_anc(other, graph)
        ix = max(0.0, min(bx1, ox1) - max(bx0, ox0))
        iy = max(0.0, min(by1, oy1) - max(by0, oy0))
        ratio = min(1.0, (ix * iy) / area)
        if ratio > best_ratio:
            best_ratio = ratio
            best_occ = other.id

    if best_ratio >= 0.95:
        return ("OCCLUDED", best_occ, best_ratio)
    if best_ratio > 0.05:
        return ("PARTIAL", best_occ, best_ratio)
    return ("VISIBLE", "", 0.0)


class SubFrameRuntime:
    """O(1) sub-frame analytical evaluator & optical-plane analyzer backed by KINE v5.4 CompiledGraph."""

    def __init__(self, graph: CompiledGraph, audio_track: Any = None):
        self.graph = graph
        self.audio_track = audio_track
        self.fps = float(graph.canvas.fps)
        self.px_per_anc = float(graph.canvas.height) / 1000.0

    def evaluate_at_dms(self, t_dms: int, scene_id: Optional[str] = None) -> Dict[str, SubFrameState]:
        """Evaluate every entity at arbitrary 0.1ms sub-frame timestamp in O(1)."""
        t_sec = dms_to_sec(t_dms)
        return self.evaluate_at_sec(t_sec, scene_id=scene_id)

    def evaluate_at_sec(self, t_sec: float, scene_id: Optional[str] = None) -> Dict[str, SubFrameState]:
        """Evaluate full physical + optical shutter state at continuous time t_sec."""
        dt = 1.0 / 240.0
        _sid, ents = evaluate_scene_frame(self.graph, t_sec, scene_id=scene_id, audio_track=self.audio_track)
        _sid_next, ents_next = evaluate_scene_frame(self.graph, t_sec + dt, scene_id=scene_id, audio_track=self.audio_track)
        next_map = {e.id: e for e in ents_next}
        t_dms = sec_to_dms(t_sec)

        out: Dict[str, SubFrameState] = {}
        for ent in ents:
            en = next_map.get(ent.id)
            ax = ((en.vel_x - ent.vel_x) / dt) if en is not None else 0.0
            ay = ((en.vel_y - ent.vel_y) / dt) if en is not None else 0.0
            vx_px, vy_px, spd_px, smear_len, samples = _shutter_metrics_from_vel(
                ent.vel_x, ent.vel_y, self.fps, self.px_per_anc
            )
            vis_state, occ_id, occ_r = _compute_occlusion_ratio(ent, ents, self.graph)
            out[ent.id] = SubFrameState(
                id=ent.id,
                kind=ent.kind,
                t_sec=t_sec,
                t_dms=t_dms,
                z=ent.z,
                pos_x=ent.pos_x,
                pos_y=ent.pos_y,
                pos_z=ent.pos_z,
                vel_x=ent.vel_x,
                vel_y=ent.vel_y,
                acc_x=ax,
                acc_y=ay,
                scale_x=ent.scale_x,
                scale_y=ent.scale_y,
                rot_deg=ent.rot_deg,
                rot_x=ent.rot_x,
                rot_y=ent.rot_y,
                opacity=ent.opacity,
                vx_px_per_frame=vx_px,
                vy_px_per_frame=vy_px,
                speed_px_per_frame=spd_px,
                smear_len_px=smear_len,
                shutter_samples=samples,
                vis_state=vis_state,
                occluder_id=occ_id,
                occlusion_ratio=occ_r,
            )
        return out

    def detect_swept_tunneling(
        self,
        entity_id: str,
        t0_dms: int,
        t1_dms: int,
        scene_id: Optional[str] = None,
        sub_steps_per_frame: int = 4,
    ) -> List[TPOpticalEvent]:
        """Detect sub-frame swept-OBB tunnel passes, peak motion blur, and occlusion across [t0..t1]."""
        dur_dms = max(0, t1_dms - t0_dms)
        if dur_dms == 0:
            return []

        frame_dms = max(1, int(round(10000.0 / max(1.0, self.fps))))
        step_dms = max(10, frame_dms // max(1, sub_steps_per_frame))
        n_steps = max(4, min(160, dur_dms // step_dms))

        max_smear_px = 0.0
        max_spd_px = 0.0
        best_occ_ratio = 0.0
        best_occ_id = ""
        tunnel_events: Dict[str, int] = {}  # occluder_id -> crossing t_dms
        was_overlapping: Dict[str, bool] = {}

        for i in range(n_steps + 1):
            t_cur = t0_dms + int(round((dur_dms * i) / float(n_steps)))
            states = self.evaluate_at_dms(t_cur, scene_id=scene_id)
            st = states.get(entity_id)
            if st is None:
                continue
            if st.speed_px_per_frame > max_spd_px:
                max_spd_px = st.speed_px_per_frame
                max_smear_px = st.smear_len_px
            if st.occlusion_ratio > best_occ_ratio:
                best_occ_ratio = st.occlusion_ratio
                best_occ_id = st.occluder_id

            # Detect fast tunnel pass: overlaps occluder at high speed (>20px/frame) and exits cleanly
            if st.occluder_id and st.speed_px_per_frame >= 20.0:
                if not was_overlapping.get(st.occluder_id, False):
                    was_overlapping[st.occluder_id] = True
                    tunnel_events.setdefault(st.occluder_id, t_cur)
            else:
                for oid in list(was_overlapping.keys()):
                    was_overlapping[oid] = False

        events: List[TPOpticalEvent] = []
        # Guardrail #4: trigger M<S> whenever spd_px >= 1.5 (smear_len >= 0.75px)
        if max_spd_px >= 1.5:
            events.append(TPOpticalEvent("M", value=max(1.0, round(max_smear_px))))
        for oid, t_cross in tunnel_events.items():
            events.append(TPOpticalEvent("T", other_id=oid, t_dms=t_cross))
        if best_occ_id and best_occ_id not in tunnel_events:
            if best_occ_ratio >= 0.95:
                events.append(TPOpticalEvent("O", value=100.0, other_id=best_occ_id))
            elif best_occ_ratio >= 0.05:
                events.append(TPOpticalEvent("P", value=round(best_occ_ratio * 100.0), other_id=best_occ_id))
        return events


def generate_perceptual_sidecars(
    tp_prog: KineTPProgram,
    graph: CompiledGraph,
    audio_track: Any = None,
    checkpoint_token_budget: int = 256,
) -> Tuple[List[TPCheckpoint], Dict[int, TPSidecar]]:
    """Auto-compute Zone 3 Ephemeral Perceptual Sidecars (Pre-Block Checkpoints + Post-Track Telemetry).

    Guaranteed zero state-drift because every value is computed directly from `dag.py` and `curves.py`.
    """
    rt = SubFrameRuntime(graph, audio_track=audio_track)
    track_sidecars: Dict[int, TPSidecar] = {}
    checkpoints: List[TPCheckpoint] = []

    # 1. Compute post-track kinesthetic + sparse optical sidecars
    for idx, tr in enumerate(tp_prog.tracks):
        vp_str, g_x10, suffix = compute_sign_aware_kinesthetic_profile(tr.curve_spec)
        opt_events: List[TPOpticalEvent] = []
        if tr.kine_prop in ("pos.x", "pos.y", "pos.z", "pin_u", "waypoints_t", "zoom"):
            opt_events = rt.detect_swept_tunneling(
                tr.target_id, tr.t0_dms, tr.t1_dms, scene_id=tr.scene_id
            )
        elif tr.kine_prop == "t":
            opt_events = [TPOpticalEvent("MORPH", extra=f"{tr.v_from}..{tr.v_to}")]
        elif tr.kine_prop in ("reveal", "mask_expand", "trim.end", "trim.start"):
            opt_events = [TPOpticalEvent("WIPE", extra=tr.kine_prop)]
        sc = TPSidecar(
            v_profile=vp_str,
            gamma_x10=g_x10,
            morph_suffix=suffix,
            optical=opt_events,
        )
        tr.sidecar = sc
        track_sidecars[idx] = sc

    # 2. Emit Pre-Block Checkpoints at each scene start and every <= 256 tokens (~15 tracks)
    tracks_per_cp = max(4, checkpoint_token_budget // 16)
    for sid in tp_prog.scene_order:
        sc_decl = tp_prog.scenes[sid]
        sc_tracks = sorted(
            [tr for tr in tp_prog.tracks if tr.scene_id == sid],
            key=lambda x: (x.t0_dms, x.t1_dms, x.target_id, x.chan, x.op),
        )
        sample_times_dms = [sc_decl.start_dms]
        for k in range(tracks_per_cp, len(sc_tracks), tracks_per_cp):
            if sc_tracks[k].t0_dms > sample_times_dms[-1]:
                sample_times_dms.append(sc_tracks[k].t0_dms)

        for t_dms in sample_times_dms:
            states = rt.evaluate_at_dms(t_dms, scene_id=sid)
            frame_idx = int(round(dms_to_sec(t_dms) * tp_prog.fps))
            active_list: List[Tuple[str, float]] = []
            carries: Dict[str, Tuple[float, float, float, float]] = {}
            for eid, st in sorted(states.items(), key=lambda kv: (kv[1].z, kv[0])):
                active_list.append((eid, st.z))
                if st.kind in ("cam2d", "cam3d") or abs(st.vel_x) > 1e-2 or abs(st.vel_y) > 1e-2 or len(carries) < 4:
                    carries[eid] = (st.pos_x, st.pos_y, st.vel_x, st.vel_y)
            checkpoints.append(TPCheckpoint(frame_idx=frame_idx, t_dms=t_dms, active=active_list, carries=carries))

    tp_prog.checkpoints = checkpoints
    return checkpoints, track_sidecars


def validate_tp_program(
    tp_prog: KineTPProgram,
    graph: Optional[CompiledGraph] = None,
    audio_track: Any = None,
) -> Dict[str, Any]:
    """Run full causal consistency, sub-frame precision, kinematics, and sidecar-sync validation."""
    issues: List[ValidationIssue] = []

    # 1. Parent DAG cycle check
    parent_map: Dict[str, str] = {}
    for eid, ent in tp_prog.entities.items():
        p_raw = ent.parent or ent.props.get("parent") or ent.props.get("p") or ""
        p_clean = str(p_raw).strip().lstrip("#")
        if p_clean:
            parent_map[eid] = p_clean
    for eid in parent_map:
        seen = {eid}
        cur = parent_map[eid]
        while cur:
            if cur in seen:
                issues.append(
                    ValidationIssue(
                        "ERR_PARENT_CYCLE",
                        "ERROR",
                        line_no=tp_prog.entities[eid].line_no,
                        entity_id=eid,
                        detail=f"Cyclic parent hierarchy detected involving '#{eid}' -> '#{cur}'.",
                    )
                )
                break
            seen.add(cur)
            cur = parent_map.get(cur, "")

    # 2. Track invariants: entity existence, duration >= 0, zero-duration non-step, overlapping base '='
    base_intervals: Dict[Tuple[str, str, str], List[Tuple[int, int, int]]] = {}
    for tr in tp_prog.tracks:
        if tr.target_id not in tp_prog.entities:
            issues.append(
                ValidationIssue(
                    "ERR_UNDEFINED_ENTITY",
                    "ERROR",
                    line_no=tr.line_no,
                    entity_id=tr.target_id,
                    t_dms=tr.t0_dms,
                    detail=f"Track targets undefined entity '#{tr.target_id}'.",
                )
            )
        if tr.t1_dms < tr.t0_dms:
            issues.append(
                ValidationIssue(
                    "ERR_NEGATIVE_DURATION",
                    "ERROR",
                    line_no=tr.line_no,
                    entity_id=tr.target_id,
                    t_dms=tr.t0_dms,
                    detail=f"Track end ({tr.t1_dms}) < start ({tr.t0_dms}).",
                )
            )
        if tr.t1_dms == tr.t0_dms and tr.op != "~" and tr.curve_spec.kind not in ("step", "step_end"):
            issues.append(
                ValidationIssue(
                    "WARN_ZERO_DUR_CONTINUOUS",
                    "WARN",
                    line_no=tr.line_no,
                    entity_id=tr.target_id,
                    t_dms=tr.t0_dms,
                    detail="Zero-duration interval uses continuous curve; use ~step/~step_end for instantaneous state jump.",
                )
            )
        # Singularity precision check: x1 < 0.025 on ~bz() instead of ~bz4()
        if tr.curve_spec.kind == "bezier" and tr.curve_raw.startswith("~bz("):
            x1 = tr.curve_spec.params[0]
            if 0.0 < x1 < 0.025:
                issues.append(
                    ValidationIssue(
                        "WARN_BEZIER_SINGULARITY_PRECISION",
                        "WARN",
                        line_no=tr.line_no,
                        entity_id=tr.target_id,
                        t_dms=tr.t0_dms,
                        detail=f"x1={x1:.3f} < 0.025 in ~bz(); use ~bz4() (per-10k) to keep delta_gamma <= 2%.",
                    )
                )
        # C1/C2 discontinuity isolation double-check
        if tr.curve_spec.kind in ("step", "step_end") and (tr.op in ("+", "*") or tr.chan in SO3_ROT_CHANS):
            issues.append(
                ValidationIssue(
                    "ERR_HEAVISIDE_COMPOSITION",
                    "ERROR",
                    line_no=tr.line_no,
                    entity_id=tr.target_id,
                    t_dms=tr.t0_dms,
                    detail="Heaviside ~step/~step_end is illegal on +, *, or SO(3) rotation tracks.",
                )
            )
        if tr.op == "=":
            key = (tr.scene_id, tr.target_id, tr.kine_prop)
            base_intervals.setdefault(key, []).append((tr.t0_dms, tr.t1_dms, tr.line_no))

    # Check overlapping '=' replacement tracks (should use '+' or '*' for superposition)
    for (sid, eid, prop), ivs in base_intervals.items():
        ivs.sort()
        for i in range(len(ivs) - 1):
            a0, a1, ln_a = ivs[i]
            b0, b1, ln_b = ivs[i + 1]
            if b0 < a1 and a1 > a0 and b1 > b0:
                issues.append(
                    ValidationIssue(
                        "WARN_OVERLAPPING_BASE_TRACK",
                        "WARN",
                        line_no=ln_b,
                        entity_id=eid,
                        t_dms=b0,
                        detail=f"Base '=' tracks on #{eid}.{prop} overlap ({a0}..{a1} vs {b0}..{b1}); use '+' or '*' for smooth superposition.",
                    )
                )

    # 3. Transition carry_vel & boundary validation
    for tx in tp_prog.transitions:
        if tx.t1_dms < tx.t0_dms:
            issues.append(
                ValidationIssue(
                    "ERR_TRANSITION_SPAN",
                    "ERROR",
                    line_no=tx.line_no,
                    t_dms=tx.t0_dms,
                    detail=f"Transition {tx.from_scene}->{tx.to_scene} has negative duration.",
                )
            )
        if tx.props.get("flow") == "carry_vel" and graph is not None:
            rt = SubFrameRuntime(graph, audio_track=audio_track)
            st_mid = rt.evaluate_at_dms((tx.t0_dms + tx.t1_dms) // 2, scene_id=tx.from_scene)
            max_v = max((math.hypot(s.vel_x, s.vel_y) for s in st_mid.values()), default=0.0)
            if max_v < 5.0:
                issues.append(
                    ValidationIssue(
                        "WARN_CARRY_VEL_DEAD_STOP",
                        "WARN",
                        line_no=tx.line_no,
                        t_dms=tx.t0_dms,
                        detail=f"Transition {tx.from_scene}->{tx.to_scene} requests flow=carry_vel but dominant velocity is ~0; add overhang (>ovh).",
                    )
                )

    # 4. Sidecar-vs-Physics sync check (if sidecars were manually supplied)
    for tr in tp_prog.tracks:
        if tr.sidecar and tr.sidecar.v_profile:
            exp_vp, exp_g, _ = compute_sign_aware_kinesthetic_profile(tr.curve_spec)
            if tr.sidecar.gamma_x10 > 0 and abs(tr.sidecar.gamma_x10 - exp_g) > max(4, int(0.25 * max(1, exp_g))):
                issues.append(
                    ValidationIssue(
                        "WARN_SIDECAR_SYNC_DRIFT",
                        "WARN",
                        line_no=tr.line_no,
                        entity_id=tr.target_id,
                        t_dms=tr.t0_dms,
                        detail=f"Supplied sidecar g{tr.sidecar.gamma_x10} drifts from analytical curve g{exp_g}; regenerate via KINE Bridge.",
                    )
                )

    n_err = sum(1 for x in issues if x.severity == "ERROR")
    n_warn = sum(1 for x in issues if x.severity == "WARN")
    return {
        "status": "FAIL" if n_err > 0 else ("WARN" if n_warn > 0 else "PASS"),
        "errors": n_err,
        "warnings": n_warn,
        "canonical_sha256": tp_prog.canonical_sha256,
        "tracks_count": len(tp_prog.tracks),
        "transitions_count": len(tp_prog.transitions),
        "issues": [x.to_dict() for x in issues],
    }


def detect_temporal_anomalies(
    frames_rgb: Sequence[np.ndarray],
    fps: float = 60.0,
    timestamps_sec: Optional[Sequence[float]] = None,
) -> List[TemporalAnomaly]:
    """Detect dropped frames, duplicate frozen frames, flash spikes, and sudden jump anomalies."""
    anomalies: List[TemporalAnomaly] = []
    n = len(frames_rgb)
    if n < 2:
        return anomalies

    expected_dt = 1.0 / max(1.0, float(fps))
    prev_luma: Optional[np.ndarray] = None
    prev_mean_luma = 0.0
    prev_diff = 0.0

    for i, fr in enumerate(frames_rgb):
        arr = np.asarray(fr, dtype=np.float32)
        if arr.ndim == 3 and arr.shape[2] >= 3:
            luma = 0.2126 * arr[..., 0] + 0.7152 * arr[..., 1] + 0.0722 * arr[..., 2]
        else:
            luma = arr
        if luma.max() > 1.5:
            luma = luma / 255.0

        t_sec = float(timestamps_sec[i]) if (timestamps_sec and i < len(timestamps_sec)) else (i * expected_dt)
        t_dms = sec_to_dms(t_sec)
        mean_luma = float(np.mean(luma))

        # Dropped frame timestamp gap check
        if timestamps_sec and i > 0 and i < len(timestamps_sec):
            dt_obs = float(timestamps_sec[i]) - float(timestamps_sec[i - 1])
            if dt_obs > 1.55 * expected_dt:
                missing_n = max(1, int(round(dt_obs / expected_dt)) - 1)
                anomalies.append(
                    TemporalAnomaly(
                        code="DROPPED_FRAME",
                        severity="WARN",
                        frame_idx=i,
                        t_dms=t_dms,
                        magnitude=dt_obs / expected_dt,
                        detail=f"Timestamp gap {dt_obs*1000:.2f}ms (~{missing_n} missing frame(s) at {fps:.0f}fps).",
                    )
                )

        if prev_luma is not None and prev_luma.shape == luma.shape:
            mad = float(np.mean(np.abs(luma - prev_luma)))
            dluma = abs(mean_luma - prev_mean_luma)

            # Duplicate frozen frame inside active motion
            if mad < 1e-4 and prev_diff > 0.015:
                anomalies.append(
                    TemporalAnomaly(
                        code="DUPLICATE_FRAME",
                        severity="WARN",
                        frame_idx=i,
                        t_dms=t_dms,
                        magnitude=mad,
                        detail=f"Zero pixel delta (MAD={mad:.6f}) immediately following active motion (prev MAD={prev_diff:.3f}).",
                    )
                )
            # Flash / exposure spike
            if dluma > 0.35:
                anomalies.append(
                    TemporalAnomaly(
                        code="FLASH_SPIKE",
                        severity="INFO",
                        frame_idx=i,
                        t_dms=t_dms,
                        magnitude=dluma,
                        detail=f"Abrupt luminance jump delta={dluma:.3f} (flash or hard cut).",
                    )
                )
            # Sudden teleportation / hard-cut spike
            if mad > 0.28 and prev_diff < 0.06:
                anomalies.append(
                    TemporalAnomaly(
                        code="TELEPORT_SPIKE",
                        severity="INFO",
                        frame_idx=i,
                        t_dms=t_dms,
                        magnitude=mad,
                        detail=f"Instantaneous frame discontinuity (MAD={mad:.3f} vs prev {prev_diff:.3f}).",
                    )
                )
            prev_diff = mad

        prev_luma = luma
        prev_mean_luma = mean_luma

    return anomalies
