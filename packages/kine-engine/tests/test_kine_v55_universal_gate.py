"""KINE v5.5 Universal Compositor Primitives & Fail-Closed Reference Gate Test Suite.

Verifies zero-overfitting design:
  - Opt-in !canvas edge=mirror|repeat|clamp|none & shutter=0..360
  - Opt-in !scene ... overlap=<sec>
  - Opt-in text split=glyphs|words with exact font-metric kerning
  - Explicit !allow <t0>..<t1> <CODE|ALL> reason="..." waiver parsing & audit trail
  - Differential channel-selective gate (re-skinning passes, fake hard-cut / camera stall / freeze fail with exit 2)
  - Auto-windowed 30fps diff strip PNG generation
  - 8-DoF camera trajectory transfer & CLI end-to-end tests
"""
from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from kine.cli import main as kine_cli_main
from kine.dag import compile_graph
from kine.dsl import WaiverDecl, parse_kine
from kine.rasterizer import render_frame_rgb8
from kine.temporal import (
    evaluate_reference_gate,
    generate_audit_diff_strip,
    transfer_camera_to_kine,
)


def _make_textured_frame(h: int, w: int, shift_x: float, shift_y: float = 0.0, hue_swap: bool = False) -> np.ndarray:
    """Deterministic rich-texture synthetic frame with subpixel translation for 8-DoF homography."""
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    x = xx - float(shift_x)
    y = yy - float(shift_y)
    # Multi-frequency checkerboard + circles + gradients for strong phase-correlation / Lucas-Kanade lock
    p1 = 0.5 + 0.5 * np.sin(x * 0.14) * np.cos(y * 0.14)
    p2 = 0.5 + 0.5 * np.sin((x + y) * 0.07)
    ring = np.exp(-(((x - w * 0.5) ** 2 + (y - h * 0.5) ** 2) / (2.0 * (min(h, w) * 0.18) ** 2)))
    r = np.clip((0.25 + 0.55 * p1 + 0.20 * ring) * 255.0, 0, 255)
    g = np.clip((0.20 + 0.50 * p2 + 0.25 * (1.0 - ring)) * 255.0, 0, 255)
    b = np.clip((0.30 + 0.45 * (1.0 - p1) + 0.20 * p2) * 255.0, 0, 255)
    if hue_swap:
        # Completely different color palette / character re-skin with IDENTICAL motion
        return np.stack([b, r, g], axis=-1).astype(np.uint8)
    return np.stack([r, g, b], axis=-1).astype(np.uint8)


def _write_mp4_from_frames(frames: list[np.ndarray], out_path: Path, fps: int = 30) -> Path:
    h, w = frames[0].shape[:2]
    cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-f", "rawvideo", "-vcodec", "rawvideo",
        "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(fps),
        "-i", "-",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "16",
        str(out_path),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    assert proc.stdin is not None
    for f in frames:
        proc.stdin.write(np.ascontiguousarray(f, dtype=np.uint8).tobytes())
    proc.stdin.close()
    rc = proc.wait()
    if rc != 0:
        raise RuntimeError(f"ffmpeg failed with rc={rc}")
    return out_path


class TestKineV55UniversalGate(unittest.TestCase):
    def test_dsl_canvas_edge_shutter_and_allow_parsing(self) -> None:
        src = '''
!canvas 320x180@30 dur=2.0s edge=mirror shutter=270
!allow 0.5s..1.2s FAKE_HARD_CUT reason="User requested intentional beat jump"
!allow 1.8s ALL reason="Custom outro"
!scene s1 dur=2.0s
#bg rect size=(320,180) fill=#112233
'''
        prog = parse_kine(src)
        self.assertEqual(prog.edge_mode, "mirror")
        self.assertAlmostEqual(prog.shutter_angle, 270.0, places=3)
        self.assertEqual(len(prog.waivers), 2)
        self.assertEqual(prog.waivers[0].code, "FAKE_HARD_CUT")
        self.assertAlmostEqual(prog.waivers[0].t0, 0.5, places=3)
        self.assertAlmostEqual(prog.waivers[0].t1, 1.2, places=3)
        self.assertIn("beat jump", prog.waivers[0].reason)
        self.assertEqual(prog.waivers[1].code, "ALL")
        self.assertAlmostEqual(prog.waivers[1].t0, 1.8, places=3)
        self.assertAlmostEqual(prog.waivers[1].t1, 1.8, places=3)

        # Neutral defaults preserved when omitted
        prog_def = parse_kine("!canvas 320x180@30 dur=1.0s\n!scene s1 dur=1.0s\n#bg rect size=(320,180) fill=#000000\n")
        self.assertEqual(prog_def.edge_mode, "none")
        self.assertAlmostEqual(prog_def.shutter_angle, 180.0, places=3)
        self.assertEqual(prog_def.waivers, [])

        # Invalid edge mode rejected
        with self.assertRaises(ValueError):
            parse_kine("!canvas 320x180@30 dur=1.0s edge=invalid_mode\n!scene s1 dur=1.0s\n")

    def test_text_split_glyphs_and_words_kerning_and_render(self) -> None:
        src_g = '''
!canvas 480x160@30 dur=1.0s
!scene s1 dur=1.0s
#title text txt="GOLD FISH" size=40 color=#FFFFFF pos=(0,0) split=glyphs
> #title_g0 pos.y [0.0s..0.5s] 0 -> 20 ~editorial
'''
        prog_g = parse_kine(src_g)
        self.assertEqual(prog_g.entities["title"].kind, "null")
        glyph_ents = [prog_g.entities[f"title_g{i}"] for i in range(8)]
        self.assertEqual("".join(e.props["txt"] for e in glyph_ents), "GOLDFISH")
        xs = [float(e.props["pos"][0]) for e in glyph_ents]
        self.assertTrue(all(xs[i] < xs[i + 1] for i in range(len(xs) - 1)), f"Non-monotonic glyph xs: {xs}")
        graph_g = compile_graph(prog_g)
        img_g = render_frame_rgb8(graph_g, 0.25)
        self.assertEqual(img_g.shape, (160, 480, 3))
        self.assertGreater(int(img_g.max()), 100)

        src_w = '''
!canvas 480x160@30 dur=1.0s
!scene s1 dur=1.0s
#line text txt="KINE ENGINE V5" size=36 color=#38BDF8 pos=(0,0) split=words
'''
        prog_w = parse_kine(src_w)
        word_ids = [k for k in prog_w.entities if k.startswith("line_w")]
        self.assertEqual(word_ids, ["line_w0", "line_w1", "line_w2"])
        wxs = [float(prog_w.entities[k].props["pos"][0]) for k in word_ids]
        self.assertTrue(wxs[0] < wxs[1] < wxs[2])

    def test_edge_mirror_fills_out_of_bounds_camera_pan(self) -> None:
        base_body = '''
!scene s1 dur=1.0s
#bg rect size=(320,180) fill=#2563EB pos=(0,0)
#cam cam2d pos=(120,0) zoom=1.0 rot=0
'''
        g_none = compile_graph(parse_kine("!canvas 320x180@30 dur=1.0s edge=none\n" + base_body))
        g_mirr = compile_graph(parse_kine("!canvas 320x180@30 dur=1.0s edge=mirror\n" + base_body))
        f_none = render_frame_rgb8(g_none, 0.5)
        f_mirr = render_frame_rgb8(g_mirr, 0.5)

        # With cam shifted right by 120px, right border is exposed black in edge=none, filled blue in edge=mirror
        right_strip_none = float(f_none[:, -40:, 2].mean())
        right_strip_mirr = float(f_mirr[:, -40:, 2].mean())
        self.assertLess(right_strip_none, 35.0)
        self.assertGreater(right_strip_mirr, 150.0)

    def test_shutter_zero_vs_high_shutter_camera_blur(self) -> None:
        body = '''
!scene s1 dur=1.0s
#bg rect size=(320,180) fill=#0F172A pos=(0,0)
#b1 rect size=(24,140) fill=#FFFFFF pos=(-60,0)
#b2 rect size=(24,140) fill=#FFFFFF pos=(0,0)
#b3 rect size=(24,140) fill=#FFFFFF pos=(60,0)
#cam cam2d pos=(0,0) zoom=1.0 rot=0
> #cam pos.x [0.0s..1.0s] -600 -> 600 ~lin
'''
        g_crisp = compile_graph(parse_kine("!canvas 320x180@30 dur=1.0s shutter=0\n" + body))
        g_blur = compile_graph(parse_kine("!canvas 320x180@30 dur=1.0s shutter=300\n" + body))
        f_crisp = render_frame_rgb8(g_crisp, 0.5).astype(np.float32)
        f_blur = render_frame_rgb8(g_blur, 0.5).astype(np.float32)
        abs_diff = np.abs(f_crisp - f_blur)
        self.assertGreater(float(abs_diff.max()), 30.0, f"Expected strong edge blur diff, got max={float(abs_diff.max())}")
        self.assertGreater(float(abs_diff.mean()), 0.15)

    def test_scene_overlap_opt_in_blending_vs_default_hard_cut(self) -> None:
        src_hard = '''
!canvas 160x90@30 dur=2.0s
!scene s1 dur=1.0s
#r1 rect size=(160,90) fill=#FF0000 pos=(0,0)
!scene s2 dur=1.0s
#r2 rect size=(160,90) fill=#0000FF pos=(0,0)
'''
        src_ov = '''
!canvas 160x90@30 dur=2.0s
!scene s1 dur=1.0s
#r1 rect size=(160,90) fill=#FF0000 pos=(0,0)
!scene s2 dur=1.0s overlap=0.4s
#r2 rect size=(160,90) fill=#0000FF pos=(0,0)
'''
        g_hard = compile_graph(parse_kine(src_hard))
        g_ov = compile_graph(parse_kine(src_ov))
        # At t=1.20s (inside s2's 1.0s..1.4s overlap window), hard-cut is pure blue while overlap blends red(s1)+blue(s2)
        fh = render_frame_rgb8(g_hard, 1.20)
        fo = render_frame_rgb8(g_ov, 1.20)
        self.assertLess(int(fh[45, 80, 0]), 15)
        self.assertGreater(int(fh[45, 80, 2]), 200)
        self.assertGreater(int(fo[45, 80, 0]), 80, f"Expected red contribution from overlapping s1, got {fo[45, 80]}")
        self.assertGreater(int(fo[45, 80, 2]), 80, f"Expected blue contribution from overlapping s2, got {fo[45, 80]}")

    def test_reference_gate_reskin_passes_and_fake_cut_fails_with_waiver_flow(self) -> None:
        h, w = 96, 160
        n = 30
        # Reference: smooth continuous pan (+12 px/frame)
        ref_frames = [_make_textured_frame(h, w, shift_x=i * 12.0, hue_swap=False) for i in range(n)]
        # Candidate 1: Complete color/character re-skin with IDENTICAL motion -> MUST PASS (0 violations)
        cand_reskin = [_make_textured_frame(h, w, shift_x=i * 12.0, hue_swap=True) for i in range(n)]
        rep_reskin = evaluate_reference_gate(ref_frames, cand_reskin, fps=30.0, locks=("rhythm", "camera"))
        self.assertEqual(rep_reskin.status, "PASS", f"Re-skin should pass: {rep_reskin.to_dict()}")
        self.assertEqual(rep_reskin.exit_code, 0)

        # Candidate 2: Stalls & freezes mid-pan (f=10..19 frozen) -> MUST FAIL (exit_code=2)
        cand_stall = list(ref_frames[:10]) + [ref_frames[10].copy() for _ in range(10)] + list(ref_frames[20:])
        rep_fail = evaluate_reference_gate(ref_frames, cand_stall, fps=30.0, locks=("rhythm", "camera"), mode="strict")
        self.assertEqual(rep_fail.status, "FAIL")
        self.assertEqual(rep_fail.exit_code, 2)
        codes = {v.code for v in rep_fail.violations}
        self.assertTrue("C1_CAMERA_STALL" in codes or "DEAD_FREEZE" in codes, f"Unexpected codes: {codes}")

        # Candidate 2 with explicit !allow waiver covering 0.25s..0.75s -> MUST PASS_WITH_WAIVERS (exit_code=0)
        waiver = WaiverDecl(t0=0.25, t1=0.75, code="ALL", reason="User requested dramatic freeze frame")
        rep_waived = evaluate_reference_gate(
            ref_frames, cand_stall, fps=30.0, locks=("rhythm", "camera"), waivers=[waiver], mode="strict"
        )
        self.assertEqual(rep_waived.status, "PASS_WITH_WAIVERS", f"Waived report: {rep_waived.to_dict()}")
        self.assertEqual(rep_waived.exit_code, 0)
        self.assertGreater(len(rep_waived.active_waivers), 0)
        self.assertIn("dramatic freeze frame", rep_waived.active_waivers[0]["reason"])

        # Candidate 2 with --ref-range 0.0..0.25 (exempting the stalled segment) -> MUST PASS
        rep_rng = evaluate_reference_gate(
            ref_frames, cand_stall, fps=30.0, locks=("rhythm", "camera"), ref_range=(0.0, 0.25), mode="strict"
        )
        self.assertEqual(rep_rng.status, "PASS")
        self.assertEqual(rep_rng.exit_code, 0)

        # Candidate 2 in adapt mode -> ADAPT_ADVISORY (exit_code=0)
        rep_adapt = evaluate_reference_gate(ref_frames, cand_stall, fps=30.0, locks=("rhythm", "camera"), mode="adapt")
        self.assertEqual(rep_adapt.status, "ADAPT_ADVISORY")
        self.assertEqual(rep_adapt.exit_code, 0)

        # Auto-windowed diff strip PNG generation
        with tempfile.TemporaryDirectory() as td:
            strip_p = Path(td) / "diff_strip.png"
            generate_audit_diff_strip(ref_frames, cand_stall, rep_fail, strip_p)
            self.assertTrue(strip_p.exists())
            with Image.open(strip_p) as im:
                self.assertGreater(im.width, 200)
                self.assertGreater(im.height, 150)

    def test_cli_gate_audit_diff_and_transfer_cam_end_to_end(self) -> None:
        h, w = 96, 160
        ref_frames = [_make_textured_frame(h, w, shift_x=i * 10.0) for i in range(20)]
        cand_bad = list(ref_frames[:6]) + [ref_frames[6].copy() for _ in range(8)] + list(ref_frames[14:])

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            ref_mp4 = _write_mp4_from_frames(ref_frames, td_p / "ref.mp4", fps=30)
            cand_mp4 = _write_mp4_from_frames(cand_bad, td_p / "cand.mp4", fps=30)
            strip_png = td_p / "strip.png"
            cam_kine = td_p / "cam_rig.kine"
            script_kine = td_p / "with_waiver.kine"
            script_kine.write_text(
                '!canvas 160x96@30 dur=1.0s\n'
                '!allow 0.10s..0.60s ALL reason="Confirmed user pause"\n'
                '!scene s1 dur=1.0s\n',
                encoding="utf-8",
            )

            # 1. Strict gate without waiver -> exit 2
            rc_fail = kine_cli_main([
                "gate", str(cand_mp4), "--ref", str(ref_mp4),
                "--lock", "rhythm,camera", "--mode", "strict",
                "--strip-out", str(strip_png), "--width", "160",
            ])
            self.assertEqual(rc_fail, 2)
            self.assertTrue(strip_png.exists())

            # 2. Strict gate with script containing !allow waiver -> exit 0
            rc_pass = kine_cli_main([
                "gate", str(cand_mp4), "--ref", str(ref_mp4),
                "--script", str(script_kine),
                "--lock", "rhythm,camera", "--mode", "strict", "--width", "160",
            ])
            self.assertEqual(rc_pass, 0)

            # 3. audit-diff CLI -> exit 0
            audit_png = td_p / "audit.png"
            rc_aud = kine_cli_main([
                "audit-diff", str(ref_mp4), str(cand_mp4), "-o", str(audit_png), "--width", "160",
            ])
            self.assertEqual(rc_aud, 0)
            self.assertTrue(audit_png.exists())

            # 4. tp-transfer-cam CLI -> emits valid parseable .kine script with #cam tracks
            rc_cam = kine_cli_main([
                "tp-transfer-cam", str(ref_mp4), "-o", str(cam_kine), "--width", "160",
            ])
            self.assertEqual(rc_cam, 0)
            cam_src = cam_kine.read_text(encoding="utf-8")
            self.assertIn("#cam cam2d", cam_src)
            self.assertIn("edge=mirror", cam_src)
            # Generated .kine must parse cleanly
            parsed_cam = parse_kine(cam_src)
            self.assertEqual(parsed_cam.edge_mode, "mirror")
            # Direct API sanity check
            res_api = transfer_camera_to_kine(ref_mp4, target_w=160)
            self.assertIn("pos.x", res_api["tracks"])


if __name__ == "__main__":
    unittest.main()
