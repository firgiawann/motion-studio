"""KINE v6.0 Visual Bug Hunter unit, edge-case & subprocess CLI tests."""

from __future__ import annotations

import json
import math
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from kine.dag import compile_graph
from kine.dsl import parse_kine
from kine.visual_hunter import (
    cluster_and_rank_tickets,
    compute_dense_flow_centroid,
    compute_entry_momentum_ratio,
    compute_frame_luminance_std,
    compute_fx_birth_bounds,
    compute_patch_mad_map,
    compute_suspicion_score,
    compute_ticket_signature,
    hunt_differential_frames,
    hunt_script_analytics,
    hunt_video_self_deltas,
    RawSignal,
    run_ref_radar,
    run_visual_hunt,
)


def _make_textured_frame(h: int = 96, w: int = 160, shift_x: int = 0, shift_y: int = 0) -> np.ndarray:
    yy, xx = np.mgrid[0:h, 0:w]
    xs = (xx - shift_x) % w
    ys = (yy - shift_y) % h
    r = 0.5 + 0.45 * np.sin(2.0 * math.pi * xs / 24.0) * np.cos(2.0 * math.pi * ys / 24.0)
    g = 0.5 + 0.45 * np.cos(2.0 * math.pi * xs / 32.0)
    b = 0.4 + 0.40 * np.sin(2.0 * math.pi * ys / 20.0)
    rgb = np.stack([r, g, b], axis=-1)
    return (np.clip(rgb, 0.0, 1.0) * 255.0).astype(np.uint8)


class TestV60MathAndStability(unittest.TestCase):
    def test_fx_birth_bounds_exact_and_offscreen(self) -> None:
        # Reproduce exact transcript bug: ellipse pos.x=1950, rx=1650 => left_edge=+300 inside ±1142.86
        res = compute_fx_birth_bounds(1950.0, -120.0, 1650.0, 1350.0, rot_deg=0.0, canvas_half_w=1142.857, canvas_half_h=500.0)
        self.assertTrue(res["inside_canvas"])
        self.assertAlmostEqual(res["left_edge"], 300.0, places=2)
        self.assertGreater(res["coverage_pct"], 30.0)
        self.assertGreaterEqual(res["recommended_pos_x"], 1142.857 + 1650.0)

        # Fixed spawn at recommended_pos_x must be cleanly outside viewport
        res_ok = compute_fx_birth_bounds(res["recommended_pos_x"], -120.0, 1650.0, 1350.0, rot_deg=0.0, canvas_half_w=1142.857, canvas_half_h=500.0)
        self.assertFalse(res_ok["inside_canvas"])
        self.assertEqual(res_ok["coverage_pct"], 0.0)

    def test_numeric_safety_nan_inf_zero(self) -> None:
        nan_frame = np.full((32, 48, 3), np.nan, dtype=np.float32)
        inf_frame = np.full((32, 48, 3), np.inf, dtype=np.float32)
        pm, pmap, pbox = compute_patch_mad_map(nan_frame, inf_frame, 8, 4)
        self.assertTrue(math.isfinite(pm))
        self.assertTrue(np.all(np.isfinite(pmap)))
        self.assertEqual(len(pbox), 4)
        self.assertEqual(compute_frame_luminance_std(nan_frame), 0.0)
        self.assertEqual(compute_entry_momentum_ratio(0.0, 0.0), 0.0)
        self.assertEqual(compute_entry_momentum_ratio(float("nan"), 10.0), 0.0)
        s = compute_suspicion_score(float("inf"), 1.0, 5)
        self.assertTrue(math.isfinite(s))
        self.assertLessEqual(s, 2.0)

    def test_phase_correlation_flow_direction(self) -> None:
        f0 = _make_textured_frame(96, 160, shift_x=0, shift_y=0)
        f_right = _make_textured_frame(96, 160, shift_x=8, shift_y=0)
        f_left = _make_textured_frame(96, 160, shift_x=-8, shift_y=0)
        fl_r = compute_dense_flow_centroid(f0, f_right)
        fl_l = compute_dense_flow_centroid(f0, f_left)
        self.assertGreater(fl_r["dx"], 4.0)
        self.assertLess(fl_l["dx"], -4.0)
        self.assertGreater(fl_r["confidence"], 0.25)


class TestV60HunterAnalyticAndAck(unittest.TestCase):
    def test_fx_onscreen_spawn_and_rig_conflict_detection(self) -> None:
        script = """
!canvas 1280x560 @30 bg=#FBFBFD dur=3.0s
!scene main dur=3.0s
#wipe ellipse pos=(1950,-120) rx=1650 ry=1350 fill=#F25430 span=0.5s..1.2s role=fx z=20
> #wipe pos.x [0.5s..1.2s] 1950 -> 0 linear
#rig null pos=(0,0) role=anchor
> #rig pos.y [1.5s..2.5s] 0 -> -700 linear
#card rect parent=#rig pos=(0,0) w=400 h=260 fill=#1E293B rot.y=0.0 role=content z=10
> #card rot.y [1.5s..2.5s] 0.0 -> -72.0 linear
"""
        prog = parse_kine(script)
        graph = compile_graph(prog)
        sigs = hunt_script_analytics(graph, ["mograph_cam"], fps=30.0)
        codes = {s.code for s in sigs}
        self.assertIn("ERR_FX_ONSCREEN_SPAWN", codes)
        self.assertIn("RIG_AXIS_CONFLICT", codes)

    def test_ack_content_hash_invalidation_and_tier0_rejection(self) -> None:
        script_v1 = '#hero rect pos=(0,0) w=200 h=100 fill=#FFFFFF\n'
        sig_v1 = compute_ticket_signature("COLD_ENTRY_MOMENTUM", 1.0, ["hero"], "main", f"1:{script_v1.strip()}")
        raw = [
            RawSignal("ERR_FX_ONSCREEN_SPAWN", 1.0, "wipe", "main", 0.95, "ev", "q"),
            RawSignal("COLD_ENTRY_MOMENTUM", 1.0, "hero", "main", 0.75, "ev", "q"),
        ]
        # Trying to !ack both Tier 0 and Tier 1 with valid signature
        src_acked = script_v1 + (
            f'!ack 1.0s ERR_FX_ONSCREEN_SPAWN:#wipe sig={sig_v1} reason="try bypass"\n'
            f'!ack 1.0s COLD_ENTRY_MOMENTUM:#hero sig={sig_v1} reason="intentional calm entry"\n'
        )
        t0, t1, _t2 = cluster_and_rank_tickets(raw, src_acked, ["editorial_cinematic"], top_k=5)
        # Tier 0 must stay BLOCKED_TIER0
        self.assertEqual(len(t0), 1)
        self.assertEqual(t0[0].status, "BLOCKED_TIER0")
        # Tier 1 must be ACKED
        self.assertEqual(len(t1), 1)
        self.assertEqual(t1[0].status, "ACKED")

        # Mutate 1 character in hero line => !ack must auto-expire!
        src_mutated = '#hero rect pos=(5,0) w=200 h=100 fill=#FFFFFF\n' + (
            f'!ack 1.0s COLD_ENTRY_MOMENTUM:#hero sig={sig_v1} reason="stale"\n'
        )
        _t0b, t1b, _t2b = cluster_and_rank_tickets([raw[1]], src_mutated, ["editorial_cinematic"], top_k=5)
        self.assertEqual(t1b[0].status, "ACK_EXPIRED")

    def test_dsl_parses_ack_directive_natively(self) -> None:
        script = """
!canvas 640x360 @30 dur=1.0s
!scene main dur=1.0s
#a rect pos=(0,0) w=100 h=100 fill=#111827
!ack 0.5s COLD_ENTRY_MOMENTUM:#a sig=deadbeef reason="calm title reveal"
"""
        prog = parse_kine(script)
        self.assertEqual(len(prog.acks), 1)
        self.assertEqual(prog.acks[0]["sig"], "deadbeef")


class TestV60PixelHunterAndCLI(unittest.TestCase):
    def test_zero_shot_pixel_hunter_and_mvr_strip(self) -> None:
        f_base = np.full((64, 128, 3), 240, dtype=np.uint8)
        f_base[10:54, 10:118] = (40, 80, 140)
        f_pop = f_base.copy()
        f_pop[20:44, 60:92] = (230, 50, 40)  # local pop-in patch
        f_blank = np.full((64, 128, 3), 255, dtype=np.uint8)

        frames = [f_base, f_base, f_pop, f_blank, f_blank, f_pop]
        sigs = hunt_video_self_deltas(frames, fps=30.0, scene_cuts_s=[])
        codes = {s.code for s in sigs}
        self.assertIn("LOCAL_POP_IMPULSE", codes)
        self.assertIn("BLANK_FLASH", codes)

        with tempfile.TemporaryDirectory() as td:
            rep = run_visual_hunt(
                out_dir=td,
                out_frames_override=frames,
                fps_override=30.0,
            )
            self.assertEqual(rep["mode"], "zero_shot")
            self.assertGreaterEqual(rep["tier1_open_count"], 1)
            strip_path = rep["tier1_tickets"][0]["strip_path"]
            self.assertTrue(strip_path and Path(strip_path).exists())
            with Image.open(strip_path) as im:
                self.assertGreater(im.width, 400)

    def test_differential_direction_inversion_and_ref_radar(self) -> None:
        ref = [_make_textured_frame(64, 96, shift_x=i * 6, shift_y=0) for i in range(6)]
        out = [_make_textured_frame(64, 96, shift_x=-i * 6, shift_y=0) for i in range(6)]
        sigs = hunt_differential_frames(ref, out, fps=30.0, scene_cuts_s=[0.1])
        codes = {s.code for s in sigs}
        self.assertIn("DIRECTION_INVERTED", codes)

        with tempfile.TemporaryDirectory() as td:
            radar = run_ref_radar(ref_path="dummy.mp4", out_dir=td, ref_frames_override=ref, fps_override=30.0)
            self.assertGreaterEqual(radar["events_count"], 1)
            self.assertTrue((Path(td) / "ref_radar.md").exists())

    def test_cli_inspect_cam2_bug_fixed_and_hunt_subprocess(self) -> None:
        script = """
!canvas 1280x720 @30 bg=#111827 dur=2.0s
!scene main dur=2.0s
#cam cam2d pos=(0,0) zoom=1.0
> #cam pos.x [0.0s..2.0s] 0 -> 100 linear
#edge_card rect pos=(1200,0) w=500 h=300 fill=#38BDF8 role=content z=5
"""
        with tempfile.TemporaryDirectory() as td:
            kp = Path(td) / "smoke.kine"
            kp.write_text(script, encoding="utf-8")
            repo_root = Path(__file__).resolve().parent.parent

            # Must NOT crash with NameError: name 'cam2' is not defined!
            p_insp = subprocess.run(
                [sys.executable, "-m", "kine", "inspect", str(kp), "--range", "0..2", "--step", "0.5"],
                cwd=str(repo_root),
                capture_output=True,
                text=True,
            )
            self.assertNotIn("NameError", p_insp.stderr)
            self.assertIn(p_insp.returncode, (0, 2))

            # `kine hunt` zero-shot CLI end-to-end
            out_dir = Path(td) / "hunt_out"
            p_hunt = subprocess.run(
                [sys.executable, "-m", "kine", "hunt", "--script", str(kp), "--out-dir", str(out_dir)],
                cwd=str(repo_root),
                capture_output=True,
                text=True,
            )
            self.assertIn(p_hunt.returncode, (0, 2), msg=p_hunt.stderr)
            data = json.loads(p_hunt.stdout)
            self.assertTrue(data["kine_version"].startswith(("6.", "7.", "8.")))
            self.assertEqual(data["mode"], "zero_shot")
            self.assertTrue((out_dir / "triage_report.md").exists())


if __name__ == "__main__":
    unittest.main()
