"""KINE-TP v1.0 External Video Frame-by-Frame Analyzer & Closed-Loop Diff Verifier.

Pure NumPy + Pillow (+ optional FFmpeg pipe for MP4 decoding; zero mandatory OpenCV/SciPy deps).
Capabilities:
- Sub-pixel FFT phase-correlation global camera motion decomposition (pan/whip vs. local object motion).
- Constant-velocity predictive multi-object tracker (identity persistence across fast motion & occlusion).
- Optical event detection: directional motion blur (M<S>), occlusion/tunneling (T#occ), shape morphing (MORPH),
  one-sided reveal/wipe (WIPE), luminance flash (FLASH), and hard-cut / whip carry-velocity transitions.
- Analytical curve fitting (`fit_trajectory_to_curve`) recovering sub-frame KINE v5.4 `CurveSpec` + `v_profile`.
- Stagger pattern grouping (`detect_stagger_patterns`) for repeated staggered entrances.
- Closed-loop diff verifier (`compute_closed_loop_diff`) producing compact `;DIFF` feedback for LLM `!patch`.
"""

from __future__ import annotations

import json
import math
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from ..curves import CurveSpec, eval_curve, synthesize_universal_curve
from .dsl import (
    KineTPProgram,
    TPCheckpoint,
    TPEntity,
    TPOpticalEvent,
    TPScene,
    TPSidecar,
    TPTrack,
    TPTransition,
    canonical_sha256,
    canonicalize_tp,
    dms_to_sec,
    sec_to_dms,
)
from .runtime import TemporalAnomaly, compute_sign_aware_kinesthetic_profile, detect_temporal_anomalies


@dataclass
class BlobObservation:
    frame_idx: int
    t_sec: float
    cx: float
    cy: float
    w: float
    h: float
    area: float
    aspect: float
    mean_rgb: Tuple[int, int, int]


@dataclass
class TrackedObject:
    track_id: str
    observations: List[BlobObservation] = field(default_factory=list)
    missing_frames: int = 0
    tunnel_events: List[Tuple[str, int]] = field(default_factory=list)
    morph_detected: bool = False
    wipe_detected: bool = False
    max_smear_px: float = 0.0


@dataclass
class VideoAnalysisResult:
    width: int
    height: int
    fps: float
    duration_sec: float
    camera_dx_per_frame: List[float]
    camera_dy_per_frame: List[float]
    transitions: List[Dict[str, Any]]
    anomalies: List[TemporalAnomaly]
    stagger_groups: List[Dict[str, Any]]
    tp_program: KineTPProgram
    tp_source: str


def decode_video_frames_ffmpeg(
    video_path: Path,
    max_frames: int = 0,
    target_w: Optional[int] = None,
    start_sec: float = 0.0,
    duration_sec: Optional[float] = None,
) -> Tuple[List[np.ndarray], float, int, int]:
    """Decode RGB8 frames from an external MP4/MOV/WebM file using FFmpeg subprocess.

    v5.8: `max_frames=0` decodes the full video duration without silently truncating at 360 frames (12s).
    Supports frame-accurate `start_sec` and `duration_sec` slicing.
    """
    probe_cmd = [
        "ffprobe",
        "-v",
        "error",
        "-select_streams",
        "v:0",
        "-show_entries",
        "stream=width,height,r_frame_rate",
        "-of",
        "json",
        str(video_path),
    ]
    p_out = subprocess.check_output(probe_cmd, stderr=subprocess.STDOUT)
    info = json.loads(p_out.decode("utf-8"))
    stream = info["streams"][0]
    src_w = int(stream["width"])
    src_h = int(stream["height"])
    num, den = (stream.get("r_frame_rate", "60/1").split("/") + ["1"])[:2]
    fps = float(num) / max(1.0, float(den))

    w = src_w
    h = src_h
    vf_args: List[str] = []
    if target_w and target_w < src_w:
        w = int(target_w)
        h = max(2, int(round(src_h * (w / float(src_w)))) & ~1)
        vf_args = ["-vf", f"scale={w}:{h}"]

    seek_args: List[str] = []
    if start_sec and float(start_sec) > 0.0:
        seek_args.extend(["-ss", f"{float(start_sec):.6f}"])
    if duration_sec is not None and float(duration_sec) > 0.0:
        seek_args.extend(["-t", f"{float(duration_sec):.6f}"])
    limit_args: List[str] = ["-frames:v", str(int(max_frames))] if (max_frames and int(max_frames) > 0) else []

    dec_cmd = [
        "ffmpeg",
        "-v",
        "error",
        "-i",
        str(video_path),
        *seek_args,
        *vf_args,
        *limit_args,
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-",
    ]
    raw = subprocess.check_output(dec_cmd)
    frame_bytes = w * h * 3
    n_frames = len(raw) // frame_bytes
    frames: List[np.ndarray] = []
    for i in range(n_frames):
        chunk = raw[i * frame_bytes : (i + 1) * frame_bytes]
        frames.append(np.frombuffer(chunk, dtype=np.uint8).reshape((h, w, 3)).copy())
    return frames, fps, w, h


def estimate_global_camera_shift(frame_a: np.ndarray, frame_b: np.ndarray) -> Tuple[float, float, float]:
    """Sub-pixel 2D FFT phase correlation returning (dx_px, dy_px, peak_confidence)."""
    a = np.asarray(frame_a, dtype=np.float32)
    b = np.asarray(frame_b, dtype=np.float32)
    if a.ndim == 3:
        a = 0.299 * a[..., 0] + 0.587 * a[..., 1] + 0.114 * a[..., 2]
        b = 0.299 * b[..., 0] + 0.587 * b[..., 1] + 0.114 * b[..., 2]

    # Downsample if very large for fast CPU FFT
    step = max(1, min(a.shape[0], a.shape[1]) // 160)
    a_s = a[::step, ::step]
    b_s = b[::step, ::step]
    h, w = a_s.shape
    if h < 8 or w < 8:
        return (0.0, 0.0, 0.0)

    win_y = np.hanning(h)[:, None]
    win_x = np.hanning(w)[None, :]
    win = win_y * win_x
    fa = np.fft.rfft2((a_s - a_s.mean()) * win)
    fb = np.fft.rfft2((b_s - b_s.mean()) * win)
    cross = fa * np.conj(fb)
    mag = np.abs(cross)
    cross /= np.maximum(mag, 1e-8)
    corr = np.fft.irfft2(cross, s=(h, w))

    peak_idx = int(np.argmax(corr))
    py, px = divmod(peak_idx, w)
    conf = float(corr[py, px])

    # Parabolic sub-pixel peak refinement
    def _quad_off(c_m: float, c_0: float, c_p: float) -> float:
        denom = c_m - 2.0 * c_0 + c_p
        if abs(denom) < 1e-9:
            return 0.0
        return max(-0.5, min(0.5, 0.5 * (c_m - c_p) / denom))

    off_y = _quad_off(float(corr[(py - 1) % h, px]), conf, float(corr[(py + 1) % h, px]))
    off_x = _quad_off(float(corr[py, (px - 1) % w]), conf, float(corr[py, (px + 1) % w]))

    dy = (py + off_y) if py <= h // 2 else (py + off_y - h)
    dx = (px + off_x) if px <= w // 2 else (px + off_x - w)
    # Negate because phase shift of B relative to A is -delta_pos
    return (round(-dx * step, 3), round(-dy * step, 3), round(conf, 4))


def _segment_foreground_blobs(
    frame_rgb: np.ndarray,
    bg_rgb: np.ndarray,
    frame_idx: int,
    t_sec: float,
    diff_thresh: float = 28.0,
    min_area: int = 24,
) -> List[BlobObservation]:
    """Fast pure-NumPy 4-connected foreground blob segmentation against background color."""
    arr = np.asarray(frame_rgb, dtype=np.float32)
    h, w = arr.shape[:2]
    # Downsample grid for fast connected-component BFS
    scale = max(1, min(h, w) // 120)
    small = arr[::scale, ::scale]
    sh, sw = small.shape[:2]
    dist = np.max(np.abs(small - bg_rgb[None, None, :]), axis=-1)
    mask = dist > diff_thresh

    visited = np.zeros((sh, sw), dtype=bool)
    blobs: List[BlobObservation] = []
    ys_all, xs_all = np.where(mask)
    min_a_s = max(2, min_area // (scale * scale))

    for sy, sx in zip(ys_all.tolist(), xs_all.tolist()):
        if visited[sy, sx]:
            continue
        # Iterative BFS flood-fill
        stack = [(sy, sx)]
        visited[sy, sx] = True
        pts_y: List[int] = []
        pts_x: List[int] = []
        while stack:
            cy_i, cx_i = stack.pop()
            pts_y.append(cy_i)
            pts_x.append(cx_i)
            for ny, nx in ((cy_i - 1, cx_i), (cy_i + 1, cx_i), (cy_i, cx_i - 1), (cy_i, cx_i + 1)):
                if 0 <= ny < sh and 0 <= nx < sw and mask[ny, nx] and not visited[ny, nx]:
                    visited[ny, nx] = True
                    stack.append((ny, nx))

        if len(pts_x) < min_a_s:
            continue
        x0, x1 = min(pts_x) * scale, (max(pts_x) + 1) * scale
        y0, y1 = min(pts_y) * scale, (max(pts_y) + 1) * scale
        bw = max(1.0, float(x1 - x0))
        bh = max(1.0, float(y1 - y0))
        cx = (float(np.mean(pts_x)) + 0.5) * scale - 0.5 * w
        cy = 0.5 * h - (float(np.mean(pts_y)) + 0.5) * scale  # KINE Y-up centered coords
        area = float(len(pts_x) * scale * scale)
        rgb_mean = small[pts_y, pts_x].mean(axis=0)
        blobs.append(
            BlobObservation(
                frame_idx=frame_idx,
                t_sec=t_sec,
                cx=round(cx, 2),
                cy=round(cy, 2),
                w=round(bw, 2),
                h=round(bh, 2),
                area=round(area, 1),
                aspect=round(bw / max(1.0, bh), 4),
                mean_rgb=(int(round(rgb_mean[0])), int(round(rgb_mean[1])), int(round(rgb_mean[2]))),
            )
        )
    blobs.sort(key=lambda b: b.area, reverse=True)
    return blobs[:12]


def fit_trajectory_to_curve(
    times_sec: Sequence[float],
    values: Sequence[float],
) -> Tuple[str, CurveSpec, float]:
    """Fit an observed 1D trajectory to KINE v5.4 universal 4-axis curve (`~u(...)`) or `~bz(...)`.

    Returns (tp_curve_raw, CurveSpec, rmse_normalized).
    """
    n = len(times_sec)
    if n < 2:
        return ("~lin", CurveSpec("linear", (), "lin"), 0.0)
    t0 = float(times_sec[0])
    t1 = float(times_sec[-1])
    dur = max(1e-6, t1 - t0)
    v0 = float(values[0])
    v1 = float(values[-1])
    span = v1 - v0
    if abs(span) < 1e-4:
        return ("~lin", CurveSpec("linear", (), "lin"), 0.0)

    taus = np.array([(float(t) - t0) / dur for t in times_sec], dtype=np.float64)
    ys = np.array([(float(v) - v0) / span for v in values], dtype=np.float64)

    # Detect step / instantaneous jump
    diffs = np.abs(np.diff(ys))
    if len(diffs) >= 2 and float(diffs.max()) > 0.85 and float(np.sum(diffs > 0.05)) <= 1:
        return ("~step", CurveSpec("step", (), "step"), 0.0)

    has_anticipation = bool(np.min(ys) < -0.04)
    has_overshoot = bool(np.max(ys) > 1.04)

    candidates: List[Tuple[str, CurveSpec]] = [("~lin", CurveSpec("linear", (), "lin"))]
    onsets = ["a"] if has_anticipation else ["w", "i", "s"]
    settles = [f"o({int(min(450, max(60, round((float(np.max(ys))-1.0)*1000))))})"] if has_overshoot else ["s", "g"]

    on_full = {"w": "weighted", "i": "impulse", "a": "anticipation", "s": "steady"}
    for on_c in onsets:
        for pk in (150, 220, 300, 420, 550, 750):
            for sh in (250, 550, 780, 900):
                for st_c in settles:
                    st_full = "stop" if st_c == "s" else ("glide" if st_c == "g" else f"overshoot({int(st_c[2:-1])/1000.0:.3f})")
                    spec = synthesize_universal_curve(on_full[on_c], pk / 1000.0, sh / 1000.0, st_full)
                    candidates.append((f"~u({on_c},{pk},{sh},{st_c})", spec))

    if has_overshoot:
        for st_m in (650, 800, 950):
            for ov_m in (100, 180, 280):
                candidates.append((f"~sp({st_m},{ov_m})", CurveSpec("spring", (st_m / 1000.0, ov_m / 1000.0), "sp")))

    best_raw = "~lin"
    best_spec = CurveSpec("linear", (), "lin")
    best_err = 1e9

    for raw_c, spec in candidates:
        preds = np.array([eval_curve(spec, float(tau)).p for tau in taus], dtype=np.float64)
        rmse = float(np.sqrt(np.mean((preds - ys) ** 2)))
        if rmse < best_err:
            best_err = rmse
            best_raw = raw_c
            best_spec = spec

    return (best_raw, best_spec, round(best_err, 5))


def detect_stagger_patterns(
    tracks: Sequence[TPTrack],
    tol_dms: int = 60,
) -> List[Dict[str, Any]]:
    """Detect repeated staggered entrance patterns (same channel, curve, and constant delta-t)."""
    by_sig: Dict[Tuple[str, str], List[TPTrack]] = {}
    for tr in tracks:
        if tr.op == "~":
            continue
        by_sig.setdefault((tr.chan, tr.curve_raw), []).append(tr)

    groups: List[Dict[str, Any]] = []
    for (chan, curve_raw), trs in by_sig.items():
        if len(trs) < 3:
            continue
        ordered = sorted(trs, key=lambda x: x.t0_dms)
        deltas = [ordered[i + 1].t0_dms - ordered[i].t0_dms for i in range(len(ordered) - 1)]
        if not deltas or min(deltas) <= 0:
            continue
        mean_d = sum(deltas) / float(len(deltas))
        if all(abs(d - mean_d) <= tol_dms for d in deltas):
            groups.append(
                {
                    "chan": chan,
                    "curve": curve_raw,
                    "entities": [t.target_id for t in ordered],
                    "stagger_dms": int(round(mean_d)),
                    "stagger_ms": round(mean_d * 0.1, 2),
                }
            )
    return groups


def _try_load_pulse_engine():
    try:
        from .pulse_model import DEFAULT_PULSE_WEIGHTS_PATH, KinePulseEngine
        if DEFAULT_PULSE_WEIGHTS_PATH.exists():
            return KinePulseEngine.load_int8(DEFAULT_PULSE_WEIGHTS_PATH)
    except Exception:
        return None
    return None


def analyze_video_frames_to_tp(
    frames_rgb: Sequence[np.ndarray],
    fps: float = 60.0,
    timestamps_sec: Optional[Sequence[float]] = None,
    backend: str = "auto",
) -> VideoAnalysisResult:
    """Analyze a sequence of RGB frames into a structured KINE-TP v1.0 draft + telemetry."""
    if not frames_rgb:
        raise ValueError("analyze_video_frames_to_tp requires at least 1 frame")

    h, w = frames_rgb[0].shape[:2]
    n_frames = len(frames_rgb)
    dt_nom = 1.0 / max(1.0, float(fps))
    dur_sec = round(n_frames * dt_nom, 6)

    # Estimate background color from border pixels of frame 0
    f0 = np.asarray(frames_rgb[0], dtype=np.float32)
    border = np.concatenate([f0[0, :, :], f0[-1, :, :], f0[:, 0, :], f0[:, -1, :]], axis=0)
    bg_rgb = np.median(border, axis=0)
    bg_hex = f"#{int(bg_rgb[0]):02X}{int(bg_rgb[1]):02X}{int(bg_rgb[2]):02X}"

    pulse_eng = None
    if backend in ("auto", "pulse"):
        pulse_eng = _try_load_pulse_engine()
        if backend == "pulse" and pulse_eng is None:
            raise RuntimeError("KINE-PULSE weights not found; use backend='auto' or 'classic'.")

    # 1. Global camera motion + transitions + anomalies
    anomalies = detect_temporal_anomalies(frames_rgb, fps=fps, timestamps_sec=timestamps_sec)
    cam_dx: List[float] = [0.0]
    cam_dy: List[float] = [0.0]
    cam_records: List[Dict[str, float]] = [{"dx_px": 0.0, "dy_px": 0.0, "log_zoom": 0.0, "inlier_ratio": 1.0}]
    transitions: List[Dict[str, Any]] = []

    if pulse_eng is not None:
        from .pulse_model import compute_boundary_frame_features, estimate_camera_homography_8dof
        for i in range(1, n_frames):
            crec = estimate_camera_homography_8dof(frames_rgb[i - 1], frames_rgb[i])
            cam_records.append(crec)
            cam_dx.append(float(crec["dx_px"]))
            cam_dy.append(float(crec["dy_px"]))
        b_feats = compute_boundary_frame_features(frames_rgb, cam_records)
        b_preds = pulse_eng.predict_boundaries(b_feats)
        for i in range(1, n_frames):
            bp = b_preds[i]
            lbl = bp["label"]
            t_s = timestamps_sec[i] if (timestamps_sec and i < len(timestamps_sec)) else (i * dt_nom)
            if lbl == "hard_cut" and bp["conf"] >= 0.55:
                transitions.append({"kind": "trans.hard_cut", "frame": i, "t_dms": sec_to_dms(t_s), "conf": bp["conf"]})
            elif lbl == "trans_whip" and bp["conf"] >= 0.50:
                dx = cam_dx[i]
                dy = cam_dy[i]
                direction = "L" if dx < 0 else ("R" if dx > 0 else ("U" if dy > 0 else "D"))
                transitions.append(
                    {"kind": "trans.whip", "frame": i, "t_dms": sec_to_dms(t_s), "dir": direction, "speed_px": round(math.hypot(dx, dy), 1), "conf": bp["conf"]}
                )
            elif lbl == "micro_flash" and bp["conf"] >= 0.60:
                transitions.append({"kind": "fx.flash", "frame": i, "t_dms": sec_to_dms(t_s), "conf": bp["conf"]})
    else:
        for i in range(1, n_frames):
            dx, dy, conf = estimate_global_camera_shift(frames_rgb[i - 1], frames_rgb[i])
            cam_dx.append(dx)
            cam_dy.append(dy)
            spd = math.hypot(dx, dy)
            t_s = timestamps_sec[i] if (timestamps_sec and i < len(timestamps_sec)) else (i * dt_nom)
            mad = float(np.mean(np.abs(frames_rgb[i].astype(np.float32) - frames_rgb[i - 1].astype(np.float32)))) / 255.0
            if mad > 0.30 and conf < 0.25:
                transitions.append({"kind": "trans.hard_cut", "frame": i, "t_dms": sec_to_dms(t_s)})
            elif spd > 28.0 and conf >= 0.20:
                direction = "L" if dx < 0 else ("R" if dx > 0 else ("U" if dy > 0 else "D"))
                transitions.append(
                    {"kind": "trans.whip", "frame": i, "t_dms": sec_to_dms(t_s), "dir": direction, "speed_px": round(spd, 1)}
                )

    # 2. Constant-velocity predictive multi-object tracking
    active_tracks: List[TrackedObject] = []
    next_id = 1
    for i, fr in enumerate(frames_rgb):
        t_s = timestamps_sec[i] if (timestamps_sec and i < len(timestamps_sec)) else (i * dt_nom)
        blobs = _segment_foreground_blobs(fr, bg_rgb, i, t_s)
        matched_blob_idx: set[int] = set()

        for tr_obj in active_tracks:
            if not tr_obj.observations:
                continue
            last = tr_obj.observations[-1]
            # Constant-velocity prediction across missing frames (occlusion persistence!)
            if len(tr_obj.observations) >= 2:
                prev = tr_obj.observations[-2]
                df = max(1, last.frame_idx - prev.frame_idx)
                vx = (last.cx - prev.cx) / df
                vy = (last.cy - prev.cy) / df
            else:
                vx, vy = 0.0, 0.0
            gap = max(1, i - last.frame_idx)
            pred_x = last.cx + vx * gap
            pred_y = last.cy + vy * gap

            best_bi = -1
            best_dist = 1e9
            max_gate = max(90.0, 2.5 * math.hypot(vx, vy) * gap + 45.0)
            for bi, bl in enumerate(blobs):
                if bi in matched_blob_idx:
                    continue
                d = math.hypot(bl.cx - pred_x, bl.cy - pred_y)
                if d < best_dist and d <= max_gate:
                    best_dist = d
                    best_bi = bi

            if best_bi >= 0:
                bl = blobs[best_bi]
                matched_blob_idx.add(best_bi)
                # Detect tunnel pass if object reappeared on opposite side after missing frames
                if tr_obj.missing_frames > 0:
                    # Find potential occluder near midpoint
                    mid_x = 0.5 * (last.cx + bl.cx)
                    mid_y = 0.5 * (last.cy + bl.cy)
                    for other in active_tracks:
                        if other.track_id == tr_obj.track_id or not other.observations:
                            continue
                        ob = other.observations[-1]
                        if abs(mid_x - ob.cx) <= 0.65 * ob.w + 30 and abs(mid_y - ob.cy) <= 0.65 * ob.h + 30:
                            tr_obj.tunnel_events.append((other.track_id, sec_to_dms(0.5 * (last.t_sec + bl.t_sec))))
                            break
                tr_obj.missing_frames = 0
                step_spd = math.hypot(bl.cx - last.cx, bl.cy - last.cy) / max(1, bl.frame_idx - last.frame_idx)
                if step_spd >= 1.5:
                    tr_obj.max_smear_px = max(tr_obj.max_smear_px, 0.5 * step_spd)
                tr_obj.observations.append(bl)
            else:
                tr_obj.missing_frames += 1

        for bi, bl in enumerate(blobs):
            if bi not in matched_blob_idx:
                active_tracks.append(TrackedObject(track_id=f"obj{next_id}", observations=[bl]))
                next_id += 1

    # 3. Synthesize KINE-TP v1.0 Program
    tp = KineTPProgram(
        timebase_hz=10000,
        width=w,
        height=h,
        fps=int(round(fps)),
        dur_dms=sec_to_dms(dur_sec),
        bg_color=bg_hex,
    )
    tp.scenes["s1"] = TPScene(id="s1", dur_dms=tp.dur_dms, start_dms=0)
    tp.scene_order = ["s1"]
    tp.entities["cam"] = TPEntity(id="cam", kind="cam2d", scene_id="s1", props={"pos": (0.0, 0.0), "zoom": 1.0})

    # Fit global camera motion if significant
    cum_cx = np.cumsum(cam_dx)
    cum_cy = np.cumsum(cam_dy)
    times_all = [timestamps_sec[i] if (timestamps_sec and i < len(timestamps_sec)) else (i * dt_nom) for i in range(n_frames)]
    if float(np.ptp(cum_cx)) > 15.0:
        if pulse_eng is not None:
            _res_c = pulse_eng.fit_trajectory(times_all, cum_cx.tolist())
            c_raw, c_spec = _res_c["curve_raw"], _res_c["spec"]
        else:
            c_raw, c_spec, _ = fit_trajectory_to_curve(times_all, cum_cx.tolist())
        vp, gx10, suf = compute_sign_aware_kinesthetic_profile(c_spec)
        tp.tracks.append(
            TPTrack(
                target_id="cam",
                chan="px",
                kine_prop="pos.x",
                scene_id="s1",
                op="=",
                t0_expr="0",
                t1_expr=f"+{tp.dur_dms}",
                t0_dms=0,
                t1_dms=tp.dur_dms,
                v_from=round(float(cum_cx[0]), 1),
                v_to=round(float(cum_cx[-1]), 1),
                curve_raw=c_raw,
                curve_spec=c_spec,
                sidecar=TPSidecar(v_profile=vp, gamma_x10=gx10, morph_suffix=suf),
            )
        )
    if float(np.ptp(cum_cy)) > 15.0:
        if pulse_eng is not None:
            _res_cy = pulse_eng.fit_trajectory(times_all, cum_cy.tolist())
            cy_raw, cy_spec = _res_cy["curve_raw"], _res_cy["spec"]
        else:
            cy_raw, cy_spec, _ = fit_trajectory_to_curve(times_all, cum_cy.tolist())
        vpy, gy10, sufy = compute_sign_aware_kinesthetic_profile(cy_spec)
        tp.tracks.append(
            TPTrack(
                target_id="cam",
                chan="py",
                kine_prop="pos.y",
                scene_id="s1",
                op="=",
                t0_expr="0",
                t1_expr=f"+{tp.dur_dms}",
                t0_dms=0,
                t1_dms=tp.dur_dms,
                v_from=round(float(cum_cy[0]), 1),
                v_to=round(float(cum_cy[-1]), 1),
                curve_raw=cy_raw,
                curve_spec=cy_spec,
                sidecar=TPSidecar(v_profile=vpy, gamma_x10=gy10, morph_suffix=sufy),
            )
        )

    # Fit tracked objects
    for z_idx, tobj in enumerate(active_tracks, start=1):
        obs = tobj.observations
        if len(obs) < 2:
            continue
        o0 = obs[0]
        fill_hex = f"#{o0.mean_rgb[0]:02X}{o0.mean_rgb[1]:02X}{o0.mean_rgb[2]:02X}"

        # Detect MORPH (aspect ratio changes significantly while centroid stays coherent)
        aspects = [b.aspect for b in obs]
        areas = [b.area for b in obs]
        aspect_ratio_change = max(aspects) / max(1e-4, min(aspects))
        area_ratio_change = max(areas) / max(1e-4, min(areas))
        if aspect_ratio_change > 1.45 and tobj.max_smear_px < 10.0:
            tobj.morph_detected = True
        elif area_ratio_change > 1.60 and abs(obs[-1].cx - o0.cx) < 0.6 * max(obs[-1].w, o0.w):
            tobj.wipe_detected = True

        ekind = "morph" if tobj.morph_detected else "rect"
        tp.entities[tobj.track_id] = TPEntity(
            id=tobj.track_id,
            kind=ekind,
            scene_id="s1",
            props={"pos": (o0.cx, o0.cy), "box": (o0.w, o0.h), "fill": fill_hex, "z": z_idx},
        )

        ts = [b.t_sec for b in obs]
        xs = [b.cx for b in obs]
        ys = [b.cy for b in obs]
        t0_d = sec_to_dms(ts[0])
        t1_d = sec_to_dms(ts[-1])
        dur_d = max(1, t1_d - t0_d)

        opt_evs: List[TPOpticalEvent] = []
        if tobj.max_smear_px >= 0.75:
            opt_evs.append(TPOpticalEvent("M", value=max(1.0, round(tobj.max_smear_px))))
        for oid, tc in tobj.tunnel_events:
            opt_evs.append(TPOpticalEvent("T", other_id=oid, t_dms=tc))
        if tobj.morph_detected:
            opt_evs.append(TPOpticalEvent("MORPH", extra="0..1"))
        if tobj.wipe_detected:
            opt_evs.append(TPOpticalEvent("WIPE", extra="reveal"))

        if abs(xs[-1] - xs[0]) > 4.0:
            if pulse_eng is not None:
                _rx = pulse_eng.fit_trajectory(ts, xs)
                c_raw, c_spec = _rx["curve_raw"], _rx["spec"]
            else:
                c_raw, c_spec, _ = fit_trajectory_to_curve(ts, xs)
            vp, gx10, suf = compute_sign_aware_kinesthetic_profile(c_spec)
            tp.tracks.append(
                TPTrack(
                    target_id=tobj.track_id,
                    chan="px",
                    kine_prop="pos.x",
                    scene_id="s1",
                    op="=",
                    t0_expr=str(t0_d),
                    t1_expr=f"+{dur_d}",
                    t0_dms=t0_d,
                    t1_dms=t1_d,
                    v_from=xs[0],
                    v_to=xs[-1],
                    curve_raw=c_raw,
                    curve_spec=c_spec,
                    sidecar=TPSidecar(v_profile=vp, gamma_x10=gx10, morph_suffix=suf, optical=list(opt_evs)),
                )
            )
        if abs(ys[-1] - ys[0]) > 4.0:
            if pulse_eng is not None:
                _ry = pulse_eng.fit_trajectory(ts, ys)
                c_raw, c_spec = _ry["curve_raw"], _ry["spec"]
            else:
                c_raw, c_spec, _ = fit_trajectory_to_curve(ts, ys)
            vp, gx10, suf = compute_sign_aware_kinesthetic_profile(c_spec)
            tp.tracks.append(
                TPTrack(
                    target_id=tobj.track_id,
                    chan="py",
                    kine_prop="pos.y",
                    scene_id="s1",
                    op="=",
                    t0_expr=str(t0_d),
                    t1_expr=f"+{dur_d}",
                    t0_dms=t0_d,
                    t1_dms=t1_d,
                    v_from=ys[0],
                    v_to=ys[-1],
                    curve_raw=c_raw,
                    curve_spec=c_spec,
                    sidecar=TPSidecar(v_profile=vp, gamma_x10=gx10, morph_suffix=suf),
                )
            )
        if tobj.morph_detected:
            c_raw, c_spec, _ = fit_trajectory_to_curve(ts, aspects)
            vp, gx10, suf = compute_sign_aware_kinesthetic_profile(c_spec)
            tp.tracks.append(
                TPTrack(
                    target_id=tobj.track_id,
                    chan="t",
                    kine_prop="t",
                    scene_id="s1",
                    op="=",
                    t0_expr=str(t0_d),
                    t1_expr=f"+{dur_d}",
                    t0_dms=t0_d,
                    t1_dms=t1_d,
                    v_from=0.0,
                    v_to=1.0,
                    curve_raw=c_raw,
                    curve_spec=c_spec,
                    sidecar=TPSidecar(v_profile=vp, gamma_x10=gx10, morph_suffix=suf, optical=[TPOpticalEvent("MORPH", extra="0..1")]),
                )
            )

    stagger_groups = detect_stagger_patterns(tp.tracks)
    tp_text = canonicalize_tp(tp, include_sidecars=True)
    tp.canonical_sha256 = canonical_sha256(tp_text)
    tp.raw_source = tp_text

    return VideoAnalysisResult(
        width=w,
        height=h,
        fps=fps,
        duration_sec=dur_sec,
        camera_dx_per_frame=cam_dx,
        camera_dy_per_frame=cam_dy,
        transitions=transitions,
        anomalies=anomalies,
        stagger_groups=stagger_groups,
        tp_program=tp,
        tp_source=tp_text,
    )


def analyze_video_file_to_tp(
    video_path: Path,
    max_frames: int = 0,
    target_w: int = 480,
    backend: str = "auto",
) -> VideoAnalysisResult:
    """Decode an external MP4/video file via FFmpeg and analyze frame-by-frame to KINE-TP v1.0."""
    frames, fps, _, _ = decode_video_frames_ffmpeg(video_path, max_frames=max_frames, target_w=target_w)
    return analyze_video_frames_to_tp(frames, fps=fps, backend=backend)


def compute_closed_loop_diff(
    ref_tp: KineTPProgram,
    cand_tp: KineTPProgram,
) -> Dict[str, Any]:
    """Closed-Loop Diff Verifier: compare reference KINE-TP vs candidate KINE-TP and emit compact `;DIFF` lines."""
    diffs: List[str] = []
    details: List[Dict[str, Any]] = []

    cand_by_op: Dict[Tuple[str, str, str], List[TPTrack]] = {}
    cand_by_ch: Dict[Tuple[str, str], List[TPTrack]] = {}
    for tr in cand_tp.tracks:
        cand_by_op.setdefault((tr.target_id, tr.chan, tr.op), []).append(tr)
        cand_by_ch.setdefault((tr.target_id, tr.chan), []).append(tr)

    for rtr in ref_tp.tracks:
        pool = cand_by_op.get((rtr.target_id, rtr.chan, rtr.op)) or cand_by_ch.get((rtr.target_id, rtr.chan))
        ctr = min(pool, key=lambda c: abs(c.t0_dms - rtr.t0_dms)) if pool else None
        if ctr is None:
            diffs.append(f";DIFF #{rtr.target_id}.{rtr.chan} MISSING_TRACK ref={rtr.t0_dms}..{rtr.t1_dms}")
            details.append({"entity": rtr.target_id, "chan": rtr.chan, "issue": "MISSING_TRACK"})
            continue

        dt0_ms = round((ctr.t0_dms - rtr.t0_dms) * 0.1, 2)
        ddur_ms = round(((ctr.t1_dms - ctr.t0_dms) - (rtr.t1_dms - rtr.t0_dms)) * 0.1, 2)
        _, rg, _ = compute_sign_aware_kinesthetic_profile(rtr.curve_spec)
        _, cg, _ = compute_sign_aware_kinesthetic_profile(ctr.curve_spec)
        dg = round((cg - rg) * 0.1, 2)

        if abs(dt0_ms) >= 2.0 or abs(ddur_ms) >= 5.0 or abs(dg) >= 0.4:
            diffs.append(
                f";DIFF #{rtr.target_id}.{rtr.chan} t0:{dt0_ms:+.1f}ms dur:{ddur_ms:+.1f}ms peak_v:{dg:+.1f}x"
            )
            details.append(
                {
                    "entity": rtr.target_id,
                    "chan": rtr.chan,
                    "dt0_ms": dt0_ms,
                    "ddur_ms": ddur_ms,
                    "dpeak_v": dg,
                }
            )

    return {
        "status": "MATCH" if not diffs else "DIFF",
        "diff_count": len(diffs),
        "diff_lines": diffs,
        "details": details,
    }
