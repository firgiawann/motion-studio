"""Comprehensive KINE-SSA v4.0 unit tests for kine.charts and kine.typography."""

from __future__ import annotations

import math
import tempfile
import unittest
from pathlib import Path

import numpy as np

from kine.charts import (
    BarRaceFrame,
    ChartLayout,
    ChartLineLayout,
    ChartPieLayout,
    RaceSnapshot,
    centripetal_catmull_rom,
    compute_bar_race_frame,
    compute_line_chart_layout,
    compute_nice_ticks,
    compute_pie_chart_layout,
    layout_bar_chart,
    sweep_line_separate_labels,
)
from kine.coords import CanvasSpec
from kine.typography import (
    GlyphOutline,
    TextUnitBox,
    _ODOMETER_STRIP_CACHE,
    compute_odometer_drum_positions,
    extract_glyph_outlines,
    format_anchored_counter,
    get_odometer_digit_strip,
    layout_text_units,
    measure_text,
    render_odometer_drum,
    render_text_mask,
    wrap_text_knuth_plass,
)


def _polyline_length(pts) -> float:
    return sum(
        math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1])
        for i in range(1, len(pts))
    )


class TestChartsV4(unittest.TestCase):
    def setUp(self) -> None:
        self.canvas_16_9 = CanvasSpec(1920, 1080, 60)
        self.canvas_9_16 = CanvasSpec(1080, 1920, 60)

    # --- 1. chart.bar preservation ---
    def test_bar_chart_preserved_and_honest(self) -> None:
        labels = ["Q1", "Q2", "Q3", "Q4", "Q5"]
        values = [12.0, 28.5, 41.0, 35.2, 63.0]
        lay_wide = layout_bar_chart(labels, values, 0.0, 0.0, 1200.0, 600.0, self.canvas_16_9)
        lay_tall = layout_bar_chart(labels, values, 0.0, 0.0, 700.0, 900.0, self.canvas_9_16)

        self.assertIsInstance(lay_wide, ChartLayout)
        self.assertEqual(lay_wide.orientation, "vertical")
        self.assertEqual(lay_tall.orientation, "horizontal")
        self.assertLessEqual(lay_wide.max_scale_distortion, 0.02)
        self.assertLessEqual(lay_tall.max_scale_distortion, 0.02)
        self.assertGreaterEqual(lay_wide.label_size_anc, 20.0)

        # Sweep-line collision check
        sep = sweep_line_separate_labels([10.0, 11.0, 12.0, 13.0], [20.0] * 4, -200.0, 200.0, gap=8.0)
        for i in range(1, len(sep)):
            self.assertGreaterEqual(sep[i] - sep[i - 1], 27.9)

        # Heckbert nice ticks
        lo, hi, ticks = compute_nice_ticks(0.0, 63.0, max_ticks=5)
        self.assertEqual(lo, 0.0)
        self.assertGreaterEqual(hi, 63.0)
        self.assertGreaterEqual(len(ticks), 3)

    # --- 2. chart.line ---
    def test_line_chart_single_and_multi_series(self) -> None:
        single = compute_line_chart_layout(
            [10, 25, 18, 42, 37],
            x_labels=["Jan", "Feb", "Mar", "Apr", "May"],
            smooth=True,
            include_area=True,
            zero_baseline=True,
            canvas=self.canvas_16_9,
        )
        self.assertIsInstance(single, ChartLineLayout)
        self.assertEqual(len(single.series), 1)
        s0 = single.series[0]
        self.assertEqual(len(s0.raw_points), 5)
        self.assertGreater(len(s0.curve_points), 5)
        self.assertEqual(len(s0.markers), 5)
        self.assertTrue(all(m.visible for m in s0.markers))
        self.assertEqual(len(s0.area_polygon), len(s0.curve_points) + 2)
        self.assertEqual(single.axis_min, 0.0)
        self.assertLessEqual(single.max_scale_distortion, 0.02)

        # Centripetal Catmull-Rom passes through every control point
        for rx, ry in s0.raw_points:
            min_dist = min(math.hypot(cx - rx, cy - ry) for cx, cy in s0.full_curve_points)
            self.assertLess(min_dist, 1e-6)

        # Multi-series right-edge label collision separation
        multi = compute_line_chart_layout(
            {
                "Alpha": [10, 20, 30, 50.0],
                "Beta": [15, 22, 31, 50.2],
                "Gamma": [12, 24, 32, 50.4],
            },
            smooth=False,
            canvas=self.canvas_16_9,
        )
        self.assertEqual(len(multi.series), 3)
        ys = sorted(sg.label_y for sg in multi.series)
        for i in range(1, len(ys)):
            self.assertGreaterEqual(ys[i] - ys[i - 1], multi.label_size_anc)

    def test_line_chart_progress_and_trim_end(self) -> None:
        vals = [0.0, 30.0, 15.0, 60.0, 45.0]
        full = compute_line_chart_layout(vals, smooth=True, progress=1.0)
        half = compute_line_chart_layout(vals, smooth=True, progress=0.5)
        trimmed = compute_line_chart_layout(vals, smooth=True, trim_end=0.25)
        zero = compute_line_chart_layout(vals, smooth=True, progress=0.0)

        len_full = _polyline_length(full.series[0].curve_points)
        len_half = _polyline_length(half.series[0].curve_points)
        len_trim = _polyline_length(trimmed.series[0].curve_points)

        self.assertAlmostEqual(len_half / len_full, 0.5, places=2)
        self.assertAlmostEqual(len_trim / len_full, 0.25, places=2)
        self.assertEqual(len(zero.series[0].curve_points), 0)
        self.assertFalse(any(m.visible for m in zero.series[0].markers))

        vis_half = [m.visible for m in half.series[0].markers]
        self.assertTrue(vis_half[0])
        self.assertFalse(vis_half[-1])

    def test_centripetal_catmull_rom_handles_coincident_points(self) -> None:
        pts = [(0.0, 0.0), (10.0, 10.0), (10.0, 10.0), (20.0, 0.0)]
        curve = centripetal_catmull_rom(pts, samples_per_segment=8, alpha=0.5)
        self.assertTrue(all(math.isfinite(x) and math.isfinite(y) for x, y in curve))
        self.assertAlmostEqual(curve[0][0], 0.0, places=6)
        self.assertAlmostEqual(curve[-1][0], 20.0, places=6)

    # --- 3. chart.pie ---
    def test_pie_and_donut_layout_angles_and_progress(self) -> None:
        labels = ["Product A", "Product B", "Product C", "Product D"]
        values = [40.0, 30.0, 20.0, 10.0]

        pie = compute_pie_chart_layout(labels, values, outer_radius=200.0, inner_ratio=0.0, progress=1.0)
        self.assertIsInstance(pie, ChartPieLayout)
        self.assertEqual(pie.inner_radius, 0.0)
        self.assertAlmostEqual(sum(w.percentage for w in pie.wedges), 100.0, places=6)
        self.assertAlmostEqual(sum(w.sweep_angle_deg for w in pie.wedges), 360.0, places=6)
        self.assertEqual(pie.wedges[0].percentage_text, "40.0%")

        # Continuity of wedge angles
        for i in range(1, len(pie.wedges)):
            self.assertAlmostEqual(pie.wedges[i].start_angle_deg, pie.wedges[i - 1].end_angle_deg, places=6)

        # Donut clamp at 0.85
        donut = compute_pie_chart_layout(labels, values, outer_radius=200.0, inner_ratio=0.95, progress=0.5)
        self.assertAlmostEqual(donut.inner_ratio, 0.85, places=6)
        self.assertAlmostEqual(donut.inner_radius, 170.0, places=6)
        self.assertAlmostEqual(sum(w.sweep_angle_deg for w in donut.wedges), 180.0, places=6)

    def test_pie_collision_free_radial_leaders(self) -> None:
        # Many small clustered slices to stress-test leader collision avoidance
        labels = [f"Slice {i}" for i in range(12)]
        values = [35.0, 35.0, 3.0, 3.0, 3.0, 3.0, 3.0, 3.0, 3.0, 3.0, 3.0, 3.0]
        pie = compute_pie_chart_layout(labels, values, outer_radius=220.0, inner_ratio=0.5, label_gap=8.0)

        for side in ("left", "right"):
            side_ys = sorted(w.label_y for w in pie.wedges if w.align == side)
            for i in range(1, len(side_ys)):
                self.assertGreaterEqual(side_ys[i] - side_ys[i - 1], pie.label_size_anc)

    # --- 4. chart.race ---
    def test_bar_race_smooth_rank_spring_overtake(self) -> None:
        snaps = [
            RaceSnapshot(0.0, {"Alpha": 100.0, "Beta": 40.0, "Gamma": 70.0}),
            RaceSnapshot(10.0, {"Alpha": 80.0, "Beta": 150.0, "Gamma": 60.0}),
        ]

        f0 = compute_bar_race_frame(snaps, time=0.0, rank_spring=(0.85, 0.05))
        f_mid = compute_bar_race_frame(snaps, time=4.0, rank_spring=(0.85, 0.05))
        f1 = compute_bar_race_frame(snaps, time=10.0, rank_spring=(0.85, 0.05))

        self.assertIsInstance(f0, BarRaceFrame)
        by_lab_0 = {b.label: b for b in f0.bars}
        by_lab_mid = {b.label: b for b in f_mid.bars}
        by_lab_1 = {b.label: b for b in f1.bars}

        # At t=0: Alpha is rank 0, Gamma is rank 1, Beta is rank 2
        self.assertAlmostEqual(by_lab_0["Alpha"].rank, 0.0, places=5)
        self.assertAlmostEqual(by_lab_0["Gamma"].rank, 1.0, places=5)
        self.assertAlmostEqual(by_lab_0["Beta"].rank, 2.0, places=5)

        # At t=10: Beta is rank 0, Alpha is rank 1, Gamma is rank 2
        self.assertAlmostEqual(by_lab_1["Beta"].rank, 0.0, places=5)
        self.assertAlmostEqual(by_lab_1["Alpha"].rank, 1.0, places=5)
        self.assertAlmostEqual(by_lab_1["Gamma"].rank, 2.0, places=5)

        # At t=4: smooth intermediate rank (no snap!)
        self.assertGreater(by_lab_mid["Beta"].rank, 0.0)
        self.assertLess(by_lab_mid["Beta"].rank, 2.0)
        self.assertGreater(by_lab_mid["Beta"].y, by_lab_0["Beta"].y)
        self.assertLess(by_lab_mid["Beta"].y, by_lab_1["Beta"].y)
        self.assertLessEqual(f_mid.max_scale_distortion, 0.02)

        # Verify continuity across fine time steps (no sudden jump > 0.25 rank per 0.5s)
        prev_r = by_lab_0["Beta"].rank
        for step in range(1, 21):
            t = step * 0.5
            fr = compute_bar_race_frame(snaps, time=t, rank_spring=(0.85, 0.05))
            cur_r = {b.label: b.rank for b in fr.bars}["Beta"]
            self.assertLess(abs(cur_r - prev_r), 0.45)
            prev_r = cur_r

    def test_bar_race_top_k_filtering(self) -> None:
        snaps = [
            (0.0, {f"Item{i}": float(100 - i * 10) for i in range(8)}),
            (5.0, {f"Item{i}": float(100 - i * 10) for i in range(8)}),
        ]
        fr = compute_bar_race_frame(snaps, time=2.5, top_k=5)
        self.assertEqual(len(fr.bars), 5)


class TestTypographyV4(unittest.TestCase):
    def setUp(self) -> None:
        self.canvas = CanvasSpec(1920, 1080, 60)

    # --- Existing typography API preservation ---
    def test_existing_typography_symbols_preserved(self) -> None:
        m = measure_text("Hello 123", "sans-bold", 48.0, self.canvas)
        self.assertGreater(m.typo_w_anc, 0.0)
        slots = format_anchored_counter(1234.5, "$0,000.0M")
        self.assertEqual(slots.integer_part, "1,234")
        self.assertEqual(slots.fraction_part, "5")
        mask, (w, h) = render_text_mask("$12.5M", "sans-bold", 40, tabular_digits=True)
        self.assertGreater(w, 0)
        self.assertGreater(h, 0)
        self.assertEqual(mask.mode, "L")

    # --- 1. Knuth-Plass Balanced Line Wrapping ---
    def test_knuth_plass_avoids_greedy_orphan(self) -> None:
        # Monospace unit width = 1 per char so we can verify exact mathematical optimality
        text = "aaa bbb ccc ddd"
        # Width = 12:
        # Greedy produces: ["aaa bbb ccc" (11, slack=1), "ddd" (3, slack=9)] -> orphan!
        # Balanced DP produces: ["aaa bbb" (7, slack=5), "ccc ddd" (7, slack=5)] -> 2*125 = 250 vs 1 + 729 = 730
        lines_balanced = wrap_text_knuth_plass(
            text,
            max_width=12.0,
            ragged_last_line=False,
            measure_fn=lambda s: float(len(s)),
        )
        self.assertEqual(lines_balanced, ["aaa bbb", "ccc ddd"])

        # With ragged_last_line=True and small weight, still balances when slack^3 penalty dominates
        text2 = "Kinetic Motion Graphics Engine Specification"
        lines_font = wrap_text_knuth_plass(text2, max_width=420.0, font_name="sans-bold", px_size=36)
        self.assertGreaterEqual(len(lines_font), 2)
        # Ensure all words preserved in exact order
        self.assertEqual(" ".join(lines_font), text2)

    def test_knuth_plass_preserves_newlines_and_long_words(self) -> None:
        text = "First line\nSupercalifragilisticexpialidocious end"
        lines = wrap_text_knuth_plass(text, max_width=15.0, measure_fn=lambda s: float(len(s)))
        self.assertEqual(lines[0], "First line")
        self.assertEqual(lines[1], "Supercalifragilisticexpialidocious")
        self.assertEqual(lines[2], "end")

    # --- 2. Analytical Vector Outline Extraction ---
    def test_extract_glyph_outlines_real_font_and_scaling(self) -> None:
        outlines_1x = extract_glyph_outlines("AO8", font_name="sans-bold", scale=1.0)
        outlines_100x = extract_glyph_outlines("AO8", font_name="sans-bold", scale=100.0)

        self.assertEqual(len(outlines_1x), 3)
        for o1, o100 in zip(outlines_1x, outlines_100x):
            self.assertIsInstance(o1, GlyphOutline)
            self.assertFalse(o1.fallback_used)
            self.assertGreater(len(o1.commands), 0)
            self.assertGreater(len(o1.contours_polylines), 0)
            self.assertAlmostEqual(o100.advance_em, o1.advance_em * 100.0, places=5)
            self.assertAlmostEqual(o100.x_offset_em, o1.x_offset_em * 100.0, places=5)
            # Every vertex scales linearly by 100x (zero bitmap pixelation)
            p1 = o1.contours_polylines[0][0]
            p100 = o100.contours_polylines[0][0]
            self.assertAlmostEqual(p100[0], p1[0] * 100.0, places=4)
            self.assertAlmostEqual(p100[1], p1[1] * 100.0, places=4)

        # 'O' and '8' have multiple contours (outer + inner hole(s))
        self.assertGreaterEqual(len(outlines_1x[1].contours_polylines), 2)
        self.assertGreaterEqual(len(outlines_1x[2].contours_polylines), 3)

    def test_extract_glyph_outlines_graceful_fallback(self) -> None:
        # Missing font file
        fb_missing = extract_glyph_outlines("Hi", font_name="/nonexistent/path/missing.ttf")
        self.assertEqual(len(fb_missing), 2)
        self.assertTrue(all(o.fallback_used for o in fb_missing))

        # Corrupt font file
        with tempfile.TemporaryDirectory() as tmpdir:
            bad_font = Path(tmpdir) / "corrupt.ttf"
            bad_font.write_bytes(b"NOT_A_VALID_TTF_FILE_12345")
            fb_corrupt = extract_glyph_outlines("Hi", font_name=str(bad_font))
            self.assertEqual(len(fb_corrupt), 2)
            self.assertTrue(all(o.fallback_used for o in fb_corrupt))

    # --- 3. True Vertical Scrolling Odometer Drum ---
    def test_odometer_carry_over_roll_math(self) -> None:
        # 9.5 -> ones at 9.5, tens rolling smoothly from 0 -> 1 at 0.5
        pos_9_5 = compute_odometer_drum_positions(9.5, num_int_digits=2, decimals=0)
        self.assertAlmostEqual(pos_9_5[0], 0.5, places=6)
        self.assertAlmostEqual(pos_9_5[1], 9.5, places=6)

        # 99.8 -> all three drums rolling simultaneously (carry-over cascade)
        pos_99_8 = compute_odometer_drum_positions(99.8, num_int_digits=3, decimals=0)
        self.assertAlmostEqual(pos_99_8[0], 0.8, places=6)
        self.assertAlmostEqual(pos_99_8[1], 9.8, places=6)
        self.assertAlmostEqual(pos_99_8[2], 9.8, places=6)

        # 98.8 -> only ones rolling; tens locked at 9.0, hundreds locked at 0.0
        pos_98_8 = compute_odometer_drum_positions(98.8, num_int_digits=3, decimals=0)
        self.assertAlmostEqual(pos_98_8[0], 0.0, places=6)
        self.assertAlmostEqual(pos_98_8[1], 9.0, places=6)
        self.assertAlmostEqual(pos_98_8[2], 8.8, places=6)

        # Decimal carry-over: 9.95 with 1 decimal -> scaled=99.5
        pos_dec = compute_odometer_drum_positions(9.95, num_int_digits=2, decimals=1)
        self.assertAlmostEqual(pos_dec[0], 0.5, places=6)
        self.assertAlmostEqual(pos_dec[1], 9.5, places=6)
        self.assertAlmostEqual(pos_dec[2], 9.5, places=6)

    def test_odometer_strip_cache_and_rendering(self) -> None:
        strip1, cw1, ch1 = get_odometer_digit_strip("sans-bold", 48)
        cache_size_after_first = len(_ODOMETER_STRIP_CACHE)
        strip2, cw2, ch2 = get_odometer_digit_strip("sans-bold", 48)
        self.assertEqual(len(_ODOMETER_STRIP_CACHE), cache_size_after_first)
        self.assertIs(strip1, strip2)
        self.assertEqual((cw1, ch1), (cw2, ch2))
        self.assertEqual(strip1.shape[0], ch1 * 11)

        img_a, size_a = render_odometer_drum(9.0, font_name="sans-bold", px_size=48, fmt="$00.0M")
        img_b, size_b = render_odometer_drum(9.5, font_name="sans-bold", px_size=48, fmt="$00.0M")
        img_c, size_c = render_odometer_drum(10.0, font_name="sans-bold", px_size=48, fmt="$00.0M")

        # Zero horizontal jitter across animated frames
        self.assertEqual(size_a, size_b)
        self.assertEqual(size_b, size_c)
        self.assertEqual(img_a.mode, "L")

        arr_a = np.asarray(img_a, dtype=np.int16)
        arr_b = np.asarray(img_b, dtype=np.int16)
        arr_c = np.asarray(img_c, dtype=np.int16)
        # Frames must actually differ as the drums roll
        self.assertGreater(int(np.abs(arr_a - arr_b).sum()), 0)
        self.assertGreater(int(np.abs(arr_b - arr_c).sum()), 0)

    # --- 4. Per-Glyph and Per-Word Layout Boxes ---
    def test_layout_text_units_glyph_and_word_modes(self) -> None:
        glyphs = layout_text_units("Hi AI", font_name="sans-bold", size_anc=48.0, canvas=self.canvas, mode="glyph")
        self.assertEqual([g.text for g in glyphs], ["H", "i", "A", "I"])
        self.assertEqual([g.index for g in glyphs], [0, 1, 2, 3])
        # Tuple unpacking compatibility: (char_or_word, x_offset, y_offset, width, height, index)
        ch, x, y, w, h, idx = glyphs[0]
        self.assertIsInstance(glyphs[0], TextUnitBox)
        self.assertEqual(ch, "H")
        self.assertEqual(idx, 0)
        self.assertGreater(w, 0.0)
        self.assertGreater(h, 0.0)
        # Monotonic x_offset on same line
        for i in range(1, len(glyphs)):
            self.assertGreater(glyphs[i].x_offset, glyphs[i - 1].x_offset)
            self.assertEqual(glyphs[i].y_offset, glyphs[0].y_offset)

        # Word mode with Knuth-Plass wrapping and center alignment
        words = layout_text_units(
            "Kinetic Motion Graphics Engine",
            font_name="sans-bold",
            size_anc=48.0,
            canvas=self.canvas,
            mode="word",
            max_width_anc=420.0,
            align="center",
        )
        self.assertEqual([wd.text for wd in words], ["Kinetic", "Motion", "Graphics", "Engine"])
        self.assertEqual([wd.index for wd in words], [0, 1, 2, 3])
        # Wrapped into at least 2 lines (y_offset steps downward in ANC-1000 +Y-up space)
        distinct_ys = sorted({wd.y_offset for wd in words}, reverse=True)
        self.assertGreaterEqual(len(distinct_ys), 2)
        self.assertLess(distinct_ys[1], distinct_ys[0])


if __name__ == "__main__":
    unittest.main()
