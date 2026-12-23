"""KINE Engine v10.0.0 — Complete AbsentMotion Parity & 3D CPU-SIMD Verification Suite."""

from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import kine
from kine import (
    AMTextTransformSpec,
    BezierNode,
    EditableVectorPath,
    KINE_SPEC,
    __version__,
    _blend_rgba_mode,
    apply_border_and_shadow_pro,
    apply_clipping_mask,
    apply_fx_3d_shape,
    apply_fx_ascii,
    apply_fx_bend,
    apply_fx_blockdissolve,
    apply_fx_boxblur,
    apply_fx_brightnesscontrast,
    apply_fx_brokenglass,
    apply_fx_bumpmap,
    apply_fx_cartoon,
    apply_fx_channelmixer,
    apply_fx_channelremap,
    apply_fx_checker,
    apply_fx_chromakey,
    apply_fx_circularripple,
    apply_fx_clouds,
    apply_fx_colorbalance,
    apply_fx_colorize,
    apply_fx_colortemp,
    apply_fx_contourlines,
    apply_fx_crop,
    apply_fx_curl,
    apply_fx_darkglow,
    apply_fx_differencematte,
    apply_fx_directionalblur,
    apply_fx_dissolve,
    apply_fx_duotone,
    apply_fx_electricedges,
    apply_fx_emboss,
    apply_fx_fadeinout,
    apply_fx_feather,
    apply_fx_findedges,
    apply_fx_flicker,
    apply_fx_fractalwarp,
    apply_fx_fracture3d,
    apply_fx_glitch,
    apply_fx_gradientmap,
    apply_fx_gradientoverlay,
    apply_fx_hextile,
    apply_fx_highlightsshadows,
    apply_fx_hotcolor,
    apply_fx_hsl,
    apply_fx_innerglow,
    apply_fx_innerpinch,
    apply_fx_innershadow,
    apply_fx_invert,
    apply_fx_iridescence,
    apply_fx_kaleidoscope,
    apply_fx_lensblur,
    apply_fx_lensflare,
    apply_fx_levels,
    apply_fx_lightglow,
    apply_fx_lightning,
    apply_fx_linearstreaks,
    apply_fx_lumakey,
    apply_fx_mattechoker,
    apply_fx_mattefringe,
    apply_fx_mirror,
    apply_fx_mosaic,
    apply_fx_outline,
    apply_fx_pagecurl,
    apply_fx_pixelate,
    apply_fx_pixelsort,
    apply_fx_polarcoords,
    apply_fx_polardisplace,
    apply_fx_posterize,
    apply_fx_pulseopacity,
    apply_fx_radialrays,
    apply_fx_rasterextrude,
    apply_fx_ripple,
    apply_fx_roughenedges,
    apply_fx_scanlines,
    apply_fx_scatter3d,
    apply_fx_sharpen,
    apply_fx_solarize,
    apply_fx_solidmatte,
    apply_fx_starfield,
    apply_fx_stripes,
    apply_fx_swirl,
    apply_fx_threshold,
    apply_fx_unsharpmask,
    apply_fx_videofeedback,
    apply_fx_viewer360,
    apply_fx_voronoi,
    apply_fx_vortexblur,
    apply_group_mask,
    compile_graph,
    compute_repeat_along_path,
    compute_scatter_repeat,
    convert_shape_to_vector,
    eval_am_text_transform,
    format_timecode,
    parse_kine,
    render_frame_linear,
)


def _make_test_rgba(h: int = 64, w: int = 64) -> np.ndarray:
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    xn = xx / max(1.0, w - 1.0)
    yn = yy / max(1.0, h - 1.0)
    rgba = np.zeros((h, w, 4), dtype=np.float32)
    dist = np.hypot(xn - 0.5, yn - 0.5)
    alpha = np.clip(1.0 - (dist - 0.32) * 14.0, 0.0, 1.0)
    rgba[..., 0] = (0.15 + 0.80 * xn) * alpha
    rgba[..., 1] = (0.20 + 0.70 * yn) * alpha
    rgba[..., 2] = (0.85 - 0.55 * xn * yn) * alpha
    rgba[..., 3] = alpha
    return rgba


class TestKineV100CompletePort(unittest.TestCase):
    def test_01_version_and_spec(self):
        self.assertTrue(__version__.startswith("10."))
        self.assertEqual(KINE_SPEC, "KINE-SSA-v10.0")

    def test_02_all_29_blend_modes(self):
        base = _make_test_rgba(48, 48)
        top = np.flip(base, axis=1).copy()
        top[..., 0] *= 0.9
        top[..., 2] = np.clip(top[..., 2] * 1.1, 0.0, top[..., 3])
        modes = [
            "normal", "add", "multiply", "screen", "overlay",
            "darken", "darker_color", "linear_burn", "color_burn",
            "lighten", "lighter_color", "linear_dodge", "color_dodge",
            "hard_light", "soft_light", "soft_overlay", "vivid_light",
            "linear_light", "pin_light", "difference", "exclusion",
            "subtract", "divide", "hue", "saturation", "color",
            "luminosity", "mask", "mask_inv", "clipping_mask",
            "luma_mask", "luma_mask_inv", "exclude_mask",
        ]
        for mode in modes:
            fb = base.copy()
            _blend_rgba_mode(fb, top, mode=mode, opacity=0.85)
            self.assertEqual(fb.shape, base.shape)
            self.assertTrue(np.all(np.isfinite(fb)), f"Non-finite output in blend mode {mode}")
            self.assertGreaterEqual(float(fb[..., 3].min()), -1e-5, f"Negative alpha in {mode}")
            self.assertLessEqual(float(fb[..., 3].max()), 1.0 + 1e-5, f"Alpha > 1 in {mode}")

        # Verify divide-by-zero safety explicitly
        zero_layer = np.zeros_like(base)
        zero_layer[..., 3] = 1.0
        fb_div = base.copy()
        _blend_rgba_mode(fb_div, zero_layer, mode="divide", opacity=1.0)
        self.assertTrue(np.all(np.isfinite(fb_div)))

        # Verify clipping_mask preserves destination alpha exactly
        fb_clip = base.copy()
        _blend_rgba_mode(fb_clip, top, mode="clipping_mask", opacity=1.0)
        self.assertTrue(np.allclose(fb_clip[..., 3], base[..., 3], atol=1e-4))

    def test_03_all_21_3d_effects_cpu_simd(self):
        src = _make_test_rgba(64, 64)
        shapes_16 = [
            "box3d", "cube3d", "hollowbox3d", "cylinder3d",
            "ellipsoid3d", "spherize3d", "torus3d", "pyramid3d",
            "octahedron3d", "heart3d", "hexprism3d", "starprism3d",
            "starpolyhedron3d", "cross3d", "ring3d", "tunnel3d",
        ]
        for sh in shapes_16:
            out = apply_fx_3d_shape(src, shape=sh, rot_x=20.0, rot_y=35.0, rot_z=10.0)
            self.assertEqual(out.shape, src.shape)
            self.assertTrue(np.all(np.isfinite(out)), f"Non-finite output in 3D shape {sh}")
            self.assertGreater(float(out[..., 3].max()), 0.1, f"Empty render for 3D shape {sh}")

        # Remaining 3D effects
        for name, fn in [
            ("fracture3d", lambda x: apply_fx_fracture3d(x, progress=0.4, cols=4, rows=4)),
            ("scatter3d", lambda x: apply_fx_scatter3d(x, amount=0.5, cols=4, rows=4)),
            ("pagecurl", lambda x: apply_fx_pagecurl(x, progress=0.4)),
            ("rasterextrude", lambda x: apply_fx_rasterextrude(x, depth_px=12.0)),
        ]:
            out = fn(src)
            self.assertEqual(out.shape, src.shape)
            self.assertTrue(np.all(np.isfinite(out)), f"Non-finite in {name}")
            self.assertGreater(float(out[..., 3].max()), 0.1, f"Empty render in {name}")

    def test_04_masking_keying_and_border_shadow_pro(self):
        src = _make_test_rgba(64, 64)
        mask = np.flip(src, axis=0).copy()
        for gm in ("mask", "exclude", "luma", "luma_inv"):
            out = apply_group_mask(src, mask, mode=gm)
            self.assertTrue(np.all(np.isfinite(out)))
        self.assertTrue(np.all(np.isfinite(apply_clipping_mask(src, mask))))

        for name, out in [
            ("chromakey", apply_fx_chromakey(src, key_color_lin=(0.2, 0.8, 0.2))),
            ("lumakey", apply_fx_lumakey(src, low=0.2, high=0.8)),
            ("differencematte", apply_fx_differencematte(src, (0.2, 0.3, 0.4))),
            ("mattechoker", apply_fx_mattechoker(src, choke=0.3, feather_px=2.0)),
            ("mattefringe", apply_fx_mattefringe(src, shrink_px=2)),
            ("solidmatte", apply_fx_solidmatte(src, color_lin=(1.0, 0.4, 0.2))),
            ("crop", apply_fx_crop(src, left=0.1, right=0.1, top=0.1, bottom=0.1, feather=0.05)),
        ]:
            self.assertEqual(out.shape, src.shape)
            self.assertTrue(np.all(np.isfinite(out)), f"Non-finite in {name}")

        bs = apply_border_and_shadow_pro(
            src,
            borders=[
                {"width_px": 3, "color_lin": (1.0, 0.8, 0.2), "grad_to_lin": (0.2, 0.7, 1.0), "angle_deg": 45.0, "align": "outer"},
                {"width_px": 2, "color_lin": (1.0, 1.0, 1.0), "align": "inner"},
            ],
            shadow_dx=4.0, shadow_dy=5.0, shadow_sigma=4.0, shadow_spread=2.0, shadow_opacity=0.6,
            inner_shadow_dx=2.0, inner_shadow_dy=2.0, inner_shadow_sigma=3.0, inner_shadow_opacity=0.4,
            inner_glow_sigma=4.0, inner_glow_strength=0.5,
        )
        self.assertEqual(bs.shape, src.shape)
        self.assertTrue(np.all(np.isfinite(bs)))
        self.assertGreater(float(bs[..., 3].sum()), float(src[..., 3].sum()))

    def test_05_text_transform_and_timecode(self):
        for comp in ("letter", "word", "line"):
            spec = AMTextTransformSpec(
                component=comp,
                anchor="letter",
                start=0.0,
                end=1.0,
                phase=0.1,
                overlap=0.5,
                shape="smooth",
                ease_in=0.4,
                ease_out=-0.3,
                random_order=(comp == "letter"),
                seed=77,
                offset_x=15.0,
                offset_y=-25.0,
                angle_deg=18.0,
                scale=1.35,
                alpha=0.2,
                fill_rgb=(0.2, 0.8, 1.0),
                stroke_rgb=(1.0, 0.3, 0.5),
            )
            states = eval_am_text_transform("HELLO WORLD\nKINE V10", spec)
            self.assertGreater(len(states), 1)
            for st in states:
                self.assertTrue(0.0 <= st.weight <= 1.0)
                self.assertTrue(0.0 <= st.alpha <= 1.0)
                self.assertTrue(math.isfinite(st.dx) and math.isfinite(st.dy) and math.isfinite(st.scale))

        self.assertEqual(format_timecode(3661.5, fps=30.0, fmt="smpte"), "01:01:01:15")
        self.assertEqual(format_timecode(65.25, fmt="ms"), "01:05.250")
        self.assertEqual(format_timecode(10.0, countdown_from=15.0, fmt="hms"), "00:00:05")
        self.assertEqual(format_timecode(float("nan"), fmt="smpte"), "00:00:00:00")

    def test_06_all_19_shapes_and_convert_to_vector_de_casteljau(self):
        all_shapes = [
            "rect", "roundrect", "ellipse", "circle", "polygon", "triangle",
            "penta", "quad", "star", "arrow", "callout", "plus", "cross",
            "pie", "ring", "arc", "moon", "teardrop", "capsule",
            "multifoil", "stamp", "wideline", "heart", "line",
        ]
        for sh in all_shapes:
            vp = convert_shape_to_vector(sh, 200.0, 160.0)
            pts = vp.flatten(steps_per_seg=8)
            self.assertGreaterEqual(len(pts), 2, f"Too few points for {sh}")
            self.assertTrue(np.all(np.isfinite(pts)), f"Non-finite points for {sh}")
            svg_d = vp.to_svg_d()
            self.assertTrue(svg_d.startswith("M "), f"Invalid SVG d for {sh}")

        # Exact de Casteljau mathematical invariance test on curved ellipse
        vp = convert_shape_to_vector("ellipse", 200.0, 120.0)
        # Sample segment 0 before subdivision at u = 0.25 and u = 0.75
        p_25_before = vp.eval_segment(0, 0.25)
        p_75_before = vp.eval_segment(0, 0.75)
        p_40_before = vp.eval_segment(0, 0.40)

        ins_idx = vp.insert_node(0, 0.40)
        self.assertEqual(ins_idx, 1)
        # Inserted node MUST lie exactly on curve at t=0.40
        self.assertAlmostEqual(vp.nodes[1].x, p_40_before[0], places=11)
        self.assertAlmostEqual(vp.nodes[1].y, p_40_before[1], places=11)
        # First sub-segment at u = 0.25 / 0.40 = 0.625 must equal p_25_before
        p_25_after = vp.eval_segment(0, 0.25 / 0.40)
        self.assertAlmostEqual(p_25_after[0], p_25_before[0], places=11)
        self.assertAlmostEqual(p_25_after[1], p_25_before[1], places=11)
        # Second sub-segment at u = (0.75 - 0.40) / 0.60 must equal p_75_before
        p_75_after = vp.eval_segment(1, (0.75 - 0.40) / 0.60)
        self.assertAlmostEqual(p_75_after[0], p_75_before[0], places=11)
        self.assertAlmostEqual(p_75_after[1], p_75_before[1], places=11)

        # Node edit, symmetric handle constraint, delete, and morph interpolation
        vp.move_node(1, 50.0, -40.0)
        vp.set_handle(1, "out", 20.0, 10.0, node_type="symmetric")
        self.assertAlmostEqual(vp.nodes[1].in_dx, -20.0, places=9)
        self.assertAlmostEqual(vp.nodes[1].in_dy, -10.0, places=9)
        vp_star = convert_shape_to_vector("star", 200.0, 200.0)
        vp_mid = vp.interpolate(vp_star, 0.5)
        self.assertEqual(len(vp_mid.nodes), max(len(vp.nodes), len(vp_star.nodes)))
        vp.delete_node(1)
        self.assertEqual(len(vp.nodes), 4)

    def test_07_all_color_distort_and_extra_fx(self):
        src = _make_test_rgba(48, 48)
        fx_calls = [
            # 20 Color & Light
            ("levels", lambda x: apply_fx_levels(x, 0.05, 0.95, 1.2)),
            ("hsl", lambda x: apply_fx_hsl(x, 30.0, 0.2, 0.05)),
            ("colorbalance", lambda x: apply_fx_colorbalance(x, (0.1, 0, -0.1), (0, 0.05, 0), (0.1, 0.05, 0))),
            ("colortemp", lambda x: apply_fx_colortemp(x, 0.3, -0.1)),
            ("duotone", lambda x: apply_fx_duotone(x)),
            ("gradientmap", lambda x: apply_fx_gradientmap(x)),
            ("gradientoverlay", lambda x: apply_fx_gradientoverlay(x)),
            ("highlightsshadows", lambda x: apply_fx_highlightsshadows(x, 0.2, -0.2)),
            ("channelmixer", lambda x: apply_fx_channelmixer(x)),
            ("invert", lambda x: apply_fx_invert(x)),
            ("colorize", lambda x: apply_fx_colorize(x)),
            ("hotcolor", lambda x: apply_fx_hotcolor(x)),
            ("posterize", lambda x: apply_fx_posterize(x, 5)),
            ("solarize", lambda x: apply_fx_solarize(x, 0.5)),
            ("threshold", lambda x: apply_fx_threshold(x, 0.5)),
            ("brightnesscontrast", lambda x: apply_fx_brightnesscontrast(x, 0.1, 0.2)),
            ("bumpmap", lambda x: apply_fx_bumpmap(x, 2.0)),
            ("darkglow", lambda x: apply_fx_darkglow(x, 4.0, 0.5)),
            ("lightglow", lambda x: apply_fx_lightglow(x, 0.4, 4.0, 0.8)),
            ("channelremap", lambda x: apply_fx_channelremap(x, "b", "r", "g", "a")),
            # 17 Distortion & Warp
            ("fractalwarp", lambda x: apply_fx_fractalwarp(x, 8.0, 3.0)),
            ("kaleidoscope", lambda x: apply_fx_kaleidoscope(x, 6)),
            ("polarcoords", lambda x: apply_fx_polarcoords(x, 1.0, False)),
            ("ripple", lambda x: apply_fx_ripple(x, 6.0, 6.0)),
            ("circularripple", lambda x: apply_fx_circularripple(x, 6.0, 6.0)),
            ("bend", lambda x: apply_fx_bend(x, 25.0)),
            ("swirl", lambda x: apply_fx_swirl(x, 1.5)),
            ("curl", lambda x: apply_fx_curl(x, 6.0)),
            ("mirror", lambda x: apply_fx_mirror(x, 0.0, 0.0)),
            ("pixelate", lambda x: apply_fx_pixelate(x, 6)),
            ("pixelsort", lambda x: apply_fx_pixelsort(x, 0.3)),
            ("glitch", lambda x: apply_fx_glitch(x, 0.5)),
            ("brokenglass", lambda x: apply_fx_brokenglass(x, 10, 6.0)),
            ("hextile", lambda x: apply_fx_hextile(x, 12.0)),
            ("viewer360", lambda x: apply_fx_viewer360(x, 25.0, 10.0)),
            ("polardisplace", lambda x: apply_fx_polardisplace(x, 6.0, 8.0)),
            ("innerpinch", lambda x: apply_fx_innerpinch(x, 0.4)),
            # 8 Blur + 10 Drawing/Edge + 10 Procedural + 6 Opacity + VideoFeedback
            ("boxblur", lambda x: apply_fx_boxblur(x, 3)),
            ("lensblur", lambda x: apply_fx_lensblur(x, 3)),
            ("directionalblur", lambda x: apply_fx_directionalblur(x, 8.0, 30.0)),
            ("sharpen", lambda x: apply_fx_sharpen(x, 0.8)),
            ("unsharpmask", lambda x: apply_fx_unsharpmask(x, 1.5, 1.0)),
            ("mosaic", lambda x: apply_fx_mosaic(x, 6)),
            ("vortexblur", lambda x: apply_fx_vortexblur(x, 10.0, 7)),
            ("linearstreaks", lambda x: apply_fx_linearstreaks(x, 10.0, 0.0, 0.4)),
            ("innerglow", lambda x: apply_fx_innerglow(x, radius_px=4.0)),
            ("innershadow", lambda x: apply_fx_innershadow(x, blur_px=4.0)),
            ("outline", lambda x: apply_fx_outline(x, width_px=2)),
            ("findedges", lambda x: apply_fx_findedges(x)),
            ("emboss", lambda x: apply_fx_emboss(x)),
            ("electricedges", lambda x: apply_fx_electricedges(x)),
            ("roughenedges", lambda x: apply_fx_roughenedges(x, 3.0)),
            ("cartoon", lambda x: apply_fx_cartoon(x, 5)),
            ("contourlines", lambda x: apply_fx_contourlines(x, 6)),
            ("ascii", lambda x: apply_fx_ascii(x, 6)),
            ("clouds", lambda x: apply_fx_clouds(x)),
            ("voronoi", lambda x: apply_fx_voronoi(x, 10)),
            ("lightning", lambda x: apply_fx_lightning(x)),
            ("lensflare", lambda x: apply_fx_lensflare(x)),
            ("radialrays", lambda x: apply_fx_radialrays(x)),
            ("starfield", lambda x: apply_fx_starfield(x, 0.01)),
            ("scanlines", lambda x: apply_fx_scanlines(x)),
            ("stripes", lambda x: apply_fx_stripes(x)),
            ("checker", lambda x: apply_fx_checker(x)),
            ("iridescence", lambda x: apply_fx_iridescence(x)),
            ("blockdissolve", lambda x: apply_fx_blockdissolve(x, 0.4)),
            ("dissolve", lambda x: apply_fx_dissolve(x, 0.3)),
            ("feather", lambda x: apply_fx_feather(x, 10.0)),
            ("flicker", lambda x: apply_fx_flicker(x, 0.25)),
            ("pulseopacity", lambda x: apply_fx_pulseopacity(x, 0.5)),
            ("fadeinout", lambda x: apply_fx_fadeinout(x, 0.25, 2.0, 0.5, 0.5)),
            ("videofeedback", lambda x: apply_fx_videofeedback(x, 3)),
        ]
        for name, fn in fx_calls:
            out = fn(src)
            self.assertEqual(out.shape, src.shape, f"Shape mismatch in {name}")
            self.assertTrue(np.all(np.isfinite(out)), f"NaN/Inf detected in {name}")

        # Repeat helpers
        pts = [(0.0, 0.0), (100.0, 0.0), (100.0, 100.0)]
        rep_p = compute_repeat_along_path(pts, count=6)
        self.assertEqual(len(rep_p), 6)
        rep_s = compute_scatter_repeat(count=8, radius=180.0, seed=3)
        self.assertEqual(len(rep_s), 8)

    def test_08_end_to_end_kine_dsl_v10_render(self):
        script = """
!canvas 320x180@30 dur=1.0s bg=#0f172a
!scene s1 dur=1.0s at=0.0s
#badge multifoil pos=(-220,0) box=(220,220) lobes=6 fill=#38bdf8 stroke=#ffffff stroke_w=4
#st stamp pos=(0,0) box=(200,160) fill=#f43f5e
#wl wideline pos=(220,0) box=(200,60) fill=#a855f7
#fx3d fx.torus3d rx=25 ry=35 depth=0.55
#fxcol fx.duotone dark=#0f172a light=#38bdf8 mix=0.35
"""
        prog = parse_kine(script)
        graph = compile_graph(prog)
        fb = render_frame_linear(graph, 0.5)
        self.assertEqual(fb.shape, (180, 320, 4))
        self.assertTrue(np.all(np.isfinite(fb)))
        self.assertGreater(float(fb[..., :3].max()), 0.15)


    def test_09_native_img_cache_byte_cap_anti_oom(self):
        import tempfile
        from PIL import Image
        import kine.rasterizer as r

        r._clear_native_img_cache()
        with tempfile.TemporaryDirectory() as td:
            img_p = Path(td) / "zoom_test.png"
            Image.new("RGBA", (512, 512), (40, 180, 240, 255)).save(img_p)
            # Simulate 45 consecutive zoom frames (unique dimensions every frame)
            for i in range(45):
                w = 600 + i * 18
                h = 400 + i * 12
                arr = r._load_native_img_sprite_linear(img_p, w, h)
                self.assertEqual(arr.shape, (h, w, 4))
                self.assertLessEqual(r._NATIVE_IMG_CACHE_BYTES, r._NATIVE_IMG_CACHE_MAX_BYTES)
                self.assertLessEqual(len(r._NATIVE_IMG_CACHE), r._NATIVE_IMG_CACHE_MAX_ITEMS)
            # Oversized transient zoom frame (>32 MB: 2400x1600x16B = 61.4 MB) must bypass cache
            bytes_before = r._NATIVE_IMG_CACHE_BYTES
            big = r._load_native_img_sprite_linear(img_p, 2400, 1600)
            self.assertEqual(big.shape, (1600, 2400, 4))
            self.assertEqual(r._NATIVE_IMG_CACHE_BYTES, bytes_before)
        r._clear_native_img_cache()


if __name__ == "__main__":
    unittest.main()
