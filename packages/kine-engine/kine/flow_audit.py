"""KINE Engine v10.3.0 — Optical Flow Velocity Profile Auditor (`kine/flow_audit.py`).

Extracts frame-by-frame motion velocity (p90 px/frame) from reference and candidate
videos using OpenCV Farneback optical flow (with pure-NumPy gradient fallback),
computes per-10-frame block velocity profiles, Spike Ratio (peak/mean), Dead Frame
counts (< 1.0 px/f), recommends calibrated Smooth Bezier presets, and compares
candidate renders against references to expose overly sharp graphs or dead stops.
"""

from __future__ import annotations

import json
import math
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

try:
    import cv2  # type: ignore
    _HAS_CV2 = True
except Exception:
    cv2 = None  # type: ignore
    _HAS_CV2 = False


def _decode_frames_gray(
    video_path: Path,
    *,
    max_width: int = 384,
    max_frames: int = 0,
) -> Tuple[List[np.ndarray], float, float, Tuple[int, int]]:
    """Decode video into grayscale float32 frames plus (fps, scale_to_native, (orig_w, orig_h))."""
    p = Path(video_path)
    if not p.exists():
        raise FileNotFoundError(f"Video not found: {p}")

    if _HAS_CV2:
        cap = cv2.VideoCapture(str(p))
        if not cap.isOpened():
            raise RuntimeError(f"OpenCV failed to open video: {p}")
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
        if not math.isfinite(fps) or fps <= 0.0:
            fps = 30.0
        orig_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        orig_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        frames: List[np.ndarray] = []
        scale_to_native = 1.0
        while True:
            ok, bgr = cap.read()
            if not ok or bgr is None:
                break
            if orig_w == 0 or orig_h == 0:
                orig_h, orig_w = bgr.shape[:2]
            gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
            h, w = gray.shape
            if max_width > 0 and w > max_width:
                scale = max_width / float(w)
                scale_to_native = 1.0 / scale
                new_h = max(16, int(round(h * scale)))
                gray = cv2.resize(gray, (max_width, new_h), interpolation=cv2.INTER_AREA)
            frames.append(gray)
            if max_frames > 0 and len(frames) >= max_frames:
                break
        cap.release()
        return frames, fps, scale_to_native, (orig_w, orig_h)

    # Pure-NumPy + ffprobe/ffmpeg fallback when OpenCV is unavailable
    probe = subprocess.run(
        [
            "ffprobe", "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=width,height,r_frame_rate",
            "-of", "json", str(p),
        ],
        capture_output=True, text=True, check=True,
    )
    info = json.loads(probe.stdout)["streams"][0]
    orig_w, orig_h = int(info["width"]), int(info["height"])
    num, _, den = str(info.get("r_frame_rate", "30/1")).partition("/")
    fps = float(num) / max(1.0, float(den or 1.0))
    out_w = min(orig_w, max_width) if max_width > 0 else orig_w
    scale_to_native = orig_w / float(max(1, out_w))
    out_h = max(16, int(round(orig_h / scale_to_native)))
    cmd = [
        "ffmpeg", "-v", "error", "-i", str(p),
        "-vf", f"scale={out_w}:{out_h},format=gray",
        "-f", "rawvideo", "-pix_fmt", "gray", "-",
    ]
    raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    frame_bytes = out_w * out_h
    n_avail = len(raw) // max(1, frame_bytes)
    if max_frames > 0:
        n_avail = min(n_avail, max_frames)
    frames = [
        np.frombuffer(raw[i * frame_bytes:(i + 1) * frame_bytes], dtype=np.uint8).reshape((out_h, out_w))
        for i in range(n_avail)
    ]
    return frames, fps, scale_to_native, (orig_w, orig_h)


def _compute_pair_flow_p90(prev_gray: np.ndarray, curr_gray: np.ndarray, scale_to_native: float) -> float:
    """Compute 90th-percentile optical flow magnitude (px/frame in native resolution)."""
    if _HAS_CV2:
        flow = cv2.calcOpticalFlowFarneback(
            prev_gray,
            curr_gray,
            None,
            pyr_scale=0.5,
            levels=3,
            winsize=15,
            iterations=3,
            poly_n=5,
            poly_sigma=1.2,
            flags=0,
        )
        mag = np.hypot(flow[..., 0], flow[..., 1]) * scale_to_native
        val = float(np.percentile(mag, 90))
        return val if math.isfinite(val) else 0.0

    # Pure-NumPy gradient optical flow fallback (Horn-Schunck local magnitude estimate)
    p = prev_gray.astype(np.float32)
    c = curr_gray.astype(np.float32)
    it = c - p
    ix = 0.5 * (np.roll(p, -1, axis=1) - np.roll(p, 1, axis=1))
    iy = 0.5 * (np.roll(p, -1, axis=0) - np.roll(p, 1, axis=0))
    grad_sq = ix * ix + iy * iy + 25.0
    mag = (np.abs(it) / np.sqrt(grad_sq)) * scale_to_native
    val = float(np.percentile(mag, 90))
    return val if math.isfinite(val) else 0.0


def recommend_smooth_curve(block_flows: Sequence[float]) -> str:
    """Recommend a calibrated KINE v10.3 Smooth Flow curve from a 10-frame velocity array."""
    if not block_flows:
        return "cont_drift"
    arr = np.asarray(block_flows, dtype=np.float64)
    peak = float(np.max(arr))
    mean = float(np.mean(arr))
    if peak < 0.8:
        return "hold_static"
    spike = peak / max(mean, 1e-6)
    n = len(arr)
    peak_idx = int(np.argmax(arr))
    rel_peak = peak_idx / max(1.0, float(n - 1))

    if spike < 1.55:
        return "cont_drift"
    if rel_peak <= 0.25:
        return "soft_entry" if spike >= 2.2 else "silky_out"
    if rel_peak >= 0.75:
        return "soft_exit"
    if spike >= 2.3:
        return "smooth_bell"
    return "balanced_flow"


def audit_video_flow(
    video_path: Path,
    *,
    block_size: int = 10,
    dead_threshold_px: float = 1.0,
    max_width: int = 384,
    max_frames: int = 0,
) -> Dict[str, Any]:
    """Extract frame-by-frame optical flow velocity telemetry grouped into 10-frame blocks."""
    frames, fps, scale_to_native, (orig_w, orig_h) = _decode_frames_gray(
        video_path, max_width=max_width, max_frames=max_frames
    )
    n_frames = len(frames)
    if n_frames == 0:
        raise ValueError(f"No frames decoded from {video_path}")

    flows: List[float] = [0.0]
    for i in range(1, n_frames):
        flows.append(round(_compute_pair_flow_p90(frames[i - 1], frames[i], scale_to_native), 2))

    bs = max(1, int(block_size))
    blocks: List[Dict[str, Any]] = []
    for start in range(0, n_frames, bs):
        end = min(n_frames, start + bs)
        seg = flows[start:end]
        b_mean = float(np.mean(seg)) if seg else 0.0
        b_peak = float(np.max(seg)) if seg else 0.0
        b_spike = b_peak / max(b_mean, 1e-6) if b_mean > 1e-6 else 0.0
        b_dead = sum(1 for v in seg if v < dead_threshold_px)
        sec_idx = (start // int(round(fps))) + 1 if fps >= 1.0 else 1
        iter_in_sec = ((start % max(1, int(round(fps)))) // bs) + 1
        blocks.append(
            {
                "label": f"B{sec_idx:02d}_I{iter_in_sec}",
                "frame_start": start,
                "frame_end": end - 1,
                "t_start_s": round(start / fps, 3),
                "t_end_s": round((end - 1) / fps, 3),
                "flow_p90": seg,
                "mean_px_f": round(b_mean, 2),
                "peak_px_f": round(b_peak, 2),
                "spike_ratio": round(b_spike, 2),
                "dead_frames": b_dead,
                "recommended_curve": recommend_smooth_curve(seg),
            }
        )

    active_flows = flows[1:] if len(flows) > 1 else flows
    g_mean = float(np.mean(active_flows)) if active_flows else 0.0
    g_peak = float(np.max(active_flows)) if active_flows else 0.0
    g_spike = g_peak / max(g_mean, 1e-6) if g_mean > 1e-6 else 0.0
    g_dead = sum(1 for v in active_flows if v < dead_threshold_px)

    return {
        "video": str(video_path),
        "backend": "opencv_farneback" if _HAS_CV2 else "numpy_gradient",
        "width": orig_w,
        "height": orig_h,
        "fps": round(fps, 3),
        "total_frames": n_frames,
        "duration_s": round(n_frames / fps, 3),
        "block_size": bs,
        "dead_threshold_px": dead_threshold_px,
        "summary": {
            "mean_px_f": round(g_mean, 2),
            "peak_px_f": round(g_peak, 2),
            "spike_ratio": round(g_spike, 2),
            "dead_frames": g_dead,
            "dead_frame_pct": round(100.0 * g_dead / max(1, len(active_flows)), 1),
        },
        "blocks": blocks,
    }


def compare_video_flow(
    ref_path: Path,
    cand_path: Path,
    *,
    block_size: int = 10,
    dead_threshold_px: float = 1.0,
    max_width: int = 384,
    max_frames: int = 0,
    spike_ratio_limit: float = 1.65,
    dead_delta_limit: int = 5,
) -> Dict[str, Any]:
    """Compare candidate optical flow profile against reference per 10-frame block."""
    ref = audit_video_flow(
        ref_path,
        block_size=block_size,
        dead_threshold_px=dead_threshold_px,
        max_width=max_width,
        max_frames=max_frames,
    )
    cand = audit_video_flow(
        cand_path,
        block_size=block_size,
        dead_threshold_px=dead_threshold_px,
        max_width=max_width,
        max_frames=max_frames,
    )

    n_blocks = min(len(ref["blocks"]), len(cand["blocks"]))
    block_diffs: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []

    for i in range(n_blocks):
        rb = ref["blocks"][i]
        cb = cand["blocks"][i]
        ref_spike = max(float(rb["spike_ratio"]), 1e-6)
        cand_spike = float(cb["spike_ratio"])
        spike_mult = round(cand_spike / ref_spike, 2) if rb["peak_px_f"] >= 1.0 else 1.0
        dead_delta = int(cb["dead_frames"]) - int(rb["dead_frames"])
        flags: List[str] = []
        if rb["peak_px_f"] >= 2.0 and spike_mult > spike_ratio_limit:
            flags.append("WARN_SHARP_GRAPH")
            warnings.append(
                {
                    "code": "WARN_SHARP_GRAPH",
                    "block": rb["label"],
                    "frames": f"F{rb['frame_start']:03d}-F{rb['frame_end']:03d}",
                    "ref_spike_ratio": rb["spike_ratio"],
                    "cand_spike_ratio": cb["spike_ratio"],
                    "ratio": spike_mult,
                    "suggestion": f"Switch from sharp preset to ~{rb['recommended_curve']}",
                }
            )
        if dead_delta >= dead_delta_limit:
            flags.append("WARN_EXCESS_DEAD_FRAMES")
            warnings.append(
                {
                    "code": "WARN_EXCESS_DEAD_FRAMES",
                    "block": rb["label"],
                    "frames": f"F{rb['frame_start']:03d}-F{rb['frame_end']:03d}",
                    "ref_dead_frames": rb["dead_frames"],
                    "cand_dead_frames": cb["dead_frames"],
                    "delta": dead_delta,
                    "suggestion": "Increase keyframe overlap (35%-55%) or use ~cont_drift / ~smooth_bell",
                }
            )
        block_diffs.append(
            {
                "label": rb["label"],
                "frames": f"F{rb['frame_start']:03d}-F{rb['frame_end']:03d}",
                "ref_mean": rb["mean_px_f"],
                "cand_mean": cb["mean_px_f"],
                "ref_peak": rb["peak_px_f"],
                "cand_peak": cb["peak_px_f"],
                "ref_spike": rb["spike_ratio"],
                "cand_spike": cb["spike_ratio"],
                "spike_mult": spike_mult,
                "ref_dead": rb["dead_frames"],
                "cand_dead": cb["dead_frames"],
                "dead_delta": dead_delta,
                "recommended_curve": rb["recommended_curve"],
                "flags": flags,
            }
        )

    return {
        "mode": "compare",
        "status": "PASS" if not warnings else "WARN",
        "reference_summary": ref["summary"],
        "candidate_summary": cand["summary"],
        "warning_count": len(warnings),
        "warnings": warnings,
        "block_comparisons": block_diffs,
    }
