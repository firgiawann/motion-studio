#!/usr/bin/env python3
"""Unbiased Statistical Benchmark Suite for KINE Engine v7.0.0 Kinematics Tracker.

Evaluates all 5 mathematical stages on freshly generated, seeded randomized
ground-truth trials (zero data leakage, zero hardcoded fixtures):
  1. 4-DoF Log-Polar FFT Camera Stabilization accuracy (dx, dy, zoom, rot_deg)
  2. Exact Hungarian optimality vs brute-force & Kalman 6D crossing/occlusion retention
  3. Sub-pixel 5-DoF object extraction (centroid, rotation, scale, opacity monotonicity)
  4. Savitzky-Golay + 4-Rule Keyframe change-point splitting under sensor noise
  5. Speed-Graph inversion & Tier-1 SUSPECT_OVER_SMOOTHED_IMPULSE precision/recall/F1
"""

from __future__ import annotations

import itertools
import json
import math
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from kine.temporal.kinematics_tracker import (
    compare_impulse_sharpness,
    estimate_camera_4dof_logpolar,
    extract_object_5dof,
    hungarian_min_cost,
    invert_speed_graph_segment,
    segment_keyframes_1d,
    track_video_kinematics,
)


def _make_canvas(h: int, w: int, rng: np.random.Generator) -> np.ndarray:
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    p1, p2, p3 = rng.uniform(0.0, 2.0 * math.pi, size=3)
    base = (
        0.35 * np.sin(xx * 0.13 + p1) * np.cos(yy * 0.11 + p2)
        + 0.25 * np.sin((xx + 0.8 * yy) * 0.10 + p3)
        + 0.20 * np.cos((xx - 1.2 * yy) * 0.16)
        + 0.15 * rng.standard_normal((h, w))
    )
    norm = np.clip((base - base.min()) / max(1e-6, base.max() - base.min()), 0.0, 1.0)
    return np.clip(np.stack([norm * 225 + 15, norm * 200 + 25, norm * 235 + 10], axis=-1), 0, 255).astype(np.uint8)


def _warp_4dof(img: np.ndarray, dx: float, dy: float, zoom: float, rot_deg: float) -> np.ndarray:
    h, w, _ = img.shape
    cy, cx = (h - 1) * 0.5, (w - 1) * 0.5
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    rad = math.radians(rot_deg)
    c, s = math.cos(rad), math.sin(rad)
    u = (xx - cx - dx) / max(1e-6, zoom)
    v = (yy - cy - dy) / max(1e-6, zoom)
    xs = cx + (c * u + s * v)
    ys = cy + (-s * u + c * v)

    x0 = np.clip(np.floor(xs).astype(np.int32), 0, w - 1)
    y0 = np.clip(np.floor(ys).astype(np.int32), 0, h - 1)
    x1 = np.clip(x0 + 1, 0, w - 1)
    y1 = np.clip(y0 + 1, 0, h - 1)
    fx = np.clip(xs - x0, 0.0, 1.0)[..., None]
    fy = np.clip(ys - y0, 0.0, 1.0)[..., None]
    f = img.astype(np.float64)
    out = (
        f[y0, x0] * (1.0 - fx) * (1.0 - fy)
        + f[y0, x1] * fx * (1.0 - fy)
        + f[y1, x0] * (1.0 - fx) * fy
        + f[y1, x1] * fx * fy
    )
    return np.clip(out, 0, 255).astype(np.uint8)


def _draw_rect(
    canvas: np.ndarray,
    cx: float,
    cy: float,
    rw: float,
    rh: float,
    rot_deg: float,
    color: Tuple[int, int, int],
    opacity: float = 1.0,
) -> np.ndarray:
    h, w, _ = canvas.shape
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    rad = math.radians(-rot_deg)
    c, s = math.cos(rad), math.sin(rad)
    dx_u = xx - cx
    dy_u = -(yy - cy)  # KINE Y-up CCW convention
    xr = c * dx_u - s * dy_u
    yr = s * dx_u + c * dy_u
    mask = (np.abs(xr) <= rw * 0.5) & (np.abs(yr) <= rh * 0.5)
    out = canvas.astype(np.float64).copy()
    out[mask] = out[mask] * (1.0 - opacity) + np.array(color, dtype=np.float64) * opacity
    return np.clip(out, 0, 255).astype(np.uint8)


def bench_stage1_camera_4dof(rng: np.random.Generator, n_trials: int = 12) -> Dict[str, Any]:
    dx_errs, dy_errs, zoom_errs, rot_errs = [], [], [], []
    finite_ok = True
    for _ in range(n_trials):
        base = _make_canvas(160, 220, rng)
        dx = float(rng.uniform(-12.0, 12.0))
        dy = float(rng.uniform(-10.0, 10.0))
        zoom = float(rng.uniform(0.92, 1.12))
        rot = float(rng.uniform(-8.0, 8.0))
        warped = _warp_4dof(base, dx, dy, zoom, rot)
        est = estimate_camera_4dof_logpolar(base, warped, max_dim=160)
        if not all(math.isfinite(float(v)) for v in est.values()):
            finite_ok = False
        dx_errs.append(abs(est["dx_px"] - dx))
        dy_errs.append(abs(est["dy_px"] - dy))
        zoom_errs.append(abs(est["zoom_scale"] - zoom))
        rot_errs.append(abs(est["rot_deg"] - rot))

    mae_dx = float(np.mean(dx_errs))
    mae_dy = float(np.mean(dy_errs))
    mae_zoom = float(np.mean(zoom_errs))
    mae_rot = float(np.mean(rot_errs))
    passed = finite_ok and mae_dx < 2.0 and mae_dy < 2.0 and mae_zoom < 0.05 and mae_rot < 2.5
    return {
        "trials": n_trials,
        "finite_ok": finite_ok,
        "mae_dx_px": round(mae_dx, 4),
        "mae_dy_px": round(mae_dy, 4),
        "mae_zoom": round(mae_zoom, 5),
        "mae_rot_deg": round(mae_rot, 4),
        "pass": passed,
    }


def bench_stage2_hungarian_and_kalman(rng: np.random.Generator, n_trials: int = 20) -> Dict[str, Any]:
    exact_matches = 0
    for _ in range(n_trials):
        r = int(rng.integers(2, 6))
        c = int(rng.integers(2, 6))
        cost = rng.uniform(0.0, 20.0, size=(r, c))
        pairs = hungarian_min_cost(cost)
        got = sum(cost[i, j] for i, j in pairs)
        # Brute force exact optimum
        best = float("inf")
        if r <= c:
            for perm in itertools.permutations(range(c), r):
                val = sum(cost[i, perm[i]] for i in range(r))
                if val < best:
                    best = val
        else:
            for perm in itertools.permutations(range(r), c):
                val = sum(cost[perm[j], j] for j in range(c))
                if val < best:
                    best = val
        if abs(got - best) < 1e-6:
            exact_matches += 1

    # Crossing + occlusion ID retention check
    bg = np.full((120, 180, 3), 22, dtype=np.uint8)
    frames = []
    for i in range(20):
        f = bg.copy()
        if i not in (9, 10):
            f = _draw_rect(f, 22.0 + i * 7.0, 44.0, 22.0, 14.0, 0.0, (240, 70, 70), 1.0)
        f = _draw_rect(f, 158.0 - i * 7.0, 76.0, 22.0, 14.0, 0.0, (60, 220, 240), 1.0)
        frames.append(f)
    rep = track_video_kinematics(frames, fps=30.0)
    retained = sum(1 for o in rep["objects"] if o["frame_count"] >= 16)
    passed = exact_matches == n_trials and retained >= 2
    return {
        "hungarian_exact_matches": f"{exact_matches}/{n_trials}",
        "crossing_occlusion_tracks_retained": retained,
        "pass": passed,
    }


def bench_stage3_5dof_extraction(rng: np.random.Generator, n_trials: int = 12) -> Dict[str, Any]:
    bg = np.full((140, 180, 3), 25, dtype=np.uint8)
    pos_errs, rot_errs = [], []
    opacity_mono_ok = 0
    for _ in range(n_trials):
        cx = float(rng.uniform(55.0, 125.0))
        cy = float(rng.uniform(45.0, 95.0))
        rot = float(rng.uniform(-65.0, 65.0))
        rw = float(rng.uniform(36.0, 52.0))
        rh = float(rng.uniform(14.0, 20.0))
        f_hi = _draw_rect(bg, cx, cy, rw, rh, rot, (245, 210, 50), opacity=0.95)
        f_lo = _draw_rect(bg, cx, cy, rw, rh, rot, (245, 210, 50), opacity=0.35)
        m_hi = np.mean(np.abs(f_hi.astype(np.float64) - bg.astype(np.float64)), axis=2) > 8.0
        m_lo = np.mean(np.abs(f_lo.astype(np.float64) - bg.astype(np.float64)), axis=2) > 8.0
        o_hi = extract_object_5dof(f_hi, bg, m_hi, 0, 0.0)
        o_lo = extract_object_5dof(f_lo, bg, m_lo, 1, 1.0 / 30.0)
        gt_px = cx - 90.0
        gt_py = 70.0 - cy
        pos_errs.append(math.hypot(o_hi.px - gt_px, o_hi.py - gt_py))
        # Angle mod 180 difference
        d_ang = abs((o_hi.rot_deg - rot + 90.0) % 180.0 - 90.0)
        rot_errs.append(d_ang)
        if o_hi.opacity > o_lo.opacity:
            opacity_mono_ok += 1

    mae_pos = float(np.mean(pos_errs))
    mae_rot = float(np.mean(rot_errs))
    passed = mae_pos < 1.5 and mae_rot < 4.0 and opacity_mono_ok == n_trials
    return {
        "trials": n_trials,
        "mae_pos_px": round(mae_pos, 4),
        "mae_rot_deg": round(mae_rot, 4),
        "opacity_monotonicity": f"{opacity_mono_ok}/{n_trials}",
        "pass": passed,
    }


def bench_stage4_keyframe_splitting(rng: np.random.Generator, n_trials: int = 15) -> Dict[str, Any]:
    fps = 30.0
    n = 90
    t = np.arange(n, dtype=np.float64) / fps
    correct_multi = 0
    for _ in range(n_trials):
        amp1 = float(rng.uniform(60.0, 140.0))
        amp2 = float(rng.uniform(45.0, 110.0))
        t_a = int(rng.integers(10, 18))
        t_b = int(rng.integers(36, 44))
        t_c = int(rng.integers(52, 60))
        t_d = int(rng.integers(76, 85))
        x = np.zeros(n, dtype=np.float64)
        for i in range(n):
            if i < t_a:
                x[i] = 0.0
            elif i <= t_b:
                u = (i - t_a) / max(1, t_b - t_a)
                x[i] = amp1 * (3 * u * u - 2 * u * u * u)
            elif i <= t_c:
                x[i] = amp1
            elif i <= t_d:
                u = (i - t_c) / max(1, t_d - t_c)
                x[i] = amp1 - amp2 * (3 * u * u - 2 * u * u * u)
            else:
                x[i] = amp1 - amp2
        # Add realistic sub-pixel tracker noise
        x_noisy = x + rng.normal(0.0, 0.35, size=n)
        segs = segment_keyframes_1d(t, x_noisy, min_delta=10.0)
        # Expect >= 2 distinct directional moves (one positive, one negative)
        has_pos = any(x_noisy[i1] - x_noisy[i0] > 25.0 for i0, i1, _ in segs)
        has_neg = any(x_noisy[i1] - x_noisy[i0] < -20.0 for i0, i1, _ in segs)
        if has_pos and has_neg:
            correct_multi += 1

    acc = correct_multi / float(n_trials)
    return {
        "trials": n_trials,
        "bidirectional_split_accuracy": round(acc, 4),
        "pass": acc >= 0.93,
    }


def bench_stage5_speed_graph_and_impulse_audit(rng: np.random.Generator, n_pairs: int = 20) -> Dict[str, Any]:
    fps = 30.0
    n = 31
    t = np.arange(n, dtype=np.float64) / fps
    u = np.linspace(0.0, 1.0, n)
    tp = fp = tn = fn = 0
    for idx in range(n_pairs):
        amp = float(rng.uniform(50.0, 200.0))
        k_exp = float(rng.uniform(8.0, 12.0))
        y_ref = amp * (1.0 - np.power(2.0, -k_exp * u))
        if idx < n_pairs // 2:
            # Positive case: candidate is over-smoothed (smoothstep / linear)
            mix = float(rng.uniform(0.0, 1.0))
            y_cand = amp * (mix * u + (1.0 - mix) * (3 * u * u - 2 * u * u * u))
            imp = compare_impulse_sharpness(y_ref, y_cand, t)
            if imp["over_smoothed"]:
                tp += 1
            else:
                fn += 1
        else:
            # Negative case: candidate matches snappy impulse (minor jitter)
            k_cand = k_exp * float(rng.uniform(0.88, 1.12))
            y_cand = amp * (1.0 - np.power(2.0, -k_cand * u))
            imp = compare_impulse_sharpness(y_ref, y_cand, t)
            if imp["over_smoothed"]:
                fp += 1
            else:
                tn += 1

    prec = tp / max(1, tp + fp)
    rec = tp / max(1, tp + fn)
    f1 = 2 * prec * rec / max(1e-9, prec + rec)
    return {
        "pairs": n_pairs,
        "tp": tp,
        "fp": fp,
        "tn": tn,
        "fn": fn,
        "precision": round(prec, 4),
        "recall": round(rec, 4),
        "f1": round(f1, 4),
        "pass": f1 >= 0.95 and fp == 0,
    }


def main() -> int:
    t0 = time.perf_counter()
    rng = np.random.default_rng(20260700)
    results = {
        "kine_version": "7.0.0",
        "benchmark": "benchmark_v70_kinematics",
        "stage1_camera_4dof": bench_stage1_camera_4dof(rng),
        "stage2_hungarian_kalman": bench_stage2_hungarian_and_kalman(rng),
        "stage3_5dof_extraction": bench_stage3_5dof_extraction(rng),
        "stage4_keyframe_splitting": bench_stage4_keyframe_splitting(rng),
        "stage5_impulse_audit": bench_stage5_speed_graph_and_impulse_audit(rng),
    }
    results["elapsed_sec"] = round(time.perf_counter() - t0, 3)
    results["overall_pass"] = all(
        results[k]["pass"]
        for k in (
            "stage1_camera_4dof",
            "stage2_hungarian_kalman",
            "stage3_5dof_extraction",
            "stage4_keyframe_splitting",
            "stage5_impulse_audit",
        )
    )
    print(json.dumps(results, indent=2))
    return 0 if results["overall_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
