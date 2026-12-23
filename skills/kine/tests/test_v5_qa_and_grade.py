"""Comprehensive Unit Tests for v5 OkLCh Grade Upgrade & Commercial Kinesthetic QA Audits."""

from __future__ import annotations

import unittest
import warnings

import numpy as np

from kine.dag import compile_graph
from kine.dsl import parse_kine
from kine.fx_vm import apply_fx_grade_oklch
from kine.qa_engine import (
    check_hard_turn_hitch,
    check_teleport_jerk,
    check_velocity_dead_stop,
    verify_program,
)


def _compile(src: str):
    prog = parse_kine(src)
    return compile_graph(prog)


class TestApplyFxGradeOklchV5(unittest.TestCase):
    def _sample_rgba(self) -> np.ndarray:
        buf = np.zeros((4, 4, 4), dtype=np.float32)
        buf[0, 0] = [0.0, 0.0, 0.0, 1.0]          # pure black
        buf[0, 1] = [0.18, 0.18, 0.18, 1.0]       # middle gray pivot
        buf[0, 2] = [0.60, 0.12, 0.08, 0.75]      # saturated warm red
        buf[0, 3] = [0.05, 0.35, 0.85, 1.0]       # saturated cool blue
        buf[1:, :, :3] = np.array([0.45, 0.22, 0.10], dtype=np.float32)
        buf[1:, :, 3] = 0.9
        return buf

    def test_identity_exposure_and_alpha_preserved(self):
        rgba = self._sample_rgba()
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            out = apply_fx_grade_oklch(rgba, exposure=1.0, contrast=1.0, sat=1.0, hue_shift_deg=0.0)
        self.assertEqual(len(caught), 0)
        np.testing.assert_allclose(out, rgba, rtol=1e-5, atol=1e-5)

        out_exp = apply_fx_grade_oklch(rgba, exposure=2.0)
        np.testing.assert_allclose(out_exp[..., :3], rgba[..., :3] * 2.0, rtol=1e-5, atol=1e-5)
        np.testing.assert_array_equal(out_exp[..., 3], rgba[..., 3])

    def test_contrast_pivot_middle_gray_and_zero_black_preservation(self):
        rgba = self._sample_rgba()
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            hi = apply_fx_grade_oklch(rgba, contrast=1.6)
            lo = apply_fx_grade_oklch(rgba, contrast=0.5)
        self.assertEqual(len(caught), 0)
        self.assertTrue(np.all(np.isfinite(hi)))
        self.assertTrue(np.all(np.isfinite(lo)))

        # Pure black stays strictly 0.0 under both high and low contrast
        np.testing.assert_array_equal(hi[0, 0, :3], [0.0, 0.0, 0.0])
        np.testing.assert_array_equal(lo[0, 0, :3], [0.0, 0.0, 0.0])

        # Middle gray (0.18) is the exact invariant pivot
        np.testing.assert_allclose(hi[0, 1, :3], [0.18, 0.18, 0.18], rtol=1e-5, atol=1e-5)
        np.testing.assert_allclose(lo[0, 1, :3], [0.18, 0.18, 0.18], rtol=1e-5, atol=1e-5)

        # High contrast pushes >0.18 brighter and <0.18 darker
        self.assertGreater(hi[0, 2, 0], rgba[0, 2, 0])
        self.assertLess(hi[0, 2, 2], rgba[0, 2, 2])

    def test_sat_backward_compat_and_saturation_alias_precedence(self):
        rgba = self._sample_rgba()
        out_sat = apply_fx_grade_oklch(rgba, sat=0.0)
        out_saturation = apply_fx_grade_oklch(rgba, saturation=0.0)
        np.testing.assert_allclose(out_sat, out_saturation, rtol=1e-5, atol=1e-5)
        # Desaturated colored pixel should become nearly achromatic (R ~= G ~= B)
        px = out_saturation[0, 2, :3]
        self.assertLess(float(np.max(px) - np.min(px)), 1e-3)

        # When both sat= and saturation= are given, saturation= takes precedence
        out_override = apply_fx_grade_oklch(rgba, sat=1.8, saturation=0.0)
        np.testing.assert_allclose(out_override, out_saturation, rtol=1e-5, atol=1e-5)

    def test_hue_shift_and_finite_sanitization_with_zero_warnings(self):
        rgba = self._sample_rgba()
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            shifted = apply_fx_grade_oklch(rgba, exposure=1.1, contrast=1.25, saturation=1.2, hue_shift_deg=120.0)
            # Zero black still preserved after full OkLCh transform
            np.testing.assert_allclose(shifted[0, 0, :3], [0.0, 0.0, 0.0], atol=1e-6)
            # Red pixel shifted by 120 deg should change noticeably
            self.assertGreater(float(np.linalg.norm(shifted[0, 2, :3] - rgba[0, 2, :3])), 0.1)

            # Extreme / non-finite input sanitization
            dirty = rgba.copy()
            dirty[2, 0] = [np.nan, np.inf, -5.0, 1.0]
            clean = apply_fx_grade_oklch(dirty, exposure=1.2, contrast=1.5, saturation=1.3, hue_shift_deg=45.0)
        self.assertEqual(len(caught), 0)
        self.assertTrue(np.all(np.isfinite(clean)))
        self.assertTrue(np.all(clean[..., :3] >= 0.0))


class TestWarnVelocityDeadStop(unittest.TestCase):
    def test_triggers_on_early_stopping_kinetic_track_and_clears_when_extended(self):
        src_early = """
!canvas 1280x720@30 dur=2.0s bg=#0B1120
#hero text pos=(0,0) box=(600,100) size=56 txt="HERO" fill=#F8FAFC
> #hero pos.x [0.0s..0.8s] -200 -> 0 ~longtail role=kinetic
"""
        g_early = _compile(src_early)
        issues = check_velocity_dead_stop(g_early, {"main"})
        self.assertTrue(any(v.code == "WARN_VELOCITY_DEAD_STOP" and "#hero" in v.nodes for v in issues))
        manifest = verify_program(g_early)
        codes = {v["code"] for v in manifest["top_violations"]}
        self.assertIn("WARN_VELOCITY_DEAD_STOP", codes)

        # Extending to scene end clears the dead-stop warning
        src_extended = """
!canvas 1280x720@30 dur=2.0s bg=#0B1120
#hero text pos=(0,0) box=(600,100) size=56 txt="HERO" fill=#F8FAFC
> #hero pos.x [0.0s..2.0s] -200 -> 0 ~longtail role=kinetic
"""
        g_ext = _compile(src_extended)
        self.assertEqual(len(check_velocity_dead_stop(g_ext, {"main"})), 0)
        manifest_ext = verify_program(g_ext)
        self.assertNotIn("WARN_VELOCITY_DEAD_STOP", {v["code"] for v in manifest_ext["top_violations"]})

    def test_triggers_on_cam3d_early_stop(self):
        src_cam = """
!canvas 1280x720@30 dur=2.0s bg=#0B1120
#cam cam3d pos=(0,0,1200) fov_y=45.24
#title text pos=(0,0) box=(500,80) size=48 txt="CAM" fill=#F8FAFC
> #cam pos.z [0.0s..0.9s] 1200 -> 950 ~longtail
"""
        g_cam = _compile(src_cam)
        issues = check_velocity_dead_stop(g_cam, {"main"})
        self.assertTrue(any(v.code == "WARN_VELOCITY_DEAD_STOP" and "#cam" in v.nodes for v in issues))


class TestWarnTeleportJerk(unittest.TestCase):
    def test_triggers_on_extreme_bezier_and_passes_on_smooth_onset(self):
        src_jerk = """
!canvas 1280x720@30 dur=2.0s bg=#0B1120
~harsh bezier(0.01,0.99,0.01,1.0)
#hero text pos=(0,0) box=(600,100) size=56 txt="JERK" fill=#F8FAFC
> #hero pos.x [0.0s..2.0s] -200 -> 0 ~harsh role=kinetic
"""
        g_jerk = _compile(src_jerk)
        issues = check_teleport_jerk(g_jerk, {"main"})
        self.assertTrue(any(v.code == "WARN_TELEPORT_JERK" and "#hero" in v.nodes for v in issues))
        manifest = verify_program(g_jerk)
        self.assertIn("WARN_TELEPORT_JERK", {v["code"] for v in manifest["top_violations"]})

        src_smooth = """
!canvas 1280x720@30 dur=2.0s bg=#0B1120
~smooth bezier(0.12,0.90,0.10,1.0)
#hero text pos=(0,0) box=(600,100) size=56 txt="SMOOTH" fill=#F8FAFC
> #hero pos.x [0.0s..2.0s] -200 -> 0 ~smooth role=kinetic
"""
        g_smooth = _compile(src_smooth)
        self.assertEqual(len(check_teleport_jerk(g_smooth, {"main"})), 0)
        manifest_smooth = verify_program(g_smooth)
        self.assertNotIn("WARN_TELEPORT_JERK", {v["code"] for v in manifest_smooth["top_violations"]})

    def test_skips_step_and_hold_curves(self):
        src_step = """
!canvas 1280x720@30 dur=1.0s bg=#0B1120
#box rect pos=(0,0) box=(200,100) fill=#38BDF8
> #box opacity [0.0s..0.5s] 0 -> 1 ~step
> #box pos.x [0.0s..0.5s] -100 -> 100 ~hold
"""
        g_step = _compile(src_step)
        self.assertEqual(len(check_teleport_jerk(g_step, {"main"})), 0)


class TestWarnHardTurnHitch(unittest.TestCase):
    def test_triggers_on_non_overlapping_tracks_and_clears_when_overlapping(self):
        # Same property back-to-back with 0.05s gap -> hitch
        src_same_prop = """
!canvas 1280x720@30 dur=2.0s bg=#0B1120
~smooth bezier(0.12,0.90,0.10,1.0)
#hero text pos=(0,0) box=(600,100) size=56 txt="HITCH" fill=#F8FAFC
> #hero pos.x [0.0s..0.8s] -200 -> 0 ~smooth role=kinetic
> #hero pos.x [0.85s..2.0s] 0 -> 200 ~smooth role=kinetic
"""
        g_same = _compile(src_same_prop)
        issues = check_hard_turn_hitch(g_same, {"main"})
        self.assertTrue(any(v.code == "WARN_HARD_TURN_HITCH" and "#hero" in v.nodes for v in issues))
        manifest = verify_program(g_same)
        self.assertIn("WARN_HARD_TURN_HITCH", {v["code"] for v in manifest["top_violations"]})

        # Perpendicular pos.x -> pos.y with zero overlap -> hitch
        src_xy = """
!canvas 1280x720@30 dur=2.0s bg=#0B1120
~smooth bezier(0.12,0.90,0.10,1.0)
#hero text pos=(0,0) box=(600,100) size=56 txt="TURN" fill=#F8FAFC
> #hero pos.x [0.0s..0.8s] -200 -> 0 ~smooth role=kinetic
> #hero pos.y [0.8s..2.0s] 0 -> 120 ~smooth role=kinetic
"""
        g_xy = _compile(src_xy)
        issues_xy = check_hard_turn_hitch(g_xy, {"main"})
        self.assertTrue(any(v.code == "WARN_HARD_TURN_HITCH" and "#hero" in v.nodes for v in issues_xy))

        # Additive overlapping track starting at 70% of track 1 -> no hitch
        src_overlap = """
!canvas 1280x720@30 dur=2.0s bg=#0B1120
~smooth bezier(0.12,0.90,0.10,1.0)
#hero text pos=(0,0) box=(600,100) size=56 txt="FLUID" fill=#F8FAFC
> #hero pos.x [0.0s..0.8s] -200 -> 0 ~smooth role=kinetic
> #hero pos.y +[0.56s..2.0s] 0 -> 120 ~smooth role=kinetic
"""
        g_ov = _compile(src_overlap)
        self.assertEqual(len(check_hard_turn_hitch(g_ov, {"main"})), 0)
        manifest_ov = verify_program(g_ov)
        self.assertNotIn("WARN_HARD_TURN_HITCH", {v["code"] for v in manifest_ov["top_violations"]})


if __name__ == "__main__":
    unittest.main()
