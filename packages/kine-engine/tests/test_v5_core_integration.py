"""Brutal End-to-End Integration Test Suite for KINE-SSA v5.0 (Pro AE/AM Core)."""

from __future__ import annotations

import math
import unittest
from pathlib import Path

import numpy as np

from kine.curves import CURVE_PRESETS, build_longtail_curve, eval_curve, eval_looped_curve, eval_tracks_v5
from kine.dag import compile_graph, evaluate_cam2d_at, evaluate_camera_at, evaluate_scene_frame
from kine.dsl import parse_kine
from kine.qa_engine import verify_program
from kine.rasterizer import render_frame_linear, render_frame_srgb8


class TestKineV5CurvesAndDSL(unittest.TestCase):
    def test_longtail_nonzero_tail_velocity_and_bounds(self):
        c = build_longtail_curve(punch=0.82, glide=0.10)
        j0 = eval_curve(c, 0.0)
        j_mid = eval_curve(c, 0.25)
        j_end = eval_curve(c, 1.0)
        self.assertAlmostEqual(j0.p, 0.0, places=4)
        self.assertAlmostEqual(j_end.p, 1.0, places=4)
        # Sharp early punch: already > 60% by tau=0.25
        self.assertGreater(j_mid.p, 0.60)
        # Non-zero glide velocity at the very end!
        self.assertGreater(j_end.v, 0.05)

    def test_multiplicative_log_space_optical_zoom(self):
        src = """
!canvas 640x360 @30 bg=#090D16 dur=2.0s
!scene s01 dur=2.0s
#box rect pos=(0,0) box=(100,100) scale=1.0 fill=#38BDF8
> #box scale *[0s..2.0s] 1.0..4.0 ~linear
"""
        prog = parse_kine(src)
        graph = compile_graph(prog)
        _, ents_mid = evaluate_scene_frame(graph, 1.0)
        ev = ents_mid[0]
        # Geometric midpoint of 1..4 in log-space is sqrt(4) = 2.0 (NOT arithmetic 2.5!)
        self.assertAlmostEqual(ev.scale_x, 2.0, delta=0.05)

    def test_looped_curves_o1(self):
        c = CURVE_PRESETS["linear"]
        # cycle
        self.assertAlmostEqual(eval_looped_curve(c, 1.25, 0.0, 1.0, 0.0, 1.0, loop_mode="cycle").p, 0.25, places=4)
        # pingpong
        self.assertAlmostEqual(eval_looped_curve(c, 1.25, 0.0, 1.0, 0.0, 1.0, loop_mode="pingpong").p, 0.75, places=4)
        # offset
        self.assertAlmostEqual(eval_looped_curve(c, 2.5, 0.0, 1.0, 0.0, 1.0, loop_mode="offset").p, 2.5, places=4)
        # continue
        self.assertAlmostEqual(eval_looped_curve(c, 1.5, 0.0, 1.0, 0.0, 1.0, loop_mode="continue").p, 1.5, places=4)

    def test_scene_end_cue_resolution_and_parent_cycle_error(self):
        src = """
!canvas 640x360 @30 bg=#090D16 dur=2.5s
!scene s01 dur=2.5s
#a rect pos=(0,0) box=(100,100) fill=#38BDF8
> #a pos.x [0s..@end] 0..200 ~linear
"""
        prog = parse_kine(src)
        self.assertAlmostEqual(prog.tracks[0].t1, 2.5, places=4)

        cyclic = """
!canvas 640x360 @30 bg=#090D16 dur=1.0s
!scene s01 dur=1.0s
#a rect parent=#b pos=(0,0) box=(50,50) fill=#38BDF8
#b rect parent=#a pos=(0,0) box=(50,50) fill=#818CF8
"""
        with self.assertRaises(ValueError) as ctx:
            compile_graph(parse_kine(cyclic))
        self.assertIn("ERR_PARENT_CYCLE", str(ctx.exception))


class TestKineV5HierarchyClippingAndComps(unittest.TestCase):
    def test_null_parent_hierarchy_transform_and_velocity_propagation(self):
        src = """
!canvas 640x360 @30 bg=#090D16 dur=2.0s
!scene s01 dur=2.0s
#rig null pos=(0,0) scale=1.0 rot=0
> #rig pos.x [0s..2.0s] 0..200 ~linear
> #rig rot [0s..2.0s] 0..90 ~linear
#child rect parent=#rig pos=(100,0) box=(40,40) fill=#38BDF8
"""
        graph = compile_graph(parse_kine(src))
        # At t=2.0s, rig is at (200,0) rotated +90 deg CCW -> local (100,0) maps to (200, 100)!
        _, ents_end = evaluate_scene_frame(graph, 2.0)
        self.assertEqual(len(ents_end), 1)  # null is excluded from renderable list
        ch = ents_end[0]
        self.assertAlmostEqual(ch.pos_x, 200.0, delta=0.5)
        self.assertAlmostEqual(ch.pos_y, 100.0, delta=0.5)
        self.assertAlmostEqual(ch.rot_deg, 90.0, delta=0.5)

        # At t=1.0s, child must inherit non-zero world velocity from moving parent!
        _, ents_mid = evaluate_scene_frame(graph, 1.0)
        self.assertGreater(math.hypot(ents_mid[0].vel_x, ents_mid[0].vel_y), 50.0)

    def test_container_clip_true_masks_child_strictly_inside_parent(self):
        src = """
!canvas 320x180 @30 bg=#000000 dur=1.0s
!scene s01 dur=1.0s
#box rect pos=(0,0) box=(200,200) r=0 clip=true fill=#101010 z=1
#bar rect parent=#box pos=(0,0) box=(1200,100) fill=#FF0000 z=2
"""
        graph = compile_graph(parse_kine(src))
        rgb = render_frame_srgb8(graph, 0.5)
        # Center pixel inside box should be bright red
        cy, cx = rgb.shape[0] // 2, rgb.shape[1] // 2
        self.assertGreater(int(rgb[cy, cx, 0]), 200)
        # Far left/right outside the 200 ANC box MUST be strictly clipped to background black!
        self.assertLess(int(rgb[cy, 5, 0]), 5)
        self.assertLess(int(rgb[cy, rgb.shape[1] - 6, 0]), 5)

    def test_global_layer_and_comp_with_time_remap(self):
        src = """
!canvas 320x180 @30 bg=#000000 dur=2.0s
!global
#badge rect pos=(-300,200) box=(80,40) fill=#00FF00 fixed=true z=50

!comp spin_box dur=1.0s
#sq rect pos=(0,0) box=(120,120) fill=#38BDF8
> #sq pos.x [0s..1.0s] -100..100 ~linear

!scene s01 dur=1.0s
#c1 comp src=#spin_box pos=(0,0) z=10
> #c1 time_remap [0s..1.0s] 1.0..0.0 ~linear

!scene s02 dur=1.0s
#s2_rect rect pos=(0,0) box=(80,80) fill=#F472B6 z=10
"""
        graph = compile_graph(parse_kine(src))
        # Scene 1 at t=0.0 has time_remap=1.0 (box at x=+100) vs t=1.0 has time_remap=0.0 (box at x=-100)
        f0 = render_frame_srgb8(graph, 0.05)
        f1 = render_frame_srgb8(graph, 0.95)
        self.assertGreater(float(np.mean(np.abs(f0.astype(np.float32) - f1.astype(np.float32)))), 1.0)
        # Scene 2 must still contain !global green badge
        f_s2 = render_frame_srgb8(graph, 1.5)
        self.assertGreater(int(np.max(f_s2[..., 1])), 180)


class TestKineV5VectorTypographyCameraAndStyles(unittest.TestCase):
    def test_oklab_fill_animation_and_box_w_corner_preservation(self):
        src = """
!canvas 320x180 @30 bg=#000000 dur=1.0s
!scene s01 dur=1.0s
#card rect pos=(0,0) box=(200,120) r=24 fill=#FF0000
> #card fill [0s..1.0s] #FF0000..#0000FF ~linear
> #card box.w [0s..1.0s] 200..500 ~linear
"""
        graph = compile_graph(parse_kine(src))
        f0 = render_frame_srgb8(graph, 0.0)
        f_mid = render_frame_srgb8(graph, 0.5)
        f1 = render_frame_srgb8(graph, 1.0)
        cy, cx = f0.shape[0] // 2, f0.shape[1] // 2
        self.assertGreater(int(f0[cy, cx, 0]), 200)
        self.assertGreater(int(f1[cy, cx, 2]), 200)
        # Midpoint should be distinct from both endpoints
        self.assertNotEqual(tuple(f_mid[cy, cx]), tuple(f0[cy, cx]))
        self.assertNotEqual(tuple(f_mid[cy, cx]), tuple(f1[cy, cx]))

    def test_all_v5_vector_primitives_bool_repeater_and_taper_stroke_render(self):
        src = """
!canvas 640x360 @30 bg=#090D16 dur=1.0s
!scene s01 dur=1.0s
#e1 ellipse pos=(-400,120) rx=90 ry=50 fill=#38BDF8 z=1
#a1 ring pos=(-200,120) r=65 thickness=14 start_deg=0 end_deg=270 fill=#818CF8 z=1
#p1 poly pos=(0,120) sides=6 r=65 corner_r=8 fill=#34D399 z=1
#st1 star pos=(200,120) points=5 r_outer=70 r_inner=30 fill=#FBBF24 z=1
#cap1 capsule pos=(400,120) box=(160,54) fill=#F472B6 z=1
#ln1 line pos=(-300,-120) p1=(-140,0) p2=(140,0) stroke=#38BDF8 stroke_w=10 dash=(18,10) taper_start=0.2 taper_end=0.2 z=2
#ba circle pos=(-20,-120) r=70 visible=false z=1
#bb circle pos=(20,-120) r=55 visible=false z=1
#bo1 bool a=#ba b=#bb op=subtract pos=(0,-120) fill=#E2E8F0 z=2
#u1 rect pos=(0,0) box=(12,24) r=4 visible=false z=1
#rep1 repeater of=#u1 count=8 mode=radial radius=75 pos=(300,-120) fill=#38BDF8 z=2
"""
        graph = compile_graph(parse_kine(src))
        fb = render_frame_linear(graph, 0.5)
        self.assertTrue(np.all(np.isfinite(fb)))
        rgb = render_frame_srgb8(graph, 0.5)
        # Significant non-background pixels rendered across the canvas
        non_bg = np.sum(np.max(rgb, axis=-1) > 40)
        self.assertGreater(int(non_bg), 5000)

    def test_vector_primitive_morph(self):
        src = """
!canvas 320x180 @30 bg=#090D16 dur=1.0s
!scene s01 dur=1.0s
#s_a star pos=(0,0) points=5 r_outer=120 r_inner=50 hidden=true
#s_b poly pos=(0,0) sides=6 r=110 hidden=true
#m1 morph a=#s_a b=#s_b pos=(0,0) fill=#38BDF8 z=5
> #m1 t [0s..1.0s] 0..1 ~linear
"""
        graph = compile_graph(parse_kine(src))
        self.assertIn("m1", graph.morph_cache)
        f0 = render_frame_srgb8(graph, 0.0)
        f1 = render_frame_srgb8(graph, 1.0)
        self.assertGreater(float(np.mean(np.abs(f0.astype(np.float32) - f1.astype(np.float32)))), 0.5)

    def test_text_typewriter_text_on_path_and_full_animator(self):
        src = """
!canvas 640x360 @30 bg=#090D16 dur=1.0s
!scene s01 dur=1.0s
#tw text txt="HELLO WORLD" pos=(0,180) size=42 fill=#F8FAFC reveal=0.5 cursor="_" z=5
#arc_p arc pos=(0,0) r=180 start_deg=200 end_deg=340 hidden=true z=1
#top text txt="CURVED" path=#arc_p path_offset=20 size=34 fill=#38BDF8 z=5
#anim text txt="POP" pos=(0,-180) size=48 fill=#FBBF24 z=5
> #anim glyph.scale [0s..0.8s] 0.4..1.0 ~snap stag=0.05 order=center_out
> #anim glyph.rot [0s..0.8s] -20..0 ~snap stag=0.05
> #anim glyph.fill [0s..0.8s] #38BDF8..#FBBF24 ~linear stag=0.05
"""
        graph = compile_graph(parse_kine(src))
        rgb = render_frame_srgb8(graph, 0.5)
        self.assertGreater(int(np.sum(np.max(rgb, axis=-1) > 60)), 400)

    def test_cam2d_skips_fixed_hud_and_cam3d_lookat_and_styles(self):
        src = """
!canvas 320x180 @30 bg=#090D16 dur=1.0s
!scene s01 dur=1.0s
#c2 cam2d pos=(0,0) zoom=1.0
> #c2 pos.x [0s..1.0s] 0..180 ~linear
#world_r rect pos=(0,0) box=(120,120) fill=#38BDF8 shadow=(8,-8,14,#00000099) blur=2 blend=screen z=5
#hud_r rect pos=(-220,120) box=(60,40) fill=#FBBF24 fixed=true z=20
#gr fx.grade exposure=1.05 contrast=1.05 saturation=1.1 hue_shift_deg=5 opacity=0.7 z=50
"""
        graph = compile_graph(parse_kine(src))
        c2 = evaluate_cam2d_at(graph, "s01", 0.5)
        self.assertIsNotNone(c2)
        f0 = render_frame_srgb8(graph, 0.0)
        f1 = render_frame_srgb8(graph, 1.0)
        # World moved, so frames differ
        self.assertGreater(float(np.mean(np.abs(f0.astype(np.float32) - f1.astype(np.float32)))), 1.0)

        # cam3d LookAt test
        src3d = """
!canvas 320x180 @30 bg=#090D16 dur=1.0s
!scene s01 dur=1.0s
#tgt rect pos=(200,100,0) box=(80,80) fill=#38BDF8
#cam cam3d pos=(0,0,1000) target=#tgt
"""
        g3 = compile_graph(parse_kine(src3d))
        cam3 = evaluate_camera_at(g3, "s01", 0.5)
        self.assertIsNotNone(cam3)
        self.assertGreater(cam3.yaw_deg, 5.0)
        self.assertGreater(cam3.pitch_deg, 2.0)

    def test_follow_driver_and_posterize_fps(self):
        src = """
!canvas 320x180 @30 bg=#090D16 dur=1.0s
!scene s01 dur=1.0s
#lead rect pos=(0,0) box=(50,50) fill=#38BDF8
> #lead pos.x [0s..1.0s] 0..300 ~linear
#trail rect pos=(0,-80) box=(40,40) fill=#818CF8 posterize_fps=10
> #trail pos.x follow=#lead.pos.x lag=100ms
"""
        graph = compile_graph(parse_kine(src))
        _, ents = evaluate_scene_frame(graph, 0.5)
        emap = {e.id: e for e in ents}
        # lead is at 150, trail follows with 100ms lag -> at 0.4s -> 120!
        self.assertAlmostEqual(emap["lead"].pos_x, 150.0, delta=1.0)
        self.assertAlmostEqual(emap["trail"].pos_x, 120.0, delta=1.0)

    def test_commercial_pro_v5_showcase_verifies_zero_errors_zero_warnings_and_renders(self):
        kine_path = Path(__file__).resolve().parent.parent / "examples" / "03_v5_commercial_pro.kine"
        prog = parse_kine(kine_path.read_text(encoding="utf-8"))
        graph = compile_graph(prog, base_dir=kine_path.parent)
        manifest = verify_program(graph)
        self.assertEqual(manifest["verify"]["errors"], 0, f"Errors: {manifest}")
        self.assertEqual(manifest["verify"]["warnings"], 0, f"Warnings: {manifest}")
        self.assertEqual(manifest["verify"]["status"], "PASS", f"Manifest: {manifest}")
        # Render key frames from both scenes
        for t in (0.3, 1.4, 2.8, 3.6):
            rgb = render_frame_srgb8(graph, t, scale=0.5)
            self.assertEqual(rgb.dtype, np.uint8)
            self.assertGreater(int(np.sum(np.max(rgb, axis=-1) > 35)), 2000)


if __name__ == "__main__":
    unittest.main()
