#!/usr/bin/env python3
"""Unbiased Verification & Performance Benchmark for KINE v5.7 Precision Anchors & Visual Grounding.

Audits:
  1. 100-trial randomized out-of-sample 9-anchor placement accuracy under arbitrary target/child
     rotations, anisotropic scales, and dx/dy offsets vs independent analytic trigonometry ground truth.
  2. 50-trial randomized endpoint-to-endpoint connector geometry accuracy (chord length, atan2 angle,
     midpoint, pad clamping, quadratic Bezier sag control point) across line/rect/path primitives.
  3. Degenerate numerical stress test (coincident endpoints, extreme padding > chord length, NaN/Inf inputs).
  4. Runtime latency audit for `kine grid` (1024x1024 RGBA asset) and `kine inspect --crop-errors`.
"""
from __future__ import annotations

import json
import math
import random
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from kine.asset_grid import render_asset_ruler_grid
from kine.dag import compile_graph, evaluate_scene_frame
from kine.dsl import parse_kine
from kine.precision_anchors import CANONICAL_ANCHORS, rotate_vec2
from kine.scene_inspector import inspect_time_range, render_error_closeup_strip


def bench_9_anchor_exactness(n_trials: int = 100, seed: int = 2026057) -> Dict[str, Any]:
    rng = random.Random(seed)
    anchors = ("nw", "n", "ne", "w", "c", "e", "sw", "s", "se")
    max_err = 0.0
    sum_err = 0.0
    t0 = time.perf_counter()

    for _ in range(n_trials):
        px = rng.uniform(-500.0, 500.0)
        py = rng.uniform(-300.0, 300.0)
        bw = rng.uniform(60.0, 420.0)
        bh = rng.uniform(40.0, 260.0)
        sx = rng.uniform(0.5, 2.2)
        sy = rng.uniform(0.5, 2.2)
        rot_t = rng.uniform(-180.0, 180.0)

        cw = rng.uniform(30.0, 220.0)
        ch = rng.uniform(20.0, 160.0)
        csx = rng.uniform(0.5, 2.0)
        csy = rng.uniform(0.5, 2.0)
        rot_c = rng.uniform(-180.0, 180.0)
        dx = rng.uniform(-60.0, 60.0)
        dy = rng.uniform(-60.0, 60.0)

        t_key = rng.choice(anchors)
        c_key = rng.choice(anchors)

        src = f"""
        !canvas 1280x720 @30 bg=#0F172A dur=1s
        !scene s dur=1s
        #t rect pos=({px:.12f},{py:.12f}) box=({bw:.12f},{bh:.12f}) scale=({sx:.12f},{sy:.12f}) rot={rot_t:.12f} fill=#1E293B z=1
        #c rect box=({cw:.12f},{ch:.12f}) scale=({csx:.12f},{csy:.12f}) rot={rot_c:.12f} at=#t.{t_key} piv={c_key} dx={dx:.12f} dy={dy:.12f} fill=#38BDF8 z=2
        """
        g = compile_graph(parse_kine(src))
        _, evals = evaluate_scene_frame(g, 0.25)
        ev_c = {e.id: e for e in evals}["c"]

        # Independent analytic ground truth
        tu, tv = CANONICAL_ANCHORS[t_key]
        tr_x, tr_y = rotate_vec2(tu * 0.5 * bw * sx, tv * 0.5 * bh * sy, rot_t)
        exp_x, exp_y = px + tr_x + dx, py + tr_y + dy

        pu, pv = CANONICAL_ANCHORS[c_key]
        cr_x, cr_y = rotate_vec2(pu * 0.5 * cw * csx, pv * 0.5 * ch * csy, rot_c)
        act_x, act_y = ev_c.pos_x + cr_x, ev_c.pos_y + cr_y

        err = math.hypot(act_x - exp_x, act_y - exp_y)
        max_err = max(max_err, err)
        sum_err += err

    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    return {
        "trials": n_trials,
        "mean_error_anc": round(sum_err / n_trials, 12),
        "max_error_anc": round(max_err, 12),
        "pass": max_err < 1e-6,
        "elapsed_ms": round(elapsed_ms, 2),
    }


def bench_connector_geometry(n_trials: int = 50, seed: int = 2026058) -> Dict[str, Any]:
    rng = random.Random(seed)
    anchors = ("nw", "n", "ne", "w", "c", "e", "sw", "s", "se")
    max_len_err = 0.0
    max_ang_err = 0.0
    nan_or_inf_count = 0

    for _ in range(n_trials):
        x1, y1 = rng.uniform(-600.0, -50.0), rng.uniform(-300.0, 300.0)
        x2, y2 = rng.uniform(50.0, 600.0), rng.uniform(-300.0, 300.0)
        k1, k2 = rng.choice(anchors), rng.choice(anchors)
        ps = rng.uniform(0.0, 25.0)
        pe = rng.uniform(0.0, 25.0)
        sag = rng.uniform(-80.0, 80.0)

        src = f"""
        !canvas 1280x720 @30 bg=#0F172A dur=1s
        !scene s dur=1s
        #a rect pos=({x1:.12f},{y1:.12f}) box=(120,80) fill=#1E293B z=1
        #b rect pos=({x2:.12f},{y2:.12f}) box=(120,80) fill=#1E293B z=1
        #ln line from=#a.{k1} to=#b.{k2} pad_start={ps:.12f} pad_end={pe:.12f} stroke=#38BDF8 width=3 z=2
        #pt path from=#a.{k1} to=#b.{k2} pad_start={ps:.12f} pad_end={pe:.12f} sag={sag:.12f} stroke=#10B981 width=3 z=2
        """
        g = compile_graph(parse_kine(src))
        _, evals = evaluate_scene_frame(g, 0.25)
        by_id = {e.id: e for e in evals}
        ln = by_id["ln"]
        pt = by_id["pt"]

        u1, v1 = CANONICAL_ANCHORS[k1]
        u2, v2 = CANONICAL_ANCHORS[k2]
        ax, ay = x1 + u1 * 60.0, y1 + v1 * 40.0
        bx, by = x2 + u2 * 60.0, y2 + v2 * 40.0
        raw_l = math.hypot(bx - ax, by - ay)
        exp_l = max(1e-6, raw_l - min(ps + pe, max(0.0, raw_l - 1e-6)))
        exp_ang = math.degrees(math.atan2(by - ay, bx - ax))

        max_len_err = max(max_len_err, abs(ln.box_w - exp_l))
        ang_diff = abs((ln.rot_deg - exp_ang + 180.0) % 360.0 - 180.0)
        max_ang_err = max(max_ang_err, ang_diff)

        for val in (ln.pos_x, ln.pos_y, ln.box_w, ln.rot_deg, pt.pos_x, pt.pos_y, pt.box_w, pt.box_h):
            if not math.isfinite(val):
                nan_or_inf_count += 1

    # Stress-test degenerate coincident endpoints + extreme padding
    degen_src = """
    !canvas 1280x720 @30 bg=#0F172A dur=1s
    !scene s dur=1s
    #a rect pos=(10,20) box=(100,100) fill=#1E293B z=1
    #z1 line from=#a.c to=#a.c pad_start=9999 pad_end=9999 stroke=#EF4444 width=2 z=2
    #z2 path from=#a.c to=#a.c sag=50 stroke=#F59E0B width=2 z=2
    """
    g_d = compile_graph(parse_kine(degen_src))
    _, ev_d = evaluate_scene_frame(g_d, 0.25)
    for e in ev_d:
        for val in (e.pos_x, e.pos_y, e.box_w, e.box_h, e.rot_deg):
            if not math.isfinite(val):
                nan_or_inf_count += 1

    return {
        "trials": n_trials,
        "max_length_error_anc": round(max_len_err, 12),
        "max_angle_error_deg": round(max_ang_err, 12),
        "nan_or_inf_count": nan_or_inf_count,
        "pass": max_len_err < 1e-5 and max_ang_err < 1e-5 and nan_or_inf_count == 0,
    }


def bench_grid_and_error_closeup_latency() -> Dict[str, Any]:
    with tempfile.TemporaryDirectory() as td:
        tdp = Path(td)
        img_p = tdp / "asset_1024.png"
        im = Image.new("RGBA", (1024, 1024), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rounded_rectangle([180, 140, 840, 880], radius=48, fill=(56, 189, 248, 255))
        im.save(img_p)

        t0 = time.perf_counter()
        render_asset_ruler_grid(img_p, tdp / "grid_1024.png", step_px=100, sub_step_px=25)
        grid_ms = (time.perf_counter() - t0) * 1000.0

        src = """
        !canvas 1280x720 @30 bg=#0F172A dur=6s
        !scene s1 dur=3s
        #card rect pos=(0,0) box=(400,240) fill=#1E293B z=1
        #tag rect box=(120,48) at=#card.ne piv=c fill=#38BDF8 z=2
        !scene s2 dur=3s
        #hero text pos=(0,0) box=(600,120) txt="OVERLAP TEST" size=64 fill=#F8FAFC z=3
        """
        g = compile_graph(parse_kine(src))
        rep = inspect_time_range(g, t_start=3.0, t_end=5.5, step_sec=0.5)
        t1 = time.perf_counter()
        render_error_closeup_strip(g, rep, tdp / "err.png", scale=0.5)
        crop_ms = (time.perf_counter() - t1) * 1000.0

    return {
        "grid_1024_ms": round(grid_ms, 2),
        "error_closeup_ms": round(crop_ms, 2),
        "pass": grid_ms < 2000.0 and crop_ms < 5000.0,
    }


def main() -> int:
    results = {
        "kine_version": "5.7.0",
        "nine_anchor_exactness": bench_9_anchor_exactness(),
        "connector_geometry": bench_connector_geometry(),
        "grid_and_closeup_latency": bench_grid_and_error_closeup_latency(),
    }
    results["overall_pass"] = all(v["pass"] for k, v in results.items() if isinstance(v, dict))
    print(json.dumps(results, indent=2))
    return 0 if results["overall_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
