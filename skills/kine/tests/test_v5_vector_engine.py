"""Comprehensive Unit Test Suite for kine.vector_engine (v5 Vector Geometry Engine)."""

from __future__ import annotations

import math
import unittest
import warnings

import numpy as np

from kine.geometry import parse_svg_path
from kine.vector_engine import (
    apply_repeater,
    boolean_op,
    build_stroke_polygons,
    dash_polyline,
    make_arc_poly,
    make_capsule_poly,
    make_circle_poly,
    make_ellipse_poly,
    make_line_poly,
    make_poly_regular,
    make_rect_poly,
    make_star_poly,
    offset_path,
    polygon_signed_area,
    polys_to_svg_d,
    round_corners,
    wiggle_path,
)


def _total_area(polys: list[np.ndarray]) -> float:
    """Net signed area of a multi-polygon (CCW outers > 0, CW holes < 0)."""
    return sum(polygon_signed_area(p) for p in polys)


def _translate(polys: list[np.ndarray], dx: float, dy: float) -> list[np.ndarray]:
    shift = np.array([dx, dy], dtype=np.float64)
    return [p + shift for p in polys]


class TestAnalyticalGenerators(unittest.TestCase):
    """Test all 8 analytical shape generators."""

    def test_make_rect_poly_sharp_and_rounded(self) -> None:
        rect = make_rect_poly(200.0, 100.0, r=0.0)
        self.assertEqual(len(rect), 1)
        self.assertEqual(rect[0].shape, (4, 2))
        self.assertEqual(rect[0].dtype, np.float64)
        self.assertAlmostEqual(polygon_signed_area(rect[0]), 20000.0, places=6)

        # Rounded rectangle: exact analytical area = w*h - (4 - pi)*r^2
        r = 25.0
        rrect = make_rect_poly(200.0, 100.0, r=r, arc_steps=24)
        self.assertEqual(len(rrect), 1)
        expected = 200.0 * 100.0 - (4.0 - math.pi) * (r ** 2)
        self.assertAlmostEqual(polygon_signed_area(rrect[0]), expected, delta=expected * 0.005)

        # Radius clamped safely to min(w, h) / 2
        clamped = make_rect_poly(200.0, 100.0, r=999.0, arc_steps=24)
        expected_cap = 200.0 * 100.0 - (4.0 - math.pi) * (50.0 ** 2)
        self.assertAlmostEqual(polygon_signed_area(clamped[0]), expected_cap, delta=expected_cap * 0.005)

        # Degenerate dimensions
        self.assertEqual(make_rect_poly(0.0, 100.0), [])
        self.assertEqual(make_rect_poly(100.0, -5.0), [])

    def test_make_circle_and_ellipse_poly(self) -> None:
        circ = make_circle_poly(100.0, steps=128)
        self.assertEqual(len(circ), 1)
        self.assertEqual(circ[0].shape, (128, 2))
        expected_c = math.pi * 100.0 ** 2
        self.assertAlmostEqual(polygon_signed_area(circ[0]), expected_c, delta=expected_c * 0.002)

        ell = make_ellipse_poly(150.0, 80.0, steps=128)
        self.assertEqual(len(ell), 1)
        expected_e = math.pi * 150.0 * 80.0
        self.assertAlmostEqual(polygon_signed_area(ell[0]), expected_e, delta=expected_e * 0.002)

        self.assertEqual(make_circle_poly(0.0), [])
        self.assertEqual(make_ellipse_poly(10.0, 0.0), [])

    def test_make_capsule_poly(self) -> None:
        cap = make_capsule_poly(240.0, 80.0, arc_steps=24)
        self.assertEqual(len(cap), 1)
        # Stadium area = (w - h)*h + pi*(h/2)^2
        expected = (240.0 - 80.0) * 80.0 + math.pi * 40.0 ** 2
        self.assertAlmostEqual(polygon_signed_area(cap[0]), expected, delta=expected * 0.005)
        self.assertAlmostEqual(float(np.min(cap[0][:, 0])), -120.0, places=6)
        self.assertAlmostEqual(float(np.max(cap[0][:, 0])), 120.0, places=6)
        self.assertAlmostEqual(float(np.min(cap[0][:, 1])), -40.0, places=6)
        self.assertAlmostEqual(float(np.max(cap[0][:, 1])), 40.0, places=6)

    def test_make_poly_regular_and_rounded(self) -> None:
        # Regular hexagon area = (3 * sqrt(3) / 2) * R^2
        R = 100.0
        hex_p = make_poly_regular(6, R, corner_r=0.0, rot_deg=0.0)
        self.assertEqual(len(hex_p), 1)
        self.assertEqual(hex_p[0].shape, (6, 2))
        expected = 1.5 * math.sqrt(3.0) * R * R
        self.assertAlmostEqual(polygon_signed_area(hex_p[0]), expected, places=5)

        # Rounded hexagon has strictly smaller area and more vertices
        hex_r = make_poly_regular(6, R, corner_r=15.0, rot_deg=30.0)
        self.assertGreater(len(hex_r[0]), 6)
        self.assertLess(polygon_signed_area(hex_r[0]), expected)
        self.assertGreater(polygon_signed_area(hex_r[0]), expected * 0.85)

    def test_make_star_poly(self) -> None:
        star = make_star_poly(5, r_outer=100.0, r_inner=45.0, corner_r=0.0, rot_deg=90.0)
        self.assertEqual(len(star), 1)
        self.assertEqual(star[0].shape, (10, 2))
        # Exact analytical area of n-point star: n * r_outer * r_inner * sin(pi / n)
        expected = 5.0 * 100.0 * 45.0 * math.sin(math.pi / 5.0)
        self.assertAlmostEqual(polygon_signed_area(star[0]), expected, places=5)

        star_r = make_star_poly(5, r_outer=100.0, r_inner=45.0, corner_r=8.0)
        self.assertGreater(len(star_r[0]), 10)
        self.assertGreater(polygon_signed_area(star_r[0]), 0.0)

    def test_make_arc_poly_open_and_closed(self) -> None:
        # Open arc
        open_polys, is_closed = make_arc_poly(100.0, 0.0, 90.0, thickness=0.0, steps=32)
        self.assertFalse(is_closed)
        self.assertEqual(len(open_polys), 1)
        self.assertEqual(open_polys[0].shape, (33, 2))
        radii = np.hypot(open_polys[0][:, 0], open_polys[0][:, 1])
        self.assertTrue(np.allclose(radii, 100.0, atol=1e-9))

        # Closed ring sector (quarter ring, R=100, thickness=20 -> r_in=90, r_out=110)
        ring_polys, is_closed = make_arc_poly(100.0, 0.0, 90.0, thickness=20.0, steps=64)
        self.assertTrue(is_closed)
        self.assertEqual(len(ring_polys), 1)
        expected = 0.25 * math.pi * (110.0 ** 2 - 90.0 ** 2)
        self.assertAlmostEqual(polygon_signed_area(ring_polys[0]), expected, delta=expected * 0.005)

        # Full 360-deg ring returns outer CCW + inner CW hole
        full_ring, is_closed = make_arc_poly(100.0, 0.0, 360.0, thickness=20.0, steps=128)
        self.assertTrue(is_closed)
        self.assertEqual(len(full_ring), 2)
        self.assertGreater(polygon_signed_area(full_ring[0]), 0.0)
        self.assertLess(polygon_signed_area(full_ring[1]), 0.0)
        expected_full = math.pi * (110.0 ** 2 - 90.0 ** 2)
        self.assertAlmostEqual(_total_area(full_ring), expected_full, delta=expected_full * 0.005)

    def test_make_line_poly(self) -> None:
        ln = make_line_poly((10.0, 20.0), (110.0, 220.0))
        self.assertEqual(len(ln), 1)
        self.assertEqual(ln[0].shape, (2, 2))
        self.assertTrue(np.allclose(ln[0], [[10.0, 20.0], [110.0, 220.0]]))


class TestPathModifiers(unittest.TestCase):
    """Test round_corners, offset_path, and wiggle_path."""

    def test_round_corners_exact_and_clamped(self) -> None:
        sq = make_rect_poly(100.0, 100.0)[0]
        filleted = round_corners(sq, radius=20.0, closed=True, arc_steps=16)
        expected = 100.0 * 100.0 - (4.0 - math.pi) * (20.0 ** 2)
        self.assertAlmostEqual(polygon_signed_area(filleted), expected, delta=expected * 0.005)

        # Over-large radius safely clamped to half edge length (50.0 -> inscribed circle)
        clamped = round_corners(sq, radius=500.0, closed=True, arc_steps=16)
        expected_circ = math.pi * 50.0 ** 2
        self.assertAlmostEqual(polygon_signed_area(clamped), expected_circ, delta=expected_circ * 0.01)

        # Open L-shaped polyline preserves endpoints
        l_poly = np.array([[0.0, 0.0], [100.0, 0.0], [100.0, 100.0]], dtype=np.float64)
        l_round = round_corners(l_poly, radius=20.0, closed=False, arc_steps=8)
        self.assertTrue(np.allclose(l_round[0], [0.0, 0.0]))
        self.assertTrue(np.allclose(l_round[-1], [100.0, 100.0]))
        self.assertGreater(len(l_round), 3)

    def test_offset_path_expand_contract_and_joins(self) -> None:
        sq = make_rect_poly(100.0, 100.0)

        # Miter expand by +10 -> 120x120 square
        exp_miter = offset_path(sq, +10.0, join="miter", miter_limit=4.0)
        self.assertEqual(len(exp_miter), 1)
        self.assertAlmostEqual(polygon_signed_area(exp_miter[0]), 120.0 * 120.0, places=4)

        # Round expand by +10 -> 100x100 + 4*100*10 + pi*10^2
        exp_round = offset_path(sq, +10.0, join="round")
        expected_round = 100.0 * 100.0 + 4.0 * 100.0 * 10.0 + math.pi * 10.0 ** 2
        self.assertAlmostEqual(polygon_signed_area(exp_round[0]), expected_round, delta=expected_round * 0.01)

        # Bevel expand by +10 -> 100x100 + 4*100*10 + 4*(0.5*10*10) = 14200
        exp_bevel = offset_path(sq, +10.0, join="bevel")
        self.assertAlmostEqual(polygon_signed_area(exp_bevel[0]), 14200.0, places=4)

        # Contract by -10 -> 80x80 square
        contracted = offset_path(sq, -10.0, join="miter")
        self.assertEqual(len(contracted), 1)
        self.assertAlmostEqual(polygon_signed_area(contracted[0]), 80.0 * 80.0, places=4)

        # Over-contraction collapses cleanly to empty
        collapsed = offset_path(sq, -60.0, join="round")
        self.assertEqual(collapsed, [])

    def test_wiggle_path_determinism_and_no_global_rng(self) -> None:
        sq = make_rect_poly(200.0, 200.0)[0]
        np_state_before = np.random.get_state()

        w1 = wiggle_path(sq, amp=12.0, freq=5.0, seed=42, closed=True, subdivs=8)
        w2 = wiggle_path(sq, amp=12.0, freq=5.0, seed=42, closed=True, subdivs=8)
        w3 = wiggle_path(sq, amp=12.0, freq=5.0, seed=99, closed=True, subdivs=8)

        np_state_after = np.random.get_state()
        self.assertTrue(np.array_equal(np_state_before[1], np_state_after[1]))
        self.assertTrue(np.array_equal(w1, w2))
        self.assertFalse(np.allclose(w1, w3))
        self.assertEqual(len(w1), 4 * 8)
        self.assertTrue(np.all(np.isfinite(w1)))

        # Zero amp keeps subdivided points on original perimeter
        w0 = wiggle_path(sq, amp=0.0, freq=5.0, seed=42, closed=True, subdivs=4)
        self.assertAlmostEqual(polygon_signed_area(w0), 40000.0, places=5)

        # Open polyline wiggle
        line = make_line_poly((0.0, 0.0), (100.0, 0.0))[0]
        wl = wiggle_path(line, amp=5.0, freq=3.0, seed=7, closed=False, subdivs=10)
        self.assertEqual(len(wl), 11)
        self.assertTrue(np.all(np.isfinite(wl)))


class TestStrokeCraft(unittest.TestCase):
    """Test dash_polyline and build_stroke_polygons (caps, joins, dash, taper)."""

    def test_dash_polyline_exact_arc_length_and_wrap_offset(self) -> None:
        line = make_line_poly((0.0, 0.0), (100.0, 0.0))[0]
        dashes = dash_polyline(line, dash=[20.0, 10.0], dash_offset=0.0, closed=False)
        # Segments: [0,20], [30,50], [60,80], [90,100]
        self.assertEqual(len(dashes), 4)
        lengths = [float(np.hypot(*(d[-1] - d[0]))) for d in dashes]
        self.assertTrue(np.allclose(lengths, [20.0, 20.0, 20.0, 10.0], atol=1e-9))

        # Wrap-around negative/large offset produces identical pattern shifted mod 30
        d_pos = dash_polyline(line, dash=[20.0, 10.0], dash_offset=5.0, closed=False)
        d_wrap = dash_polyline(line, dash=[20.0, 10.0], dash_offset=35.0, closed=False)
        d_neg = dash_polyline(line, dash=[20.0, 10.0], dash_offset=-25.0, closed=False)
        self.assertEqual(len(d_pos), len(d_wrap))
        self.assertEqual(len(d_pos), len(d_neg))
        for a, b, c in zip(d_pos, d_wrap, d_neg):
            self.assertTrue(np.allclose(a, b, atol=1e-9))
            self.assertTrue(np.allclose(a, c, atol=1e-9))

        # Odd-length dash array repeats as [10, 10]
        d_odd = dash_polyline(line, dash=[10.0], dash_offset=0.0, closed=False)
        self.assertEqual(len(d_odd), 5)

    def test_stroke_caps_butt_square_round(self) -> None:
        line = make_line_poly((0.0, 0.0), (100.0, 0.0))[0]
        w = 20.0

        p_butt = build_stroke_polygons(line, width=w, closed=False, cap="butt")
        self.assertEqual(len(p_butt), 1)
        self.assertAlmostEqual(polygon_signed_area(p_butt[0]), 100.0 * w, places=4)

        p_sq = build_stroke_polygons(line, width=w, closed=False, cap="square")
        self.assertEqual(len(p_sq), 1)
        self.assertAlmostEqual(polygon_signed_area(p_sq[0]), (100.0 + w) * w, places=4)

        p_rnd = build_stroke_polygons(line, width=w, closed=False, cap="round")
        self.assertEqual(len(p_rnd), 1)
        expected_rnd = 100.0 * w + math.pi * (0.5 * w) ** 2
        self.assertAlmostEqual(polygon_signed_area(p_rnd[0]), expected_rnd, delta=expected_rnd * 0.01)

    def test_stroke_joins_and_closed_ring(self) -> None:
        l_poly = np.array([[0.0, 0.0], [100.0, 0.0], [100.0, 100.0]], dtype=np.float64)
        for join in ("miter", "round", "bevel"):
            res = build_stroke_polygons(l_poly, width=20.0, closed=False, cap="butt", join=join)
            self.assertEqual(len(res), 1)
            self.assertGreater(polygon_signed_area(res[0]), 3500.0)

        # Closed square uniform stroke -> outer CCW (120x120) + inner CW hole (80x80)
        sq = make_rect_poly(100.0, 100.0)[0]
        closed_stroke = build_stroke_polygons(sq, width=20.0, closed=True, join="miter")
        self.assertEqual(len(closed_stroke), 2)
        self.assertAlmostEqual(polygon_signed_area(closed_stroke[0]), 120.0 ** 2, places=3)
        self.assertAlmostEqual(polygon_signed_area(closed_stroke[1]), -(80.0 ** 2), places=3)
        self.assertAlmostEqual(_total_area(closed_stroke), 120.0 ** 2 - 80.0 ** 2, places=3)

    def test_stroke_taper_smoothstep_and_dashed(self) -> None:
        line = make_line_poly((0.0, 0.0), (200.0, 0.0))[0]
        w = 20.0
        # Integral of smoothstep(x) on [0,1] is 0.5; with taper_start=0.5, taper_end=0.5,
        # exact area = 0.5 * L * w = 2000.0!
        tapered = build_stroke_polygons(
            line,
            width=w,
            closed=False,
            cap="butt",
            taper_start=0.5,
            taper_end=0.5,
        )
        self.assertEqual(len(tapered), 1)
        expected_area = 0.5 * 200.0 * w
        self.assertAlmostEqual(polygon_signed_area(tapered[0]), expected_area, delta=expected_area * 0.01)

        # Dashed stroke produces multiple polygons
        dashed = build_stroke_polygons(
            line,
            width=10.0,
            closed=False,
            cap="round",
            dash=[30.0, 20.0],
            dash_offset=0.0,
        )
        self.assertEqual(len(dashed), 4)
        for p in dashed:
            self.assertGreater(polygon_signed_area(p), 0.0)


class TestShapeRepeater(unittest.TestCase):
    """Test linear, radial (36-tick gauge), and grid repeaters."""

    def test_linear_repeater(self) -> None:
        sq = make_rect_poly(20.0, 20.0)
        copies = apply_repeater(
            sq,
            count=5,
            mode="linear",
            step_pos=(50.0, 10.0),
            step_rot_deg=15.0,
            step_scale=0.9,
            step_opacity=0.8,
        )
        self.assertEqual(len(copies), 5)
        for i, (polys, op) in enumerate(copies):
            self.assertAlmostEqual(op, 0.8 ** i, places=6)
            cx = float(np.mean(polys[0][:, 0]))
            cy = float(np.mean(polys[0][:, 1]))
            self.assertAlmostEqual(cx, 50.0 * i, places=5)
            self.assertAlmostEqual(cy, 10.0 * i, places=5)
            expected_area = 400.0 * ((0.9 ** i) ** 2)
            self.assertAlmostEqual(polygon_signed_area(polys[0]), expected_area, places=4)

    def test_radial_36_tick_gauge(self) -> None:
        tick = make_rect_poly(16.0, 4.0)
        R = 200.0
        copies = apply_repeater(tick, count=36, mode="radial", radius=R)
        self.assertEqual(len(copies), 36)
        for i, (polys, op) in enumerate(copies):
            self.assertAlmostEqual(op, 1.0, places=6)
            cx = float(np.mean(polys[0][:, 0]))
            cy = float(np.mean(polys[0][:, 1]))
            ang = math.radians(10.0 * i)
            self.assertAlmostEqual(cx, R * math.cos(ang), places=5)
            self.assertAlmostEqual(cy, R * math.sin(ang), places=5)
            self.assertAlmostEqual(polygon_signed_area(polys[0]), 64.0, places=5)

    def test_grid_repeater(self) -> None:
        dot = make_circle_poly(5.0, steps=16)
        copies = apply_repeater(dot, count=10, mode="grid", step_pos=(30.0, 40.0), cols=4)
        self.assertEqual(len(copies), 10)
        # Index 9 -> col = 9 % 4 = 1, row = 9 // 4 = 2 -> (30, 80)
        p9 = copies[9][0][0]
        self.assertAlmostEqual(float(np.mean(p9[:, 0])), 30.0, places=5)
        self.assertAlmostEqual(float(np.mean(p9[:, 1])), 80.0, places=5)


class TestBooleanOperations(unittest.TestCase):
    """Test all 4 boolean ops and exact area conservation laws."""

    def _assert_area_conservation(
        self,
        polys_a: list[np.ndarray],
        polys_b: list[np.ndarray],
        tol_frac: float = 0.02,
    ) -> None:
        area_a = _total_area(polys_a)
        area_b = _total_area(polys_b)

        res_union = boolean_op(polys_a, polys_b, op="union")
        res_inter = boolean_op(polys_a, polys_b, op="intersect")
        res_sub = boolean_op(polys_a, polys_b, op="subtract")
        res_xor = boolean_op(polys_a, polys_b, op="xor")

        for res in (res_union, res_inter, res_sub, res_xor):
            for p in res:
                self.assertTrue(np.all(np.isfinite(p)), "Boolean output contains NaN/Inf")

        a_u = _total_area(res_union)
        a_i = _total_area(res_inter)
        a_s = _total_area(res_sub)
        a_x = _total_area(res_xor)

        scale = max(1.0, abs(area_a) + abs(area_b))
        self.assertAlmostEqual(a_u + a_i, area_a + area_b, delta=scale * tol_frac)
        self.assertAlmostEqual(a_s, area_a - a_i, delta=scale * tol_frac)
        self.assertAlmostEqual(a_x, a_u - a_i, delta=scale * tol_frac)

    def test_boolean_overlapping_rectangles(self) -> None:
        a = make_rect_poly(100.0, 100.0)
        b = _translate(make_rect_poly(100.0, 100.0), 50.0, 50.0)
        # Overlap is 50x50 = 2500
        self.assertAlmostEqual(_total_area(boolean_op(a, b, "intersect")), 2500.0, delta=1.0)
        self.assertAlmostEqual(_total_area(boolean_op(a, b, "union")), 17500.0, delta=1.0)
        self.assertAlmostEqual(_total_area(boolean_op(a, b, "subtract")), 7500.0, delta=1.0)
        self.assertAlmostEqual(_total_area(boolean_op(a, b, "xor")), 15000.0, delta=1.0)
        self._assert_area_conservation(a, b, tol_frac=0.001)

    def test_boolean_overlapping_circles(self) -> None:
        a = make_circle_poly(100.0, steps=64)
        b = _translate(make_circle_poly(100.0, steps=64), 100.0, 0.0)
        self._assert_area_conservation(a, b, tol_frac=0.005)
        # Analytical lens intersection area for d = R: 2*R^2*(pi/3 - sqrt(3)/4)
        expected_lens = 2.0 * (100.0 ** 2) * (math.pi / 3.0 - math.sqrt(3.0) / 4.0)
        a_i = _total_area(boolean_op(a, b, "intersect"))
        self.assertAlmostEqual(a_i, expected_lens, delta=expected_lens * 0.02)

    def test_boolean_nested_hole_punching(self) -> None:
        outer = make_rect_poly(200.0, 200.0)
        inner = make_circle_poly(50.0, steps=48)
        sub = boolean_op(outer, inner, op="subtract")
        self.assertEqual(len(sub), 2)
        self.assertGreater(polygon_signed_area(sub[0]), 0.0)
        self.assertLess(polygon_signed_area(sub[1]), 0.0)
        expected = 40000.0 - _total_area(inner)
        self.assertAlmostEqual(_total_area(sub), expected, delta=1.0)
        self._assert_area_conservation(outer, inner, tol_frac=0.001)

    def test_boolean_disjoint_polygons(self) -> None:
        a = make_rect_poly(60.0, 60.0)
        b = _translate(make_rect_poly(60.0, 60.0), 200.0, 0.0)
        self.assertEqual(boolean_op(a, b, "intersect"), [])
        self.assertEqual(len(boolean_op(a, b, "union")), 2)
        self.assertEqual(len(boolean_op(a, b, "xor")), 2)
        self.assertEqual(len(boolean_op(a, b, "subtract")), 1)
        self._assert_area_conservation(a, b, tol_frac=0.001)

    def test_boolean_identical_and_adjacent_polygons(self) -> None:
        a = make_rect_poly(100.0, 100.0)
        self.assertEqual(boolean_op(a, a, "subtract"), [])
        self.assertEqual(boolean_op(a, a, "xor"), [])
        self.assertAlmostEqual(_total_area(boolean_op(a, a, "union")), 10000.0, delta=1.0)
        self.assertAlmostEqual(_total_area(boolean_op(a, a, "intersect")), 10000.0, delta=1.0)

        # Adjacent touching squares sharing an edge
        b = _translate(make_rect_poly(100.0, 100.0), 100.0, 0.0)
        u = boolean_op(a, b, "union")
        self.assertEqual(len(u), 1)
        self.assertAlmostEqual(_total_area(u), 20000.0, delta=1.0)
        self.assertEqual(boolean_op(a, b, "intersect"), [])

    def test_boolean_concave_star_vs_rect(self) -> None:
        star = make_star_poly(5, r_outer=120.0, r_inner=50.0)
        rect = _translate(make_rect_poly(140.0, 100.0), 40.0, 20.0)
        self._assert_area_conservation(star, rect, tol_frac=0.005)


class TestSvgExportAndMorphInterop(unittest.TestCase):
    """Verify polys_to_svg_d feeds directly into kine.geometry.parse_svg_path."""

    def test_svg_d_roundtrip_with_kine_geometry(self) -> None:
        outer = make_rect_poly(200.0, 200.0)
        hole = make_circle_poly(50.0, steps=32)
        punched = boolean_op(outer, hole, op="subtract")

        d_str = polys_to_svg_d(punched, closed=True)
        self.assertIn("M ", d_str)
        self.assertIn("Z", d_str)

        subpaths = parse_svg_path(d_str)
        self.assertEqual(len(subpaths), 2)
        self.assertTrue(all(sp.closed for sp in subpaths))

        # Open polyline export has no Z
        arc, closed = make_arc_poly(80.0, 0.0, 180.0, thickness=0.0, steps=16)
        self.assertFalse(closed)
        d_open = polys_to_svg_d(arc, closed=False)
        self.assertNotIn("Z", d_open)
        sub_open = parse_svg_path(d_open)
        self.assertEqual(len(sub_open), 1)
        self.assertFalse(sub_open[0].closed)

    def test_zero_warnings_across_pipeline(self) -> None:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            s = make_star_poly(6, 100.0, 45.0, corner_r=6.0)
            o = offset_path(s, 8.0, join="round")
            w = wiggle_path(o[0], amp=3.0, freq=4.0, seed=1)
            st = build_stroke_polygons(w, width=6.0, closed=True, taper_start=0.2, taper_end=0.2)
            rep = apply_repeater(st, count=6, mode="radial", radius=150.0)
            _ = polys_to_svg_d(rep[0][0], closed=True)
        self.assertEqual(len(caught), 0, f"Unexpected warnings: {[str(x.message) for x in caught]}")


if __name__ == "__main__":
    unittest.main()
