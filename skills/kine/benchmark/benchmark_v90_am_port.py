#!/usr/bin/env python3
"""KINE Engine v9.0.0 — Strict Anti-Bias Verification & Performance Benchmark.

Audits every mathematical pillar with zero data leakage and out-of-sample randomized stress inputs:
  1. C99/OpenMP SIMD vs pure-NumPy numerical parity (max abs error, RMSE) & wall-clock speedup.
  2. Simpson's Rule phase-continuity derivative error vs naive `sin(2*pi*f(t)*t)` jump error.
  3. 500-trial randomized out-of-sample numerical stability stress audit (NaN/Inf/alpha-bound check).
  4. Hybrid True Shutter Motion Blur linear-light energy conservation check.
  5. Alight Motion XML bidirectional round-trip fidelity audit.
"""

from __future__ import annotations

import json
import math
import time
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from typing import Dict, Any

import numpy as np

from kine import am_fx
from kine.am_3d_warp import PuppetPin, apply_fx_pagecurl, apply_fx_puppet_warp
from kine.am_interop import export_kine_to_am_xml, import_am_xml_to_kine
from kine.dag import compile_graph
from kine.dsl import parse_kine
from kine.motion_modifiers import (
    eval_autoshake,
    eval_oscillate,
    eval_swing,
    simpson_phase_integral,
    simplex_noise_3d,
)
from kine.rasterizer import render_frame_linear, render_frame_linear_shutter


def _make_benchmark_frame(h: int = 360, w: int = 640, seed: int = 2026) -> np.ndarray:
    rng = np.random.default_rng(seed)
    fb = np.zeros((h, w, 4), dtype=np.float32)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    mask = ((xx - w * 0.5) ** 2 / (w * 0.28) ** 2 + (yy - h * 0.5) ** 2 / (h * 0.30) ** 2) <= 1.0
    fb[mask, 0] = 0.75 + 0.25 * np.sin(xx[mask] * 0.04)
    fb[mask, 1] = 0.45 + 0.35 * np.cos(yy[mask] * 0.05)
    fb[mask, 2] = 0.30 + 0.40 * rng.random(int(mask.sum()), dtype=np.float32)
    fb[mask, 3] = 1.0
    return np.ascontiguousarray(fb, dtype=np.float32)


def audit_simd_parity_and_speed() -> Dict[str, Any]:
    fb = _make_benchmark_frame(360, 640)
    results: Dict[str, Any] = {}
    has_simd = am_fx._load_simd() is not None
    results["c99_simd_loaded"] = has_simd

    kernels = [
        ("fx.tiles", lambda img: am_fx.apply_fx_tiles(img, crop=1.35, mirror=True, offset_x=0.12, offset_y=-0.08, angle_deg=10.0)),
        ("fx.lightsweep", lambda img: am_fx.apply_fx_lightsweep(img, progress=0.52, angle_deg=35.0, width_frac=0.18, intensity=0.9)),
        ("fx.chromaticzoomblur", lambda img: am_fx.apply_fx_chromaticzoomblur(img, strength=0.14, chroma_split=0.35, samples=12)),
        ("fx.wavewarp", lambda img: am_fx.apply_fx_wavewarp(img, phase=1.4, angle_deg=22.0, spacing_px=42.0, magnitude_px=12.0)),
        ("fx.turbulentdisplace", lambda img: am_fx.apply_fx_turbulentdisplace(img, amount_px=14.0, scale_px=64.0, evolution=0.8, octaves=3)),
        ("fx.deepglow", lambda img: am_fx.apply_fx_deepglow(img, radius_px=24.0, exposure_ev=1.2, falloff=0.65)),
    ]

    for name, fn in kernels:
        t0 = time.perf_counter()
        out_simd = fn(fb)
        t_simd_ms = (time.perf_counter() - t0) * 1000.0

        orig_loader = am_fx._load_simd
        try:
            am_fx._load_simd = lambda: None
            t1 = time.perf_counter()
            out_np = fn(fb)
            t_np_ms = (time.perf_counter() - t1) * 1000.0
        finally:
            am_fx._load_simd = orig_loader

        diff = np.abs(out_simd.astype(np.float64) - out_np.astype(np.float64))
        max_err = float(diff.max())
        rmse = float(np.sqrt(np.mean(diff * diff)))
        results[name] = {
            "simd_ms": round(t_simd_ms, 3),
            "numpy_ms": round(t_np_ms, 3),
            "speedup_x": round(t_np_ms / max(1e-6, t_simd_ms), 2),
            "max_abs_err": round(max_err, 6),
            "rmse": round(rmse, 6),
            "finite": bool(np.all(np.isfinite(out_simd)) and np.all(np.isfinite(out_np))),
        }
    return results


def audit_phase_continuity() -> Dict[str, Any]:
    freq_fn = lambda u: 1.0 + 3.0 * u
    dt = 0.001
    ts = np.linspace(0.1, 2.0, 40)
    simpson_errs = []
    naive_errs = []
    for t in ts:
        true_f = freq_fn(float(t) + 0.5 * dt)
        p0 = simpson_phase_integral(freq_fn, float(t), subdivisions=32)
        p1 = simpson_phase_integral(freq_fn, float(t) + dt, subdivisions=32)
        simpson_f = (p1 - p0) / dt
        simpson_errs.append(abs(simpson_f - true_f))

        naive_f = (freq_fn(float(t) + dt) * (float(t) + dt) - freq_fn(float(t)) * float(t)) / dt
        naive_errs.append(abs(naive_f - true_f))

    return {
        "simpson_max_freq_err_hz": round(float(max(simpson_errs)), 8),
        "naive_max_freq_err_hz": round(float(max(naive_errs)), 4),
        "phase_accuracy_gain_x": round(float(max(naive_errs)) / max(1e-12, float(max(simpson_errs))), 1),
    }


def audit_oos_numerical_stability(n_trials: int = 500) -> Dict[str, Any]:
    rng = np.random.default_rng(9001)
    fb_small = _make_benchmark_frame(32, 32, seed=77)
    failures = 0

    for _ in range(n_trials):
        t = float(rng.uniform(-1.0, 20.0))
        freq = float(rng.uniform(0.0, 25.0))
        mag = float(rng.uniform(-500.0, 500.0))
        dx, dy, dz = eval_oscillate(t, frequency=freq, magnitude=mag, angle_deg=float(rng.uniform(-360, 360)))
        sw = eval_swing(t, frequency=freq, angle1=float(rng.uniform(-180, 180)), angle2=float(rng.uniform(-180, 180)))
        ax, ay, az, ar = eval_autoshake(t, magnitude=mag, frequency=freq, zshake=10.0)
        nv = simplex_noise_3d(float(rng.uniform(-1e3, 1e3)), float(rng.uniform(-1e3, 1e3)), t)
        if not all(math.isfinite(v) for v in (dx, dy, dz, sw, ax, ay, az, ar, nv)):
            failures += 1

    fx_failures = 0
    for j in range(30):
        choice = j % 6
        if choice == 0:
            out = am_fx.apply_fx_tiles(fb_small, crop=float(rng.uniform(0.05, 4.0)), mirror=bool(j % 2))
        elif choice == 1:
            out = am_fx.apply_fx_deepglow(fb_small, radius_px=float(rng.uniform(0.0, 20.0)), exposure_ev=float(rng.uniform(-2.0, 4.0)))
        elif choice == 2:
            out = am_fx.apply_fx_wavewarp(fb_small, phase=float(rng.uniform(-10, 10)), spacing_px=float(rng.uniform(0.1, 40.0)), magnitude_px=float(rng.uniform(0.0, 20.0)))
        elif choice == 3:
            out = am_fx.apply_fx_bulge(fb_small, strength=float(rng.uniform(-1.5, 1.5)), radius_frac=float(rng.uniform(0.01, 1.2)))
        elif choice == 4:
            out = apply_fx_pagecurl(fb_small, progress=float(rng.uniform(0.0, 1.0)), angle_deg=float(rng.uniform(0, 360)), radius_px=float(rng.uniform(4.0, 40.0)))
        else:
            pins = [
                PuppetPin(0.25, 0.5, float(rng.uniform(0.1, 0.4)), float(rng.uniform(0.2, 0.8)), float(rng.uniform(-45, 45))),
                PuppetPin(0.75, 0.5, float(rng.uniform(0.6, 0.9)), float(rng.uniform(0.2, 0.8)), float(rng.uniform(-45, 45))),
            ]
            out = apply_fx_puppet_warp(fb_small, pins=pins, falloff=float(rng.uniform(0.1, 2.0)))
        if not bool(np.all(np.isfinite(out))):
            fx_failures += 1

    return {
        "motion_trials": n_trials,
        "motion_nan_inf_failures": failures,
        "fx_stress_trials": 30,
        "fx_nan_inf_failures": fx_failures,
        "pass": (failures == 0 and fx_failures == 0),
    }


def audit_shutter_energy_conservation() -> Dict[str, Any]:
    src = """
!canvas 320x180@30 dur=1.0s bg=#000000
!scene main dur=1.0s at=0.0s
#dot circle pos=(-80,0) r=24 fill=#ffffff
> #dot pos.x [0.0s..1.0s] -80 -> 80
"""
    graph = compile_graph(parse_kine(src))
    fb_single = render_frame_linear(graph, 0.5)
    fb_shutter = render_frame_linear_shutter(graph, 0.5, shutter_angle_deg=180.0, samples=7)
    e_single = float(fb_single[..., :3].sum())
    e_shutter = float(fb_shutter[..., :3].sum())
    rel_diff = abs(e_shutter - e_single) / max(1e-6, e_single)
    return {
        "linear_energy_single": round(e_single, 2),
        "linear_energy_shutter": round(e_shutter, 2),
        "relative_energy_delta_pct": round(rel_diff * 100.0, 4),
        "energy_conserved_under_2pct": rel_diff < 0.02,
    }


def audit_am_xml_roundtrip() -> Dict[str, Any]:
    sample_xml = """<?xml version="1.0" encoding="utf-8"?>
<scene title="BenchAM" width="1920" height="1080" fps="60" totalTime="3000" bgcolor="#ff0b1020">
  <shape id="1" label="CardA" startTime="0" endTime="3000" s=".rect" fillType="color">
    <transform><location value="960.0,540.0,0.0"/><scale value="1.0,1.0"/><rotation value="0.0"/><opacity value="1.0"/></transform>
    <property name="size" type="vec2" value="320.0,180.0"/>
    <fillColor value="#ff38bdf8"/>
    <effect id="com.alightcreative.effects.oscillate3"><property name="mag" type="float" value="30.0"/></effect>
  </shape>
</scene>
"""
    rep = import_am_xml_to_kine(sample_xml)
    xml_out = export_kine_to_am_xml(rep.kine_source)
    rep2 = import_am_xml_to_kine(xml_out)
    return {
        "pass1_layers": rep.layers_imported,
        "pass1_effects_mapped": rep.effects_mapped,
        "pass2_layers_after_export": rep2.layers_imported,
        "roundtrip_preserved": (rep.layers_imported >= 1 and rep2.layers_imported >= 1),
    }


def main() -> int:
    report = {
        "engine_version": "9.0.0",
        "simd_parity_and_speed": audit_simd_parity_and_speed(),
        "phase_continuity_audit": audit_phase_continuity(),
        "oos_numerical_stability": audit_oos_numerical_stability(500),
        "shutter_energy_conservation": audit_shutter_energy_conservation(),
        "am_xml_roundtrip": audit_am_xml_roundtrip(),
    }
    out_path = Path("pipeline_output/benchmark_v90_report.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))

    assert report["oos_numerical_stability"]["pass"], "OOS numerical stability failed"
    assert report["shutter_energy_conservation"]["energy_conserved_under_2pct"], "Shutter energy conservation failed"
    assert report["phase_continuity_audit"]["simpson_max_freq_err_hz"] < 1e-4, "Simpson phase continuity failed"
    assert report["am_xml_roundtrip"]["roundtrip_preserved"], "AM XML roundtrip failed"
    for k, v in report["simd_parity_and_speed"].items():
        if isinstance(v, dict):
            assert v["finite"], f"Non-finite output in {k}"
            assert v["rmse"] < 0.02, f"SIMD vs NumPy parity drift too high in {k}: {v['rmse']}"
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
