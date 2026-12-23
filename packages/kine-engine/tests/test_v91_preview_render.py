"""Rigorous unit & edge-case tests for KINE Engine v9.1.0:
- Windowed 30fps Preview Render (`kine/preview_render.py`, `kine preview-render`)
- Automatic Complex-Moment Detector (`detect_complex_windows`)
- Deactive interaction (`-deactive verify, hunter` keeps `preview-render` active & mandatory)
- Rasterizer & DSL precision fixes: `fx.blur`, `circle` 3D Flip (`rot.y`/`rot.x`),
  `fill=none` transparency, `mask_only=true` Copy Background, and `shake_*`/`autoshake_*` parity.
"""

from __future__ import annotations

import json
import math
import tempfile
import unittest
from pathlib import Path

import numpy as np

from kine.dag import compile_graph
from kine.deactive import get_deactivated_modules, is_module_deactivated
from kine.dsl import parse_kine
from kine.motion_modifiers import apply_move_modifiers_dict
from kine.preview_render import (
    build_preview_lattice,
    compute_patch_mad_8x4,
    detect_complex_windows,
    parse_time_range,
    run_preview_render,
)
from kine.rasterizer import render_frame_rgb8


class TestV91PreviewRenderAndFixes(unittest.TestCase):
    def test_parse_time_range_formats(self) -> None:
        self.assertEqual(parse_time_range("1.4s..2.3s"), (1.4, 2.3))
        self.assertEqual(parse_time_range("1.4-2.3"), (1.4, 2.3))
        self.assertEqual(parse_time_range("1400ms..2300ms"), (1.4, 2.3))
        # Reversed range auto-normalizes
        self.assertEqual(parse_time_range("2.3s..1.4s"), (1.4, 2.3))
        with self.assertRaises(ValueError):
            parse_time_range("abc..def")

    def test_preview_lattice_exact_30fps_and_preroll(self) -> None:
        t0, t1, lat = build_preview_lattice(1.4, 2.3, duration=5.0, pre_roll_sec=0.4, fps=30.0)
        self.assertAlmostEqual(t0, 1.0, places=6)
        self.assertAlmostEqual(t1, 2.3, places=6)
        # 1.3s at 30fps -> floor(39.0) + 1 = 40 frames
        self.assertEqual(len(lat), 40)
        self.assertAlmostEqual(lat[0].t_sec, 1.0, places=6)
        self.assertTrue(lat[0].is_preroll)
        self.assertAlmostEqual(lat[-1].t_sec, 2.3, places=6)
        self.assertFalse(lat[-1].is_preroll)
        # Monotonicity
        for i in range(1, len(lat)):
            self.assertGreaterEqual(lat[i].t_sec, lat[i - 1].t_sec)

    def test_preview_lattice_edge_cases(self) -> None:
        # Clamp pre-roll at t=0.0
        t0, t1, lat = build_preview_lattice(0.1, 0.5, duration=2.0, pre_roll_sec=0.4, fps=30.0)
        self.assertEqual(t0, 0.0)
        self.assertEqual(t1, 0.5)
        self.assertGreaterEqual(len(lat), 15)
        # Zero-span range produces 1 frame cleanly
        t0z, t1z, latz = build_preview_lattice(1.0, 1.0, duration=2.0, pre_roll_sec=0.0, fps=30.0)
        self.assertEqual(len(latz), 1)
        self.assertEqual(latz[0].t_sec, 1.0)
        # Non-finite rejection
        with self.assertRaises(ValueError):
            build_preview_lattice(float("nan"), 1.0, duration=2.0)
        with self.assertRaises(ValueError):
            build_preview_lattice(0.0, float("inf"), duration=2.0)

    def test_deactive_verify_hunter_keeps_preview_render_mandatory(self) -> None:
        src = """
!canvas 320x180@30 dur=2.0s bg=#FFFFFF
!deactive verify, hunter reason="User prompt: -deactive verify, hunter"
!scene s01 dur=2.0s at=0.0s
#c1 circle pos=(0,0) r=60 fill=#2563EB
> #c1 pos.x [0.2s..1.2s] -120 -> 120 ~am_main
"""
        prog = parse_kine(src)
        self.assertIsNotNone(is_module_deactivated("verify", prog=prog))
        self.assertIsNotNone(is_module_deactivated("hunter", prog=prog))
        self.assertIsNone(is_module_deactivated("preview-render", prog=prog))
        self.assertIn("verify", get_deactivated_modules(prog=prog))

        with tempfile.TemporaryDirectory() as td:
            rep = run_preview_render(src, range_str="0.4s..0.9s", out_dir=Path(td), pre_roll_sec=0.2, scale=0.5)
            self.assertEqual(rep["status"], "PASS")
            self.assertTrue(rep["deactive_verify_hunter_active"])
            self.assertTrue(rep["mandatory_for_ai"])
            self.assertTrue(Path(rep["grid_path"]).exists())
            self.assertTrue(Path(rep["meta_path"]).exists())
            self.assertGreater(rep["frame_count"], 15)

    def test_explicit_deactive_preview_render_short_circuits(self) -> None:
        src = """
!canvas 320x180@30 dur=1.0s bg=#FFFFFF
!deactive preview-render reason="User explicitly disabled preview-render"
!scene s01 dur=1.0s at=0.0s
#c1 circle pos=(0,0) r=50 fill=#2563EB
"""
        with tempfile.TemporaryDirectory() as td:
            rep = run_preview_render(src, range_str="0.2s..0.6s", out_dir=Path(td))
            self.assertEqual(rep["status"], "DEACTIVATED")
            self.assertTrue(rep["deactivated"])
            self.assertEqual(len(list(Path(td).glob("*"))), 0)

    def test_complex_window_auto_detector(self) -> None:
        src = """
!canvas 320x180@30 dur=6.0s bg=#FFFFFF
!scene s01 dur=3.0s at=0.0s
#c1 circle pos=(0,0) r=60 fill=#2563EB
> #c1 pos.x [1.2s..1.8s] -250 -> 250 ~am_main
!scene s02 dur=3.0s at=3.0s
#c2 circle pos=(0,0) r=60 fill=#F43F5E
> #c2 rot.y [3.4s..4.4s] 0 -> 360 ~am_main
"""
        graph = compile_graph(parse_kine(src))
        wins = detect_complex_windows(graph, max_windows=3, sort_by="time")
        self.assertGreaterEqual(len(wins), 2)
        all_reasons = {r for w in wins for r in w.reasons}
        self.assertTrue("scene_transition" in all_reasons or "3d_flip" in all_reasons or "high_velocity_motion" in all_reasons)

    def test_fix_fx_blur_no_peak_luma_typeerror(self) -> None:
        src = """
!canvas 320x180@30 dur=1.0s bg=#0B0F19
!scene s01 dur=1.0s at=0.0s
#c1 circle pos=(0,0) r=70 fill=#38BDF8
#b1 fx.blur z=10 sigma=8.0
"""
        g = compile_graph(parse_kine(src))
        img = render_frame_rgb8(g, 0.5)
        self.assertEqual(img.shape, (180, 320, 3))
        self.assertTrue(np.all(np.isfinite(img)))

    def test_fix_circle_3d_flip_no_collapse(self) -> None:
        src = """
!canvas 640x360@30 dur=2.0s bg=#FFFFFF
!scene s01 dur=2.0s at=0.0s
#c1 circle pos=(0,0) r=120 fill=#2563EB
> #c1 rot.y [0.0s..2.0s] 0 -> 180 ~linear
"""
        g = compile_graph(parse_kine(src))
        nw_0 = int(np.sum(np.any(render_frame_rgb8(g, 0.0) < 245, axis=-1)))
        nw_45 = int(np.sum(np.any(render_frame_rgb8(g, 0.5) < 245, axis=-1)))
        # At 45 deg foreshortening, visible area should be ~70-95% of 0 deg, NEVER collapsed (<10%)!
        self.assertGreater(nw_45, int(nw_0 * 0.55))

    def test_fix_fill_none_transparent_center(self) -> None:
        src = """
!canvas 320x180@30 dur=1.0s bg=#FFFFFF
!scene s01 dur=1.0s at=0.0s
#c1 circle pos=(0,0) r=60 fill=none stroke=#111827 stroke_w=20
"""
        g = compile_graph(parse_kine(src))
        img = render_frame_rgb8(g, 0.5)
        # Center pixel must remain pure white (transparent fill)
        center = img[90, 160]
        self.assertGreater(int(center[0]), 250)
        self.assertGreater(int(center[1]), 250)
        self.assertGreater(int(center[2]), 250)
        # Stroke ring must be drawn (dark pixels exist)
        self.assertGreater(int(np.sum(np.any(img < 100, axis=-1))), 80)

    def test_fix_mask_only_copy_background(self) -> None:
        src = """
!canvas 320x180@30 dur=1.0s bg=#FFFFFF
!scene s01 dur=1.0s at=0.0s
#bar  rect   z=1 pos=(0,0) box=(1600,60) fill=#2563EB
#lens circle z=2 pos=(0,0) r=55 fill=#FFFFFF mask_only=true
#grd  fx.grade z=5 hue_shift_deg=160 saturation=1.6 mask=#lens
"""
        g = compile_graph(parse_kine(src))
        img = render_frame_rgb8(g, 0.5)
        # Outside lens (x=40, y=90): bar remains blue (B > R)
        out_px = img[90, 40]
        self.assertGreater(int(out_px[2]), int(out_px[0]) + 40)
        # Inside lens (x=160, y=90): hue-shifted bar is NOT white blob and NOT original blue
        in_px = img[90, 160]
        self.assertLess(int(in_px[2]), int(out_px[2]) - 30)

    def test_fix_autoshake_shorthand_alias_parity(self) -> None:
        r_canon = apply_move_modifiers_dict({"autoshake_mag": 30.0, "autoshake_freq": 8.0, "autoshake_z": 10.0}, 0.73)
        r_alias = apply_move_modifiers_dict({"shake_mag": 30.0, "shake_freq": 8.0, "shake_z": 10.0}, 0.73)
        for k in ("dx", "dy", "dz", "drot"):
            self.assertAlmostEqual(r_canon[k], r_alias[k], places=9)
        self.assertGreater(abs(r_canon["dx"]) + abs(r_canon["dy"]), 0.0)

    def test_patch_mad_8x4_bounds(self) -> None:
        a = np.zeros((64, 128, 3), dtype=np.uint8)
        b = np.full((64, 128, 3), 255, dtype=np.uint8)
        self.assertEqual(compute_patch_mad_8x4(a, a), (0.0, 0.0))
        m, mx = compute_patch_mad_8x4(a, b)
        self.assertAlmostEqual(m, 1.0, places=5)
        self.assertAlmostEqual(mx, 1.0, places=5)


if __name__ == "__main__":
    unittest.main()
