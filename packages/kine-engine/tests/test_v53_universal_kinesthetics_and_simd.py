"""Brutal verification suite for KINE-SSA v5.3:
1. C99/OpenMP SIMD sprite affine blit + 2-tier mipmap pyramid + C99 vignette + real speed benchmark.
2. Universal 4-axis Kinesthetic Curve Synthesizer (`curve(onset=, peak_at=, sharpness=, settle=)`) across all 6 genres.
3. Universal Timeline Primitives: `pre_roll=`, `overhang=` (seconds & multiplier), relational `overlap=`, `after=`, `sync=peak`.
4. Sensory Telemetry in `kine verify` (`feel`, `accel_f`, `onset_v`, `peak_v`, `cut_v`) + `WARN_SHORT_EXTREME_CURVE` + `WARN_DATA_VIZ_UNSETTLED`.
5. End-to-end showcase `examples/05_v53_universal_kinesthetics.kine` PASS (0 errors, 0 warnings).
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
import unittest
from pathlib import Path

import numpy as np

from kine import __version__
from kine.curves import CURVE_PRESETS, classify_curve_feel, eval_curve, synthesize_universal_curve
from kine.dag import compile_graph, evaluate_cam2d_at, evaluate_scene_frame
from kine.dsl import parse_kine
from kine.fx_vm import apply_fx_vignette
from kine.html_elements import clear_html_sprite_cache, select_sprite_mip
from kine.qa_engine import verify_program
from kine.rasterizer import _C_LIB, _blit_sprite_affine_rgba32f, render_frame_rgb8


class TestV53C99SimdAndMipmap(unittest.TestCase):
    def test_version_is_5_3_0_and_c99_kernels_loaded(self):
        self.assertGreaterEqual(tuple(int(x) for x in __version__.split(".")), (5, 3, 0))
        self.assertIsNotNone(_C_LIB)
        self.assertTrue(hasattr(_C_LIB, "kine_blit_sprite_affine_f32"))
        self.assertTrue(hasattr(_C_LIB, "kine_fx_grade_vignette_f32"))

    def test_c99_blit_accuracy_and_speed_and_mipmap(self):
        clear_html_sprite_cache()
        sp_large = np.full((800, 1600, 4), 0.5, dtype=np.float32)
        sp_large[..., 3] = 1.0
        mip1 = select_sprite_mip(sp_large, 600.0, 300.0)
        self.assertEqual(mip1.shape, (400, 800, 4))
        self.assertAlmostEqual(float(np.mean(mip1[..., 0])), 0.5, places=4)
        mip2 = select_sprite_mip(sp_large, 300.0, 150.0)
        self.assertEqual(mip2.shape, (200, 400, 4))

        fb = np.zeros((576, 576, 4), dtype=np.float32)
        _blit_sprite_affine_rgba32f(fb, sp_large, 288.0, 288.0, 500.0, 300.0, rot_deg=5.0, opacity=0.8)
        self.assertAlmostEqual(float(fb[288, 288, 3]), 0.8, delta=0.02)

        t0 = time.perf_counter()
        for _ in range(19):
            _blit_sprite_affine_rgba32f(fb, sp_large, 288.0, 288.0, 500.0, 300.0, rot_deg=5.0, opacity=0.8)
        dt_ms = (time.perf_counter() - t0) * 1000.0
        # Must be drastically faster than the old ~494ms pure NumPy path
        self.assertLess(dt_ms, 180.0, msg=f"C99 blit too slow: {dt_ms:.1f}ms")

    def test_c99_vignette_preserves_center_and_darkens_corners(self):
        fb = np.ones((200, 200, 4), dtype=np.float32)
        out = apply_fx_vignette(fb, strength=0.6, radius=0.7)
        self.assertGreater(float(out[100, 100, 0]), 0.95)
        self.assertLess(float(out[2, 2, 0]), 0.65)


class TestV53Universal4AxisCurvesAndTimeline(unittest.TestCase):
    def test_universal_4_axis_curves_across_all_genres(self):
        # 1. Alight Motion weighted glide
        c_am = synthesize_universal_curve("weighted", 0.20, 0.95, "glide")
        f_am = classify_curve_feel(c_am, dur_sec=2.0, fps=60, overhang_sec=1.2)
        self.assertEqual(f_am["feel"], "weighted_glide")
        self.assertGreater(f_am["cut_v"], 0.12)

        # 2. Cinema steady dolly
        c_cin = CURVE_PRESETS["cinema_dolly"]
        f_cin = classify_curve_feel(c_cin, dur_sec=3.0, fps=24, overhang_sec=0.5)
        self.assertEqual(f_cin["feel"], "steady_dolly")

        # 3. UI crisp stop
        c_ui = CURVE_PRESETS["ui_crisp"]
        f_ui = classify_curve_feel(c_ui, dur_sec=0.7, fps=60)
        self.assertEqual(f_ui["feel"], "smooth_settle")
        self.assertLess(f_ui["cut_v"], 0.10)

        # 4. Cartoon anticipation + overshoot
        c_toon = CURVE_PRESETS["toon_bounce"]
        f_toon = classify_curve_feel(c_toon, dur_sec=0.8, fps=60)
        self.assertEqual(f_toon["feel"], "anticipation_bounce")

        # 5. Anime on-2s discrete step
        c_an = CURVE_PRESETS["anime_on2s"]
        f_an = classify_curve_feel(c_an, dur_sec=0.6, fps=24)
        self.assertEqual(f_an["feel"], "stepped_discrete")
        self.assertEqual(eval_curve(c_an, 0.0).p, 0.0)
        self.assertEqual(eval_curve(c_an, 1.0).p, 1.0)

    def test_overhang_pre_roll_and_relational_chaining_in_dsl_and_dag(self):
        src = """
!canvas 640x360 @30 dur=2.0s bg=#000000
~g curve(onset=weighted, peak_at=0.20, sharpness=0.90, settle=glide)
!scene s1 dur=2.0s bg=#000000
#cam cam2d pos=(0,0) zoom=1.0
> #cam pos.x [0.0s..2.0s] 0 -> 400 ~g pre_roll=0.3s overhang=1.5s
> #cam pos.y +[overlap=0.37 dur=1.2s] 0 -> 120 ~g
> #cam rot +[after=0.1s dur=0.5s] 0 -> 5 ~ui_crisp
> #cam zoom *[sync=peak dur=0.8s] 1.0 -> 1.2 ~am_catch
"""
        prog = parse_kine(src)
        tr_x, tr_y, tr_r, tr_z = prog.tracks
        self.assertAlmostEqual(tr_x.props["pre_roll_sec"], 0.3, places=4)
        self.assertAlmostEqual(tr_x.props["overhang_sec"], 1.5, places=4)
        # overlap=0.37 on [0..2.0] -> t0 = 0.74s
        self.assertAlmostEqual(tr_y.t0, 0.74, places=3)
        self.assertAlmostEqual(tr_y.t1, 1.94, places=3)
        # after=0.1s on tr_y (t1=1.94) -> t0 = 2.04s
        self.assertAlmostEqual(tr_r.t0, 2.04, places=3)
        # sync=peak on tr_r -> starts inside tr_r
        self.assertGreaterEqual(tr_z.t0, tr_r.t0)
        self.assertLessEqual(tr_z.t0, tr_r.t1)

        graph = compile_graph(prog)
        # Because of pre_roll=0.3s, at t=0.0s cam has ALREADY moved past 0 and has non-zero velocity!
        c0 = evaluate_cam2d_at(graph, "s1", 0.0)
        self.assertGreater(c0.pos_x, 3.5)
        self.assertGreater(c0.vel_x, 20.0)
        # Because of overhang=1.5s, at t=2.0s (cut), cam is STILL moving (not dead-stopped at 400)!
        c_end = evaluate_cam2d_at(graph, "s1", 2.0)
        self.assertLess(c_end.pos_x, 395.0)
        self.assertGreater(c_end.vel_x, 15.0)


class TestV53SensoryTelemetryAndCategoryGuards(unittest.TestCase):
    def test_short_extreme_curve_guard_is_category_aware(self):
        # 0.35s am_main without overhang -> harsh_snap (5 accel frames) -> warns in mograph_cam, NOT in editorial_cinematic
        src_bad = """
!canvas 640x360 @60 dur=1.5s bg=#0F172A profile=mograph_cam
!scene s1 dur=1.5s bg=#0F172A
#cam cam2d pos=(0,0) zoom=1.0
> #cam pos.x [0.0s..0.35s] 0 -> 150 ~am_main
"""
        g_bad = compile_graph(parse_kine(src_bad))
        m_mc = verify_program(g_bad, categories="mograph_cam")
        self.assertIn("WARN_SHORT_EXTREME_CURVE", {v["code"] for v in m_mc["top_violations"]})
        self.assertEqual(m_mc["curves"]["cam.pos.x"]["feel"], "harsh_snap")
        # Editorial cinematic does NOT overfit mograph_cam rules!
        m_ed = verify_program(g_bad, categories="editorial_cinematic")
        self.assertNotIn("WARN_SHORT_EXTREME_CURVE", {v["code"] for v in m_ed["top_violations"]})

        # Adding overhang=1.4s resolves WARN_SHORT_EXTREME_CURVE cleanly!
        src_good = src_bad.replace("~am_main", "~am_main overhang=1.4s")
        m_good = verify_program(compile_graph(parse_kine(src_good)), categories="mograph_cam")
        self.assertNotIn("WARN_SHORT_EXTREME_CURVE", {v["code"] for v in m_good["top_violations"]})

    def test_data_viz_unsettled_guard(self):
        src = """
!canvas 640x360 @30 dur=1.5s bg=#0F172A profile=data_viz
!scene s1 dur=1.5s bg=#0F172A
#cnt counter value=0 pos=(0,0) size=48 font="mono-bold" fill=#FFFFFF z=2
> #cnt value [0.0s..1.5s] 0 -> 500 ~cinema_dolly overhang=1.0s
"""
        m = verify_program(compile_graph(parse_kine(src)))
        self.assertIn("WARN_DATA_VIZ_UNSETTLED", {v["code"] for v in m["top_violations"]})

    def test_v53_showcase_verifies_pass_zero_warnings_and_renders(self):
        showcase = Path(__file__).resolve().parent.parent / "examples" / "05_v53_universal_kinesthetics.kine"
        proc = subprocess.run(
            [sys.executable, "-m", "kine", "verify", str(showcase), "--category", "mograph_cam+typography_explainer"],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr + proc.stdout)
        data = json.loads(proc.stdout)
        self.assertEqual(data["verify"]["status"], "PASS")
        self.assertEqual(data["verify"]["errors"], 0)
        self.assertEqual(data["verify"]["warnings"], 0)
        self.assertIn("feel", data["curves"]["cam.pos.x"])
        # Render mid-frame to ensure C99 blit + mipmap + HTML + pin all work cleanly
        img = render_frame_rgb8(compile_graph(parse_kine(showcase.read_text(encoding="utf-8"))), 1.5)
        self.assertEqual(img.shape, (720, 1280, 3))


if __name__ == "__main__":
    unittest.main()
