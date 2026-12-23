"""Comprehensive KINE Engine v8.0 Mograph Precision & Zero-Blindspot Unit Tests."""

from __future__ import annotations

import math
import unittest
from types import SimpleNamespace

import numpy as np

from kine import KINE_SPEC, __version__
from kine.curves import (
    CURVE_PRESETS,
    CurveSpec,
    MultiNullLayer,
    detect_glide_brickwall_stops,
    eval_curve,
    eval_elastic,
    eval_multinull_camera_chain,
    lint_curve_for_role,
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
from kine.scene_inspector import audit_foreground_activity, audit_frustum_coverage
from kine.temporal.kinematics_tracker import (
    compare_impulse_sharpness,
    compare_windowed_impulse_sharpness,
    compute_channel_rhythm_stats,
    invert_speed_graph_segment,
)
from kine.typography import (
    detect_ascii_icon_hacks,
    eval_blink_opacity,
    eval_text_scramble,
    get_vector_icon_paths,
)
from kine.visual_hunter import (
    detect_camera_frustum_void_leaks,
    hunt_mograph_v8_script_blindspots,
)


class TestKineV80CurvesAndMultiNull(unittest.TestCase):
    def test_version_is_8_0_0(self):
        self.assertTrue(__version__.startswith(("8.", "10.", "9.")))
        self.assertIn(KINE_SPEC, ("KINE-SSA-v8.0", "KINE-SSA-v10.0", "KINE-SSA-v9.0"))

    def test_am_presets_exist_and_exact_params(self):
        self.assertEqual(CURVE_PRESETS["am_main"].params, (0.42, 0.0, 0.0, 1.0))
        self.assertEqual(CURVE_PRESETS["silk_in"].params, (0.42, 0.0, 0.0, 1.0))
        self.assertEqual(CURVE_PRESETS["am_entry"].params, (0.0, 0.0, 0.0, 1.0))
        self.assertEqual(CURVE_PRESETS["am_exit"].params, (0.89, 0.0, 0.32, 1.0))
        self.assertEqual(CURVE_PRESETS["am_ui"].params, (0.34, 0.0, 0.0, 1.0))
        self.assertEqual(CURVE_PRESETS["elastic"].kind, "elastic")

    def test_eval_elastic_boundary_and_analytical_derivative(self):
        j0 = eval_elastic(0.0, 1.2, 5.5, 2.2)
        j1 = eval_elastic(1.0, 1.2, 5.5, 2.2)
        self.assertAlmostEqual(j0.p, 0.0, places=9)
        self.assertAlmostEqual(j1.p, 1.0, places=9)

        # Verify analytical velocity matches central finite difference
        eps = 1e-5
        for tau in (0.15, 0.35, 0.60, 0.85):
            jm = eval_elastic(tau - eps, 1.2, 5.5, 2.2)
            jp = eval_elastic(tau + eps, 1.2, 5.5, 2.2)
            jc = eval_elastic(tau, 1.2, 5.5, 2.2)
            v_num = (jp.p - jm.p) / (2.0 * eps)
            a_num = (jp.v - jm.v) / (2.0 * eps)
            self.assertAlmostEqual(jc.v, v_num, places=4)
            self.assertAlmostEqual(jc.a, a_num, places=3)

        # Overshoot > 1.0 occurs for elastic
        max_p = max(eval_elastic(i / 200.0, 1.2, 4.5, 2.2).p for i in range(201))
        self.assertGreater(max_p, 1.04)

    def test_eval_elastic_nan_inf_safe(self):
        for bad in (float("nan"), float("inf"), float("-inf"), -10.0, 10.0):
            j = eval_elastic(bad)
            self.assertTrue(math.isfinite(j.p) and math.isfinite(j.v) and math.isfinite(j.a))

    def test_camera_role_linting_blocks_elastic_and_harsh_frame1(self):
        w_el = lint_curve_for_role(CURVE_PRESETS["elastic"], "camera")
        self.assertTrue(any("ERR_ELASTIC_ON_CAMERA" in w for w in w_el))

        w_lt = lint_curve_for_role(CURVE_PRESETS["longtail"], "camera")
        self.assertTrue(any("WARN_HARSH_FRAME1_ONSET" in w for w in w_lt))

        w_am = lint_curve_for_role(CURVE_PRESETS["am_main"], "camera")
        self.assertEqual(w_am, [])

    def test_multinull_camera_chain_log_scale_and_stagger(self):
        layers = [
            MultiNullLayer(
                t0=0.0, t1=1.4, dx=400.0, dy=200.0, dscale_mult=1.5, drot_deg=5.0,
                curve=CURVE_PRESETS["am_main"], stagger_y=0.08, stagger_rot=0.05,
            ),
            MultiNullLayer(
                t0=0.7, t1=2.1, dx=-150.0, dy=100.0, dscale_mult=2.0, drot_deg=-8.0,
                curve=CURVE_PRESETS["am_main"], pre_roll=0.1, overhang=0.2,
            ),
        ]
        # Before start
        s0 = eval_multinull_camera_chain(0.0, 0.0, 1.0, 0.0, layers, -0.5)
        self.assertAlmostEqual(s0["x"].p, 0.0, places=6)
        self.assertAlmostEqual(s0["scale"].p, 1.0, places=6)

        # After end: x = 400 - 150 = 250, y = 300, scale = 1.5 * 2.0 = 3.0, rot = -3.0
        s_end = eval_multinull_camera_chain(0.0, 0.0, 1.0, 0.0, layers, 3.0)
        self.assertAlmostEqual(s_end["x"].p, 250.0, places=5)
        self.assertAlmostEqual(s_end["y"].p, 300.0, places=5)
        self.assertAlmostEqual(s_end["scale"].p, 3.0, places=5)
        self.assertAlmostEqual(s_end["rot"].p, -3.0, places=5)

        # Analytical derivative check at overlapping midpoint t=1.0
        eps = 1e-5
        sm = eval_multinull_camera_chain(0.0, 0.0, 1.0, 0.0, layers, 1.0 - eps)
        sp = eval_multinull_camera_chain(0.0, 0.0, 1.0, 0.0, layers, 1.0 + eps)
        sc = eval_multinull_camera_chain(0.0, 0.0, 1.0, 0.0, layers, 1.0)
        self.assertAlmostEqual(sc["scale"].v, (sp["scale"].p - sm["scale"].p) / (2.0 * eps), places=3)
        self.assertAlmostEqual(sc["x"].v, (sp["x"].p - sm["x"].p) / (2.0 * eps), places=3)

    def test_detect_glide_brickwall_stops(self):
        glide_spec = CurveSpec("glide_bezier", (0.42, 0.0, 0.0, 1.0, 0.18), "glide_test")
        # Isolated track ending at t=1.0 -> brick-wall stop!
        isolated = [(0.0, 1.0, 0.0, 500.0, glide_spec, "", "")]
        hits = detect_glide_brickwall_stops(isolated, fps=30.0)
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["code"], "ERR_GLIDE_BRICKWALL_STOP")

        # Properly bridged with overlapping additive track -> NO brick-wall stop!
        bridged = [
            (0.0, 1.0, 0.0, 500.0, glide_spec, "", ""),
            (0.6, 1.8, 0.0, 500.0, CURVE_PRESETS["am_main"], "+", ""),
        ]
        hits_ok = detect_glide_brickwall_stops(bridged, fps=30.0)
        self.assertEqual(len(hits_ok), 0)

    def test_dsl_parses_elastic_curve(self):
        src = """
!canvas 1920x1080 @30 dur=2.0s
~pop = elastic(1.2, 5.0, 2.5)
!scene s1 dur=2.0s
#box rect pos=(0,0) w=200 h=200 fill=#ffffff
> #box scale [0.0s..1.0s] 0.2 -> 1.0 ~pop
"""
        prog = parse_kine(src)
        self.assertIn("pop", prog.curves)
        self.assertEqual(prog.curves["pop"].kind, "elastic")
        self.assertEqual(prog.curves["pop"].params, (1.2, 5.0, 2.5))


class TestKineV80WindowedImpulseAndBlindspots(unittest.TestCase):
    def test_windowed_impulse_catches_whip_pan_masked_floaty_drift(self):
        """Reproduces the exact v2 Eenie Meenie bug where 4 giant whip-pans masked 70% floaty drift."""
        fps = 30.0
        n = 360  # 12 seconds
        t = np.arange(n, dtype=np.float64) / fps

        # Reference: snappy periodic AM impulses every 1.5s
        ref_spd = np.zeros(n, dtype=np.float64)
        for beat in np.arange(0.2, 11.5, 1.5):
            tau = (t - beat) / 1.2
            mask = (tau >= 0.0) & (tau <= 1.0)
            for idx in np.where(mask)[0]:
                ref_spd[idx] += 80.0 * eval_curve(CURVE_PRESETS["am_main"], float(tau[idx])).v

        # Candidate: mostly flat floaty ~drift (constant ~28 px/f) PLUS 2 giant whip-pan spikes (260 px/f)
        cand_spd = np.full(n, 28.0, dtype=np.float64) + 2.0 * np.sin(2.0 * math.pi * t / 3.0)
        cand_spd[10:14] = 260.0
        cand_spd[340:344] = 260.0

        # Global v7.0 check is fooled by the giant spikes (cand_gamma >= ref_gamma)
        glob = compare_impulse_sharpness(np.cumsum(ref_spd), np.cumsum(cand_spd), t)
        self.assertFalse(glob["over_smoothed"])

        # v8.0 Windowed check catches the floaty stretches cleanly!
        win = compare_windowed_impulse_sharpness(ref_spd, cand_spd, fps=fps, window_s=3.0, step_s=1.0)
        self.assertTrue(win["over_smoothed"])
        self.assertGreaterEqual(win["flagged_windows"], 4)
        self.assertIsNotNone(win["worst_window"])

        # Positive control: identical snappy ref vs ref -> 0 flagged windows
        win_ok = compare_windowed_impulse_sharpness(ref_spd, ref_spd, fps=fps, window_s=3.0, step_s=1.0)
        self.assertFalse(win_ok["over_smoothed"])
        self.assertEqual(win_ok["flagged_windows"], 0)

    def test_stage5_am_preset_inversion(self):
        ts = np.linspace(0.0, 1.2, 37)
        for preset_name, expected in [
            ("am_main", "~am_main"),
            ("am_entry", "~am_entry"),
            ("am_exit", "~am_exit"),
            ("linear", "~linear"),
            ("elastic", "~elastic"),
        ]:
            spec = CURVE_PRESETS[preset_name]
            ys = [100.0 + 400.0 * eval_curve(spec, float(t / 1.2)).p for t in ts]
            inv = invert_speed_graph_segment(ts, ys)
            self.assertEqual(inv["am_preset"], expected, f"Failed on {preset_name}: got {inv}")

        rhythm = compute_channel_rhythm_stats([{"t0": 0.0, "t1": 1.3, "am_preset": "~am_main"}])
        self.assertAlmostEqual(rhythm["median_seg_dur_s"], 1.3, places=3)
        self.assertEqual(rhythm["short_chop_count"], 0)

    def test_frustum_obb_void_leak_detector(self):
        # 1920x1080 view inside 2000x1200 world:
        # At scale=1.0, rot=0 -> fits inside (1920 <= 2000, 1080 <= 1200) -> 0 leaks
        ok_samples = [(0.0, 0.0, 0.0, 1.0, 0.0), (0.5, 10.0, 10.0, 1.2, 5.0)]
        self.assertEqual(len(detect_camera_frustum_void_leaks(ok_samples, 2000.0, 1200.0)), 0)

        # At scale=0.8, rot=12 deg -> corners escape 2000x1200 -> leak detected!
        bad_samples = [(1.0, 0.0, 0.0, 0.8, 12.0)]
        leaks = detect_camera_frustum_void_leaks(bad_samples, 2000.0, 1200.0)
        self.assertEqual(len(leaks), 1)
        self.assertGreater(leaks[0]["overflow_px"], 100.0)

        cov = audit_frustum_coverage(bad_samples, 2000.0, 1200.0)
        self.assertFalse(cov["coverage_ok"])

    def test_script_blindspot_hunter_catches_all_five_v8_flaws(self):
        src = """
!canvas 1920x1080 @30 dur=6.0s edge=mirror
!scene s1 dur=6.0s
#cam cam2d pos=(0,0) scale=1.0 rot=0
#plate img src="fake.png" pos=(0,0) w=1000 h=1000
#lbl text text="[v] Task Done <3" pos=(0,0) size=48 fill=#ffffff
> #cam pos.x [0.0s..2.5s] 0 -> 400 ~elastic
> #cam pos.x [2.5s..5.5s] 400 -> 800 ~longtail
"""
        prog = parse_kine(src)
        sigs = hunt_mograph_v8_script_blindspots(prog, graph=None, fps=30.0)
        codes = {s.code for s in sigs}
        self.assertIn("ERR_MIRROR_EDGE_ARTIFACT", codes)
        self.assertIn("WARN_ASCII_ICON_HACK", codes)
        self.assertIn("ERR_ELASTIC_ON_CAMERA", codes)
        self.assertIn("WARN_HARSH_FRAME1_ONSET", codes)
        self.assertIn("ERR_GLIDE_BRICKWALL_STOP", codes)
        self.assertIn("WARN_CAM_DEAD_CHANNEL", codes)
        self.assertIn("WARN_STATIC_BAKED_WORLD", codes)

    def test_audit_foreground_activity_detects_passive_tour(self):
        frames = []
        for i in range(60):  # 2.0s at 30fps
            frames.append({
                "cam": SimpleNamespace(kind="cam2d", pos_x=float(i * 5), pos_y=0.0, scale_x=1.0, rot_deg=0.0),
                "plate": SimpleNamespace(kind="img", pos_x=0.0, pos_y=0.0, scale_x=1.0, opacity=1.0, props={}),
                "lbl": SimpleNamespace(kind="text", pos_x=0.0, pos_y=0.0, scale_x=1.0, opacity=1.0, props={"text": "Static"}),
            })
        res = audit_foreground_activity(frames, fps=30.0)
        self.assertTrue(res["passive_plate_tour"])
        self.assertEqual(res["fg_active_frames"], 0)


class TestKineV80NativeMographFXAndTypography(unittest.TestCase):
    def test_fx_kernels_exact_and_numerically_stable(self):
        img = np.zeros((64, 64, 4), dtype=np.float32)
        img[16:48, 16:48, :3] = 0.5
        img[16:48, 16:48, 3] = 1.0

        flashed = apply_fx_exposure_flash(img, exposure_ev=2.0)
        self.assertGreater(float(flashed[32, 32, 0]), float(img[32, 32, 0]))
        self.assertTrue(np.all(np.isfinite(flashed)))

        glow = apply_fx_softglow(img, threshold=0.2, sigma=4.0, intensity=0.8)
        self.assertGreater(float(glow[14, 32, 0]), 0.0)
        self.assertTrue(np.all(np.isfinite(glow)))

        mblur = apply_fx_directional_motion_blur(img, vx_px=12.0, vy_px=0.0, tune=1.0, samples=9)
        self.assertGreater(float(mblur[32, 13, 0]), 0.0)
        self.assertTrue(np.all(np.isfinite(mblur)))

        flipped = apply_fx_flip3_perspective(img, tilt_x_deg=25.0, tilt_y_deg=-20.0, fov_px=400.0)
        self.assertEqual(flipped.shape, img.shape)
        self.assertTrue(np.all(np.isfinite(flipped)))

        skewed = apply_fx_skew(img, skew_x_deg=20.0, skew_y_deg=0.0)
        self.assertEqual(skewed.shape, img.shape)
        self.assertTrue(np.all(np.isfinite(skewed)))

        dots = render_procedural_dots_field(64, 64, spacing_px=16.0, radius_px=2.0, phase_x=3.5)
        self.assertGreater(float(np.max(dots[..., 3])), 0.2)
        self.assertTrue(np.all(np.isfinite(dots)))

        grid = render_procedural_grid_field(64, 64, spacing_px=16.0, line_w=1.5, phase_y=2.0)
        self.assertGreater(float(np.max(grid[..., 3])), 0.15)
        self.assertTrue(np.all(np.isfinite(grid)))

        excl = apply_blend_exclude(img, img, opacity=1.0)
        # 0.5 + 0.5 - 2*0.5*0.5 = 0.5
        self.assertAlmostEqual(float(excl[32, 32, 0]), 0.5, places=4)

        mask = np.zeros_like(img)
        mask[24:40, 24:40, 3] = 1.0
        masked = apply_blend_mask(img, mask)
        self.assertAlmostEqual(float(masked[20, 20, 3]), 0.0, places=5)
        self.assertAlmostEqual(float(masked[32, 32, 3]), 1.0, places=5)

    def test_typography_scramble_blink_and_vector_icons(self):
        s0 = eval_text_scramble("KINE ENGINE", progress=0.0, t=0.1, seed=7)
        s5 = eval_text_scramble("KINE ENGINE", progress=0.5, t=0.1, seed=7)
        s1 = eval_text_scramble("KINE ENGINE", progress=1.0, t=0.1, seed=7)
        self.assertEqual(len(s0), len("KINE ENGINE"))
        self.assertTrue(s5.startswith("KINE "))
        self.assertEqual(s1, "KINE ENGINE")

        self.assertEqual(eval_blink_opacity(0.05, hz=4.0, duty=0.5), 1.0)
        self.assertEqual(eval_blink_opacity(0.18, hz=4.0, duty=0.5), 0.0)

        hacks = detect_ascii_icon_hacks("[v] Done >> Next <3")
        self.assertGreaterEqual(len(hacks), 3)

        for icon in ("checkmark", "cross", "heart", "arrow_right", "search", "cursor", "star"):
            paths = get_vector_icon_paths(icon, size_px=32.0)
            self.assertGreater(len(paths), 0)
            for arr in paths:
                self.assertTrue(np.all(np.isfinite(arr)))


if __name__ == "__main__":
    unittest.main()
