"""Tests for KINE v5 HTML/CSS Static Element Engine + Bug Fixes (scene bg & visible=false)."""

import unittest
import numpy as np

from kine.dag import compile_graph
from kine.dsl import KineSyntaxError, parse_kine
from kine.html_elements import clear_html_sprite_cache
from kine.rasterizer import render_frame_rgb8


class TestKineV5HtmlElements(unittest.TestCase):
    def test_html_template_and_kine_motion(self):
        clear_html_sprite_cache()
        src = """
!canvas 640x360@30 dur=1.0s bg=#FFFFFF

!html_css
.pill {
  width: 100%;
  height: 100%;
  border-radius: 36px;
  background: linear-gradient(135deg, #2563EB, #7C3AED);
  color: #FFFFFF;
  font-family: sans-serif;
  font-size: 36px;
  font-weight: 700;
  display: flex;
  align-items: center;
  justify-content: center;
}
!endhtml_css

!html badge_tpl
<div class="pill">{{txt}}</div>
!endhtml

~punch longtail(0.90, 0.14)

!scene s1 dur=1.0s bg=#000000
#rig null pos=(0,0)
#card html template=#badge_tpl txt="KINE v5" parent=#rig pos=(0,0) box=(360,120) pad=16 scale=1.0 opacity=1.0
> #rig pos.y [0.0s..0.5s] -200 -> 0 ~punch
> #card rot [0.0s..0.5s] -12 -> 0 ~punch
> #card reveal [0.0s..0.5s] 0.2 -> 1.0 ~punch
"""
        prog = parse_kine(src)
        self.assertIn("badge_tpl", prog.html_templates)
        self.assertIn(".pill", prog.html_css)

        graph = compile_graph(prog)
        img0 = render_frame_rgb8(graph, 0.0)
        self.assertEqual(img0.shape, (360, 640, 3))
        self.assertEqual((int(img0[4, 4, 0]), int(img0[4, 4, 1]), int(img0[4, 4, 2])), (0, 0, 0))

        img_mid = render_frame_rgb8(graph, 0.6)
        center_patch = img_mid[150:210, 260:380]
        self.assertGreater(float(np.mean(center_patch[..., 2])), 80.0)
        self.assertEqual((int(img_mid[4, 4, 0]), int(img_mid[4, 4, 2])), (0, 0))

    def test_html_duplicate_template_raises_ssa_error(self):
        src = """
!canvas 320x180@30 dur=1.0s
!html dup
<div>A</div>
!endhtml
!html dup
<div>B</div>
!endhtml
"""
        with self.assertRaises(KineSyntaxError):
            parse_kine(src)

    def test_visible_false_hides_entity(self):
        src = """
!canvas 320x180@30 dur=1.0s bg=#000000
!scene s1 dur=1.0s bg=#000000
#hidden_box rect pos=(0,0) box=(200,200) fill=#FF0000 visible=false
"""
        prog = parse_kine(src)
        graph = compile_graph(prog)
        img = render_frame_rgb8(graph, 0.5)
        self.assertEqual(int(np.max(img)), 0)


if __name__ == "__main__":
    unittest.main()
