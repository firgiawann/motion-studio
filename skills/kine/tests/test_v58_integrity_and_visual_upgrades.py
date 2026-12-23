"""Comprehensive Unit & Regression Tests for KINE v5.8 Integrity & Visual Upgrades."""
from __future__ import annotations

import math
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from kine.dag import compile_graph
from kine.dsl import WaiverDecl, parse_kine
from kine.rasterizer import render_frame_srgb8
from kine.scene_inspector import inspect_time_range
from kine.temporal.diff_gate import evaluate_reference_gate


def _make_textured_pan_frames(n_frames: int, dx_per_frame: float, w: int = 160, h: int = 90) -> list[np.ndarray]:
    """Generate deterministic high-contrast textured frames translating by dx_per_frame."""
    rng = np.random.default_rng(42)
    base = np.zeros((h, w + int(abs(dx_per_frame) * n_frames) + 80, 3), dtype=np.uint8)
    # Deterministic geometric texture blocks so 8-DoF homography tracks exact sub-pixel dx
    for _ in range(90):
        x0 = int(rng.integers(0, base.shape[1] - 24))
        y0 = int(rng.integers(0, h - 18))
        bw = int(rng.integers(8, 24))
        bh = int(rng.integers(8, 18))
        col = rng.integers(40, 245, size=3, dtype=np.uint8)
        base[y0 : y0 + bh, x0 : x0 + bw] = col

    frames = []
    start_x = 20 if dx_per_frame >= 0 else (base.shape[1] - w - 20)
    for i in range(n_frames):
        ox = int(round(start_x + i * dx_per_frame))
        ox = max(0, min(base.shape[1] - w, ox))
        frames.append(base[:, ox : ox + w].copy())
    return frames


class TestKineV58IntegrityUpgrades(unittest.TestCase):
    def test_gate_fail_closed_on_empty_ref_range(self) -> None:
        """Out-of-bounds ref_range must FAIL-CLOSED with ERR_EMPTY_COMPARISON_RANGE (never silent PASS)."""
        frames = _make_textured_pan_frames(20, dx_per_frame=4.0)
        rep = evaluate_reference_gate(
            ref_frames=frames,
            cand_frames=frames,
            fps=30.0,
            ref_range=(12.0, 27.7),
            mode="strict",
        )
        self.assertEqual(rep.status, "FAIL")
        self.assertEqual(rep.exit_code, 2)
        codes = {v.code for v in rep.violations}
        self.assertIn("ERR_EMPTY_COMPARISON_RANGE", codes)

    def test_gate_direction_inverted_and_blank_frame_gap(self) -> None:
        """Gate must catch opposite-direction motion (DIRECTION_INVERTED) and solid blank screen gaps (BLANK_FRAME_GAP)."""
        ref_f = _make_textured_pan_frames(20, dx_per_frame=8.0)
        cand_inv = _make_textured_pan_frames(20, dx_per_frame=-8.0)
        rep_inv = evaluate_reference_gate(ref_f, cand_inv, fps=30.0, locks=("camera",), mode="strict")
        self.assertEqual(rep_inv.status, "FAIL")
        self.assertIn("DIRECTION_INVERTED", {v.code for v in rep_inv.violations})

        cand_blk = [f.copy() for f in ref_f]
        for idx in (8, 9, 10):
            cand_blk[idx][:] = 255  # Accidental solid white blank gap
        rep_blk = evaluate_reference_gate(ref_f, cand_blk, fps=30.0, locks=("rhythm",), mode="strict")
        self.assertEqual(rep_blk.status, "FAIL")
        self.assertIn("BLANK_FRAME_GAP", {v.code for v in rep_blk.violations})

    def test_gate_waiver_budget_cap(self) -> None:
        """Exceeding max_waivers in strict mode must emit unwaivable ERR_WAIVER_BUDGET_EXCEEDED."""
        ref_f = _make_textured_pan_frames(20, dx_per_frame=10.0)
        cand_f = [ref_f[0].copy() for _ in range(20)]  # Frozen -> C1_CAMERA_STALL + DEAD_FREEZE
        waivers = (WaiverDecl(t0=0.0, t1=1.0, code="ALL", reason="test", line_no=1),)
        rep = evaluate_reference_gate(
            ref_f, cand_f, fps=30.0, locks=("camera",), waivers=waivers, mode="strict", max_waivers=1
        )
        self.assertEqual(rep.status, "FAIL")
        self.assertIn("ERR_WAIVER_BUDGET_EXCEEDED", {v.code for v in rep.violations})

    def test_dual_scene_overlap_ghosting_detection(self) -> None:
        """inspect_time_range must flag ERR_OVERLAP_GHOSTING when !scene overlap= blends overlapping foreground text."""
        buggy = """
        !canvas 1280x720 @30 bg=#FBFBFD dur=4s
        !scene s1 dur=2s
        #t1 text pos=(0,0) box=(600,120) txt="HONEY" size=84 fill=#111827 z=10
        !scene s2 dur=2s overlap=0.12s
        #t2 text pos=(10,5) box=(600,120) txt="HONEY" size=84 fill=#111827 z=10
        """
        g_bug = compile_graph(parse_kine(buggy))
        rep_bug = inspect_time_range(g_bug, t_start=1.5, t_end=2.5, step_sec=0.25)
        codes_bug = {iss["code"] for iss in rep_bug["issues"]}
        self.assertIn("ERR_OVERLAP_GHOSTING", codes_bug)

        fixed = buggy.replace("overlap=0.12s", "overlap=0.0s")
        g_fix = compile_graph(parse_kine(fixed))
        rep_fix = inspect_time_range(g_fix, t_start=1.5, t_end=2.5, step_sec=0.25)
        codes_fix = {iss["code"] for iss in rep_fix["issues"]}
        self.assertNotIn("ERR_OVERLAP_GHOSTING", codes_fix)

    def test_native_img_primitive_and_crop_loss_warning(self) -> None:
        """Native #id img must render cleanly via SIMD blit and trigger WARN_IMAGE_CROP_LOSS when cover slices >22%."""
        with tempfile.TemporaryDirectory() as td:
            img_p = Path(td) / "wide_eyes.png"
            im = Image.new("RGBA", (800, 200), (30, 64, 175, 255))
            d = ImageDraw.Draw(im)
            d.ellipse([120, 40, 260, 160], fill=(250, 204, 21, 255))
            d.ellipse([540, 40, 680, 160], fill=(250, 204, 21, 255))
            im.save(img_p)

            src = f"""
            !canvas 640x360 @30 bg=#0F172A dur=2s
            !scene main dur=2s
            #card img src="{img_p}" pos=(0,0) box=(300,300) fit=cover r=16 stroke=#F5B324 stroke_w=6 z=10
            """
            g = compile_graph(parse_kine(src))
            rep = inspect_time_range(g, t_start=0.0, t_end=1.5, step_sec=0.5)
            self.assertIn("WARN_IMAGE_CROP_LOSS", {iss["code"] for iss in rep["issues"]})

            rgb = render_frame_srgb8(g, 0.5)
            self.assertEqual(rgb.shape, (360, 640, 3))
            # Center pixel must reflect rendered image, not pure dark background
            self.assertGreater(int(rgb[180, 320].max()), 80)

    def test_25d_perspective_rot_y_flip_under_cam2d(self) -> None:
        """rot.y perspective flip must render cleanly directly under cam2d (including 45 deg foreshortening & 180 deg flip)."""
        src = """
        !canvas 640x360 @30 bg=#0F172A dur=2s
        !scene main dur=2s
        #cam cam2d pos=(0,0) zoom=1.0 rot=0
        #card rect pos=(0,0) box=(360,220) fill=#38BDF8 r=16 z=10
        > #card rot.y [0s..2s] 0 -> 180 ~lin
        """
        g = compile_graph(parse_kine(src))
        f0 = render_frame_srgb8(g, 0.0)
        f45 = render_frame_srgb8(g, 0.5)
        f180 = render_frame_srgb8(g, 2.0)

        # Count blue card pixels: at 45 deg foreshortened width must be strictly narrower than at 0 deg
        m0 = int(np.sum(f0[..., 2] > 150))
        m45 = int(np.sum(f45[..., 2] > 150))
        m180 = int(np.sum(f180[..., 2] > 150))
        self.assertGreater(m0, 5000)
        self.assertGreater(m45, 2500)
        self.assertLess(m45, m0)
        self.assertGreater(m180, 5000)


if __name__ == "__main__":
    unittest.main()
