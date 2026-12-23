"""Comprehensive unit tests for KINE-SSA v5.0 AE/Alight Motion Text Animation Primitives."""

from __future__ import annotations

import math
import random
import unittest

import numpy as np

from kine.coords import CanvasSpec
from kine.typography import (
    AnimatedGlyphUnit,
    TextRangeSelector,
    compute_text_animator_units,
    eval_range_weights,
    layout_text_on_path,
    load_font,
    slice_graphemes_typewriter,
)


def _angle_diff_deg(a: float, b: float) -> float:
    """Smallest signed angular difference in degrees in [-180, 180]."""
    return ((a - b + 180.0) % 360.0) - 180.0


class TestTypewriterGraphemes(unittest.TestCase):
    def test_ascii_reveal_bounds_and_steps(self) -> None:
        self.assertEqual(slice_graphemes_typewriter("Hello", 0.0), "")
        self.assertEqual(slice_graphemes_typewriter("Hello", -0.5), "")
        self.assertEqual(slice_graphemes_typewriter("Hello", 1.0), "Hello")
        self.assertEqual(slice_graphemes_typewriter("Hello", 1.8), "Hello")
        self.assertEqual(slice_graphemes_typewriter("Hello", 0.4), "He")
        self.assertEqual(slice_graphemes_typewriter("", 0.5), "")

    def test_combining_marks_and_zwj_stay_intact(self) -> None:
        # "Cafe\u0301" has 4 grapheme clusters: 'C', 'a', 'f', 'e\u0301'
        text_comb = "Cafe\u0301"
        self.assertEqual(slice_graphemes_typewriter(text_comb, 0.75), "Caf")
        self.assertEqual(slice_graphemes_typewriter(text_comb, 1.0), "Cafe\u0301")

        # Multi-mark cluster: 'a' + grave + dot below
        text_multi = "a\u0300\u0323b"
        self.assertEqual(slice_graphemes_typewriter(text_multi, 0.5), "a\u0300\u0323")
        self.assertEqual(slice_graphemes_typewriter(text_multi, 1.0), "a\u0300\u0323b")

        # ZWJ emoji family sequence stays atomic (1 grapheme cluster + '!')
        family = "\U0001F468\u200D\U0001F469\u200D\U0001F467\u200D\U0001F466"
        text_zwj = f"Hi{family}!"  # 4 clusters: 'H', 'i', family, '!'
        self.assertEqual(slice_graphemes_typewriter(text_zwj, 0.5), "Hi")
        self.assertEqual(slice_graphemes_typewriter(text_zwj, 0.75), f"Hi{family}")
        self.assertEqual(slice_graphemes_typewriter(text_zwj, 1.0), text_zwj)

    def test_blinking_and_steady_cursor(self) -> None:
        # Steady cursor when cursor_blink_hz <= 0
        self.assertEqual(slice_graphemes_typewriter("Hi", 0.5, cursor="|", cursor_blink_hz=0.0, t=0.75), "H|")
        self.assertEqual(slice_graphemes_typewriter("Hi", 0.0, cursor="_", cursor_blink_hz=-1.0, t=0.9), "_")

        # 1 Hz blink: 0.0..0.5s ON, 0.5..1.0s OFF, 1.0..1.5s ON
        self.assertEqual(slice_graphemes_typewriter("ABCD", 0.5, cursor="|", cursor_blink_hz=1.0, t=0.0), "AB|")
        self.assertEqual(slice_graphemes_typewriter("ABCD", 0.5, cursor="|", cursor_blink_hz=1.0, t=0.25), "AB|")
        self.assertEqual(slice_graphemes_typewriter("ABCD", 0.5, cursor="|", cursor_blink_hz=1.0, t=0.5), "AB")
        self.assertEqual(slice_graphemes_typewriter("ABCD", 0.5, cursor="|", cursor_blink_hz=1.0, t=0.75), "AB")
        self.assertEqual(slice_graphemes_typewriter("ABCD", 0.5, cursor="|", cursor_blink_hz=1.0, t=1.0), "AB|")

        # 2 Hz blink: period 0.5s -> 0.0..0.25 ON, 0.25..0.5 OFF
        self.assertEqual(slice_graphemes_typewriter("XY", 1.0, cursor="▌", cursor_blink_hz=2.0, t=0.1), "XY▌")
        self.assertEqual(slice_graphemes_typewriter("XY", 1.0, cursor="▌", cursor_blink_hz=2.0, t=0.3), "XY")


class TestRangeSelectorWeights(unittest.TestCase):
    def test_all_five_falloff_shapes(self) -> None:
        n = 5
        # 1. step: all 1.0 inside [0, 1]
        w_step = eval_range_weights(n, 0.0, 1.0, falloff="step", order="forward")
        self.assertEqual(w_step, [1.0] * n)

        # 2. ramp_up: strictly increasing in (0, 1)
        w_up = eval_range_weights(n, 0.0, 1.0, falloff="ramp_up", order="forward")
        for i in range(1, n):
            self.assertGreater(w_up[i], w_up[i - 1])
        self.assertAlmostEqual(w_up[0], 0.1, places=6)
        self.assertAlmostEqual(w_up[-1], 0.9, places=6)

        # 3. ramp_down: exact mirror of ramp_up
        w_dn = eval_range_weights(n, 0.0, 1.0, falloff="ramp_down", order="forward")
        for a, b in zip(w_up, reversed(w_dn)):
            self.assertAlmostEqual(a, b, places=6)

        # 4. triangle: symmetric peak at center
        w_tri = eval_range_weights(n, 0.0, 1.0, falloff="triangle", order="forward")
        self.assertAlmostEqual(w_tri[2], 1.0, places=6)
        self.assertAlmostEqual(w_tri[0], w_tri[4], places=6)
        self.assertAlmostEqual(w_tri[1], w_tri[3], places=6)
        self.assertLess(w_tri[0], w_tri[1])
        self.assertLess(w_tri[1], w_tri[2])

        # 5. smooth: symmetric C1 bell peaking at 1.0 in center
        w_sm = eval_range_weights(n, 0.0, 1.0, falloff="smooth", order="forward")
        self.assertAlmostEqual(w_sm[2], 1.0, places=6)
        self.assertAlmostEqual(w_sm[0], w_sm[4], places=6)
        self.assertAlmostEqual(w_sm[1], w_sm[3], places=6)
        self.assertLess(w_sm[0], w_sm[1])
        self.assertLess(w_sm[1], w_sm[2])
        # All weights strictly bounded in [0, 1]
        for ws in (w_step, w_up, w_dn, w_tri, w_sm):
            self.assertTrue(all(0.0 <= w <= 1.0 for w in ws))

    def test_range_window_and_offset(self) -> None:
        # Half window [0.0, 0.5] selects first 2 of 4 units
        w_first = eval_range_weights(4, 0.0, 0.5, range_offset=0.0, falloff="step", order="forward")
        self.assertEqual(w_first, [1.0, 1.0, 0.0, 0.0])

        # Shifted by offset=0.5 -> selects last 2 of 4 units
        w_last = eval_range_weights(4, 0.0, 0.5, range_offset=0.5, falloff="step", order="forward")
        self.assertEqual(w_last, [0.0, 0.0, 1.0, 1.0])

        # Completely shifted out of [0, 1] -> all zeros
        w_out = eval_range_weights(4, 0.0, 0.5, range_offset=1.5, falloff="step", order="forward")
        self.assertEqual(w_out, [0.0, 0.0, 0.0, 0.0])

    def test_all_four_orders_and_deterministic_random(self) -> None:
        # forward vs reverse
        wf = eval_range_weights(6, 0.0, 1.0, falloff="ramp_up", order="forward")
        wr = eval_range_weights(6, 0.0, 1.0, falloff="ramp_up", order="reverse")
        for a, b in zip(wf, reversed(wr)):
            self.assertAlmostEqual(a, b, places=6)

        # center_out: symmetric around center, center activates first (lowest position -> highest ramp_down)
        wc_odd = eval_range_weights(5, 0.0, 1.0, falloff="ramp_down", order="center_out")
        self.assertAlmostEqual(wc_odd[0], wc_odd[4], places=6)
        self.assertAlmostEqual(wc_odd[1], wc_odd[3], places=6)
        self.assertGreater(wc_odd[2], wc_odd[1])
        self.assertGreater(wc_odd[1], wc_odd[0])

        wc_even = eval_range_weights(4, 0.0, 0.5, falloff="step", order="center_out")
        self.assertEqual(wc_even, [0.0, 1.0, 1.0, 0.0])

        # random: deterministic for same seed, distinct for different seed, zero global RNG mutation
        py_state_before = random.getstate()
        np_state_before = np.random.get_state()
        w_r1 = eval_range_weights(10, 0.0, 1.0, falloff="ramp_up", order="random", seed=42)
        w_r2 = eval_range_weights(10, 0.0, 1.0, falloff="ramp_up", order="random", seed=42)
        w_r3 = eval_range_weights(10, 0.0, 1.0, falloff="ramp_up", order="random", seed=99)
        py_state_after = random.getstate()
        np_state_after = np.random.get_state()

        self.assertEqual(w_r1, w_r2)
        self.assertNotEqual(w_r1, w_r3)
        # Same multiset of weights as forward (bijection permutation)
        self.assertEqual(sorted(w_r1), sorted(eval_range_weights(10, 0.0, 1.0, falloff="ramp_up", order="forward")))
        self.assertEqual(py_state_before, py_state_after)
        self.assertTrue(np.array_equal(np_state_before[1], np_state_after[1]))

    def test_edge_cases_and_validation(self) -> None:
        self.assertEqual(eval_range_weights(0), [])
        self.assertEqual(eval_range_weights(1, 0.0, 1.0, falloff="smooth"), [1.0])
        with self.assertRaises(ValueError):
            eval_range_weights(4, falloff="invalid_shape")
        with self.assertRaises(ValueError):
            eval_range_weights(4, order="invalid_order")


class TestTextAnimatorUnits(unittest.TestCase):
    def setUp(self) -> None:
        self.canvas = CanvasSpec(1920, 1080, 60)

    def test_multi_property_animator_and_stagger(self) -> None:
        text = "KINE"
        # At t=0.0 (before animation), units remain at resting state
        u_start = compute_text_animator_units(
            text,
            font_name="sans-bold",
            size_anc=48.0,
            canvas=self.canvas,
            unit_mode="glyph",
            dx=20.0,
            dy=-30.0,
            scale=1.5,
            rot_deg=45.0,
            opacity=0.2,
            blur=8.0,
            fill_lin=(1.0, 0.2, 0.0),
            base_fill_lin=(1.0, 1.0, 1.0),
            t=0.0,
            t0=0.0,
            t1=1.0,
            stag_s=0.1,
        )
        self.assertEqual(len(u_start), 4)
        self.assertEqual([u.text for u in u_start], ["K", "I", "N", "E"])
        for u in u_start:
            self.assertIsInstance(u, AnimatedGlyphUnit)
            self.assertAlmostEqual(u.scale, 1.0, places=6)
            self.assertAlmostEqual(u.rot_deg, 0.0, places=6)
            self.assertAlmostEqual(u.opacity, 1.0, places=6)
            self.assertAlmostEqual(u.blur_px, 0.0, places=6)
            self.assertEqual(u.fill_lin, (1.0, 1.0, 1.0))

        # At t=2.0 (after all staggered units complete), all units reach full delta
        u_end = compute_text_animator_units(
            text,
            font_name="sans-bold",
            size_anc=48.0,
            canvas=self.canvas,
            unit_mode="glyph",
            dx=20.0,
            dy=-30.0,
            scale=1.5,
            rot_deg=45.0,
            opacity=0.2,
            blur=8.0,
            fill_lin=(1.0, 0.2, 0.0),
            base_fill_lin=(1.0, 1.0, 1.0),
            t=2.0,
            t0=0.0,
            t1=1.0,
            stag_s=0.1,
        )
        for s_u, e_u in zip(u_start, u_end):
            self.assertAlmostEqual(e_u.x_anc - s_u.x_anc, 20.0, places=6)
            self.assertAlmostEqual(e_u.y_anc - s_u.y_anc, -30.0, places=6)
            self.assertAlmostEqual(e_u.scale, 1.5, places=6)
            self.assertAlmostEqual(e_u.rot_deg, 45.0, places=6)
            self.assertAlmostEqual(e_u.opacity, 0.2, places=6)
            self.assertAlmostEqual(e_u.blur_px, 8.0, places=6)
            for c_got, c_exp in zip(e_u.fill_lin, (1.0, 0.2, 0.0)):
                self.assertAlmostEqual(c_got, c_exp, places=6)

        # At mid-stagger t=0.5 with quadratic ease-in: earlier glyphs lead later glyphs
        u_mid = compute_text_animator_units(
            text,
            font_name="sans-bold",
            size_anc=48.0,
            canvas=self.canvas,
            unit_mode="glyph",
            dx=20.0,
            dy=-30.0,
            scale=1.5,
            rot_deg=45.0,
            opacity=0.2,
            blur=8.0,
            fill_lin=(1.0, 0.2, 0.0),
            base_fill_lin=(1.0, 1.0, 1.0),
            t=0.5,
            t0=0.0,
            t1=1.0,
            stag_s=0.1,
            curve_eval_fn=lambda p: p * p,
        )
        for i in range(1, len(u_mid)):
            self.assertLess(u_mid[i].progress, u_mid[i - 1].progress)
            self.assertLess(u_mid[i].rot_deg, u_mid[i - 1].rot_deg)
            self.assertLess(u_mid[i].blur_px, u_mid[i - 1].blur_px)
            self.assertGreater(u_mid[i].opacity, u_mid[i - 1].opacity)

    def test_tracking_word_and_line_modes_and_range_selector(self) -> None:
        # Tracking shifts each subsequent glyph right by exact `tracking_anc`
        u_no_track = compute_text_animator_units(
            "ABCD", font_name="sans-bold", size_anc=48.0, canvas=self.canvas, unit_mode="glyph", tracking_anc=0.0
        )
        u_tracked = compute_text_animator_units(
            "ABCD", font_name="sans-bold", size_anc=48.0, canvas=self.canvas, unit_mode="glyph", tracking_anc=15.0
        )
        for idx, (a, b) in enumerate(zip(u_no_track, u_tracked)):
            self.assertAlmostEqual(b.x_anc - a.x_anc, idx * 15.0, places=5)

        # Word mode
        words = compute_text_animator_units(
            "Hello Kinetic World",
            font_name="sans-bold",
            size_anc=48.0,
            canvas=self.canvas,
            unit_mode="word",
            t=1.0,
        )
        self.assertEqual([w.text for w in words], ["Hello", "Kinetic", "World"])
        self.assertGreater(words[1].x_anc, words[0].x_anc)
        self.assertGreater(words[2].x_anc, words[1].x_anc)

        # Line mode with explicit newlines and line_height_mult
        lines_tight = compute_text_animator_units(
            "Line One\nLine Two",
            font_name="sans-bold",
            size_anc=48.0,
            canvas=self.canvas,
            unit_mode="line",
            line_height_mult=1.0,
        )
        lines_loose = compute_text_animator_units(
            "Line One\nLine Two",
            font_name="sans-bold",
            size_anc=48.0,
            canvas=self.canvas,
            unit_mode="line",
            line_height_mult=2.0,
        )
        self.assertEqual([ln.text for ln in lines_tight], ["Line One", "Line Two"])
        step_tight = lines_tight[0].y_anc - lines_tight[1].y_anc
        step_loose = lines_loose[0].y_anc - lines_loose[1].y_anc
        self.assertAlmostEqual(step_loose / step_tight, 2.0, places=5)

        # Range selector restricts animation to first half only
        sel = TextRangeSelector(range_start=0.0, range_end=0.5, falloff="step", order="forward")
        u_sel = compute_text_animator_units(
            "ABCD",
            font_name="sans-bold",
            size_anc=48.0,
            canvas=self.canvas,
            unit_mode="glyph",
            dy=50.0,
            rot_deg=30.0,
            t=1.0,
            t0=0.0,
            t1=1.0,
            range_selector=sel,
        )
        self.assertAlmostEqual(u_sel[0].y_anc, 50.0, places=5)
        self.assertAlmostEqual(u_sel[1].y_anc, 50.0, places=5)
        self.assertAlmostEqual(u_sel[2].y_anc, 0.0, places=5)
        self.assertAlmostEqual(u_sel[3].y_anc, 0.0, places=5)
        self.assertAlmostEqual(u_sel[0].rot_deg, 30.0, places=5)
        self.assertAlmostEqual(u_sel[3].rot_deg, 0.0, places=5)


class TestLayoutTextOnPath(unittest.TestCase):
    def test_straight_diagonal_line_tangent_and_upright(self) -> None:
        # 45-degree diagonal line of length 1000 * sqrt(2)
        path = np.array([[0.0, 0.0], [1000.0, 1000.0]], dtype=np.float64)
        total_len = math.hypot(1000.0, 1000.0)
        font_size = 36.0
        tracking = 5.0
        text = "KINE"

        placed = layout_text_on_path(
            text,
            path,
            font_size_px=font_size,
            path_offset=0.1,
            tracking_px=tracking,
            align="tangent",
            font_name="sans",
        )
        self.assertEqual(len(placed), 4)
        self.assertEqual([g[0] for g in placed], list(text))

        font = load_font("sans", int(round(font_size)))
        expected_s = 0.1 * total_len
        for ch, x, y, ang in placed:
            exp_x = expected_s / math.sqrt(2.0)
            exp_y = expected_s / math.sqrt(2.0)
            self.assertAlmostEqual(x, exp_x, places=4)
            self.assertAlmostEqual(y, exp_y, places=4)
            self.assertAlmostEqual(ang, 45.0, places=5)
            expected_s += float(font.getlength(ch)) + tracking

        # Upright mode sets every angle to 0.0 while preserving exact (x, y)
        placed_up = layout_text_on_path(
            text,
            path,
            font_size_px=font_size,
            path_offset=0.1,
            tracking_px=tracking,
            align="upright",
            font_name="sans",
        )
        for p_tan, p_up in zip(placed, placed_up):
            self.assertEqual(p_tan[0], p_up[0])
            self.assertAlmostEqual(p_tan[1], p_up[1], places=6)
            self.assertAlmostEqual(p_tan[2], p_up[2], places=6)
            self.assertEqual(p_up[3], 0.0)

    def test_circle_arc_length_and_tangent_angles(self) -> None:
        # Circle of radius R=200 sampled densely (361 points from 0 to 2*pi)
        radius = 200.0
        thetas = np.linspace(0.0, 2.0 * math.pi, 361)
        circle_pts = np.stack([radius * np.cos(thetas), radius * np.sin(thetas)], axis=1)

        text = "CIRCLE PATH"
        placed = layout_text_on_path(
            text,
            circle_pts,
            font_size_px=28.0,
            path_offset=0.125,  # starts near theta = pi/4 (45 deg)
            tracking_px=4.0,
            align="tangent",
            font_name="sans",
        )
        self.assertEqual(len(placed), len(text))

        for _, x, y, ang in placed:
            # Every glyph lies on the circle of radius R
            r_actual = math.hypot(x, y)
            self.assertAlmostEqual(r_actual, radius, delta=0.5)
            # Tangent on CCW circle is radial angle + 90 degrees
            radial_deg = math.degrees(math.atan2(y, x))
            expected_tangent_deg = radial_deg + 90.0
            self.assertLess(abs(_angle_diff_deg(ang, expected_tangent_deg)), 1.5)

    def test_empty_and_degenerate_paths(self) -> None:
        self.assertEqual(layout_text_on_path("", np.array([[0.0, 0.0], [100.0, 0.0]]), 24.0), [])
        self.assertEqual(layout_text_on_path("Hi", np.array([[0.0, 0.0]]), 24.0), [])
        self.assertEqual(layout_text_on_path("Hi", np.array([[5.0, 5.0], [5.0, 5.0]]), 24.0), [])
        with self.assertRaises(ValueError):
            layout_text_on_path("Hi", np.array([[0.0, 0.0], [100.0, 0.0]]), 24.0, align="invalid")


if __name__ == "__main__":
    unittest.main()
