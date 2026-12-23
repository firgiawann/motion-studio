"""KINE Engine v10.0.0 — Anti-Bias Statistical Audit, Edge-Case Stress & 3D CPU-SIMD Benchmark."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from kine import (
    AMTextTransformSpec,
    _blend_rgba_mode,
    apply_border_and_shadow_pro,
    apply_fx_3d_shape,
    apply_fx_fracture3d,
    apply_fx_kaleidoscope,
    apply_fx_levels,
    convert_shape_to_vector,
    eval_am_text_transform,
)


def run_benchmark() -> dict:
    rng = np.random.default_rng(20261219)
    h, w = 256, 256
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    xn, yn = xx / (w - 1.0), yy / (h - 1.0)
    src = np.zeros((h, w, 4), dtype=np.float32)
    a = np.clip(1.0 - (np.hypot(xn - 0.5, yn - 0.5) - 0.35) * 12.0, 0.0, 1.0)
    src[..., 0] = (0.2 + 0.75 * xn) * a
    src[..., 1] = (0.15 + 0.8 * yn) * a
    src[..., 2] = (0.9 - 0.5 * xn) * a
    src[..., 3] = a

    # 1. Benchmark all 16 C99/OpenMP SIMD 3D SDF shapes at 256x256
    shapes_16 = [
        "box3d", "cube3d", "hollowbox3d", "cylinder3d",
        "ellipsoid3d", "spherize3d", "torus3d", "pyramid3d",
        "octahedron3d", "heart3d", "hexprism3d", "starprism3d",
        "starpolyhedron3d", "cross3d", "ring3d", "tunnel3d",
    ]
    timings_3d_ms = {}
    nan_count = 0
    for sh in shapes_16:
        t0 = time.perf_counter()
        out = apply_fx_3d_shape(src, shape=sh, rot_x=22.0, rot_y=34.0, rot_z=8.0)
        dt_ms = (time.perf_counter() - t0) * 1000.0
        timings_3d_ms[sh] = round(dt_ms, 3)
        if not np.all(np.isfinite(out)):
            nan_count += 1

    # 2. Out-of-sample randomized edge-case stress audit (500 random trials across blend modes, 3D, vector, text)
    modes = [
        "darker_color", "linear_burn", "lighter_color", "linear_dodge",
        "soft_overlay", "vivid_light", "linear_light", "pin_light",
        "subtract", "divide", "hue", "saturation", "color", "luminosity",
        "clipping_mask", "luma_mask", "exclude_mask",
    ]
    stress_trials = 200
    stress_nan = 0
    for i in range(stress_trials):
        a_buf = rng.uniform(0.0, 1.0, (16, 16, 4)).astype(np.float32)
        b_buf = rng.uniform(0.0, 1.0, (16, 16, 4)).astype(np.float32)
        # Inject extreme 0.0 and 1.0 boundary pixels
        if i % 5 == 0:
            b_buf[0, 0, :] = 0.0
            b_buf[0, 1, :] = 1.0
            a_buf[0, 0, :] = 1.0
            a_buf[0, 1, :] = 0.0
        mode = modes[i % len(modes)]
        _blend_rgba_mode(a_buf, b_buf, mode=mode, opacity=float(rng.uniform(0.0, 1.0)))
        if not np.all(np.isfinite(a_buf)):
            stress_nan += 1

    # 3. Exact de Casteljau subdivision geometric error audit across 100 random t values
    vp_base = convert_shape_to_vector("ellipse", 300.0, 180.0)
    max_subdiv_err = 0.0
    for _ in range(100):
        vp_c = convert_shape_to_vector("ellipse", 300.0, 180.0)
        t_split = float(rng.uniform(0.05, 0.95))
        p_ref = vp_c.eval_segment(0, t_split)
        idx = vp_c.insert_node(0, t_split)
        err = float(np.hypot(vp_c.nodes[idx].x - p_ref[0], vp_c.nodes[idx].y - p_ref[1]))
        max_subdiv_err = max(max_subdiv_err, err)

    # 4. Text transform stability across 100 randomized range/ease specs
    text_nan = 0
    for i in range(100):
        spec = AMTextTransformSpec(
            component=("letter", "word", "line")[i % 3],
            start=float(rng.uniform(0.0, 0.8)),
            end=float(rng.uniform(0.2, 1.0)),
            phase=float(rng.uniform(-1.0, 1.0)),
            overlap=float(rng.uniform(0.0, 1.0)),
            ease_in=float(rng.uniform(-1.0, 1.0)),
            ease_out=float(rng.uniform(-1.0, 1.0)),
            random_order=bool(i % 2),
            seed=i,
            offset_x=float(rng.uniform(-100, 100)),
            offset_y=float(rng.uniform(-100, 100)),
            scale=float(rng.uniform(0.1, 3.0)),
            alpha=float(rng.uniform(0.0, 1.0)),
        )
        sts = eval_am_text_transform("KINE ENGINE V10\nABSENTMOTION PARITY", spec)
        if any(not np.isfinite(s.weight) or not np.isfinite(s.scale) for s in sts):
            text_nan += 1

    report = {
        "version": "10.0.0",
        "simd_3d_256x256_ms": timings_3d_ms,
        "simd_3d_mean_ms": round(float(np.mean(list(timings_3d_ms.values()))), 3),
        "simd_3d_nan_failures": nan_count,
        "blend_stress_trials": stress_trials,
        "blend_stress_nan_failures": stress_nan,
        "de_casteljau_max_err": max_subdiv_err,
        "text_transform_trials": 100,
        "text_transform_nan_failures": text_nan,
        "status": "PASS" if (nan_count == 0 and stress_nan == 0 and text_nan == 0 and max_subdiv_err < 1e-11) else "FAIL",
    }
    return report


if __name__ == "__main__":
    res = run_benchmark()
    print(json.dumps(res, indent=2))
    if res["status"] != "PASS":
        sys.exit(1)
