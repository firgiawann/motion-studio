#!/usr/bin/env python3
"""Strict Anti-Bias & Out-of-Sample Verification Benchmark for KINE Engine v8.0.0.

Tests four orthogonal axes with zero data leakage:
  1. Windowed vs Global Impulse Sharpness Audit (Whip-Pan Masking Blindspot)
  2. Stage-5 AM Curve Family Inversion Accuracy across held-out durations & noise
  3. 5-Blindspot Visual Bug Hunter Confusion Matrix (Positive & Negative Controls)
  4. Numerical Stability & Degenerate Edge-Case Audit (Zero NaN / Inf / Div-by-Zero)
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any, Dict, List

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from kine.curves import (
    CURVE_PRESETS,
    CurveSpec,
    MultiNullLayer,
    detect_glide_brickwall_stops,
    eval_curve,
    eval_elastic,
    eval_multinull_camera_chain,
)
from kine.dsl import parse_kine
from kine.fx_vm import (
    apply_blend_exclude,
    apply_blend_mask,
    apply_fx_directional_motion_blur,
    apply_fx_exposure_flash,
    apply_fx_flip3_perspective,
    apply_fx_skew,
    apply_fx_softglow,
    render_procedural_dots_field,
    render_procedural_grid_field,
)
from kine.temporal.kinematics_tracker import (
    compare_impulse_sharpness,
    compare_windowed_impulse_sharpness,
    invert_speed_graph_segment,
)
from kine.typography import detect_ascii_icon_hacks, eval_blink_opacity, eval_text_scramble
from kine.visual_hunter import (
    detect_camera_frustum_void_leaks,
    hunt_mograph_v8_script_blindspots,
)


def benchmark_windowed_impulse_blindspot(seed: int = 20261219) -> Dict[str, Any]:
    """Benchmark 1: 20 randomized held-out timelines (10 snappy controls, 10 whip-masked floaty defects)."""
    rng = np.random.default_rng(seed)
    fps = 30.0
    n = 360  # 12s
    t = np.arange(n, dtype=np.float64) / fps

    tp = fp = tn = fn = 0
    v7_global_caught = 0

    for trial in range(10):
        # Generate randomized snappy AM reference timeline
        ref_spd = np.zeros(n, dtype=np.float64)
        period = float(rng.uniform(1.25, 1.75))
        amp = float(rng.uniform(60.0, 110.0))
        t_cur = 0.2
        while t_cur < 10.8:
            dur = float(rng.uniform(1.0, 1.5))
            tau = (t - t_cur) / dur
            idxs = np.where((tau >= 0.0) & (tau <= 1.0))[0]
            for idx in idxs:
                ref_spd[idx] += amp * eval_curve(CURVE_PRESETS["am_main"], float(tau[idx])).v
            t_cur += period

        # (A) Negative control: snappy candidate with slight realistic scale/phase perturbation
        cand_ok = ref_spd * float(rng.uniform(0.90, 1.12)) + rng.uniform(0.0, 1.5, size=n)
        res_ok = compare_windowed_impulse_sharpness(ref_spd, cand_ok, fps=fps, window_s=3.0, step_s=1.0)
        if res_ok["over_smoothed"]:
            fp += 1
        else:
            tn += 1

        # (B) Positive defect: floaty ~drift between 2-3 huge whip-pan spikes
        base_drift = float(np.mean(ref_spd)) * float(rng.uniform(0.65, 0.90))
        cand_bad = np.full(n, base_drift, dtype=np.float64) + 2.5 * np.sin(2.0 * math.pi * t / 2.8)
        for sp_idx in (12, 335):
            cand_bad[sp_idx : sp_idx + 4] = float(rng.uniform(220.0, 300.0))

        glob = compare_impulse_sharpness(np.cumsum(ref_spd), np.cumsum(cand_bad), t)
        if glob["over_smoothed"]:
            v7_global_caught += 1

        res_bad = compare_windowed_impulse_sharpness(ref_spd, cand_bad, fps=fps, window_s=3.0, step_s=1.0)
        if res_bad["over_smoothed"]:
            tp += 1
        else:
            fn += 1

    precision = tp / max(1, tp + fp)
    recall = tp / max(1, tp + fn)
    f1 = 2.0 * precision * recall / max(1e-9, precision + recall)
    return {
        "trials_pos": 10,
        "trials_neg": 10,
        "v7_global_recall": round(v7_global_caught / 10.0, 4),
        "v8_windowed_precision": round(precision, 4),
        "v8_windowed_recall": round(recall, 4),
        "v8_windowed_f1": round(f1, 4),
        "pass": bool(precision >= 0.95 and recall >= 0.95),
    }


def benchmark_stage5_am_inversion(seed: int = 8001) -> Dict[str, Any]:
    """Benchmark 2: Held-out durations (0.7s..2.5s) and noise levels for Stage-5 AM curve inversion."""
    rng = np.random.default_rng(seed)
    families = [
        ("am_main", "~am_main"),
        ("am_entry", "~am_entry"),
        ("am_exit", "~am_exit"),
        ("linear", "~linear"),
        ("elastic", "~elastic"),
    ]
    durations = (0.7, 1.2, 1.8, 2.5)
    noise_levels = (0.0, 0.0015, 0.003)

    total = 0
    correct = 0
    rmses: List[float] = []
    for preset, expected in families:
        spec = CURVE_PRESETS[preset]
        for dur in durations:
            n = max(18, int(round(dur * 30.0)) + 1)
            ts = np.linspace(0.0, dur, n)
            for sigma in noise_levels:
                ys = np.array([100.0 + 500.0 * eval_curve(spec, float(ti / dur)).p for ti in ts], dtype=np.float64)
                if sigma > 0.0:
                    ys[1:-1] += rng.normal(0.0, sigma * 500.0, size=n - 2)
                inv = invert_speed_graph_segment(ts, ys)
                total += 1
                if inv["am_preset"] == expected:
                    correct += 1
                rmses.append(float(inv["rmse_norm"]))

    acc = correct / max(1, total)
    return {
        "samples_tested": total,
        "accuracy": round(acc, 4),
        "mean_rmse_norm": round(float(np.mean(rmses)), 5),
        "pass": bool(acc >= 0.95),
    }


def benchmark_five_blindspot_confusion_matrix() -> Dict[str, Any]:
    """Benchmark 3: Verify 100% precision & recall across positive defects and clean controls."""
    clean_script = """
!canvas 1920x1080 @30 dur=6.0s
!scene s1 dur=6.0s
#cam cam2d pos=(0,0) scale=1.0 rot=0
#bg rect pos=(0,0) w=4000 h=2600 fill=#0F172A role=bg
#lbl text text="Hello World" pos=(0,0) size=56 fill=#ffffff
> #cam pos.x [0.0s..1.4s] 0 -> 300 ~am_main
> #cam pos.x [0.8s..2.2s] 0 -> 250 ~am_main +
> #cam rot [0.1s..1.6s] 0 -> 4.0 ~am_main
> #lbl scale [0.3s..1.2s] 0.6 -> 1.0 ~am_ui
"""
    clean_prog = parse_kine(clean_script)
    clean_sigs = hunt_mograph_v8_script_blindspots(clean_prog, graph=None, fps=30.0)
    clean_codes = {s.code for s in clean_sigs}

    bad_script = """
!canvas 1920x1080 @30 dur=6.0s edge=mirror
!scene s1 dur=6.0s
#cam cam2d pos=(0,0) scale=1.0 rot=0
#plate img src="ui.png" pos=(0,0) w=1000 h=1000
#lbl text text="[v] Done >> <3" pos=(0,0) size=48 fill=#ffffff
> #cam pos.x [0.0s..2.5s] 0 -> 400 ~elastic
> #cam pos.x [2.5s..5.5s] 400 -> 800 ~longtail
"""
    bad_prog = parse_kine(bad_script)
    bad_sigs = hunt_mograph_v8_script_blindspots(bad_prog, graph=None, fps=30.0)
    bad_codes = {s.code for s in bad_sigs}

    required_bad = {
        "ERR_MIRROR_EDGE_ARTIFACT",
        "WARN_ASCII_ICON_HACK",
        "ERR_ELASTIC_ON_CAMERA",
        "WARN_HARSH_FRAME1_ONSET",
        "ERR_GLIDE_BRICKWALL_STOP",
        "WARN_CAM_DEAD_CHANNEL",
        "WARN_STATIC_BAKED_WORLD",
    }
    leaks_ok = detect_camera_frustum_void_leaks([(0.0, 0.0, 0.0, 1.0, 0.0)], 2400.0, 1400.0)
    leaks_bad = detect_camera_frustum_void_leaks([(0.0, 0.0, 0.0, 0.75, 12.0)], 2000.0, 1200.0)

    passed = (
        len(clean_codes) == 0
        and required_bad.issubset(bad_codes)
        and len(leaks_ok) == 0
        and len(leaks_bad) == 1
    )
    return {
        "clean_false_positives": sorted(clean_codes),
        "bad_detected_codes": sorted(bad_codes),
        "frustum_leak_ok": len(leaks_ok) == 0 and len(leaks_bad) == 1,
        "pass": bool(passed),
    }


def benchmark_numerical_stability() -> Dict[str, Any]:
    """Benchmark 4: Degenerate/extreme inputs across all v8.0 math & FX kernels (0 NaN / 0 Inf)."""
    failures: List[str] = []
    # Elastic & MultiNull extremes
    for bad_t in (float("nan"), float("inf"), float("-inf"), -1e6, 0.0, 0.5, 1.0, 1e6):
        j = eval_elastic(bad_t, amp=50.0, decay=0.0, freq=100.0)
        if not (math.isfinite(j.p) and math.isfinite(j.v) and math.isfinite(j.a)):
            failures.append(f"eval_elastic({bad_t})")

    layers = [MultiNullLayer(t0=0.0, t1=0.0, dx=100.0, dscale_mult=0.0, drot_deg=180.0)]
    st = eval_multinull_camera_chain(0.0, 0.0, 0.0, 0.0, layers, 0.5)
    for k, j in st.items():
        if not (math.isfinite(j.p) and math.isfinite(j.v) and math.isfinite(j.a)):
            failures.append(f"multinull.{k}")

    # FX kernels on NaN-contaminated buffer + extreme angles/EVs
    dirty = np.full((32, 32, 4), 0.5, dtype=np.float32)
    dirty[0, 0, 0] = np.nan
    dirty[0, 1, 1] = np.inf
    dirty[0, 2, 2] = -np.inf

    fx_outputs = {
        "exposure_hi": apply_fx_exposure_flash(dirty, exposure_ev=99.0),
        "exposure_nan": apply_fx_exposure_flash(dirty, exposure_ev=float("nan")),
        "softglow": apply_fx_softglow(dirty, threshold=0.999, sigma=500.0, intensity=10.0),
        "motionblur": apply_fx_directional_motion_blur(dirty, vx_px=1e6, vy_px=float("nan"), tune=50.0),
        "flip3_90": apply_fx_flip3_perspective(dirty, tilt_x_deg=90.0, tilt_y_deg=-90.0, fov_px=1.0),
        "skew_89": apply_fx_skew(dirty, skew_x_deg=89.9, skew_y_deg=89.9),
        "dots": render_procedural_dots_field(32, 32, spacing_px=0.0, radius_px=999.0),
        "grid": render_procedural_grid_field(32, 32, spacing_px=0.0, line_w=999.0),
        "exclude": apply_blend_exclude(dirty, dirty, opacity=1.0),
        "mask": apply_blend_mask(dirty, dirty, invert=True),
    }
    for name, arr in fx_outputs.items():
        if not np.all(np.isfinite(arr)):
            failures.append(f"fx.{name}")

    # Typography edge cases
    _ = eval_text_scramble("", progress=float("nan"), t=float("inf"))
    op = eval_blink_opacity(float("nan"), hz=float("inf"))
    if not math.isfinite(op):
        failures.append("eval_blink_opacity")

    return {
        "kernels_checked": len(fx_outputs) + 3,
        "failures": failures,
        "pass": len(failures) == 0,
    }


def main() -> int:
    report = {
        "benchmark": "KINE_v8.0_mograph_anti_bias_audit",
        "b1_windowed_impulse_blindspot": benchmark_windowed_impulse_blindspot(),
        "b2_stage5_am_inversion": benchmark_stage5_am_inversion(),
        "b3_five_blindspot_confusion_matrix": benchmark_five_blindspot_confusion_matrix(),
        "b4_numerical_stability": benchmark_numerical_stability(),
    }
    report["overall_pass"] = all(
        report[k]["pass"]
        for k in (
            "b1_windowed_impulse_blindspot",
            "b2_stage5_am_inversion",
            "b3_five_blindspot_confusion_matrix",
            "b4_numerical_stability",
        )
    )
    print(json.dumps(report, indent=2))
    return 0 if report["overall_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
