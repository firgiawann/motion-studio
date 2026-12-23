"""Brutal unit & integration tests for KINE-PULSE v1.0 inside KINE Engine v5.4-TP."""
from __future__ import annotations

import math
import unittest

import numpy as np

from kine.curves import CurveSpec, eval_curve, synthesize_universal_curve
from kine.temporal import (
    DEFAULT_PULSE_WEIGHTS_PATH,
    ClosedFormRidge,
    KinePulseEngine,
    analyze_video_frames_to_tp,
    compute_sharp_edge_fix_mask,
    estimate_camera_homography_8dof,
    estimate_psf_motion_blur,
    extract_appearance_descriptor,
    solve_curve_varpro_huber_lm,
)


class TestKinePulseV1(unittest.TestCase):
    def test_int8_weights_exist_compact_and_load(self) -> None:
        self.assertTrue(DEFAULT_PULSE_WEIGHTS_PATH.exists(), "INT8 weights must be bundled")
        size_kb = DEFAULT_PULSE_WEIGHTS_PATH.stat().st_size / 1024.0
        self.assertLess(size_kb, 512.0, f"INT8 weights should be ultra-compact, got {size_kb:.1f} KB")
        eng = KinePulseEngine.load_int8()
        self.assertTrue(eng.metadata["trained"])
        self.assertGreater(eng.lru.param_count(), 20000)

    def test_lru_poles_strictly_stable(self) -> None:
        eng = KinePulseEngine.load_int8()
        for lay in eng.lru.layers:
            r = np.exp(-np.exp(np.clip(lay.params["nu_log"], -6.0, 2.5)))
            self.assertTrue(np.all((r > 0.0) & (r < 1.0)), "LRU eigenvalues must lie strictly inside unit circle")

    def test_ridge_warm_start_exact(self) -> None:
        rng = np.random.default_rng(1)
        X = rng.standard_normal((200, 6))
        W_true = np.array([[1.5, -0.5], [0.2, 2.0], [-1.0, 0.3], [0.0, 0.7], [0.8, -1.2], [-0.4, 0.4]])
        Y = X @ W_true + np.array([3.0, -2.0])
        rdg = ClosedFormRidge().fit(X, Y, lam=1e-4)
        pred = rdg.predict(X)
        self.assertLess(float(np.max(np.abs(pred - Y))), 1e-2)

    def test_varpro_huber_lm_rejects_single_frame_jitter_spike(self) -> None:
        times = np.linspace(0.0, 0.5, 22)
        spec = synthesize_universal_curve("weighted", 0.25, 0.75, "stop")
        ys = np.array([eval_curve(spec, float(t / 0.5)).p * 500.0 for t in times])
        vs = np.array([eval_curve(spec, float(t / 0.5)).v * 1000.0 for t in times])
        ys_spike = ys.copy()
        ys_spike[-3] += 48.0  # Fake single-frame spike
        res = solve_curve_varpro_huber_lm(times, ys_spike, vel_psf=vs)
        self.assertFalse(res["is_overshoot_real"], "Single-frame spike must NOT trigger fake overshoot/spring")

    def test_varpro_huber_lm_accepts_real_spring_overshoot(self) -> None:
        times = np.linspace(0.0, 0.5, 26)
        spec = CurveSpec("spring", (0.78, 0.22), "sp")
        ys = np.array([eval_curve(spec, float(t / 0.5)).p * 500.0 for t in times])
        vs = np.array([eval_curve(spec, float(t / 0.5)).v * 1000.0 for t in times])
        res = solve_curve_varpro_huber_lm(times, ys, vel_psf=vs)
        self.assertTrue(res["is_overshoot_real"], "Coherent spring overshoot with velocity sign-flip must be detected")
        self.assertLess(res["rmse_norm"], 0.05)

    def test_perception_primitives_and_anisotropic_psf(self) -> None:
        rng = np.random.default_rng(12)
        f0 = rng.integers(0, 255, size=(120, 160, 3), dtype=np.uint8)
        f1 = np.roll(f0, shift=6, axis=1)
        cam = estimate_camera_homography_8dof(f0, f1)
        self.assertGreater(cam["conf"], 0.1)
        psf = estimate_psf_motion_blur(f0, vx_hint=40.0, vy_hint=0.0, shutter_angle_deg=180.0)
        self.assertGreater(psf["sigma_par"], psf["sigma_perp"])
        self.assertAlmostEqual(psf["smear_len_px"], 20.0, delta=0.5)
        fix_mask = compute_sharp_edge_fix_mask(f0)
        self.assertEqual(fix_mask.shape, (120, 160))
        desc = extract_appearance_descriptor(f0, 0.0, 0.0, 40.0, 40.0)
        self.assertEqual(desc.shape, (40,))
        self.assertAlmostEqual(float(np.linalg.norm(desc)), 1.0, delta=1e-4)

    def test_end_to_end_video_analyzer_pulse_backend(self) -> None:
        w, h = 160, 120
        frames = []
        for i in range(18):
            img = np.full((h, w, 3), (18, 22, 34), dtype=np.uint8)
            u = i / 17.0
            p = eval_curve(synthesize_universal_curve("weighted", 0.25, 0.8, "stop"), u).p
            cx = int(round(30 + p * 95))
            img[46:74, max(0, cx - 14):min(w, cx + 14)] = (250, 204, 21)
            frames.append(img)
        res = analyze_video_frames_to_tp(frames, fps=60.0, backend="pulse")
        self.assertTrue(len(res.tp_program.tracks) >= 1)
        self.assertIn("!tb 10k", res.tp_source)


if __name__ == "__main__":
    unittest.main()
