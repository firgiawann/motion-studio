"""KINE Engine v10.3.2 Field-Tested Regression Suite:
1. UTF-8 string parsing without Latin-1 mojibake (dsl.py)
2. Parented text over colored bubble passes APCA contrast without false positive (qa_engine.py)
3. cam3d fixed=true background (z < 0) stays behind Z < 0 objects, HUD (z >= 0) stays in front (rasterizer.py)
4. Container clip=true clips oversized child inside parent rounded card
5. Native ~am_bounce, ~am_cyclic, and ~app_switch curves in .kine DSL
"""
from __future__ import annotations

import unittest

import numpy as np

from kine import __version__
from kine.dag import compile_graph
from kine.dsl import parse_kine
from kine.qa_engine import verify_program
from kine.rasterizer import render_frame_rgb8


class TestV1032FieldFixes(unittest.TestCase):
    def test_utf8_symbols_no_mojibake(self) -> None:
        src = """
!canvas 480x240@30 dur=1.0s bg=#0F172A
!scene main dur=1.0s at=0.0s
#t1 text txt="Polaroid · ♥ ↑ ✓\\nLine 2" size=96 pos=(0,0) fill=#FFFFFF
"""
        prog = parse_kine(src)
        txt = prog.entities["t1"].props["txt"]
        self.assertEqual(txt, "Polaroid · ♥ ↑ ✓\nLine 2")
        self.assertNotIn("â", txt)
        frame = render_frame_rgb8(compile_graph(prog), 0.1)
        self.assertEqual(frame.shape, (240, 480, 3))
        self.assertGreater(float(frame.max()), 150.0)

    def test_parented_white_text_in_colored_bubble_no_false_apca(self) -> None:
        src = """
!canvas 720x960@30 dur=1.0s bg=#FCF7F4
!scene main dur=1.0s at=0.0s
#bubble rect pos=(0,0) box=(380,96) r=28 fill=#007AFF
#msg text txt="On my way!" size=34 pos=(0,0) fill=#FFFFFF parent=#bubble
"""
        prog = parse_kine(src)
        graph = compile_graph(prog)
        rep = verify_program(graph)
        apca_errs = [v for v in rep.get("violations", []) if v.get("code") == "ERR_LOW_APCA_CONTRAST"]
        self.assertEqual(apca_errs, [], f"Unexpected false-positive APCA error: {apca_errs}")

    def test_cam3d_fixed_background_and_hud_z_ordering(self) -> None:
        src = """
!canvas 400x400@30 dur=1.0s bg=#000000
!scene main dur=1.0s at=0.0s
#cam cam3d pos=(0,0,1000) fov=45
#bg rect pos=(0,0) box=(1200,1200) fill=#102040 fixed=true z=-100
#card rect pos=(0,0,-120) box=(360,360) fill=#2CD464
#hud rect pos=(0,0) box=(100,100) fill=#FF3355 fixed=true z=100
"""
        graph = compile_graph(parse_kine(src))
        frame = render_frame_rgb8(graph, 0.2)
        # Center pixel must be HUD red (#FF3355)
        center = frame[200, 200]
        self.assertGreater(int(center[0]), 200)
        self.assertLess(int(center[1]), 90)
        # Mid-ring pixel (around offset 60px from center) must be 3D green card (#2CD464), NOT occluded by #bg!
        mid = frame[200, 255]
        self.assertGreater(int(mid[1]), 160, f"3D Z<0 card occluded by fixed bg! pixel={mid}")
        # Outer corner must be fixed background (#102040)
        corner = frame[10, 10]
        self.assertGreater(int(corner[2]), 40)
        self.assertLess(int(corner[1]), 60)

    def test_container_clip_true_clips_oversized_child(self) -> None:
        src = """
!canvas 400x400@30 dur=1.0s bg=#0B0F19
!scene main dur=1.0s at=0.0s
#card rect pos=(0,0) box=(300,300) r=24 fill=#1E293B clip=true
#carousel rect pos=(0,0) box=(900,120) fill=#2CD464 parent=#card
"""
        graph = compile_graph(parse_kine(src))
        frame = render_frame_rgb8(graph, 0.1)
        # Inside card: green carousel visible
        self.assertGreater(int(frame[200, 200][1]), 150)
        # Far outside card horizontally (x=25, y=200): MUST stay dark canvas, NOT green overflow!
        outside = frame[200, 25]
        self.assertLess(int(outside[1]), 40, f"Child overflowed clip=true parent! pixel={outside}")

    def test_dsl_native_am_bounce_cyclic_and_app_switch_curves(self) -> None:
        src = """
!canvas 320x240@30 dur=2.0s bg=#0F172A
!scene main dur=2.0s at=0.0s
#a rect pos=(-100,0) box=(60,60) fill=#38BDF8
#b rect pos=(0,0) box=(60,60) fill=#2CD464
#c rect pos=(100,0) box=(60,60) fill=#F59E0B
> #a pos.y [0.0s..1.0s] -100 -> 100 ~am_bounce
> #b pos.y [0.0s..1.0s] -100 -> 100 ~am_cyclic
> #c pos.y [0.0s..1.0s] -100 -> 100 ~app_switch
"""
        graph = compile_graph(parse_kine(src))
        frame = render_frame_rgb8(graph, 0.5)
        self.assertEqual(frame.shape, (240, 320, 3))
        self.assertEqual(__version__, "10.3.2")


if __name__ == "__main__":
    unittest.main()
