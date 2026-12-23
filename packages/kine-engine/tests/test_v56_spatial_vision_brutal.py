"""Brutal Unit & Integration Verification Suite for KINE v5.6 Spatial-Temporal Vision & Lifespan Engine."""
from __future__ import annotations

import json
import math
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from kine.cli import main as cli_main
from kine.dag import compile_graph, evaluate_scene_frame
from kine.dsl import parse_kine
from kine.qa_engine import verify_program
from kine.scene_inspector import (
    format_inspection_report_text,
    inspect_time_range,
    parse_time_range,
    render_debug_overlay_strip,
    simulate_patch,
)


class TestV56LifespanAndLayout(unittest.TestCase):
    def test_explicit_span_hard_culling_and_parent_propagation(self) -> None:
        src = """
        !canvas 1280x720 @30 dur=6.0s bg=#0B1020
        !scene s1 dur=6.0s
        #rig null pos=(0,0)
        #box rect parent=#rig box=(200,120) fill=#38BDF8 span=1.0s..3.5s
        #clipbox rect pos=(0,0) box=(400,400) fill=#1E293B clip=true in=0.5s out=2.0s
        #child rect parent=#clipbox box=(100,100) fill=#FACC15
        """
        prog = parse_kine(src)
        graph = compile_graph(prog)

        # Before span: #box absent
        _, ev0 = evaluate_scene_frame(graph, 0.2)
        ids0 = {e.id for e in ev0}
        self.assertNotIn("box", ids0)
        self.assertNotIn("clipbox", ids0)
        self.assertNotIn("child", ids0)

        # Inside both spans
        _, ev1 = evaluate_scene_frame(graph, 1.5)
        ids1 = {e.id for e in ev1}
        self.assertIn("box", ids1)
        self.assertIn("clipbox", ids1)
        self.assertIn("child", ids1)

        # After clipbox out=2.0s: both clipbox and its clipped child are culled; box still alive
        _, ev2 = evaluate_scene_frame(graph, 2.5)
        ids2 = {e.id for e in ev2}
        self.assertIn("box", ids2)
        self.assertNotIn("clipbox", ids2)
        self.assertNotIn("child", ids2)

        # After box out=3.5s: box is strictly gone
        _, ev3 = evaluate_scene_frame(graph, 4.0)
        self.assertNotIn("box", {e.id for e in ev3})

    def test_relational_layout_and_auto_reflow_exact_math(self) -> None:
        src = """
        !canvas 1280x720 @30 dur=2.0s bg=#0B1020
        !scene s1 dur=2.0s
        #a rect box=(200,100) fill=#38BDF8 slot=top_left pad=40
        #b rect box=(200,80) fill=#FACC15 below=#a gap=20 align=left
        #c rect box=(120,80) fill=#34D399 right_of=#a gap=30 align=top
        #row_box null pos=(0,200) layout=row gap=40 fit=safe
        #r1 rect parent=#row_box box=(600,120) fill=#F472B6
        #r2 rect parent=#row_box box=(600,120) fill=#A78BFA
        #r3 rect parent=#row_box box=(600,120) fill=#FB923C
        """
        prog = parse_kine(src)
        graph = compile_graph(prog)
        _, evs = evaluate_scene_frame(graph, 0.5)
        by_id = {e.id: e for e in evs}

        # Exact below=#a gap=20: a.y + 50 + 20 + 40 == b.y
        self.assertAlmostEqual(by_id["b"].pos_y, by_id["a"].pos_y - 50.0 - 20.0 - 40.0, places=3)
        self.assertAlmostEqual(by_id["b"].pos_x, by_id["a"].pos_x, places=3)

        # Exact right_of=#a gap=30: a.x + 100 + 30 + 60 == c.x
        self.assertAlmostEqual(by_id["c"].pos_x, by_id["a"].pos_x + 100.0 + 30.0 + 60.0, places=3)
        self.assertAlmostEqual(by_id["c"].pos_y, (by_id["a"].pos_y + 50.0) - 40.0, places=3)

        # Auto-reflow fit=safe: 3 x 600 + 2 x 40 = 1880 > safe_w (~1600), so must scale down inside safe_area
        safe_l, _safe_b, safe_r, _safe_t = graph.canvas.safe_area()
        left_edge = by_id["r1"].pos_x - 0.5 * by_id["r1"].box_w * by_id["r1"].scale_x
        right_edge = by_id["r3"].pos_x + 0.5 * by_id["r3"].box_w * by_id["r3"].scale_x
        self.assertGreaterEqual(left_edge, safe_l - 1.0)
        self.assertLessEqual(right_edge, safe_r + 1.0)
        self.assertLess(by_id["r1"].scale_x, 1.0)


class TestV56SpatialTemporalVision(unittest.TestCase):
    def test_range_inspect_z_occlusion_lingering_and_swept_collision(self) -> None:
        src = """
        !canvas 1280x720 @30 dur=10.0s bg=#0B1020
        !scene s1 dur=7.0s
        #bg rect pos=(0,0) box=(1778,1000) fill=#0F172A z=0 role=bg
        #old_card rect pos=(0,0) box=(360,220) fill=#38BDF8 z=2
        > #old_card pos.x [0.0s..2.0s] -400 -> 0 ~am_glide
        #new_card rect pos=(0,0) box=(420,260) fill=#FACC15 z=5 in=5.5s
        > #new_card opacity [5.5s..5.8s] 0 -> 1 ~linear
        #flyer circle pos=(-600,-280) r=45 fill=#34D399 z=8 in=5.2s out=8.8s
        > #flyer pos.x [5.2s..6.8s] -600 -> 600 ~linear
        #top_label rect pos=(0,-280) box=(160,90) fill=#F472B6 z=7 in=5.0s out=7.0s
        !scene s2 dur=3.0s
        #bg2 rect pos=(0,0) box=(1778,1000) fill=#1E293B z=0 role=bg
        #hero text txt="CLEAN SCENE 2" size=54 color=#FFFFFF pos=(0,0) z=5
        """
        prog = parse_kine(src)
        graph = compile_graph(prog)
        rep = inspect_time_range(graph, t_start=5.0, t_end=9.0, step_sec=1.0)

        codes = {i["code"] for i in rep["issues"]}
        # #old_card is idle since 2.0s and superseded/occluded by younger #new_card at t=5.5s+
        self.assertIn("ERR_LINGERING_ENTITY", codes)
        self.assertIn("ERR_Z_OCCLUDED_CONTENT", codes)
        # Mid-flight swept collision between #flyer and #top_label caught even with coarse step_sec=1.0!
        pair_set = {tuple(sc["entities"]) for sc in rep["swept_collisions"]}
        self.assertIn(("flyer", "top_label"), pair_set)
        # Transition at 7.0s cleanly audited
        self.assertEqual(len(rep["transitions"]), 1)
        self.assertAlmostEqual(rep["transitions"][0]["cut_at_s"], 7.0, places=2)
        self.assertIn("hero", rep["transitions"][0]["added"])
        self.assertIn("new_card", rep["transitions"][0]["removed"])

        # Text formatter produces clean structured output
        txt = format_inspection_report_text(rep)
        self.assertIn("LIFECYCLE LEDGER", txt)
        self.assertIn("TRANSITION AUDIT", txt)
        self.assertIn("SWEPT-PATH COLLISIONS", txt)

    def test_scoped_override_and_override_budget_enforcement(self) -> None:
        src = """
        !canvas 1280x720 @30 dur=8.0s bg=#0B1020
        !allow 5.0s..8.0s KEEP:#old_card reason="Intentional layered card comparison"
        !allow 5.0s..8.0s OVERLAP:#old_card,#new_card reason="Intentional layered card comparison"
        !scene s1 dur=8.0s
        #bg rect pos=(0,0) box=(1778,1000) fill=#0F172A z=0 role=bg
        #old_card rect pos=(0,0) box=(300,200) fill=#38BDF8 z=2
        > #old_card pos.x [0.0s..1.5s] -300 -> 0 ~linear
        #new_card rect pos=(0,0) box=(360,240) fill=#FACC15 z=5 in=5.2s
        """
        prog = parse_kine(src)
        graph = compile_graph(prog)
        rep = inspect_time_range(graph, t_start=5.0, t_end=8.0, step_sec=0.5, max_overrides_per_scene=3)
        self.assertEqual(rep["summary"]["errors"], 0)
        self.assertGreaterEqual(len(rep["active_overrides"]), 1)

        # Exceeding override budget must fail closed!
        rep_strict = inspect_time_range(graph, t_start=5.0, t_end=8.0, step_sec=0.5, max_overrides_per_scene=1)
        self.assertIn("ERR_OVERRIDE_BUDGET_EXCEEDED", {i["code"] for i in rep_strict["issues"]})

    def test_intent_contracts_and_dry_run_patch_simulator(self) -> None:
        base_src = """!canvas 1280x720 @30 dur=6.0s bg=#0B1020
!scene s1 dur=6.0s
#bg rect pos=(0,0) box=(1778,1000) fill=#0F172A z=0 role=bg
#old rect pos=(0,0) box=(300,200) fill=#38BDF8 z=2
> #old pos.x [0.0s..1.0s] -200 -> 0 ~linear
#new rect pos=(0,0) box=(320,220) fill=#FACC15 z=5 in=3.0s snap=true
> #new pos.y [3.0s..6.0s] -60 -> 60 ~linear
?at 4.5s only_active(#bg, #new)
"""
        prog = parse_kine(base_src)
        graph = compile_graph(prog)
        # verify_program catches failing intent contract
        man = verify_program(graph)
        v_codes = {v["code"] for v in man["top_violations"]}
        self.assertIn("ERR_INTENT_CONTRACT_FAILED", v_codes)

        # Dry-run patch adding out=2.9s to #old resolves both lingering, z-occlusion, and intent contract!
        patch_src = """!patch
#old rect pos=(0,0) box=(300,200) fill=#38BDF8 z=2 out=2.9s
"""
        delta = simulate_patch(base_src, patch_src, t_start=3.0, t_end=6.0, step_sec=0.5)
        self.assertTrue(delta["safe_to_apply"])
        self.assertLess(delta["delta_errors"], 0)
        self.assertEqual(delta["after_status"], "PASS")
        resolved_codes = {i["code"] for i in delta["resolved_issues"]}
        self.assertIn("ERR_INTENT_CONTRACT_FAILED", resolved_codes)

    def test_set_of_mark_debug_overlay_and_cli_inspect(self) -> None:
        src = """!canvas 640x360 @30 dur=4.0s bg=#0B1020
!scene s1 dur=2.0s
#bg rect pos=(0,0) box=(1778,1000) fill=#0F172A z=0 role=bg
#card rect pos=(-200,0) box=(300,200) fill=#38BDF8 z=4
!scene s2 dur=2.0s
#bg2 rect pos=(0,0) box=(1778,1000) fill=#1E293B z=0 role=bg
#title text txt="HELLO V5.6" size=56 color=#FFFFFF pos=(0,0) z=5
"""
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            sc_p = td_p / "demo.kine"
            strip_p = td_p / "overlay.png"
            out_json = td_p / "report.json"
            sc_p.write_text(src, encoding="utf-8")

            rc = cli_main([
                "inspect", str(sc_p),
                "--range", "1.0s..3.5s",
                "--step", "0.5",
                "--format", "json",
                "--strip-out", str(strip_p),
                "-o", str(out_json),
            ])
            self.assertEqual(rc, 0)
            self.assertTrue(strip_p.exists())
            with Image.open(strip_p) as im:
                self.assertEqual(im.mode, "RGB")
                self.assertGreater(im.width, 300)
            data = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertEqual(data["summary"]["status"], "PASS")
            self.assertEqual(len(data["transitions"]), 1)

    def test_numerical_stability_edge_cases(self) -> None:
        # Zero-scale, extreme zoom, empty scene, clamped ranges must never produce NaN/Inf
        src = """!canvas 1280x720 @30 dur=2.0s bg=#000000
!scene s1 dur=1.0s
#cam cam2d pos=(0,0) zoom=0.0001
#tiny rect pos=(0,0) box=(0,0) scale=0.0 fill=#FFFFFF z=2
!scene s2 dur=1.0s
"""
        prog = parse_kine(src)
        graph = compile_graph(prog)
        t0, t1 = parse_time_range("99s..-5s", prog.duration)
        self.assertGreaterEqual(t0, 0.0)
        self.assertLessEqual(t1, prog.duration)
        rep = inspect_time_range(graph, t_start=0.0, t_end=2.0, step_sec=0.5)
        raw_json = json.dumps(rep, allow_nan=False)
        self.assertNotIn("NaN", raw_json)
        self.assertNotIn("Infinity", raw_json)


if __name__ == "__main__":
    unittest.main()
