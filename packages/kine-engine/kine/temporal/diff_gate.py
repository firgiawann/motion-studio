"""KINE v5.5 — Fail-Closed Channel-Selective Reference Gate, Explicit Waiver Engine (!allow),
Auto-Windowed 30fps Diff Strip Generator, and Direct 8-DoF Camera Motion Transfer.

Design Principles (Zero-Overfitting & Universal):
  1. Never hardcode style taste: all checks are strictly DIFFERENTIAL (candidate vs reference).
  2. Channel-Selective Locking (--lock rhythm,camera,blur): changing characters, colors, text,
     or grading NEVER causes false failures when only motion dynamics are locked.
  3. Fail-Closed by Default + Explicit Waivers (!allow t0..t1 CODE reason="..." or --waive-all):
     unacknowledged divergences exit with code 2 in strict mode; intentional user modifications
     pass cleanly and are transparently listed in ACTIVE WAIVERS.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image, ImageDraw

from kine.dsl import WaiverDecl
from kine.temporal.pulse_model import (
    DEFAULT_PULSE_WEIGHTS_PATH,
    KinePulseEngine,
    compute_boundary_frame_features,
    estimate_camera_homography_8dof,
    estimate_psf_motion_blur,
)
from kine.temporal.video_analyzer import decode_video_frames_ffmpeg


VALID_LOCK_CHANNELS = ("rhythm", "camera", "blur")
VIOLATION_CODES = (
    "FAKE_HARD_CUT",
    "MISSING_HARD_CUT",
    "C1_CAMERA_STALL",
    "MISSING_BLUR",
    "DEAD_FREEZE",
)


@dataclass
class GateViolation:
    code: str
    channel: str
    t_start: float
    t_end: float
    frame_start: int
    frame_end: int
    severity: float
    message: str
    ref_value: str = ""
    cand_value: str = ""
    waived: bool = False
    waiver_reason: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "code": self.code,
            "channel": self.channel,
            "t_start": round(self.t_start, 4),
            "t_end": round(self.t_end, 4),
            "frame_start": self.frame_start,
            "frame_end": self.frame_end,
            "severity": round(self.severity, 4),
            "message": self.message,
            "ref_value": self.ref_value,
            "cand_value": self.cand_value,
            "waived": self.waived,
            "waiver_reason": self.waiver_reason,
        }


@dataclass
class ReferenceGateReport:
    status: str  # "PASS", "PASS_WITH_WAIVERS", "FAIL", "ADAPT_ADVISORY"
    exit_code: int  # 0 or 2
    mode: str
    locks: Tuple[str, ...]
    ref_range: Optional[Tuple[float, float]]
    fps: float
    frames_compared: int
    violations: List[GateViolation] = field(default_factory=list)
    active_waivers: List[Dict[str, Any]] = field(default_factory=list)
    metrics: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        unwaived = [v for v in self.violations if not v.waived]
        waived = [v for v in self.violations if v.waived]
        return {
            "status": self.status,
            "exit_code": self.exit_code,
            "mode": self.mode,
            "locks": list(self.locks),
            "ref_range": [round(self.ref_range[0], 4), round(self.ref_range[1], 4)] if self.ref_range else None,
            "fps": round(self.fps, 3),
            "frames_compared": self.frames_compared,
            "unwaived_count": len(unwaived),
            "waived_count": len(waived),
            "active_waivers": self.active_waivers,
            "violations": [v.to_dict() for v in self.violations],
            "metrics": self.metrics,
        }


def _match_waiver(
    viol: GateViolation,
    waivers: Sequence[WaiverDecl],
    waive_all: Optional[str] = None,
) -> Optional[str]:
    if waive_all:
        return f"--waive-all: {waive_all}"
    for w in waivers:
        code_ok = (w.code.upper() == "ALL") or (w.code.upper() == viol.code.upper())
        if not code_ok:
            continue
        # Overlap check with 1-frame tolerance (0.04s)
        tol = 0.04
        if (viol.t_start <= w.t1 + tol) and (viol.t_end >= w.t0 - tol):
            return w.reason or f"!allow {w.t0:.2f}s..{w.t1:.2f}s {w.code}"
    return None


def compute_max_patch_mad(fa: np.ndarray, fb: np.ndarray, grid_x: int = 8, grid_y: int = 4) -> float:
    """Vectorized 8x4 spatial tile Mean Absolute Difference returning max tile MAD in [0, 1].

    Detects localized 1-frame object pop-ins (5-15% of frame) and matching-background hard cuts
    that global whole-frame MAD dilutes below threshold.
    """
    diff = np.abs(fb - fa)
    if diff.ndim == 3:
        diff = np.mean(diff, axis=-1)
    h, w = diff.shape[:2]
    gy = min(grid_y, max(1, h))
    gx = min(grid_x, max(1, w))
    ht = (h // gy) * gy
    wt = (w // gx) * gx
    if ht <= 0 or wt <= 0:
        return float(np.mean(diff)) / 255.0
    tiles = diff[:ht, :wt].reshape(gy, ht // gy, gx, wt // gx)
    tile_means = tiles.mean(axis=(1, 3)) / 255.0
    val = float(np.max(tile_means))
    return val if math.isfinite(val) else 0.0


def _extract_motion_profile(
    frames_rgb: Sequence[np.ndarray],
    pulse_eng: Optional[KinePulseEngine],
) -> Dict[str, Any]:
    n = len(frames_rgb)
    cams: List[Dict[str, float]] = [
        {"dx_px": 0.0, "dy_px": 0.0, "zoom_scale": 1.0, "log_zoom": 0.0, "rot_deg": 0.0, "inlier_ratio": 1.0, "conf": 1.0}
    ]
    speeds = np.zeros((n,), dtype=np.float32)
    dxs = np.zeros((n,), dtype=np.float32)
    dys = np.zeros((n,), dtype=np.float32)
    mads = np.zeros((n,), dtype=np.float32)
    patch_mads = np.zeros((n,), dtype=np.float32)
    stds = np.zeros((n,), dtype=np.float32)
    aniso = np.zeros((n,), dtype=np.float32)

    if n > 0:
        f0 = np.asarray(frames_rgb[0], dtype=np.float32)
        l0 = 0.299 * f0[..., 0] + 0.587 * f0[..., 1] + 0.114 * f0[..., 2] if f0.ndim == 3 else f0
        stds[0] = float(np.std(l0)) / 255.0

    for i in range(1, n):
        c = estimate_camera_homography_8dof(frames_rgb[i - 1], frames_rgb[i])
        cams.append(c)
        dx_f = float(c["dx_px"])
        dy_f = float(c["dy_px"])
        dxs[i] = dx_f
        dys[i] = dy_f
        spd = math.hypot(dx_f, dy_f)
        speeds[i] = spd
        fa = np.asarray(frames_rgb[i - 1], dtype=np.float32)
        fb = np.asarray(frames_rgb[i], dtype=np.float32)
        mads[i] = float(np.mean(np.abs(fb - fa))) / 255.0
        patch_mads[i] = compute_max_patch_mad(fa, fb, grid_x=8, grid_y=4)
        lb = 0.299 * fb[..., 0] + 0.587 * fb[..., 1] + 0.114 * fb[..., 2] if fb.ndim == 3 else fb
        stds[i] = float(np.std(lb)) / 255.0
        psf = estimate_psf_motion_blur(frames_rgb[i], dx_f, dy_f)
        aniso[i] = float(psf["anisotropy"])

    b_feats = compute_boundary_frame_features(frames_rgb, cams)
    if pulse_eng is not None:
        boundaries = pulse_eng.predict_boundaries(b_feats)
    else:
        boundaries = []
        for i in range(n):
            lbl = "none"
            if mads[i] > 0.30 and float(cams[i].get("conf", 0.0)) < 0.25:
                lbl = "hard_cut"
            elif speeds[i] > 28.0:
                lbl = "whip_pan"
            boundaries.append({"frame_idx": i, "label": lbl, "conf": 0.8})

    return {
        "cams": cams,
        "speeds": speeds,
        "dxs": dxs,
        "dys": dys,
        "mads": mads,
        "patch_mads": patch_mads,
        "stds": stds,
        "anisotropy": aniso,
        "boundaries": boundaries,
    }


def evaluate_reference_gate(
    ref_frames: Sequence[np.ndarray],
    cand_frames: Sequence[np.ndarray],
    fps: float = 30.0,
    locks: Sequence[str] = ("rhythm", "camera", "blur"),
    ref_range: Optional[Tuple[float, float]] = None,
    waivers: Sequence[WaiverDecl] = (),
    waive_all: Optional[str] = None,
    mode: str = "strict",
    max_waivers: int = 6,
) -> ReferenceGateReport:
    """Differential, Channel-Selective, Fail-Closed Gate using KINE-PULSE v1.1.

    Checks ONLY locked dynamics channels (`rhythm`, `camera`, `blur`) — NEVER raw pixels/colors —
    so re-skinning characters, changing text, or re-grading colors will NOT false-fail.
    """
    n = min(len(ref_frames), len(cand_frames))
    if n < 2:
        raise ValueError("evaluate_reference_gate requires at least 2 frames in both ref and candidate.")

    fps_f = max(1.0, float(fps))
    dt = 1.0 / fps_f
    lock_set = tuple(c.strip().lower() for c in locks if c.strip().lower() in VALID_LOCK_CHANNELS)

    pulse_eng = None
    if DEFAULT_PULSE_WEIGHTS_PATH.exists():
        try:
            pulse_eng = KinePulseEngine.load_int8(DEFAULT_PULSE_WEIGHTS_PATH)
        except Exception:
            pulse_eng = None

    ref_p = _extract_motion_profile(ref_frames[:n], pulse_eng)
    cand_p = _extract_motion_profile(cand_frames[:n], pulse_eng)

    def _in_range(f_idx: int) -> bool:
        if ref_range is None:
            return True
        t_s = f_idx * dt
        return ref_range[0] <= t_s <= ref_range[1]

    in_range_indices = [i for i in range(n) if _in_range(i)]
    violations: List[GateViolation] = []
    if len(in_range_indices) < 2:
        violations.append(
            GateViolation(
                code="ERR_EMPTY_COMPARISON_RANGE",
                channel="rhythm",
                t_start=float(ref_range[0]) if ref_range else 0.0,
                t_end=float(ref_range[1]) if ref_range else 0.0,
                frame_start=0,
                frame_end=0,
                severity=1.0,
                message=f"Fail-closed: requested ref_range {ref_range} matched only {len(in_range_indices)} frame(s) out of {n} decoded frames.",
                ref_value=f"decoded=0..{(n-1)*dt:.2f}s",
                cand_value=f"matched={len(in_range_indices)}",
            )
        )

    # 1. RHYTHM CHANNEL: FAKE_HARD_CUT, ERR_LOCAL_POP_IMPULSE & MISSING_HARD_CUT
    max_local_pop_delta = 0.0
    if "rhythm" in lock_set:
        ref_b = ref_p["boundaries"]
        cand_b = cand_p["boundaries"]
        for i in range(1, n):
            if not _in_range(i):
                continue
            cl = cand_b[i]["label"]
            rl_win = {ref_b[j]["label"] for j in range(max(0, i - 2), min(n, i + 3))}
            c_mad = float(cand_p["mads"][i])
            c_pm = float(cand_p["patch_mads"][i])
            r_pm_win = float(np.max(ref_p["patch_mads"][max(1, i - 1) : min(n, i + 2)]))
            pop_delta = c_pm - r_pm_win
            if pop_delta > max_local_pop_delta:
                max_local_pop_delta = pop_delta
            c_inlier = float(cand_p["cams"][i].get("inlier_ratio", 1.0))

            # v5.9: Do NOT excuse candidate hard_cut when ref is a continuous trans_whip;
            # also catch matching-background (white-on-white) cuts via local tile MAD + homography drop.
            is_global_fake_cut = (cl == "hard_cut") and ("hard_cut" not in rl_win) and (c_mad >= 0.14)
            is_local_fake_cut = (
                ("hard_cut" not in rl_win)
                and (c_pm >= 0.30)
                and (c_inlier < 0.30)
                and (r_pm_win < 0.15)
                and (c_mad >= 0.05)
            )
            flagged_cut = False
            if is_global_fake_cut or is_local_fake_cut:
                flagged_cut = True
                violations.append(
                    GateViolation(
                        code="FAKE_HARD_CUT",
                        channel="rhythm",
                        t_start=i * dt,
                        t_end=i * dt,
                        frame_start=i,
                        frame_end=i,
                        severity=min(1.0, max(c_mad * 2.5, c_pm * 1.5)),
                        message=f"Candidate emits hard_cut at f={i} ({i*dt:.2f}s) where reference is continuous ({sorted(rl_win)}; global_MAD={c_mad:.3f}, tile_MAD={c_pm:.3f}).",
                        ref_value=",".join(sorted(rl_win)),
                        cand_value=f"hard_cut (MAD={c_mad:.3f}, tile={c_pm:.3f})",
                    )
                )
            elif ("hard_cut" not in rl_win) and (c_pm >= 0.28) and (pop_delta >= 0.22):
                # v5.9 Differential 8x4 Local Patch-MAD: catches 1-frame object pop-in/pop-out absent in reference
                violations.append(
                    GateViolation(
                        code="ERR_LOCAL_POP_IMPULSE",
                        channel="rhythm",
                        t_start=i * dt,
                        t_end=i * dt,
                        frame_start=i,
                        frame_end=i,
                        severity=min(1.0, pop_delta * 1.8),
                        message=f"Sudden localized 1-frame pop impulse at f={i} ({i*dt:.2f}s): cand max_tile_MAD={c_pm:.3f} vs ref={r_pm_win:.3f} (delta={pop_delta:.3f}).",
                        ref_value=f"tile_MAD={r_pm_win:.3f}",
                        cand_value=f"tile_MAD={c_pm:.3f}",
                    )
                )
            elif ref_b[i]["label"] == "hard_cut":
                cl_win = {cand_b[j]["label"] for j in range(max(0, i - 2), min(n, i + 3))}
                if ("hard_cut" not in cl_win) and ("trans_whip" not in cl_win):
                    violations.append(
                        GateViolation(
                            code="MISSING_HARD_CUT",
                            channel="rhythm",
                            t_start=i * dt,
                            t_end=i * dt,
                            frame_start=i,
                            frame_end=i,
                            severity=0.75,
                            message=f"Reference has hard_cut at f={i} ({i*dt:.2f}s) but candidate has none ({sorted(cl_win)}).",
                            ref_value="hard_cut",
                            cand_value=",".join(sorted(cl_win)),
                        )
                    )

    # 2. CAMERA CHANNEL: C1_CAMERA_STALL & DEAD_FREEZE
    if "camera" in lock_set:
        rs = ref_p["speeds"]
        cs = cand_p["speeds"]
        # C1_CAMERA_STALL: ref moves strongly (>8 px/f) for >=2 consecutive frames while candidate stalls (<1.5 px/f)
        stall_start = -1
        for i in range(1, n):
            is_stall = _in_range(i) and (float(rs[i]) >= 8.0) and (float(cs[i]) <= 1.5)
            if is_stall and stall_start < 0:
                stall_start = i
            elif (not is_stall or i == n - 1) and stall_start >= 0:
                end_i = i if is_stall else (i - 1)
                if end_i - stall_start + 1 >= 2:
                    peak_r = float(np.max(rs[stall_start:end_i + 1]))
                    mean_c = float(np.mean(cs[stall_start:end_i + 1]))
                    violations.append(
                        GateViolation(
                            code="C1_CAMERA_STALL",
                            channel="camera",
                            t_start=stall_start * dt,
                            t_end=end_i * dt,
                            frame_start=stall_start,
                            frame_end=end_i,
                            severity=min(1.0, peak_r / 25.0),
                            message=f"Camera velocity stalls to {mean_c:.1f} px/f during f={stall_start}..{end_i} while reference carries {peak_r:.1f} px/f.",
                            ref_value=f"{peak_r:.1f} px/f",
                            cand_value=f"{mean_c:.1f} px/f",
                        )
                    )
                stall_start = -1

        # DEAD_FREEZE: candidate completely frozen (MAD < 0.002) for >=4 frames while reference is actively moving (MAD > 0.015)
        frz_start = -1
        for i in range(1, n):
            is_frz = _in_range(i) and (float(cand_p["mads"][i]) < 0.002) and (float(ref_p["mads"][i]) > 0.015)
            if is_frz and frz_start < 0:
                frz_start = i
            elif (not is_frz or i == n - 1) and frz_start >= 0:
                end_i = i if is_frz else (i - 1)
                if end_i - frz_start + 1 >= 4:
                    violations.append(
                        GateViolation(
                            code="DEAD_FREEZE",
                            channel="camera",
                            t_start=frz_start * dt,
                            t_end=end_i * dt,
                            frame_start=frz_start,
                            frame_end=end_i,
                            severity=0.85,
                            message=f"Candidate frozen for {end_i - frz_start + 1} frames (f={frz_start}..{end_i}) while reference is moving.",
                            ref_value=f"MAD={float(np.mean(ref_p['mads'][frz_start:end_i+1])):.3f}",
                            cand_value=f"MAD={float(np.mean(cand_p['mads'][frz_start:end_i+1])):.4f}",
                        )
                    )
                frz_start = -1

        # v5.8 DIRECTION_INVERTED: 2D optical flow vector cosine check (catches inverted wipes/pans)
        inv_start = -1
        for i in range(1, n):
            r_spd = float(rs[i])
            c_spd = float(cs[i])
            if _in_range(i) and r_spd >= 3.5 and c_spd >= 3.5:
                dot = float(ref_p["dxs"][i] * cand_p["dxs"][i] + ref_p["dys"][i] * cand_p["dys"][i])
                cos_sim = dot / max(1e-6, r_spd * c_spd)
                is_inv = cos_sim < -0.35
            else:
                is_inv = False
            if is_inv and inv_start < 0:
                inv_start = i
            elif (not is_inv or i == n - 1) and inv_start >= 0:
                end_i = i if is_inv else (i - 1)
                if end_i - inv_start + 1 >= 3:
                    r_dx_m = float(np.mean(ref_p["dxs"][inv_start:end_i + 1]))
                    c_dx_m = float(np.mean(cand_p["dxs"][inv_start:end_i + 1]))
                    violations.append(
                        GateViolation(
                            code="DIRECTION_INVERTED",
                            channel="camera",
                            t_start=inv_start * dt,
                            t_end=end_i * dt,
                            frame_start=inv_start,
                            frame_end=end_i,
                            severity=0.90,
                            message=f"Motion vector direction inverted during f={inv_start}..{end_i} (cos_theta < -0.35; ref dx={r_dx_m:.1f} vs cand dx={c_dx_m:.1f} px/f).",
                            ref_value=f"dx={r_dx_m:.1f} px/f",
                            cand_value=f"dx={c_dx_m:.1f} px/f",
                        )
                    )
                inv_start = -1

    # v5.8 BLANK_FRAME_GAP: candidate drops to solid blank frame (std < 0.008) while ref is visually active (std > 0.04)
    if "rhythm" in lock_set:
        blk_start = -1
        for i in range(1, n):
            is_blk = _in_range(i) and (float(cand_p["stds"][i]) < 0.008) and (float(ref_p["stds"][i]) > 0.04)
            if is_blk and blk_start < 0:
                blk_start = i
            elif (not is_blk or i == n - 1) and blk_start >= 0:
                end_i = i if is_blk else (i - 1)
                if end_i - blk_start + 1 >= 2:
                    violations.append(
                        GateViolation(
                            code="BLANK_FRAME_GAP",
                            channel="rhythm",
                            t_start=blk_start * dt,
                            t_end=end_i * dt,
                            frame_start=blk_start,
                            frame_end=end_i,
                            severity=0.85,
                            message=f"Candidate drops to solid blank screen for {end_i - blk_start + 1} frames (f={blk_start}..{end_i}) while reference has active content.",
                            ref_value=f"std={float(np.mean(ref_p['stds'][blk_start:end_i+1])):.3f}",
                            cand_value=f"std={float(np.mean(cand_p['stds'][blk_start:end_i+1])):.4f}",
                        )
                    )
                blk_start = -1

    # 3. BLUR CHANNEL: MISSING_BLUR during high-speed whip/motion
    if "blur" in lock_set:
        for i in range(1, n):
            if not _in_range(i):
                continue
            if float(ref_p["speeds"][i]) >= 18.0 and float(ref_p["anisotropy"][i]) >= 0.42:
                if float(cand_p["anisotropy"][i]) < float(ref_p["anisotropy"][i]) - 0.25:
                    violations.append(
                        GateViolation(
                            code="MISSING_BLUR",
                            channel="blur",
                            t_start=i * dt,
                            t_end=i * dt,
                            frame_start=i,
                            frame_end=i,
                            severity=min(1.0, float(ref_p["anisotropy"][i] - cand_p["anisotropy"][i])),
                            message=f"Fast motion at f={i} ({i*dt:.2f}s) lacks directional motion blur (anisotropy {cand_p['anisotropy'][i]:.2f} vs ref {ref_p['anisotropy'][i]:.2f}).",
                            ref_value=f"aniso={ref_p['anisotropy'][i]:.2f}",
                            cand_value=f"aniso={cand_p['anisotropy'][i]:.2f}",
                        )
                    )

    # Apply explicit waivers & build transparent ACTIVE WAIVERS audit trail
    used_waivers: List[Dict[str, Any]] = []
    for v in violations:
        w_reason = _match_waiver(v, waivers, waive_all=waive_all)
        if w_reason is not None:
            v.waived = True
            v.waiver_reason = w_reason
            used_waivers.append({
                "code": v.code,
                "window": f"{v.t_start:.2f}s..{v.t_end:.2f}s",
                "reason": w_reason,
            })

    # v5.8 Waiver Budget Enforcement: prevent masking architectural defects with excessive !allow directives
    if waive_all is None and max_waivers > 0 and len(used_waivers) > max_waivers:
        violations.append(
            GateViolation(
                code="ERR_WAIVER_BUDGET_EXCEEDED",
                channel="rhythm",
                t_start=0.0,
                t_end=(n - 1) * dt,
                frame_start=0,
                frame_end=n - 1,
                severity=1.0,
                message=f"Waiver budget exceeded: {len(used_waivers)} waived violations > max_waivers={max_waivers}. Fix root scene/camera architecture instead of suppressing defects.",
                ref_value=f"max_waivers={max_waivers}",
                cand_value=f"waived={len(used_waivers)}",
            )
        )

    # Compute overall camera velocity correlation & cross-correlation timing lag metric
    rs_vec = ref_p["speeds"][1:n]
    cs_vec = cand_p["speeds"][1:n]
    best_lag_f = 0
    if float(np.std(rs_vec)) > 1e-4 and float(np.std(cs_vec)) > 1e-4:
        vel_corr = float(np.corrcoef(rs_vec, cs_vec)[0, 1])
        max_lag = min(45, max(0, len(rs_vec) // 3))
        if max_lag >= 1:
            r0 = rs_vec - float(np.mean(rs_vec))
            c0 = cs_vec - float(np.mean(cs_vec))
            best_score = vel_corr
            for lag in range(-max_lag, max_lag + 1):
                if lag == 0:
                    continue
                if lag > 0:
                    ra, ca = r0[:-lag], c0[lag:]
                else:
                    ra, ca = r0[-lag:], c0[:lag]
                denom = float(np.linalg.norm(ra) * np.linalg.norm(ca))
                if denom > 1e-6:
                    sc = float(np.dot(ra, ca) / denom)
                    if sc > best_score + 0.05:
                        best_score = sc
                        best_lag_f = lag
    else:
        vel_corr = 1.0 if float(np.mean(np.abs(rs_vec - cs_vec))) < 1.5 else 0.0

    unwaived = [v for v in violations if not v.waived]
    if not unwaived:
        status = "PASS_WITH_WAIVERS" if used_waivers else "PASS"
        exit_code = 0
    elif mode == "adapt":
        status = "ADAPT_ADVISORY"
        exit_code = 0
    else:
        status = "FAIL"
        exit_code = 2

    return ReferenceGateReport(
        status=status,
        exit_code=exit_code,
        mode=mode,
        locks=lock_set,
        ref_range=ref_range,
        fps=fps_f,
        frames_compared=n,
        violations=violations,
        active_waivers=used_waivers,
        metrics={
            "camera_speed_corr": round(vel_corr, 4),
            "timing_lag_frames": int(best_lag_f),
            "timing_lag_ms": round(best_lag_f * dt * 1000.0, 1),
            "max_local_pop_delta": round(float(max_local_pop_delta), 4),
            "ref_peak_speed_px": round(float(np.max(rs_vec)) if len(rs_vec) else 0.0, 2),
            "cand_peak_speed_px": round(float(np.max(cs_vec)) if len(cs_vec) else 0.0, 2),
        },
    )


def generate_audit_diff_strip(
    ref_frames: Sequence[np.ndarray],
    cand_frames: Sequence[np.ndarray],
    report: ReferenceGateReport,
    out_path: Path,
    max_windows: int = 4,
    window_frames: int = 7,
    thumb_w: int = 200,
) -> Path:
    """Render an auto-cropped 30fps side-by-side diff strip focusing on Top-K violating/divergent windows.

    Layout per window:
      Row 1: Reference frames
      Row 2: Absolute luminance-difference heatmap (highlights exact divergence)
      Row 3: Candidate frames
    """
    n = min(len(ref_frames), len(cand_frames))
    h0, w0 = ref_frames[0].shape[:2]
    thumb_h = max(48, int(round(thumb_w * h0 / max(1, w0))))

    # Pick center frames from highest-severity violations; fallback to evenly spaced if clean
    centers: List[Tuple[int, str]] = []
    sorted_v = sorted(report.violations, key=lambda x: (not x.waived, x.severity), reverse=True)
    for v in sorted_v:
        mid = (v.frame_start + v.frame_end) // 2
        if all(abs(mid - c[0]) >= window_frames for c in centers):
            tag = f"{v.code}{'(WAIVED)' if v.waived else ''} @f={mid}"
            centers.append((mid, tag))
        if len(centers) >= max_windows:
            break
    if not centers:
        step = max(1, n // max(1, max_windows))
        for k in range(min(max_windows, max(1, n))):
            f_c = min(n - 1, k * step + step // 2)
            centers.append((f_c, f"CLEAN_CHECK @f={f_c}"))

    pad = 8
    header_h = 24
    block_h = header_h + 3 * thumb_h + 2 * pad
    sheet_w = pad + window_frames * (thumb_w + pad)
    sheet_h = pad + len(centers) * (block_h + pad)

    canvas = Image.new("RGB", (sheet_w, sheet_h), (14, 18, 28))
    draw = ImageDraw.Draw(canvas)

    half = window_frames // 2
    for bi, (cf, tag) in enumerate(centers):
        y_top = pad + bi * (block_h + pad)
        draw.text((pad, y_top + 4), f"WINDOW {bi+1}: {tag}  |  STATUS={report.status}", fill=(248, 250, 252))
        f_start = max(0, min(n - window_frames, cf - half))
        for k in range(window_frames):
            fi = min(n - 1, f_start + k)
            x_left = pad + k * (thumb_w + pad)

            rf = Image.fromarray(np.asarray(ref_frames[fi], dtype=np.uint8)).resize((thumb_w, thumb_h), Image.BILINEAR)
            cf_img = Image.fromarray(np.asarray(cand_frames[fi], dtype=np.uint8)).resize((thumb_w, thumb_h), Image.BILINEAR)

            diff_arr = np.abs(np.asarray(rf, dtype=np.float32) - np.asarray(cf_img, dtype=np.float32)).mean(axis=-1)
            heat = np.zeros((thumb_h, thumb_w, 3), dtype=np.uint8)
            heat[..., 0] = np.clip(diff_arr * 2.5, 0, 255).astype(np.uint8)
            heat[..., 1] = np.clip(diff_arr * 0.9, 0, 255).astype(np.uint8)
            heat[..., 2] = np.clip(60.0 - diff_arr * 0.5, 0, 255).astype(np.uint8)
            hm_img = Image.fromarray(heat)

            canvas.paste(rf, (x_left, y_top + header_h))
            canvas.paste(hm_img, (x_left, y_top + header_h + thumb_h + 2))
            canvas.paste(cf_img, (x_left, y_top + header_h + 2 * thumb_h + 4))
            draw.text((x_left + 4, y_top + header_h + 2), f"REF f{fi}", fill=(250, 204, 21))
            draw.text((x_left + 4, y_top + header_h + 2 * thumb_h + 6), f"CAND f{fi}", fill=(56, 189, 248))

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(str(out_path))
    return out_path


def transfer_camera_to_kine(
    video_path: Path,
    max_frames: int = 0,
    target_w: int = 320,
    canvas_w: int = 1920,
    canvas_h: int = 1080,
) -> Dict[str, Any]:
    """Extract 8-DoF camera trajectory (pan X/Y, log-zoom, rotation) from a reference video via KINE-PULSE v1.1
    and emit ready-to-use KINE-SSA `#cam` tracks."""
    frames, fps, _, _ = decode_video_frames_ffmpeg(video_path, max_frames=max_frames, target_w=target_w)
    if len(frames) < 2:
        raise ValueError("Reference video needs at least 2 frames for camera transfer.")
    h, w = frames[0].shape[:2]
    scale_x = canvas_w / max(1.0, float(w))
    scale_y = canvas_h / max(1.0, float(h))

    pulse_eng = KinePulseEngine.load_int8(DEFAULT_PULSE_WEIGHTS_PATH) if DEFAULT_PULSE_WEIGHTS_PATH.exists() else None

    dx_l, dy_l, lz_l, rot_l = [0.0], [0.0], [0.0], [0.0]
    for i in range(1, len(frames)):
        c = estimate_camera_homography_8dof(frames[i - 1], frames[i])
        dx_l.append(float(c["dx_px"]) * scale_x)
        dy_l.append(-float(c["dy_px"]) * scale_y)  # KINE Y-up
        lz_l.append(float(c["log_zoom"]))
        rot_l.append(float(c["rot_deg"]))

    times = [i / max(1.0, float(fps)) for i in range(len(frames))]
    dur = round(times[-1], 4)
    cum_x = np.cumsum(dx_l).tolist()
    cum_y = np.cumsum(dy_l).tolist()
    cum_z = np.exp(np.cumsum(lz_l)).tolist()
    cum_r = np.cumsum(rot_l).tolist()

    def _fit_chan(vals: List[float]) -> Tuple[str, float, float]:
        if pulse_eng is not None:
            res = pulse_eng.fit_trajectory(times, vals)
            return res["curve_raw"], float(res["v0"]), float(res["v1"])
        return "~lin", float(vals[0]), float(vals[-1])

    lines = [
        f"; KINE-PULSE v1.1 8-DoF Camera Transfer from {video_path.name}",
        f"!canvas {canvas_w}x{canvas_h}@{int(round(fps))} dur={dur}s edge=mirror shutter=180",
        f"!scene master dur={dur}s",
        "#cam cam2d pos=(0,0) zoom=1.0 rot=0",
    ]
    tracks_meta: Dict[str, Any] = {}
    if float(np.ptp(cum_x)) > 12.0:
        c_raw, v0, v1 = _fit_chan(cum_x)
        lines.append(f"> #cam pos.x [0.0s..{dur}s] {v0:.1f} -> {v1:.1f} {c_raw}")
        tracks_meta["pos.x"] = {"v0": round(v0, 2), "v1": round(v1, 2), "curve": c_raw}
    if float(np.ptp(cum_y)) > 12.0:
        c_raw, v0, v1 = _fit_chan(cum_y)
        lines.append(f"> #cam pos.y [0.0s..{dur}s] {v0:.1f} -> {v1:.1f} {c_raw}")
        tracks_meta["pos.y"] = {"v0": round(v0, 2), "v1": round(v1, 2), "curve": c_raw}
    if float(np.ptp(cum_z)) > 0.03:
        c_raw, v0, v1 = _fit_chan(cum_z)
        lines.append(f"> #cam zoom *[0.0s..{dur}s] {max(0.1, v0):.3f} -> {max(0.1, v1):.3f} {c_raw}")
        tracks_meta["zoom"] = {"v0": round(v0, 4), "v1": round(v1, 4), "curve": c_raw}
    if float(np.ptp(cum_r)) > 1.0:
        c_raw, v0, v1 = _fit_chan(cum_r)
        lines.append(f"> #cam rot [0.0s..{dur}s] {v0:.2f} -> {v1:.2f} {c_raw}")
        tracks_meta["rot"] = {"v0": round(v0, 2), "v1": round(v1, 2), "curve": c_raw}

    return {
        "source": str(video_path),
        "fps": round(float(fps), 3),
        "frames": len(frames),
        "duration_sec": dur,
        "tracks": tracks_meta,
        "kine_source": "\n".join(lines) + "\n",
    }
