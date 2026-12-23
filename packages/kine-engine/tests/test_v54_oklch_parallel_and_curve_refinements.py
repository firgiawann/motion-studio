"""Brutal verification suite for KINE-SSA v5.4 upgrades:
1. C99/OpenMP SIMD OkLCh color grading (`kine_fx_grade_oklch_f32`) accuracy, HDR fallback, NaN safety & speedup.
2. Zero-onset-pollution `glide_bezier` (`v(0)==0.0` exact for weighted onset, `v(1)>0.12`, analytical derivative).
3. Fluid-head `cinema_dolly` inertia ramp (no mechanical 91.6% linear conveyor belt).
4. Calibrated `am_catch` and `am_launch` curves (smooth commercial ~5.1x peak, no 13.33x teleport spike).
5. Fork-safe spawn multi-process GOP parallel frame rendering (`workers=2` bit-identical to `workers=1`).
"""

from __future__ import annotations

import hashlib
import tempfile
import time
import unittest
from pathlib import Path

import numpy as np

import kine
from kine import fx_vm, rasterizer
from kine.curves import CURVE_PRESETS, classify_curve_feel, eval_curve, synthesize_universal_curve
from kine.dag import compile_graph
from kine.dsl import parse_kine
from kine.io_pipeline import _resolve_worker_count, render_video_cas


class TestV54C99OkLChGrading(unittest.TestCase):
    def test_version_and_oklch_kernel_loaded(self) -> None:
        self.assertGreaterEqual(tuple(int(x) for x in kine.__version__.split(".")[:2]), (5, 4))
        self.assertIsNotNone(rasterizer._C_LIB)
        self.assertTrue(hasattr(rasterizer._C_LIB, "kine_fx_grade_oklch_f32"))

    def test_c99_oklch_matches_numpy_sdr_hdr_and_nan_safety(self) -> None:
        rng = np.random.default_rng(123)
        img = rng.uniform(0.0, 1.5, size=(128, 128, 4)).astype(np.float32)
        # Inject HDR highlights (> 4.0) to verify exact libm fallback path
        img[0:4, 0:4, :3] = 6.5
        # Inject zero blacks and alpha gradient
        img[4:8, 4:8, :3] = 0.0
        img[..., 3] = rng.uniform(0.0, 1.0, size=(128, 128)).astype(np.float32)

        out_c = fx_vm.apply_fx_grade_oklch(img, exposure=1.18, contrast=1.25, sat=1.22, hue_shift_deg=18.0)

        saved = rasterizer._C_LIB
        try:
            rasterizer._C_LIB = None
            out_py = fx_vm.apply_fx_grade_oklch(img, exposure=1.18, contrast=1.25, sat=1.22, hue_shift_deg=18.0)
        finally:
            rasterizer._C_LIB = saved

        self.assertTrue(np.all(np.isfinite(out_c)))
        np.testing.assert_allclose(out_c[..., 3], img[..., 3], atol=1e-6)
        mean_diff = float(np.mean(np.abs(out_c - out_py)))
        max_diff = float(np.max(np.abs(out_c - out_py)))
        self.assertLess(mean_diff, 5e-5, f"Mean OkLCh diff too high: {mean_diff}")
        self.assertLess(max_diff, 5e-4, f"Max OkLCh diff too high: {max_diff}")

        # Verify NaN/Inf input does not poison output
        bad = img.copy()
        bad[0, 0, 0] = np.nan
        bad[0, 1, 1] = np.inf
        bad[0, 2, 2] = -np.inf
        out_bad = fx_vm.apply_fx_grade_oklch(bad, exposure=1.1, contrast=1.2, sat=1.1, hue_shift_deg=5.0)
        self.assertTrue(np.all(np.isfinite(out_bad)))

    def test_c99_oklch_is_faster_than_numpy(self) -> None:
        rng = np.random.default_rng(7)
        img = rng.uniform(0.0, 1.0, size=(384, 384, 4)).astype(np.float32)
        _ = fx_vm.apply_fx_grade_oklch(img, exposure=1.1, contrast=1.2, sat=1.15, hue_shift_deg=10.0)
        t0 = time.perf_counter()
        for _ in range(10):
            _ = fx_vm.apply_fx_grade_oklch(img, exposure=1.1, contrast=1.2, sat=1.15, hue_shift_deg=10.0)
        t_c = time.perf_counter() - t0

        saved = rasterizer._C_LIB
        try:
            rasterizer._C_LIB = None
            t0 = time.perf_counter()
            for _ in range(10):
                _ = fx_vm.apply_fx_grade_oklch(img, exposure=1.1, contrast=1.2, sat=1.15, hue_shift_deg=10.0)
            t_py = time.perf_counter() - t0
        finally:
            rasterizer._C_LIB = saved

        self.assertLess(t_c, t_py * 0.65, f"Expected C99 OkLCh speedup, got C99={t_c:.3f}s vs NumPy={t_py:.3f}s")


class TestV54UniversalCurveMathRefinements(unittest.TestCase):
    def test_glide_bezier_zero_onset_pollution_and_exact_derivatives(self) -> None:
        sp = synthesize_universal_curve("weighted", 0.24, 0.82, "glide", "wg_test")
        self.assertEqual(sp.kind, "glide_bezier")
        j0 = eval_curve(sp, 0.0)
        j1 = eval_curve(sp, 1.0)
        self.assertAlmostEqual(j0.p, 0.0, places=6)
        self.assertAlmostEqual(j0.v, 0.0, places=6, msg="weighted+glide MUST have exact v(0)=0.0!")
        self.assertAlmostEqual(j1.p, 1.0, places=6)
        self.assertGreaterEqual(j1.v, 0.14, msg="glide tail MUST stay alive at t=1.0")

        # Monotonicity & analytical velocity verification by central finite differences
        prev_p = -1.0
        eps = 1e-5
        for i in range(1, 50):
            t = i / 50.0
            j = eval_curve(sp, t)
            self.assertGreaterEqual(j.p, prev_p)
            prev_p = j.p
            fd_v = (eval_curve(sp, t + eps).p - eval_curve(sp, t - eps).p) / (2.0 * eps)
            self.assertAlmostEqual(j.v, fd_v, delta=2e-3)

    def test_cinema_dolly_is_fluid_head_not_conveyor(self) -> None:
        sp = CURVE_PRESETS["cinema_dolly"]
        self.assertAlmostEqual(eval_curve(sp, 0.0).v, 0.0, places=6)
        tel = classify_curve_feel(sp, dur_sec=2.0, fps=60.0)
        self.assertGreaterEqual(tel["peak_v"], 1.20, "cinema_dolly must have real fluid-head inertia ramp")
        self.assertLessEqual(tel["peak_v"], 1.60, "cinema_dolly must stay smooth and cinematic")
        self.assertGreaterEqual(tel["cut_v"], 0.12)
        self.assertNotEqual(tel["feel"], "linear_conveyor")

    def test_am_catch_and_am_launch_calibrated_and_symmetric(self) -> None:
        catch = CURVE_PRESETS["am_catch"]
        launch = CURVE_PRESETS["am_launch"]
        tc = classify_curve_feel(catch, dur_sec=1.2, fps=60.0)
        tl = classify_curve_feel(launch, dur_sec=1.2, fps=60.0)
        self.assertLessEqual(tc["peak_v"], 6.0, "am_catch must not explode to 13.33x")
        self.assertGreaterEqual(tc["peak_v"], 3.5)
        self.assertLessEqual(tl["peak_v"], 6.0, "am_launch must not explode to 13.33x")
        self.assertAlmostEqual(tc["peak_v"], tl["peak_v"], delta=0.15)
        self.assertEqual(tl["feel"], "launch_accel")


class TestV54ParallelGopRendering(unittest.TestCase):
    def test_resolve_worker_count_policy(self) -> None:
        self.assertEqual(_resolve_worker_count(1, 100), 1)
        self.assertEqual(_resolve_worker_count(0, 4), 1)
        self.assertEqual(_resolve_worker_count(2, 20), 2)

    def test_parallel_workers_match_single_process_render(self) -> None:
        script = """
!canvas 160x90 @15 bg=#0B1020 dur=1.0s
~hero curve(onset=weighted, peak_at=0.25, sharpness=0.75, settle=glide)
!scene s1 dur=1.0s
  #bg rect pos=(0,0) box=(160,90) fill=#101B33
  #orb circle pos=(-40,0) radius=16 fill=#38BDF8
  > #orb pos.x [@start..@end] -40 -> 40 ~hero
"""
        prog = parse_kine(script)
        graph = compile_graph(prog)
        with tempfile.TemporaryDirectory(prefix="kine_v54_mp_") as td:
            tdp = Path(td)
            out1 = tdp / "single.mp4"
            out2 = tdp / "parallel.mp4"
            s1 = render_video_cas(graph, out1, cache_dir=tdp / "c1", scale=1.0, workers=1)
            s2 = render_video_cas(graph, out2, cache_dir=tdp / "c2", scale=1.0, workers=2)
            self.assertEqual(s1["total_frames"], 15)
            self.assertEqual(s2["total_frames"], 15)
            self.assertTrue(out1.exists() and out1.stat().st_size > 500)
            self.assertTrue(out2.exists() and out2.stat().st_size > 500)
            # Identical frame bytes fed into deterministic H.264 encoder -> identical file size & hash
            h1 = hashlib.sha256(out1.read_bytes()).hexdigest()
            h2 = hashlib.sha256(out2.read_bytes()).hexdigest()
            self.assertEqual(h1, h2, "Parallel GOP workers must produce bit-identical MP4 output!")


if __name__ == "__main__":
    unittest.main()
