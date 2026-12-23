"""Comprehensive Unit & Anti-Overfitting Tests for KINE v5.9 Continuity & Category-Aware Inspection."""
from __future__ import annotations

import unittest

import numpy as np

from kine.dag import compile_graph
from kine.dsl import parse_kine
from kine.scene_inspector import inspect_time_range
from kine.temporal.diff_gate import compute_max_patch_mad, evaluate_reference_gate


def _make_static_white_frames(n: int = 16, w: int = 160, h: int = 80) -> list[np.ndarray]:
    return [np.full((h, w, 3), 248, dtype=np.uint8) for _ in range(n)]


class TestKineV59ContinuityAndCategories(unittest.TestCase):
    def test_local_patch_mad_catches_1_frame_pop_in_and_allows_ref_snap(self) -> None:
        """8x4 Patch-MAD must catch an 8% object popping in on 1 frame, yet pass if reference has the same beat-snap."""
        ref_clean = _make_static_white_frames(16)
        cand_pop = _make_static_white_frames(16)
        # Draw a dark badge covering ~6% of the frame starting abruptly at frame 8
        for idx in range(8, 16):
            cand_pop[idx][20:42, 60:100] = (15, 23, 42)

        # Verify global MAD is tiny (< 0.08) while 8x4 max_tile_mad catches it cleanly (> 0.40)
        global_mad = float(np.mean(np.abs(cand_pop[8].astype(np.float32) - cand_pop[7].astype(np.float32)))) / 255.0
        tile_mad = compute_max_patch_mad(cand_pop[7].astype(np.float32), cand_pop[8].astype(np.float32))
        self.assertLess(global_mad, 0.08)
        self.assertGreater(tile_mad, 0.35)

        # Unintended pop-in (absent in reference) -> FAIL with ERR_LOCAL_POP_IMPULSE or FAKE_HARD_CUT
        rep_fail = evaluate_reference_gate(ref_clean, cand_pop, fps=30.0, locks=("rhythm",), mode="strict")
        self.assertEqual(rep_fail.status, "FAIL")
        codes = {v.code for v in rep_fail.violations}
        self.assertTrue(bool(codes & {"ERR_LOCAL_POP_IMPULSE", "FAKE_HARD_CUT"}), f"Got {codes}")

        # Reference ALSO has the same beat-snap -> PASS (zero overfitting to smooth-only style!)
        rep_ok = evaluate_reference_gate(cand_pop, cand_pop, fps=30.0, locks=("rhythm",), mode="strict")
        self.assertEqual(rep_ok.status, "PASS")
        self.assertEqual(len(rep_ok.violations), 0)

    def test_analytical_abrupt_pop_in_and_pop_out_with_exemptions(self) -> None:
        """inspect_time_range must flag WARN_ABRUPT_POP_IN/OUT on bare mid-scene spans and clear on fade or snap=true."""
        abrupt_src = """
        !canvas 960x540 @30 bg=#0B1020 dur=4s profile=mograph_cam
        !scene s1 dur=4s
        #bg rect pos=(0,0) box=(1778,1000) fill=#0B1020 role=bg z=0
        #pill rect pos=(0,0) box=(360,120) fill=#38BDF8 span=1.0s..2.5s z=10
        """
        g_ab = compile_graph(parse_kine(abrupt_src))
        rep_ab = inspect_time_range(g_ab, t_start=0.0, t_end=4.0, step_sec=0.5)
        codes_ab = {i["code"] for i in rep_ab["issues"]}
        self.assertIn("WARN_ABRUPT_POP_IN", codes_ab)
        self.assertIn("WARN_ABRUPT_POP_OUT", codes_ab)

        # Adding opacity fade-in & fade-out clears both warnings
        smooth_src = abrupt_src + """
        > #pill opacity [1.0s..1.35s] 0.0 -> 1.0 ~lin
        > #pill opacity [2.15s..2.5s] 1.0 -> 0.0 ~lin
        """
        g_sm = compile_graph(parse_kine(smooth_src))
        rep_sm = inspect_time_range(g_sm, t_start=0.0, t_end=4.0, step_sec=0.5)
        codes_sm = {i["code"] for i in rep_sm["issues"]}
        self.assertNotIn("WARN_ABRUPT_POP_IN", codes_sm)
        self.assertNotIn("WARN_ABRUPT_POP_OUT", codes_sm)

        # Explicit snap=true also exempts intentional 1-frame beat pop-ins
        snap_src = abrupt_src.replace("span=1.0s..2.5s", "span=1.0s..2.5s snap=true")
        g_sn = compile_graph(parse_kine(snap_src))
        rep_sn = inspect_time_range(g_sn, t_start=0.0, t_end=4.0, step_sec=0.5)
        codes_sn = {i["code"] for i in rep_sn["issues"]}
        self.assertNotIn("WARN_ABRUPT_POP_IN", codes_sn)
        self.assertNotIn("WARN_ABRUPT_POP_OUT", codes_sn)

    def test_category_aware_inspect_allows_cinematic_slow_dissolve_and_static_dataviz(self) -> None:
        """editorial_cinematic must allow slow cross-dissolve (>=0.40s) and calm frames without mograph false-positives."""
        src = """
        !canvas 960x540 @30 bg=#0B1020 dur=6s
        !scene s1 dur=3s
        #card1 rect pos=(0,0) box=(500,240) fill=#1E293B z=10
        !scene s2 dur=3s overlap=0.60s
        #card2 rect pos=(0,0) box=(500,240) fill=#334155 z=10
        """
        g = compile_graph(parse_kine(src))

        rep_mograph = inspect_time_range(g, t_start=0.0, t_end=6.0, step_sec=0.5, categories="mograph_cam")
        codes_mo = {i["code"] for i in rep_mograph["issues"]}
        self.assertIn("ERR_OVERLAP_GHOSTING", codes_mo)
        self.assertIn("WARN_VISUAL_STAGNATION", codes_mo)

        rep_cine = inspect_time_range(g, t_start=0.0, t_end=6.0, step_sec=0.5, categories="editorial_cinematic")
        codes_ci = {i["code"] for i in rep_cine["issues"]}
        self.assertNotIn("ERR_OVERLAP_GHOSTING", codes_ci)
        self.assertNotIn("WARN_VISUAL_STAGNATION", codes_ci)


if __name__ == "__main__":
    unittest.main()
