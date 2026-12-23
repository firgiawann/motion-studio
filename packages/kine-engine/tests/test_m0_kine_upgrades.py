"""M0 Verification Suite: AM Curves, Safe AM Interop (<nullobj>, <embedScene>, Hollowbox), and NumPy Fallback."""
from __future__ import annotations

import math
import unittest
from unittest import mock

import numpy as np

from kine import __version__
from kine.am_interop import (
    AM_EXPERIMENTAL_FEATURES,
    euler_to_quat_am,
    extract_am_preset_bundle,
    import_am_xml_to_kine,
)
from kine.curves import (
    CURVE_PRESETS,
    CurveSpec,
    eval_am_bounce,
    eval_am_cyclic,
    eval_curve,
    speed_graph_to_cubic_bezier,
)
from kine.dag import compile_graph
from kine.dsl import parse_kine
from kine import rasterizer


class TestM0CurvesAndSpeedGraph(unittest.TestCase):
    def test_am_bounce_boundaries_and_rebound(self) -> None:
        j0 = eval_am_bounce(0.0, bounciness=0.65, bounces=3)
        j1 = eval_am_bounce(1.0, bounciness=0.65, bounces=3)
        self.assertAlmostEqual(j0.p, 0.0, places=6)
        self.assertAlmostEqual(j1.p, 1.0, places=6)
        samples = [eval_am_bounce(i / 40.0, bounciness=0.7, bounces=3).p for i in range(41)]
        self.assertTrue(all(math.isfinite(x) for x in samples))
        self.assertGreater(max(samples), 0.95)
        # Rebound means non-monotonic slope (velocity sign changes)
        diffs = [samples[i + 1] - samples[i] for i in range(len(samples) - 1)]
        self.assertTrue(any(d < -1e-4 for d in diffs))

    def test_am_cyclic_oscillates_and_is_finite(self) -> None:
        j0 = eval_am_cyclic(0.0, cycles=2.0, sharpness=0.5, skew=0.0)
        jmid = eval_am_cyclic(0.25, cycles=2.0, sharpness=0.5, skew=0.0)
        j1 = eval_am_cyclic(1.0, cycles=2.0, sharpness=0.5, skew=0.0)
        self.assertTrue(all(math.isfinite(j.p) and math.isfinite(j.v) for j in (j0, jmid, j1)))
        self.assertAlmostEqual(j0.p, 0.0, places=4)
        self.assertAlmostEqual(j1.p, 1.0, places=4)

    def test_speed_graph_to_cubic_bezier_openfish_mapping(self) -> None:
        x1, y1, x2, y2 = speed_graph_to_cubic_bezier(out_influence=80.0, in_influence=60.0)
        self.assertAlmostEqual(x1, 0.40, places=4)
        self.assertAlmostEqual(x2, 0.70, places=4)
        self.assertTrue(0.0 <= x1 <= 1.0 and 0.0 <= x2 <= 1.0)
        spec = CurveSpec("bezier", (x1, y1, x2, y2), "from_speed")
        self.assertAlmostEqual(eval_curve(spec, 0.0).p, 0.0, places=5)
        self.assertAlmostEqual(eval_curve(spec, 1.0).p, 1.0, places=5)

    def test_new_presets_registered_and_evaluable(self) -> None:
        expected = [
            "am_bounce",
            "am_cyclic",
            "apple_settle",
            "sway_out",
            "sway_return",
            "sway_fast",
            "sway_slow",
            "long_tail_settle",
            "fast_settle",
            "stack_exit",
            "stack_up1",
            "stack_up2",
            "am_card_fan",
            "am_hollowbox_turn",
            "am_page_curl",
            "am_pre_cut_whip",
            "am_post_cut_decay",
        ]
        for name in expected:
            self.assertIn(name, CURVE_PRESETS, f"Missing preset: {name}")
            spec = CURVE_PRESETS[name]
            j0 = eval_curve(spec, 0.0)
            jm = eval_curve(spec, 0.5)
            j1 = eval_curve(spec, 1.0)
            self.assertTrue(all(math.isfinite(j.p) for j in (j0, jm, j1)), f"Non-finite eval for {name}")


class TestM0AMInteropSafetyAndExtensions(unittest.TestCase):
    SAMPLE_AM_XML = """<?xml version="1.0" encoding="utf-8"?>
    <scene title="TestRig" width="1080" height="1920" fps="60" totalTime="2000" bgcolor="#ff111827">
      <nullobj id="10" label="CamNull" startTime="0" endTime="2000">
        <transform>
          <location value="540,960,0">
            <kf t="0.0" v="540,960,0" e="cubicBezier(0.42, 0.0, 0.22, 1.0)" />
            <kf t="1.0" v="740,860,0" />
          </location>
          <rotation value="0" />
          <scale value="1,1" />
        </transform>
      </nullobj>
      <embedScene id="20" label="NestedCard" startTime="0" endTime="2000" parent="10">
        <transform>
          <location value="540,960,0" />
          <scale value="1,1" />
          <opacity value="1" />
        </transform>
        <effect id="com.alightcreative.effects.tiles" />
      </embedScene>
      <shape id="30" label="HeroPill" s=".roundrect" startTime="0" endTime="2000">
        <fillColor value="#ff2cd464" />
        <property name="size" type="vec2" value="160,80" />
        <transform>
          <location value="540,960,0" />
        </transform>
      </shape>
    </scene>
    """

    def test_nullobj_and_embedscene_import(self) -> None:
        rep = import_am_xml_to_kine(self.SAMPLE_AM_XML)
        self.assertGreaterEqual(rep.layers_imported, 3)
        self.assertIn("#CamNull null", rep.kine_source)
        self.assertIn("#NestedCard group", rep.kine_source)
        self.assertIn("com.alightcreative.effects.tiles->fx.tiles", rep.effects_mapped)

    def test_euler_to_quat_am_unit_norm_and_experimental_marker(self) -> None:
        self.assertIn("hollowbox_quat", AM_EXPERIMENTAL_FEATURES)
        q = euler_to_quat_am(30.0, -45.0, 15.0)
        norm = math.sqrt(sum(c * c for c in q))
        self.assertAlmostEqual(norm, 1.0, places=6)

    def test_extract_am_preset_bundle(self) -> None:
        bundle = extract_am_preset_bundle(self.SAMPLE_AM_XML)
        self.assertEqual(bundle["meta"]["title"], "TestRig")
        self.assertGreaterEqual(len(bundle["curves"]), 1)
        self.assertGreaterEqual(len(bundle["null_rigs"]), 1)
        self.assertIn("#2CD464", bundle["palette"])
        self.assertIn("fx.tiles", bundle["effects"])

    def test_xxe_and_oversized_xml_rejected(self) -> None:
        xxe = '<?xml version="1.0"?><!DOCTYPE foo [<!ENTITY xxe "boom">]><scene>&xxe;</scene>'
        with self.assertRaises(ValueError):
            import_am_xml_to_kine(xxe)
        huge = "<scene>" + ("a" * (5 * 1024 * 1024 + 16)) + "</scene>"
        with self.assertRaises(ValueError):
            import_am_xml_to_kine(huge)


class TestM0NumpyFallback(unittest.TestCase):
    def test_render_without_simd_shared_library(self) -> None:
        src = """
!canvas 320x180@30 dur=1.0s bg=#0F172A
!scene main dur=1.0s at=0.0s
#box rect pos=(0,0) box=(120,80) r=16 fill=#2CD464
#lbl text text="FALLBACK" size=24 pos=(0,0) fill=#FFFFFF
"""
        graph = compile_graph(parse_kine(src))
        with mock.patch.object(rasterizer, "_C_LIB", None):
            frame = rasterizer.render_frame_rgb8(graph, 0.25)
        self.assertEqual(frame.shape, (180, 320, 3))
        self.assertEqual(frame.dtype, np.uint8)
        self.assertGreater(float(frame.mean()), 10.0)
        self.assertTrue(__version__.startswith("10.3"))


if __name__ == "__main__":
    unittest.main()
