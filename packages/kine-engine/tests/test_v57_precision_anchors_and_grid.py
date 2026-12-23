"""Comprehensive Unit & Numerical Audit Tests for KINE v5.7 Precision Anchors & Visual Grounding."""
from __future__ import annotations

import json
import math
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

from kine.asset_grid import analyze_asset_alpha_bbox, render_asset_ruler_grid
from kine.dag import compile_graph, evaluate_scene_frame
from kine.dsl import parse_kine
from kine.precision_anchors import CANONICAL_ANCHORS, rotate_vec2
from kine.scene_inspector import inspect_time_range, render_error_closeup_strip


class TestKineV57PrecisionAnchorsAndGrid(unittest.TestCase):
    def test_all_9_canonical_anchors_with_rotation_and_scale(self) -> None:
        """All 9 canonical anchors (nw..se) must align exact corners under arbitrary target & child rotation/scale."""
        for tgt_anchor in ("nw", "n", "ne", "w", "c", "e", "sw", "s", "se"):
            for child_piv in ("nw", "ne", "c", "sw", "se"):
                src = f"""
                !canvas 1280x720 @30 bg=#0F172A dur=2s
                !scene main dur=2s
                #card rect pos=(140,-60) box=(360,200) scale=(1.2,0.8) rot=33 fill=#1E293B z=1
                #badge rect box=(80,40) scale=(1.5,1.25) rot=-21 at=#card.{tgt_anchor} piv={child_piv} dx=12 dy=-8 fill=#38BDF8 z=2
                """
                prog = parse_kine(src)
                graph = compile_graph(prog)
                _, evals = evaluate_scene_frame(graph, 0.5)
                by_id = {e.id: e for e in evals}
                card = by_id["card"]
                badge = by_id["badge"]

                # Ground truth target anchor point
                tu, tv = CANONICAL_ANCHORS[tgt_anchor]
                chw, chh = 0.5 * 360.0 * 1.2, 0.5 * 200.0 * 0.8
                rx, ry = rotate_vec2(tu * chw, tv * chh, 33.0)
                exp_anchor_x = 140.0 + rx + 12.0
                exp_anchor_y = -60.0 + ry - 8.0

                # Actual world position of badge's own piv corner
                pu, pv = CANONICAL_ANCHORS[child_piv]
                bhw, bhh = 0.5 * 80.0 * 1.5, 0.5 * 40.0 * 1.25
                bx, by = rotate_vec2(pu * bhw, pv * bhh, -21.0)
                act_corner_x = badge.pos_x + bx
                act_corner_y = badge.pos_y + by

                self.assertAlmostEqual(act_corner_x, exp_anchor_x, places=6)
                self.assertAlmostEqual(act_corner_y, exp_anchor_y, places=6)
                # Ensure no double-pivot shift in rasterizer
                self.assertAlmostEqual(badge.piv_x, 0.0, places=9)
                self.assertAlmostEqual(badge.piv_y, 0.0, places=9)

    def test_canvas_safe_anchors_and_multihop_chain_velocity(self) -> None:
        """Multi-hop chains (#a -> #b at=#a.ne -> #c at=#b.e) & canvas/safe anchors must resolve topologically."""
        src = """
        !canvas 1280x720 @30 bg=#0F172A dur=3s
        !scene main dur=3s
        #corner rect box=(100,60) at=safe.nw piv=nw fill=#38BDF8 z=1
        #a rect pos=(-200,0) box=(200,100) fill=#1E293B z=2
        > #a pos.x [0s..2s] -200 -> 200 ~lin
        #b rect box=(80,40) at=#a.ne piv=sw dx=10 dy=5 fill=#F59E0B z=3
        #c rect box=(40,40) at=#b.e piv=w fill=#10B981 z=4
        """
        prog = parse_kine(src)
        graph = compile_graph(prog)
        _, evals = evaluate_scene_frame(graph, 1.0)
        by_id = {e.id: e for e in evals}

        sl, sb, sr, st = graph.canvas.safe_area()
        corner = by_id["corner"]
        self.assertAlmostEqual(corner.pos_x - 50.0, sl, places=6)
        self.assertAlmostEqual(corner.pos_y + 30.0, st, places=6)

        a, b, c = by_id["a"], by_id["b"], by_id["c"]
        # At t=1.0s, a.pos_x == 0.0, vel_x == 200.0
        self.assertAlmostEqual(a.pos_x, 0.0, places=5)
        self.assertAlmostEqual(b.pos_x - 40.0, a.pos_x + 100.0 + 10.0, places=5)
        self.assertAlmostEqual(b.pos_y - 20.0, a.pos_y + 50.0 + 5.0, places=5)
        self.assertAlmostEqual(c.pos_x - 20.0, b.pos_x + 40.0, places=5)
        self.assertAlmostEqual(b.vel_x, a.vel_x, places=4)
        self.assertAlmostEqual(c.vel_x, a.vel_x, places=4)

    def test_endpoint_connectors_line_rect_path_and_zero_length_guard(self) -> None:
        """from=.. to=.. connectors must compute exact chord length, angle, padding, sag, and guard zero-length."""
        src = """
        !canvas 1280x720 @30 bg=#0F172A dur=2s
        !scene main dur=2s
        #n1 rect pos=(-300,0) box=(100,80) fill=#1E293B z=1
        #n2 rect pos=(300,200) box=(100,80) fill=#1E293B z=1
        #wire_line line from=#n1.e to=#n2.w pad_start=10 pad_end=20 stroke=#38BDF8 width=4 z=2
        #wire_bar rect from=#n1.e to=#n2.w pad_start=10 pad_end=20 h=8 fill=#F59E0B z=2
        #wire_arc path from=#n1.e to=#n2.w sag=60 stroke=#10B981 width=3 z=2
        #degen_line line from=#n1.c to=#n1.c pad_start=50 pad_end=50 stroke=#EF4444 width=2 z=2
        """
        prog = parse_kine(src)
        graph = compile_graph(prog)
        _, evals = evaluate_scene_frame(graph, 0.5)
        by_id = {e.id: e for e in evals}

        # n1.e = (-250, 0), n2.w = (250, 200) -> dx=500, dy=200
        raw_len = math.hypot(500.0, 200.0)
        exp_len = raw_len - 30.0
        exp_ang = math.degrees(math.atan2(200.0, 500.0))

        wl = by_id["wire_line"]
        wb = by_id["wire_bar"]
        wa = by_id["wire_arc"]
        dl = by_id["degen_line"]

        self.assertAlmostEqual(wl.box_w, exp_len, places=5)
        self.assertAlmostEqual(wl.rot_deg, exp_ang, places=5)
        self.assertAlmostEqual(wb.box_w, exp_len, places=5)
        self.assertAlmostEqual(wb.box_h, 8.0, places=5)
        self.assertIn(" Q ", str(wa.props.get("d", "")))
        self.assertTrue(math.isfinite(dl.pos_x) and math.isfinite(dl.pos_y) and math.isfinite(dl.rot_deg))
        self.assertGreater(dl.box_w, 0.0)

    def test_asset_ruler_grid_alpha_bbox_and_cli(self) -> None:
        """kine grid must compute exact alpha bbox + 9 canonical pivots and render full + ROI grids."""
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            img_path = tdp / "sprite.png"
            im = Image.new("RGBA", (400, 300), (0, 0, 0, 0))
            draw = ImageDraw.Draw(im)
            draw.rectangle([100, 50, 299, 199], fill=(56, 189, 248, 255))
            im.save(img_path)

            meta = analyze_asset_alpha_bbox(im)
            self.assertEqual(meta["image_size_px"], [400, 300])
            self.assertEqual(meta["opaque_bbox_px"], [100, 50, 300, 200])
            self.assertEqual(meta["canonical_pivots"]["nw"]["px"], [100.0, 50.0])
            self.assertEqual(meta["canonical_pivots"]["se"]["px"], [300.0, 200.0])
            self.assertEqual(meta["canonical_pivots"]["c"]["px"], [200.0, 125.0])

            out_grid = tdp / "grid.png"
            res = render_asset_ruler_grid(img_path, out_grid, step_px=100, sub_step_px=25, roi=(80, 40, 220, 160))
            self.assertTrue(out_grid.exists())
            self.assertEqual(res["roi_px"], [80, 40, 220, 160])

            out_cli = tdp / "cli_grid.png"
            proc = subprocess.run(
                [sys.executable, "-m", "kine.cli", "grid", str(img_path), "-o", str(out_cli), "--step", "50"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertTrue(out_cli.exists())
            parsed = json.loads(proc.stdout)
            self.assertEqual(parsed["opaque_bbox_px"], [100, 50, 300, 200])

    def test_error_closeup_crop_and_cheatsheet_budget(self) -> None:
        """kine inspect --crop-errors must emit a valid RGB close-up strip, and CHEATSHEET.md must be < 480 tokens."""
        src = """
        !canvas 960x540 @30 bg=#0F172A dur=6s
        !scene s1 dur=3s
        #old_title text pos=(0,40) box=(600,100) txt="OLD TITLE" size=64 fill=#FFFFFF z=2
        !scene s2 dur=3s
        #new_title text pos=(0,40) box=(600,100) txt="NEW TITLE" size=64 fill=#38BDF8 z=3
        """
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            script_path = tdp / "demo.kine"
            crop_path = tdp / "err_crops.png"
            script_path.write_text(src, encoding="utf-8")

            prog = parse_kine(src)
            graph = compile_graph(prog)
            rep = inspect_time_range(graph, t_start=3.0, t_end=5.5, step_sec=0.5)
            out = render_error_closeup_strip(graph, rep, crop_path, scale=0.5)
            self.assertIsNotNone(out)
            self.assertTrue(crop_path.exists())
            with Image.open(crop_path) as cim:
                self.assertEqual(cim.mode, "RGB")
                self.assertGreaterEqual(cim.width, 320)
                self.assertEqual(cim.height, 320)

        cs_path = Path(__file__).resolve().parent.parent / "CHEATSHEET.md"
        self.assertTrue(cs_path.exists())
        text = cs_path.read_text(encoding="utf-8")
        # Conservative BPE estimate (~1.35 tokens/word) must stay well under 480 tokens
        words = len(text.split())
        est_tokens = int(round(words * 1.35))
        self.assertLessEqual(est_tokens, 480, f"CHEATSHEET.md too large: {words} words (~{est_tokens} tokens)")


if __name__ == "__main__":
    unittest.main()
