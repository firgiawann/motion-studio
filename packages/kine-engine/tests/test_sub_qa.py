"""Comprehensive Unit Tests for KINE-SSA v4.0 Autonomous Verification & Self-Healing Engine."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from kine.dag import compile_graph, evaluate_scene_frame
from kine.dsl import parse_kine
from kine.qa_engine import (
    VerificationManifest,
    Violation,
    check_ik_angular_velocity,
    check_particle_text_occlusion,
    check_transition_optical_flow,
    compute_prominence_vector,
    detect_micro_slop,
    evaluate_witness_predicate,
    lint_program_roles,
    self_heal_program,
    verify_program,
)


def _compile(src: str):
    prog = parse_kine(src)
    return compile_graph(prog)


class TestPublicSymbolsAndManifestBudget(unittest.TestCase):
    def test_public_dataclasses_and_role_linter(self):
        v = Violation(code="ERR_TEST", severity="error", t=(0.1, 0.2), nodes=["#a"], detail="boom")
        vd = v.to_dict()
        self.assertEqual(vd["severity"], "ERROR")
        self.assertEqual(vd["code"], "ERR_TEST")
        self.assertEqual(vd["nodes"], ["#a"])

        m = VerificationManifest(verify={"status": "PASS"}, prominence=[{"id": "#a", "vec": [0.1, 0.9, 0.0, 1.0], "score": 0.5}])
        md = m.to_dict()
        self.assertIn("prominence", md)

        src = """
!canvas 1280x720@30 dur=2.0s bg=#0B1120
#t1 text pos=(0,0) box=(600,120) size=64 txt="HELLO" fill=#F8FAFC
> #t1 pos.y [0.0s..1.0s] -100 -> 0 ~lin role=kinetic
"""
        graph = _compile(src)
        csum, warns = lint_program_roles(graph)
        self.assertIn("t1.pos.y", csum)
        self.assertGreater(len(warns), 0)

    def test_manifest_stays_under_1200_tokens_with_prominence(self):
        ex_dir = Path(__file__).resolve().parent.parent / "examples"
        src = (ex_dir / "01_showcase_multiscene.kine").read_text(encoding="utf-8")
        prog = parse_kine(src, base_dir=ex_dir)
        graph = compile_graph(prog, base_dir=ex_dir)
        manifest = verify_program(graph)
        m_json = json.dumps(manifest)
        self.assertLess(len(m_json), 4200, "Manifest exceeds <1,200 token budget")
        self.assertIn("prominence", manifest)
        self.assertIn(manifest["verify"]["status"], ("PASS", "WARN"))
        self.assertEqual(manifest["verify"]["errors"], 0)


class TestWitnessPredicateEvaluator(unittest.TestCase):
    def test_all_predicates_pass_and_fail(self):
        src = """
!canvas 1280x720@30 dur=2.0s bg=#0B1120
@hit 0.5s
#title text pos=(0,120) box=(600,100) size=56 txt="HERO" fill=#F8FAFC
#sub   text pos=(0,-120) box=(500,80) size=42 txt="SUBTITLE" fill=#38BDF8
#ghost text pos=(0,0) box=(200,60) size=36 txt="HIDDEN" fill=#F8FAFC opacity=0
#dim   text pos=(0,-240) box=(400,60) size=36 txt="LOW CONTRAST" fill=#111827
#oob   text pos=(900,450) box=(300,80) size=48 txt="CLIPPED" fill=#F8FAFC
> #sub pos.x [0.0s..1.0s] -200 -> 200 ~lin role=mechanical
"""
        graph = _compile(src)

        # visible(#id)
        ok, _ = evaluate_witness_predicate("visible(#title)", graph, 0.5)
        self.assertTrue(ok)
        ok, _ = evaluate_witness_predicate("visible(#ghost)", graph, 0.5)
        self.assertFalse(ok)

        # apca>=val and apca(#id)>=val
        ok, _ = evaluate_witness_predicate("apca(#title)>=60", graph, 0.5)
        self.assertTrue(ok)
        ok, _ = evaluate_witness_predicate("apca(#dim)>=60", graph, 0.5)
        self.assertFalse(ok)
        ok, _ = evaluate_witness_predicate("apca>=60", graph, 0.5)
        self.assertFalse(ok)  # #dim pulls min APCA below 60

        # no_overlap(#a,#b)
        ok, _ = evaluate_witness_predicate("no_overlap(#title,#sub)", graph, 0.5)
        self.assertTrue(ok)

        # within_safe(#id)
        ok, _ = evaluate_witness_predicate("within_safe(#title)", graph, 0.5)
        self.assertTrue(ok)
        ok, _ = evaluate_witness_predicate("within_safe(#oob)", graph, 0.5)
        self.assertFalse(ok)

        # vel(#id)<=val and vel<=val
        ok, _ = evaluate_witness_predicate("vel(#title)<=5", graph, 0.5)
        self.assertTrue(ok)
        ok, _ = evaluate_witness_predicate("vel(#sub)<=5", graph, 0.5)
        self.assertFalse(ok)
        ok, _ = evaluate_witness_predicate("vel<=5", graph, 0.5)
        self.assertFalse(ok)

        # area(#id)>val
        ok, _ = evaluate_witness_predicate("area(#title)>100", graph, 0.5)
        self.assertTrue(ok)
        ok, _ = evaluate_witness_predicate("area(#ghost)>10", graph, 0.5)
        self.assertFalse(ok)

        # Compound `and` expressions
        ok, _ = evaluate_witness_predicate("visible(#title) and apca(#title)>=60 and within_safe(#title)", graph, 0.5)
        self.assertTrue(ok)
        ok, _ = evaluate_witness_predicate("visible(#title) and apca(#dim)>=60", graph, 0.5)
        self.assertFalse(ok)

    def test_witness_failure_emits_err_witness_failed_in_verify(self):
        src = """
!canvas 1280x720@30 dur=2.0s bg=#0B1120
@hit 0.5s
#a text pos=(0,0) box=(400,80) size=48 txt="OVERLAP A" fill=#F8FAFC
#b text pos=(0,10) box=(400,80) size=48 txt="OVERLAP B" fill=#F8FAFC
?@hit visible(#a) and no_overlap(#a,#b)
"""
        graph = _compile(src)
        manifest = verify_program(graph)
        codes = {v["code"] for v in manifest["top_violations"]}
        self.assertIn("ERR_WITNESS_FAILED", codes)
        self.assertEqual(manifest["verify"]["status"], "FAIL")


class TestMicroSlopDetector(unittest.TestCase):
    def test_detects_near_aligned_edges_and_ignores_exact_or_far(self):
        # 6 ANC-1000 X offset -> micro-slop
        src_slop = """
!canvas 1280x720@30 dur=1.0s bg=#0B1120
#box1 rect pos=(0,150) box=(300,80) fill=#38BDF8
#box2 rect pos=(6,-150) box=(300,80) fill=#818CF8
"""
        g_slop = _compile(src_slop)
        _, ents = evaluate_scene_frame(g_slop, 0.5)
        slops = detect_micro_slop(ents, g_slop, t=0.5)
        self.assertEqual(len(slops), 1)
        self.assertEqual(slops[0].code, "WARN_MICRO_SLOP")
        self.assertEqual(slops[0].severity, "warn")

        # Exact alignment (delta=0) -> zero micro-slop
        src_exact = """
!canvas 1280x720@30 dur=1.0s bg=#0B1120
#box1 rect pos=(0,150) box=(300,80) fill=#38BDF8
#box2 rect pos=(0,-150) box=(300,80) fill=#818CF8
"""
        g_exact = _compile(src_exact)
        _, ents_e = evaluate_scene_frame(g_exact, 0.5)
        self.assertEqual(len(detect_micro_slop(ents_e, g_exact, t=0.5)), 0)

        # Far offset (delta=120 > 15) -> zero micro-slop
        src_far = """
!canvas 1280x720@30 dur=1.0s bg=#0B1120
#box1 rect pos=(-120,150) box=(200,80) fill=#38BDF8
#box2 rect pos=(120,-150) box=(200,80) fill=#818CF8
"""
        g_far = _compile(src_far)
        _, ents_f = evaluate_scene_frame(g_far, 0.5)
        self.assertEqual(len(detect_micro_slop(ents_f, g_far, t=0.5)), 0)


class TestProminenceVector(unittest.TestCase):
    def test_4_channel_prominence_ordering_and_bounds(self):
        src = """
!canvas 1280x720@30 dur=2.0s bg=#0B1120
#hero text pos=(0,0) box=(900,180) size=96 txt="MAIN HERO" fill=#F8FAFC
#tiny rect pos=(700,400) box=(40,40) fill=#1E293B
> #hero pos.x [0.0s..1.0s] -200 -> 200 ~snap role=kinetic
"""
        graph = _compile(src)
        _, ents = evaluate_scene_frame(graph, 0.25)
        prom = compute_prominence_vector(ents, graph)
        self.assertIn("hero", prom)
        self.assertIn("tiny", prom)
        self.assertEqual(len(prom["hero"]["vec"]), 4)
        for val in prom["hero"]["vec"] + prom["tiny"]["vec"]:
            self.assertGreaterEqual(val, 0.0)
            self.assertLessEqual(val, 1.0)
        self.assertGreater(prom["hero"]["score"], prom["tiny"]["score"])


class TestParticleSwarmOcclusion(unittest.TestCase):
    def test_dense_foreground_particles_flag_occlusion(self):
        src = """
!canvas 1280x720@30 dur=2.0s bg=#0B1120
#title  text         z=1 pos=(0,0) box=(700,120) size=64 txt="OCCLUDED" fill=#F8FAFC
#swarm  sim.particle z=2 pos=(0,0) count=300 seed=7 life=1.5s emit_start=0.0s emit_dur=0.2s vel=(0,20) spread=30deg grav=0 drag=0.1 r=8 fill=#38BDF8
"""
        graph = _compile(src)
        issues = check_particle_text_occlusion(graph, {"main"})
        self.assertTrue(any(v.code == "WARN_PARTICLE_TEXT_OCCLUSION" for v in issues))

        # Moving particles behind text (z=0 < z=1) clears the occlusion warning
        src_bg = src.replace("z=2", "z=0")
        graph_bg = _compile(src_bg)
        issues_bg = check_particle_text_occlusion(graph_bg, {"main"})
        self.assertEqual(len(issues_bg), 0)


class TestIKAngularVelocitySnap(unittest.TestCase):
    def test_fast_ik_snap_flags_error_and_smooth_ik_passes(self):
        src_snap = """
!canvas 1280x720@30 dur=1.0s bg=#0B1120
#arm rig.ik2 root=(0,0) l1=120 l2=120 bend=cw target=(180,20) stroke_w=16 fill=#38BDF8
> #arm target.x [0.40s..0.46s] 180 -> -180 ~snap role=kinetic
"""
        g_snap = _compile(src_snap)
        issues = check_ik_angular_velocity(g_snap, {"main"})
        self.assertTrue(any(v.code == "ERR_IK_ANGLE_SNAP" and v.severity == "error" for v in issues))

        src_smooth = """
!canvas 1280x720@30 dur=2.0s bg=#0B1120
#arm rig.ik2 root=(0,0) l1=120 l2=120 bend=cw target=(180,20) stroke_w=16 fill=#38BDF8
> #arm target.y [0.2s..1.8s] 20 -> 80 ~snap role=kinetic
"""
        g_smooth = _compile(src_smooth)
        self.assertEqual(len(check_ik_angular_velocity(g_smooth, {"main"})), 0)


class TestOpticalFlowTransitionContinuity(unittest.TestCase):
    def test_velocity_reversal_flags_discontinuity_and_matched_flow_passes(self):
        src_bad = """
!canvas 1280x720@30 dur=2.0s bg=#0B1120
!scene s01 dur=1.0s at=0.0s
#a rect pos=(0,0) box=(200,100) fill=#38BDF8
> #a pos.x [0.4s..1.0s] -200 -> 200 ~lin role=mechanical
!scene s02 dur=1.0s at=1.0s
#b rect pos=(0,0) box=(200,100) fill=#A855F7
> #b pos.x [1.0s..1.6s] 200 -> -200 ~lin role=mechanical
> #s01->#s02 trans.whip [0.85s..1.15s] dir=R flow=carry_vel
"""
        g_bad = _compile(src_bad)
        issues = check_transition_optical_flow(g_bad, {"s01", "s02"})
        self.assertTrue(any(v.code == "WARN_OPTICAL_FLOW_DISCONTINUITY" for v in issues))

        src_good = """
!canvas 1280x720@30 dur=2.0s bg=#0B1120
!scene s01 dur=1.0s at=0.0s
#a rect pos=(0,0) box=(200,100) fill=#38BDF8
> #a pos.x [0.4s..1.0s] -200 -> 200 ~lin role=mechanical
!scene s02 dur=1.0s at=1.0s
#b rect pos=(0,0) box=(200,100) fill=#A855F7
> #b pos.x [1.0s..1.6s] -200 -> 200 ~lin role=mechanical
> #s01->#s02 trans.whip [0.85s..1.15s] dir=R flow=carry_vel
"""
        g_good = _compile(src_good)
        self.assertEqual(len(check_transition_optical_flow(g_good, {"s01", "s02"})), 0)


class TestAutonomousSelfHealingDriver(unittest.TestCase):
    def test_heals_low_contrast_overlap_safe_margin_and_micro_slop(self):
        broken_src = """
!canvas 1280x720@30 dur=2.0s bg=#0B1120
#t1 text pos=(0,460) box=(500,80) size=48 txt="CLIPPED DARK" fill=#111827
#t2 text pos=(8,0)   box=(400,70) size=42 txt="LINE ONE" fill=#F8FAFC
#t3 text pos=(0,10)  box=(400,70) size=42 txt="LINE TWO" fill=#F8FAFC
"""
        res = self_heal_program(broken_src, max_iters=3)
        self.assertEqual(res["status"], "PASS", f"Self-healing failed: {res}")
        self.assertGreaterEqual(res["iterations"], 1)
        self.assertLessEqual(res["iterations"], 3)
        self.assertTrue(len(res["patches"]) >= 1)
        self.assertIn("!patch", res["patches"][0])
        self.assertEqual(res["manifest"]["verify"]["status"], "PASS")
        self.assertGreaterEqual(len(res["violation_hash_history"]), 2)

    def test_clean_program_passes_zero_iterations(self):
        clean_src = """
!canvas 1280x720@30 dur=1.5s bg=#0B1120
#title text pos=(0,0) box=(600,100) size=56 txt="CLEAN TITLE" fill=#F8FAFC
"""
        res = self_heal_program(clean_src, max_iters=3)
        self.assertEqual(res["status"], "PASS")
        self.assertEqual(res["iterations"], 0)

    def test_halts_with_err_coupled_conflict_when_unfixable(self):
        # Unfixable witness failure (ghost entity with opacity=0 required visible)
        unfixable_src = """
!canvas 1280x720@30 dur=1.5s bg=#0B1120
@t1 0.5s
#ghost text pos=(0,0) box=(400,80) size=48 txt="INVISIBLE" fill=#F8FAFC opacity=0
?@t1 visible(#ghost)
"""
        res = self_heal_program(unfixable_src, max_iters=3)
        self.assertEqual(res["status"], "ERR_COUPLED_CONFLICT")
        self.assertGreaterEqual(len(res["violation_hash_history"]), 1)


if __name__ == "__main__":
    unittest.main()
