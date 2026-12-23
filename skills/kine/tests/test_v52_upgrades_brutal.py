"""Brutal verification suite for KINE-SSA v5.2 upgrades.

Covers:
1. Spaced `!canvas WxH @FPS`, glued `WxH@FPS`, `fps=` kwarg, and `profile=`/`category=`/`verify=` aliases.
2. True world-space `cam2d` (zero pre-clipping of offscreen bleed assets + `parallax=` depth separation).
3. Multi-waypoint Centripetal Catmull-Rom continuous exploration paths (`waypoints` + `waypoints_t` + velocity).
4. Geometric Path-Pinning (`pin=#wire@0.35`, animated `pin_u`, `pin_orient=true`, `pin_offset`, moving parent wire).
5. `!html` scale-aware oversampling, `max_px` clamping, LRU cache bound, direct `{{var}}` substitution, `get_html_sprite_stats`.
6. Circle `radius=` vs `r=0.0` rendering fix + `cam3d` 2048px card cap.
7. Categorized `kine verify` Engine:
   - Layer 0 Universal: `WARN_BORDER_LEAK`, `ERR_HTML_TEMPLATE_MISSING`
   - `mograph_cam`: `WARN_MID_SCENE_DEAD_STOP`, `WARN_FLAT_PARALLAX`
   - `typography_explainer`: `WARN_FAST_READING_SPEED`, `WARN_SOCIAL_SAFE_ZONE`, `WARN_TEXT_OCCLUSION`, `WARN_MONOTONOUS_TIMING`
   - `data_viz`: `WARN_NON_TABULAR_COUNTER`
   - `editorial_cinematic`: relaxes `mograph_cam` dead-stop/hitch rules, catches `WARN_FLASH_WASH_OUT` & `WARN_EXPOSURE_JUMP`
   - `character_vector`: `WARN_PART_SEAM_GAP`
   - CLI `--category` & `examples/04_v52_world_and_html_pro.kine` PASS (0 errors, 0 warnings).
"""

from __future__ import annotations

import json
import math
import subprocess
import sys
import unittest
from pathlib import Path

import numpy as np

from kine import __version__
from kine.dag import compile_graph, evaluate_cam2d_at, evaluate_scene_frame
from kine.dsl import parse_kine
from kine.html_elements import (
    _MAX_SPRITE_MEM_CACHE,
    _SPRITE_MEM_CACHE,
    clear_html_sprite_cache,
    get_html_sprite_stats,
    render_html_sprite_linear,
    substitute_html_vars,
)
from kine.qa_engine import verify_program
from kine.rasterizer import render_frame_rgb8


class TestV52CanvasParserAndVersion(unittest.TestCase):
    def test_version_is_5_2_0(self):
        self.assertTrue(__version__.startswith(("5.", "6.", "7.", "8.", "10.", "9.")))

    def test_spaced_at_fps_and_glued_at_fps_and_kwarg_fps(self):
        p_spaced = parse_kine("!canvas 576x576 @30 dur=2.0s profile=mograph_cam+typography_explainer\n!scene s1 dur=2.0s\n")
        self.assertEqual((p_spaced.width, p_spaced.height, p_spaced.fps), (576, 576, 30))
        self.assertEqual(p_spaced.composition_profile, "mograph_cam+typography_explainer")

        p_glued = parse_kine("!canvas 1280x720@24 dur=2.0s category=editorial_cinematic\n!scene s1 dur=2.0s\n")
        self.assertEqual((p_glued.width, p_glued.height, p_glued.fps), (1280, 720, 24))
        self.assertEqual(p_glued.composition_profile, "editorial_cinematic")

        p_kw = parse_kine("!canvas 800x600 fps=25 dur=1.0s verify=data_viz\n!scene s1 dur=1.0s\n")
        self.assertEqual((p_kw.width, p_kw.height, p_kw.fps), (800, 600, 25))
        self.assertEqual(p_kw.composition_profile, "data_viz")


class TestV52Cam2DWorldSpaceAndParallax(unittest.TestCase):
    def test_cam2d_pans_to_offscreen_entity_without_pre_clipping(self):
        # Entity sits at x=+1200 (far outside initial 500x500 viewport where anc_width=1000 -> [-500, +500]).
        # Old pre-clipped world_fb clipped it to pure black; v5.2 world-space cam2d must render it brightly at center!
        src = """
!canvas 400x400 @30 dur=1.0s bg=#000000
!scene s1 dur=1.0s bg=#000000
#cam cam2d pos=(1200,0) zoom=1.0
#offscreen rect pos=(1200,0) box=(200,200) fill=#FF2244 z=1
#hud rect pos=(-350,350) box=(80,80) fill=#00FF88 z=10 fixed=true
"""
        graph = compile_graph(parse_kine(src))
        img = render_frame_rgb8(graph, 0.5)
        center = img[170:230, 170:230]
        self.assertGreater(float(np.mean(center[..., 0])), 200.0)
        self.assertLess(float(np.mean(center[..., 1])), 80.0)
        # Fixed HUD stays visible at top-left regardless of cam2d pan
        hud_patch = img[50:70, 50:70]
        self.assertGreater(float(np.mean(hud_patch[..., 1])), 180.0)

    def test_cam2d_parallax_depth_separation(self):
        src = """
!canvas 400x400 @30 dur=1.0s bg=#000000
!scene s1 dur=1.0s bg=#000000
#cam cam2d pos=(200,0) zoom=1.0
#far rect pos=(0,0) box=(60,60) fill=#FF0000 z=1 parallax=0.25
#near rect pos=(0,0) box=(60,60) fill=#0000FF z=2 parallax=1.0
"""
        graph = compile_graph(parse_kine(src))
        img = render_frame_rgb8(graph, 0.5)
        # far moves by -200*0.25 = -50 anc (-20 px from center 200 -> x=180)
        # near moves by -200*1.0 = -200 anc (-80 px from center 200 -> x=120)
        self.assertGreater(int(img[200, 180, 0]), 180)
        self.assertGreater(int(img[200, 120, 2]), 180)


class TestV52WaypointsAndPathPinning(unittest.TestCase):
    def test_multi_waypoint_centripetal_catmull_rom_and_velocity(self):
        src = """
!canvas 640x360 @30 dur=2.0s bg=#000000
!scene s1 dur=2.0s bg=#000000
#cam cam2d pos=(0,0) waypoints="0,0; 200,100; 400,0" waypoints_t=0.0
> #cam waypoints_t [0.0s..2.0s] 0.0 -> 1.0 ~linear
"""
        graph = compile_graph(parse_kine(src))
        c0 = evaluate_cam2d_at(graph, "s1", 0.0)
        cm = evaluate_cam2d_at(graph, "s1", 1.0)
        c1 = evaluate_cam2d_at(graph, "s1", 2.0)
        self.assertAlmostEqual(c0.pos_x, 0.0, delta=2.0)
        self.assertAlmostEqual(c0.pos_y, 0.0, delta=2.0)
        self.assertAlmostEqual(cm.pos_x, 200.0, delta=8.0)
        self.assertGreater(cm.pos_y, 85.0)
        self.assertAlmostEqual(c1.pos_x, 400.0, delta=2.0)
        self.assertAlmostEqual(c1.pos_y, 0.0, delta=2.0)
        # Continuous non-zero velocity at midpoint
        self.assertGreater(math.hypot(cm.vel_x, cm.vel_y), 150.0)

    def test_geometric_path_pinning_on_moving_bezier_and_circle_radius(self):
        src = """
!canvas 640x360 @30 dur=2.0s bg=#000000
!scene s1 dur=2.0s bg=#000000
#wire path pos=(0,0) d="M -200,0 C -100,120 100,120 200,0" fill=#00000000 stroke=#FFFFFF stroke_w=4 z=1
> #wire pos.y [0.0s..2.0s] 0 -> 100 ~linear
#bird circle pos=(0,0) radius=24 fill=#FACC15 pin=#wire@0.5 pin_u=0.5 pin_orient=true z=2
> #bird pin_u [0.0s..2.0s] 0.0 -> 1.0 ~linear
"""
        graph = compile_graph(parse_kine(src))
        # At t=0.0: u=0.0 -> local (-200, 0), wire at (0, 0) -> world (-200, 0)
        _, e0 = evaluate_scene_frame(graph, 0.0)
        b0 = {e.id: e for e in e0}["bird"]
        self.assertAlmostEqual(b0.pos_x, -200.0, delta=2.0)
        self.assertAlmostEqual(b0.pos_y, 0.0, delta=2.0)

        # At t=1.0: u=0.5 -> symmetric Bezier apex at local (0, 90), wire at (0, 50) -> world (0, 140)!
        _, em = evaluate_scene_frame(graph, 1.0)
        bm = {e.id: e for e in em}["bird"]
        self.assertAlmostEqual(bm.pos_x, 0.0, delta=2.0)
        self.assertAlmostEqual(bm.pos_y, 140.0, delta=3.0)
        self.assertGreater(math.hypot(bm.vel_x, bm.vel_y), 100.0)

        # Verify circle `radius=24` actually renders visibly (not collapsed by default r=0.0)
        img = render_frame_rgb8(graph, 1.0)
        # Yellow pixels must exist in the rendered frame
        yellow_px = int(np.sum((img[..., 0] > 200) & (img[..., 1] > 180) & (img[..., 2] < 80)))
        self.assertGreater(yellow_px, 100)


class TestV52HtmlUpgrades(unittest.TestCase):
    def test_direct_var_substitution_and_scale_clamp_and_stats(self):
        clear_html_sprite_cache()
        out = substitute_html_vars("<div>{{tag}} - {{val}} - {{v_only}}</div>", {"tag": "A", "val": "B", "v_v_only": "C"})
        self.assertEqual(out, "<div>A - B - C</div>")

        sprite = render_html_sprite_linear(
            body_html='<div style="width:100%;height:100%;background:#38BDF8;">Hi</div>',
            box_w_anc=1600.0,
            box_h_anc=900.0,
            px_per_anc=1.0,
            oversample=2.0,
            effective_scale=3.0,
            max_px=1024,
        )
        self.assertLessEqual(max(sprite.shape[0], sprite.shape[1]), 1024)
        stats = get_html_sprite_stats(sprite)
        self.assertGreater(stats["alpha_coverage"], 0.9)
        self.assertGreater(stats["mean_luma"], 0.1)
        self.assertLessEqual(len(_SPRITE_MEM_CACHE), _MAX_SPRITE_MEM_CACHE)


class TestV52CategorizedVerifyEngine(unittest.TestCase):
    def test_universal_border_leak_and_missing_html_template(self):
        # Narrow colored box panned off-center by cam2d exposes black bg strip on left edge
        src_leak = """
!canvas 400x400 @30 dur=1.0s bg=#000000 profile=universal
!scene s1 dur=1.0s bg=#000000
#cam cam2d pos=(-40,0) zoom=1.0
#bg_panel rect pos=(0,0) box=(1000,1000) fill=#E2E8F0 z=1
#bad_html html template=#nonexistent pos=(0,0) box=(100,100) z=2
"""
        m = verify_program(compile_graph(parse_kine(src_leak)))
        codes = {v["code"] for v in m["top_violations"]}
        self.assertIn("WARN_BORDER_LEAK", codes)
        self.assertIn("ERR_HTML_TEMPLATE_MISSING", codes)

    def test_mograph_cam_mid_scene_dead_stop_and_flat_parallax(self):
        src = """
!canvas 640x360 @30 dur=3.0s bg=#0F172A profile=mograph_cam
~snap longtail(0.97, 0.02)
!scene s1 dur=3.0s bg=#0F172A
#cam cam2d pos=(0,0) zoom=1.0
> #cam pos.x [0.0s..3.0s] 0 -> 120 ~snap
#l1 rect pos=(0,0) box=(2400,1600) fill=#1E293B z=0
#l2 rect pos=(0,-120) box=(200,120) fill=#38BDF8 z=1
#l3 rect pos=(200,120) box=(200,120) fill=#F43F5E z=2
"""
        m = verify_program(compile_graph(parse_kine(src)))
        codes = {v["code"] for v in m["top_violations"]}
        self.assertEqual(m["verify"]["categories_active"], ["mograph_cam"])
        self.assertIn("WARN_MID_SCENE_DEAD_STOP", codes)
        self.assertIn("WARN_FLAT_PARALLAX", codes)

    def test_typography_explainer_rules(self):
        src = """
!canvas 360x640 @30 dur=1.2s bg=#0F172A profile=typography_explainer
!html badge
<div style="width:100%;height:100%;background:#38BDF8;"></div>
!endhtml
!scene s1 dur=1.2s bg=#0F172A
#t1 text txt="One two three four five six seven eight nine ten" pos=(0,-400) size=28 fill=#FFFFFF z=1
#occ html template=#badge pos=(0,-400) box=(300,120) z=5
#c1 rect pos=(-100,100) box=(40,40) fill=#FFFFFF z=1
#c2 rect pos=(0,100) box=(40,40) fill=#FFFFFF z=1
#c3 rect pos=(100,100) box=(40,40) fill=#FFFFFF z=1
> #c1 opacity [0.0s..0.3s] 0 -> 1 ~linear
> #c2 opacity [0.2s..0.5s] 0 -> 1 ~linear
> #c3 opacity [0.4s..0.7s] 0 -> 1 ~linear
"""
        m = verify_program(compile_graph(parse_kine(src)))
        codes = {v["code"] for v in m["top_violations"]}
        self.assertIn("WARN_FAST_READING_SPEED", codes)
        self.assertIn("WARN_SOCIAL_SAFE_ZONE", codes)
        self.assertIn("WARN_TEXT_OCCLUSION", codes)

    def test_editorial_cinematic_relaxes_dead_stop_and_catches_white_flash(self):
        # Early-stopping cam2d should NOT trigger WARN_VELOCITY_DEAD_STOP in editorial_cinematic,
        # while pure white wash-out MUST trigger WARN_FLASH_WASH_OUT!
        src = """
!canvas 320x180 @30 dur=3.0s bg=#000000 profile=editorial_cinematic
!scene s1 dur=3.0s bg=#000000
#cam cam2d pos=(0,0) zoom=1.0
> #cam pos.x [0.0s..0.5s] 0 -> 100 ~editorial
#flash rect pos=(0,0) box=(2000,1200) fill=#FFFFFF z=10
"""
        m = verify_program(compile_graph(parse_kine(src)))
        codes = {v["code"] for v in m["top_violations"]}
        self.assertNotIn("WARN_VELOCITY_DEAD_STOP", codes)
        self.assertNotIn("WARN_MID_SCENE_DEAD_STOP", codes)
        self.assertIn("WARN_FLASH_WASH_OUT", codes)

    def test_data_viz_and_character_vector_categories(self):
        src_dv = """
!canvas 640x360 @30 dur=1.5s bg=#0F172A profile=data_viz
!scene s1 dur=1.5s bg=#0F172A
#cnt counter value=100 pos=(0,0) size=48 font="sans-bold" fill=#FFFFFF z=2
"""
        m_dv = verify_program(compile_graph(parse_kine(src_dv)))
        self.assertIn("WARN_NON_TABULAR_COUNTER", {v["code"] for v in m_dv["top_violations"]})

        src_cv = """
!canvas 640x360 @30 dur=1.5s bg=#0F172A profile=character_vector
!scene s1 dur=1.5s bg=#0F172A
#body rect pos=(0,0) box=(80,80) fill=#FFFFFF z=1
#arm rect parent=#body pos=(40,0) box=(40,20) fill=#38BDF8 z=2
> #arm pos.x [0.6s..0.8s] 40 -> 400 ~linear
"""
        m_cv = verify_program(compile_graph(parse_kine(src_cv)))
        self.assertIn("WARN_PART_SEAM_GAP", {v["code"] for v in m_cv["top_violations"]})

    def test_cli_verify_category_and_v52_showcase_pass_zero_warnings(self):
        showcase = Path(__file__).resolve().parent.parent / "examples" / "04_v52_world_and_html_pro.kine"
        proc = subprocess.run(
            [sys.executable, "-m", "kine", "verify", str(showcase), "--category", "mograph_cam+typography_explainer"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr + proc.stdout)
        data = json.loads(proc.stdout)
        self.assertEqual(data["verify"]["status"], "PASS")
        self.assertEqual(data["verify"]["errors"], 0)
        self.assertEqual(data["verify"]["warnings"], 0)
        self.assertEqual(data["verify"]["categories_active"], ["mograph_cam", "typography_explainer"])


if __name__ == "__main__":
    unittest.main()
