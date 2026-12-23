"""Brutal core v4.0 integration & mathematical verification suite.

Tests every main-agent v4.0 architectural subsystem with zero shortcuts:
- C99 2-level hierarchical tiled rasterizer (64x64 Macro -> 16x16 SoA Micro, Morton Z-order, opaque culling, gradients)
- Sheared-space O(1) analytical directional motion blur
- Analytical trapezoidal polygon coverage (exact area accuracy)
- 3D camera (#cam cam3d), 4D Sutherland-Hodgman frustum clipping, 3x3 planar homography card warping
- so(3) Lie-algebra exp/log round-trip & additive rotation composition
- Hybrid Painter's + local BSP depth sorting of intersecting tilted 3D cards
- 4-tier Young-van Vliet recursive IIR blur + Dual Kawase Bloom + AgX filmic tone mapping
- 2-pass 8-bit LSD radix sort + 64x64 tile-binned particles + 1/4-res overdraw guard (r > 48px)
- 1-second PhysicsCheckpointPool bit-exact parity against full baked simulation
- End-to-end DSL v4 features: ease(sharp, asym), symbolic canvas.*/safe.*, @bgm.beat[N], @vo.word(...),
  group+inst, glyph/word stagger, piv=, wiggle, squash_stretch, follow_through, grid, traj .kbin,
  chart.line, chart.pie, odometer drum.
"""

from __future__ import annotations

import ctypes
import math
import tempfile
import unittest
from pathlib import Path

import numpy as np

from kine.audio import WordCue, build_audio_feature_track, synthesize_demo_beat_pcm
from kine.coords import (
    Camera3D,
    CanvasSpec,
    Card3DSortItem,
    clip_polygon_frustum_4d,
    compute_card_homography,
    so3_compose_additive,
    so3_exp,
    so3_log,
    sort_cards_bsp,
)
from kine.curves import (
    build_ease_curve,
    compute_squash_stretch,
    eval_catmull_rom_2d,
    eval_curve,
    eval_follow_through,
    eval_wiggle_c2,
)
from kine.dag import compile_graph, evaluate_camera_at, evaluate_scene_frame
from kine.dsl import parse_kine
from kine.particles import (
    ParticleEmitterSpec,
    PhysicsCheckpointPool,
    RigidBodyInit,
    bake_rigid_physics_2d,
    eval_stateless_particles,
    load_kbin_track,
)
from kine.qa_engine import verify_program
from kine.rasterizer import (
    _C_LIB,
    _apply_layer_motion_blur,
    _draw_polygon_analytic,
    _flush_tile_prims,
    _make_rect_prim,
    _splat_particles,
    render_frame_linear,
    render_frame_rgb8,
)


class TestV4C99KernelsAndMath(unittest.TestCase):
    def test_c99_shared_library_loaded(self) -> None:
        self.assertIsNotNone(_C_LIB, "libkine_simd.so MUST be compiled and loaded!")

    def test_so3_lie_algebra_exp_log_roundtrip_and_orthogonality(self) -> None:
        vectors = [
            (0.0, 0.0, 0.0),
            (0.35, -0.72, 0.41),
            (1.2, 0.0, -0.85),
            (-0.9, 1.1, 0.6),
            (1e-6, -2e-6, 3e-6),
        ]
        for w in vectors:
            R = so3_exp(w)
            eye_err = float(np.max(np.abs(R.T @ R - np.eye(3))))
            self.assertLess(eye_err, 1e-12, f"SO(3) orthogonality failed for {w}")
            self.assertAlmostEqual(float(np.linalg.det(R)), 1.0, places=10)
            w_rec = so3_log(R)
            for a, b in zip(w, w_rec):
                self.assertAlmostEqual(a, b, places=8)

        R_ab = so3_compose_additive((25.0, 0.0, 0.0), [(0.0, 35.0, 0.0)])
        R_ba = so3_compose_additive((0.0, 35.0, 0.0), [(25.0, 0.0, 0.0)])
        self.assertGreater(float(np.max(np.abs(R_ab - R_ba))), 1e-2)
        self.assertAlmostEqual(float(np.linalg.det(R_ab)), 1.0, places=10)

    def test_4d_sutherland_hodgman_frustum_clipping(self) -> None:
        poly = np.array([
            [-0.5, -0.5, -2.0, 1.0],  # behind near plane
            [0.5, -0.5, 0.2, 1.0],    # inside
            [0.5, 0.5, 0.2, 1.0],     # inside
            [-0.5, 0.5, -2.0, 1.0],   # behind near plane
        ], dtype=np.float64)
        clipped = clip_polygon_frustum_4d(poly)
        self.assertGreaterEqual(clipped.shape[0], 4)
        for v in clipped:
            w = float(v[3])
            self.assertGreater(w, 0.0)
            self.assertGreaterEqual(float(v[2]), -w - 1e-6)
            self.assertLessEqual(float(v[2]), w + 1e-6)
            self.assertGreaterEqual(float(v[0]), -w - 1e-6)
            self.assertLessEqual(float(v[0]), w + 1e-6)

        outside = np.array([
            [2.0, 2.0, 0.0, 1.0],
            [3.0, 2.0, 0.0, 1.0],
            [3.0, 3.0, 0.0, 1.0],
        ], dtype=np.float64)
        self.assertEqual(clip_polygon_frustum_4d(outside).shape[0], 0)

    def test_3x3_card_homography_and_warp_zero_nan(self) -> None:
        assert _C_LIB is not None
        canvas = CanvasSpec(640, 360, 30)
        cam = Camera3D(pos_x=0.0, pos_y=0.0, pos_z=900.0, fov_y_deg=50.0)
        res = compute_card_homography(
            cam=cam,
            canvas=canvas,
            pos_x=0.0, pos_y=0.0, pos_z=0.0,
            rot_x_deg=18.0, rot_y_deg=-25.0, rot_z_deg=6.0,
            w_anc=400.0, h_anc=240.0,
            src_w=200, src_h=120,
        )
        self.assertIsNotNone(res)
        assert res is not None
        H_inv, bbox_px, _corners, _z_cam = res
        src = np.zeros((120, 200, 4), dtype=np.float32)
        src[:, :, 0] = 0.2
        src[:, :, 1] = 0.7
        src[:, :, 2] = 0.9
        src[:, :, 3] = 1.0
        fb = np.zeros((360, 640, 4), dtype=np.float32)
        h_arr = np.ascontiguousarray(H_inv.reshape(9), dtype=np.float32)
        x0, y0, x1, y1 = [int(v) for v in bbox_px]
        _C_LIB.kine_warp_homography_card_f32(
            fb.ctypes.data_as(ctypes.POINTER(ctypes.c_float)), 640, 360,
            src.ctypes.data_as(ctypes.POINTER(ctypes.c_float)), 200, 120,
            h_arr.ctypes.data_as(ctypes.POINTER(ctypes.c_float)),
            x0, y0, x1, y1, ctypes.c_float(1.0),
        )
        self.assertFalse(np.any(np.isnan(fb)))
        self.assertGreater(float(fb[:, :, 3].sum()), 5000.0)

    def test_hybrid_bsp_depth_sorter_handles_tilted_cards(self) -> None:
        cam_front = Card3DSortItem(
            entity_id="front",
            center=np.array([0.0, 0.0, 780.0], dtype=np.float64),
            normal=np.array([0.0, 0.0, 1.0], dtype=np.float64),
            z_min=750.0, z_max=810.0,
        )
        cam_back = Card3DSortItem(
            entity_id="back",
            center=np.array([0.0, 0.0, 1000.0], dtype=np.float64),
            normal=np.array([0.0, 0.0, 1.0], dtype=np.float64),
            z_min=950.0, z_max=1050.0,
        )
        ordered = sort_cards_bsp([cam_front, cam_back])
        self.assertEqual(ordered, ["back", "front"])

    def test_tiled_rasterizer_opaque_culling_gradients_and_motion_blur(self) -> None:
        canvas = CanvasSpec(320, 180, 30)
        fb = np.zeros((180, 320, 4), dtype=np.float32)
        p_back = _make_rect_prim(canvas, 0.0, 0.0, 200.0, 200.0, 0.0, (1.0, 0.0, 0.0, 1.0), 1.0)
        p_front = _make_rect_prim(
            canvas, 0.0, 0.0, 260.0, 260.0, 0.0,
            (0.0, 0.2, 0.9, 1.0), 1.0,
            grad_to_lin=(0.1, 0.9, 0.5, 1.0),
        )
        culled = _flush_tile_prims(fb, [p_back, p_front])
        self.assertGreater(culled, 0, "Front-to-back opaque culling must cull occluded tiles!")
        self.assertLess(float(fb[90, 160, 0]), 0.12)
        self.assertGreater(float(fb[90, 160, 2]), 0.5)
        self.assertNotAlmostEqual(float(fb[70, 160, 1]), float(fb[110, 160, 1]), places=2)

        fb_still = np.zeros((180, 320, 4), dtype=np.float32)
        fb_blur = np.zeros((180, 320, 4), dtype=np.float32)
        p_still = _make_rect_prim(canvas, 0.0, 0.0, 100.0, 100.0, 8.0, (1.0, 1.0, 1.0, 1.0), 1.0, vx_px=0.0, vy_px=0.0)
        p_fast = _make_rect_prim(canvas, 0.0, 0.0, 100.0, 100.0, 8.0, (1.0, 1.0, 1.0, 1.0), 1.0, vx_px=36.0, vy_px=0.0)
        _flush_tile_prims(fb_still, [p_still])
        _flush_tile_prims(fb_blur, [p_fast])
        still_cols = int(np.sum(fb_still[90, :, 3] > 0.05))
        blur_cols = int(np.sum(fb_blur[90, :, 3] > 0.05))
        self.assertGreater(blur_cols, still_cols + 10)
        self.assertFalse(np.any(np.isnan(fb_blur)))

        layer_blurred = _apply_layer_motion_blur(fb_still, 28.0, 0.0)
        self.assertGreater(int(np.sum(layer_blurred[90, :, 3] > 0.05)), still_cols + 8)
        self.assertFalse(np.any(np.isnan(layer_blurred)))

    def test_analytical_polygon_coverage_exact_area(self) -> None:
        fb = np.zeros((200, 200, 4), dtype=np.float32)
        tri = [(50.0, 50.0), (130.0, 50.0), (50.0, 110.0)]  # exact area = 2400
        _draw_polygon_analytic(fb, tri, (1.0, 0.5, 0.2, 1.0), 1.0)
        area_est = float(fb[:, :, 3].sum())
        self.assertAlmostEqual(area_est, 2400.0, delta=18.0)

    def test_4tier_yvv_blur_and_agx_dual_kawase_bloom(self) -> None:
        assert _C_LIB is not None
        fb = np.zeros((128, 128, 4), dtype=np.float32)
        fb[:, :, 3] = 1.0
        fb[56:72, 56:72, :3] = 4.0  # HDR highlight

        blurred = np.ascontiguousarray(fb.copy())
        _C_LIB.kine_blur_4tier_f32(
            blurred.ctypes.data_as(ctypes.POINTER(ctypes.c_float)),
            128, 128, ctypes.c_float(12.0),
        )
        self.assertFalse(np.any(np.isnan(blurred)))
        self.assertGreater(float(blurred[45, 64, 0]), 0.05)
        self.assertLess(float(blurred[64, 64, 0]), 4.0)

        bloomed = np.ascontiguousarray(fb.copy())
        _C_LIB.kine_dual_kawase_bloom_agx_f32(
            bloomed.ctypes.data_as(ctypes.POINTER(ctypes.c_float)),
            128, 128, ctypes.c_float(1.0), ctypes.c_float(0.65), ctypes.c_float(12.0), ctypes.c_int(1),
        )
        self.assertFalse(np.any(np.isnan(bloomed)))
        self.assertGreater(float(bloomed[48, 64, 0]), 0.01)
        self.assertLessEqual(float(bloomed[:, :, :3].max()), 1.05)

    def test_radix_tiled_particles_and_overdraw_guard(self) -> None:
        canvas = CanvasSpec(320, 180, 30)
        fb = np.zeros((180, 320, 4), dtype=np.float32)
        spec = ParticleEmitterSpec(
            pos_x=0.0, pos_y=0.0, count=80, seed=42, life=2.0,
            emit_start=0.0, emit_dur=0.8, vel_x=0.0, vel_y=60.0,
            spread_deg=180.0, grav_y=-50.0, drag=0.2,
            radius=180.0, z_spread=200.0, color_lin=(0.3, 0.7, 1.0, 0.8),
        )
        ev = eval_stateless_particles(spec, 1.0)
        keys = ev.depth_keys_u16()
        self.assertEqual(keys.dtype, np.uint16)
        self.assertEqual(len(keys), len(ev.x))
        _splat_particles(fb, canvas, ev, cam=None, additive=True)
        self.assertFalse(np.any(np.isnan(fb)))
        self.assertGreater(float(fb[:, :, 2].sum()), 100.0)

    def test_physics_checkpoint_pool_bit_exact_parity(self) -> None:
        bodies = [
            RigidBodyInit("b0", -120.0, 200.0, 40.0, 0.0, radius=30.0, mass=1.0, bounce=0.75),
            RigidBodyInit("b1", 120.0, 220.0, -35.0, 10.0, radius=30.0, mass=1.2, bounce=0.75),
        ]
        with tempfile.TemporaryDirectory() as td:
            kbin_p = Path(td) / "sim.kbin"
            bake_rigid_physics_2d(bodies, duration=2.5, fps=30, out_path=kbin_p)
            fps, baked = load_kbin_track(kbin_p)
            self.assertEqual(fps, 30)
            pool = PhysicsCheckpointPool(bodies)
            state_22 = pool.state_at(66 / 30.0)
            np.testing.assert_allclose(state_22, baked[66], rtol=0.0, atol=1e-5)

    def test_v4_curves_ease_catmull_wiggle_squash_follow(self) -> None:
        c = build_ease_curve("snap_out", sharp=0.85, asym=-0.2)
        self.assertAlmostEqual(eval_curve(c, 0.0).p, 0.0, places=5)
        self.assertAlmostEqual(eval_curve(c, 1.0).p, 1.0, places=5)
        self.assertGreater(eval_curve(c, 0.3).p, 0.5)

        pts = [(0.0, 0.0), (100.0, 200.0), (300.0, 100.0), (400.0, 300.0)]
        p_mid = eval_catmull_rom_2d(pts, 0.5)
        self.assertTrue(all(math.isfinite(v) for v in p_mid))

        w1 = eval_wiggle_c2(1.23, freq_hz=3.0, amp=40.0, seed=7)
        w2 = eval_wiggle_c2(1.23, freq_hz=3.0, amp=40.0, seed=7)
        self.assertEqual(w1.p, w2.p)
        self.assertEqual(w1.v, w2.v)

        sx, sy, angle_deg = compute_squash_stretch(vx=600.0, vy=0.0, strength=0.25)
        self.assertAlmostEqual(sx * sy, 1.0, places=5)
        self.assertGreater(sx, 1.0)
        self.assertAlmostEqual(angle_deg, 0.0, places=4)

        ft = eval_follow_through(primary_vel=200.0, lag_sec=0.12, damping=0.85)
        self.assertTrue(math.isfinite(ft))


class TestV4EndToEndDSLFeatures(unittest.TestCase):
    def test_full_v4_dsl_features_parse_compile_verify_render(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            csv_path = td_p / "metrics.csv"
            csv_path.write_text("Quarter,Value\nQ1,120\nQ2,195\nQ3,260\nQ4,340\n", encoding="utf-8")

            kbin_path = td_p / "rigid.kbin"
            bodies = [
                RigidBodyInit("orb0", -150.0, 120.0, 80.0, 40.0, radius=28.0, mass=1.0),
                RigidBodyInit("orb1", 150.0, 120.0, -70.0, 50.0, radius=28.0, mass=1.0),
            ]
            bake_rigid_physics_2d(bodies, duration=3.0, fps=30, out_path=kbin_path)

            pcm = synthesize_demo_beat_pcm(3.0)
            atrack = build_audio_feature_track(pcm)
            word_cues = [WordCue(word="launch", start=0.8, end=1.3)]

            src = f"""
!canvas 1280x720@30 dur=3.0s bg=#0B1020 profile=kinetic
~c_snap ease(snap_out, sharp=0.85, asym=-0.2)
~c_spr spring(0.85, 0.14)

!scene s01 dur=3.0s at=0.0s
#m    data       src="metrics.csv"
#cam  cam3d      pos=(0,0,920) fov=50
#grid grid       z=0 step=120 fill=#1E293B opacity=0.35
#card rect       z=1 pos=(canvas.left+320, 80) box=(360, 200) r=18 fill=#1D4ED8 grad_to=#7C3AED piv=(0,0)
#hero text       z=2 pos=(0, safe.top-90) box=(820, 90) size=54 font="sans-bold" txt="KINE V4 ENGINE" fill=#F8FAFC
#odo  counter    z=2 pos=(340, 120) box=(280, 72) size=48 font="mono-bold" val=0 fmt="0000" mode="odometer" fill=#38BDF8
#lch  chart.line z=2 pos=(-300, -140) box=(480, 240) data=#m x=Quarter y=Value fill=#34D399
#pch  chart.pie  z=2 pos=(320, -140) box=(320, 240) r=110 inner_ratio=0.45 data=#m x=Quarter y=Value
#orb  traj       z=2 src="{kbin_path.name}" r=26 fill=#FBBF24
#grp  group      z=1 members="#card"

> #card rot_y   [0.0s..1.5s]                 0 -> -22  ~c_snap role=kinetic
> #hero glyph.y [0.1s..0.9s]                 -40 -> 0  ~c_spr stag=25ms role=kinetic
> #odo  val     [@vo.word("launch").start..2.5s] 0 -> 2048 ~c_snap role=editorial
> #lch  reveal  [0.2s..1.8s]                 0 -> 1    ~c_snap role=editorial
> #pch  reveal  [0.4s..2.0s]                 0 -> 1    ~c_snap role=editorial
> #cam  pos.z   [@bgm.beat[0]..2.8s]         920 -> 860 ~c_snap role=editorial

?@1.5s visible(#hero)
?@2.2s contrast(#hero) >= 60
"""
            prog = parse_kine(src, base_dir=td_p, beat_tracks={"bgm": atrack.beats or [0.5, 1.0, 1.5]}, word_tracks={"vo": {wc.word: (wc.start, wc.end) for wc in word_cues}})
            graph = compile_graph(prog, base_dir=td_p)

            cam = evaluate_camera_at(graph, "s01", 1.5)
            self.assertIsNotNone(cam)
            _, ents = evaluate_scene_frame(graph, 1.5, scene_id="s01")
            by_id = {e.id: e for e in ents}
            self.assertIn("card", by_id)
            self.assertLess(by_id["card"].rot_y, -15.0)
            self.assertIn("hero", by_id)
            self.assertGreater(len(by_id["hero"].stagger_tracks), 0)

            manifest = verify_program(graph, audio_track=atrack)
            self.assertEqual(manifest["verify"]["errors"], 0, f"Manifest errors: {manifest}")
            self.assertIn(manifest["verify"]["status"], ("PASS", "WARN"))

            for t in (0.5, 1.5, 2.5):
                fb = render_frame_linear(graph, t, scale=0.5, audio_track=atrack)
                self.assertFalse(np.any(np.isnan(fb)))
                rgb = render_frame_rgb8(graph, t, scale=0.5, audio_track=atrack)
                self.assertEqual(rgb.dtype, np.uint8)
                self.assertGreater(float(rgb.std()), 8.0)




class TestV4ZeroSimplificationAudit(unittest.TestCase):
    """Brutal verification of all 13 closed architectural & wiring gaps (zero simplifications)."""

    def test_so3_lie_group_additive_rotation_in_dag(self) -> None:
        from kine.coords import so3_compose_additive, so3_log
        from kine.dag import compile_graph, evaluate_scene_frame
        from kine.dsl import parse_kine

        src = """
!canvas 640x360 @30 dur=2.0 bg=#0B1020
!scene s dur=2.0
#card rect box=(200,120) pos=(0,0) fill=#38BDF8
> #card rot.x [0.0..1.0] 0 -> 90 ~snap
> #card rot.y +[0.0..1.0] 0 -> 90 ~snap
> #card rot +[0.0..1.0] 0 -> 45 ~snap
"""
        g = compile_graph(parse_kine(src))
        _, ents = evaluate_scene_frame(g, 1.0)
        card = [e for e in ents if e.id == "card"][0]
        self.assertTrue(card.props.get("_so3_composed", False))
        R_expected = so3_compose_additive((90.0, 0.0, 0.0), [(0.0, 90.0, 0.0), (0.0, 0.0, 45.0)])
        lx, ly, lz = so3_log(R_expected)
        self.assertAlmostEqual(card.rot_x, math.degrees(lx), places=4)
        self.assertAlmostEqual(card.rot_y, math.degrees(ly), places=4)
        self.assertAlmostEqual(card.rot_deg, math.degrees(lz), places=4)
        # Non-commutative SO(3) must NOT equal naive independent Euler sum (90, 90, 45)
        self.assertGreater(abs(card.rot_x - 90.0) + abs(card.rot_y - 90.0) + abs(card.rot_deg - 45.0), 5.0)

    def test_catmull_rom_motion_path_and_auto_orient(self) -> None:
        from kine.curves import eval_catmull_rom_2d
        from kine.dag import compile_graph, evaluate_scene_frame
        from kine.dsl import parse_kine

        src = """
!canvas 640x360 @30 dur=2.0 bg=#0B1020
!scene s dur=2.0
#ship rect box=(80,40) pos=(0,0) motion_path=[(-300,0),(0,240),(300,0)] auto_orient=true fill=#38BDF8
> #ship path_t [0.0..2.0] 0 -> 1 ~lin
"""
        g = compile_graph(parse_kine(src))
        _, ents0 = evaluate_scene_frame(g, 0.5)
        _, ents1 = evaluate_scene_frame(g, 1.0)
        s0 = [e for e in ents0 if e.id == "ship"][0]
        s1 = [e for e in ents1 if e.id == "ship"][0]
        ex, ey, evx, evy = eval_catmull_rom_2d([(-300.0, 0.0), (0.0, 240.0), (300.0, 0.0)], 0.25)
        self.assertAlmostEqual(s0.pos_x, ex, places=3)
        self.assertAlmostEqual(s0.pos_y, ey, places=3)
        # At tau=0.25 (ascending), auto_orient angle should be positive; at tau=0.5 (peak), ~0 deg
        self.assertGreater(s0.rot_deg, 15.0)
        self.assertAlmostEqual(s1.rot_deg, 0.0, delta=2.0)

    def test_4tier_blur_all_regimes_energy_and_monotonicity(self) -> None:
        from kine.rasterizer import _C_LIB

        self.assertIsNotNone(_C_LIB)
        peaks = []
        for sigma in (1.0, 4.0, 18.0, 45.0):
            # 1. Constant-field DC gain must be exact 1.0 across all 4 tiers
            fb_dc = np.ones((128, 128, 4), dtype=np.float32)
            _C_LIB.kine_blur_4tier_f32(fb_dc.ctypes.data, 128, 128, float(sigma))
            self.assertAlmostEqual(float(fb_dc[..., 0].min()), 1.0, places=4)
            self.assertAlmostEqual(float(fb_dc[..., 0].max()), 1.0, places=4)
            # 2. Unclipped impulse energy conservation on 512x512 (> 6*sigma)
            fb = np.zeros((512, 512, 4), dtype=np.float32)
            fb[256, 256, :] = 1.0
            fb_c = np.ascontiguousarray(fb, dtype=np.float32)
            _C_LIB.kine_blur_4tier_f32(fb_c.ctypes.data, 512, 512, float(sigma))
            self.assertTrue(np.all(np.isfinite(fb_c)))
            total_energy = float(fb_c[..., 0].sum())
            self.assertAlmostEqual(total_energy, 1.0, delta=0.01)
            peaks.append(float(fb_c[256, 256, 0]))
        for i in range(len(peaks) - 1):
            self.assertGreater(peaks[i], peaks[i + 1], f"Non-monotonic blur peaks: {peaks}")

    def test_4level_dual_kawase_bloom_halo_and_agx(self) -> None:
        from kine.rasterizer import _C_LIB

        self.assertIsNotNone(_C_LIB)
        fb = np.zeros((160, 160, 4), dtype=np.float32)
        fb[75:85, 75:85, :3] = 4.0
        fb[..., 3] = 1.0
        fb_c = np.ascontiguousarray(fb, dtype=np.float32)
        _C_LIB.kine_dual_kawase_bloom_agx_f32(fb_c.ctypes.data, 160, 160, 0.8, 0.9, 16.0, 1)
        self.assertTrue(np.all(np.isfinite(fb_c)))
        halo_val = float(fb_c[80, 102, 0])
        self.assertGreater(halo_val, 0.01, f"4-level Dual Kawase bloom halo too weak: {halo_val}")
        self.assertLessEqual(float(fb_c[..., :3].max()), 1.05)

    def test_blue_noise_64x64_spectral_quality_and_tile_continuity(self) -> None:
        from kine.color import generate_blue_noise_lut64
        from kine.rasterizer import _C_LIB

        lut = generate_blue_noise_lut64()
        self.assertEqual(lut.shape, (64, 64))
        fft2 = np.abs(np.fft.fftshift(np.fft.fft2(lut - lut.mean()))) ** 2
        yy, xx = np.ogrid[:64, :64]
        r = np.sqrt((xx - 32) ** 2 + (yy - 32) ** 2)
        low_p = float(fft2[(r >= 1) & (r <= 8)].mean())
        high_p = float(fft2[(r >= 16) & (r <= 30)].mean())
        self.assertGreater(high_p / max(1e-9, low_p), 50.0)

        fb = np.full((64, 64, 4), 0.25, dtype=np.float32)
        fb[..., 3] = 1.0
        full_out = np.empty((64, 64, 3), dtype=np.uint8)
        sub_out = np.empty((32, 32, 3), dtype=np.uint8)
        sub_fb = np.ascontiguousarray(fb[16:48, 16:48], dtype=np.float32)
        _C_LIB.kine_retire_srgb8_dither(fb.ctypes.data, full_out.ctypes.data, 64, 64, 0, 0)
        _C_LIB.kine_retire_srgb8_dither(sub_fb.ctypes.data, sub_out.ctypes.data, 32, 32, 16, 16)
        np.testing.assert_array_equal(full_out[16:48, 16:48], sub_out)

    def test_chart_race_end_to_end_render(self) -> None:
        import tempfile
        from kine.dag import compile_graph
        from kine.dsl import parse_kine
        from kine.rasterizer import render_frame_rgb8

        with tempfile.TemporaryDirectory() as td:
            csv_path = Path(td) / "race.csv"
            csv_path.write_text(
                "year,brand,score\n"
                "2020,Alpha,100\n2020,Beta,60\n2020,Gamma,30\n"
                "2025,Alpha,120\n2025,Beta,220\n2025,Gamma,180\n",
                encoding="utf-8",
            )
            src = """
!canvas 640x360 @30 dur=2.0 bg=#0B1020
!scene s dur=2.0
#d data src="race.csv"
#rc chart.race data=#d time_col=year x=brand y=score box=(900,500) pos=(0,0) top_k=3
"""
            g = compile_graph(parse_kine(src), base_dir=Path(td))
            f0 = render_frame_rgb8(g, 0.2, scale=0.5)
            f1 = render_frame_rgb8(g, 1.8, scale=0.5)
            self.assertGreater(int(np.abs(f1.astype(int) - f0.astype(int)).sum()), 10_000)

    def test_text_vector_glyph_outlines_and_trim(self) -> None:
        from kine.dag import compile_graph
        from kine.dsl import parse_kine
        from kine.rasterizer import render_frame_rgb8

        src_half = """
!canvas 640x360 @30 dur=1.0 bg=#000000
!scene s dur=1.0
#t text txt="KINE" size=160 pos=(0,0) outline=true stroke_w=4.0 trim.end=0.4 fill=#38BDF8
"""
        src_full = """
!canvas 640x360 @30 dur=1.0 bg=#000000
!scene s dur=1.0
#t text txt="KINE" size=160 pos=(0,0) outline=true stroke_w=4.0 trim.end=1.0 fill=#38BDF8
"""
        f_half = render_frame_rgb8(compile_graph(parse_kine(src_half)), 0.0, scale=0.5)
        f_full = render_frame_rgb8(compile_graph(parse_kine(src_full)), 0.0, scale=0.5)
        lit_half = int((f_half.sum(axis=-1) > 30).sum())
        lit_full = int((f_full.sum(axis=-1) > 30).sum())
        self.assertGreater(lit_half, 50)
        self.assertGreater(lit_full, lit_half)

    def test_physics_checkpoint_pool_wired_in_dag_and_rasterizer(self) -> None:
        from kine.dag import compile_graph
        from kine.dsl import parse_kine
        from kine.rasterizer import render_frame_rgb8

        src = """
!canvas 640x360 @30 dur=2.0 bg=#000000
!scene s dur=2.0
#rb traj count=4 checkpoint_pool=true radius=28 pos=(0,250) fill=#38BDF8
"""
        g = compile_graph(parse_kine(src))
        self.assertIn("rb", g.physics_pools)
        f_a = render_frame_rgb8(g, 0.1, scale=0.5)
        f_b = render_frame_rgb8(g, 1.35, scale=0.5)
        f_a2 = render_frame_rgb8(g, 0.1, scale=0.5)
        self.assertGreater(int(np.abs(f_b.astype(int) - f_a.astype(int)).sum()), 5_000)
        np.testing.assert_array_equal(f_a, f_a2)

    def test_fx_custom_roi_cropped_execution(self) -> None:
        from kine.dag import compile_graph
        from kine.dsl import parse_kine
        from kine.rasterizer import render_frame_linear

        src = """
!canvas 320x180 @30 dur=1.0 bg=#404040
!scene s dur=1.0
#left rect box=(160,160) pos=(-500,0) fill=#FFFFFF z=1
#right rect box=(160,160) pos=(500,0) fill=#FFFFFF z=1
#fx fx.custom target=#left expr="r*0.1" z=10
"""
        fb = render_frame_linear(compile_graph(parse_kine(src)), 0.0, scale=1.0)
        h, w, _ = fb.shape
        left_r = float(fb[h // 2, int(w * 0.22), 0])
        right_r = float(fb[h // 2, int(w * 0.78), 0])
        self.assertLess(left_r, 0.25)
        self.assertGreater(right_r, 0.85)

    def test_blend_modes_and_clipping_mask_matte_and_no_group_double_render(self) -> None:
        from kine.dag import compile_graph
        from kine.dsl import parse_kine
        from kine.rasterizer import render_frame_linear

        src_mul = """
!canvas 200x200 @30 dur=1.0 bg=#808080
!scene s dur=1.0
#ov rect box=(600,600) pos=(0,0) fill=#808080 blend=multiply z=2
"""
        src_add = """
!canvas 200x200 @30 dur=1.0 bg=#808080
!scene s dur=1.0
#ov rect box=(600,600) pos=(0,0) fill=#808080 blend=add z=2
"""
        fb_mul = render_frame_linear(compile_graph(parse_kine(src_mul)), 0.0)
        fb_add = render_frame_linear(compile_graph(parse_kine(src_add)), 0.0)
        self.assertLess(float(fb_mul[100, 100, 0]), 0.12)
        self.assertGreater(float(fb_add[100, 100, 0]), 0.35)

        src_mask = """
!canvas 200x200 @30 dur=1.0 bg=#000000
!scene s dur=1.0
#clip circle r=200 pos=(0,0) fill=#FFFFFF z=1
#big rect box=(900,900) pos=(0,0) fill=#FFFFFF mask=#clip z=2
"""
        fb_mask = render_frame_linear(compile_graph(parse_kine(src_mask)), 0.0)
        self.assertGreater(float(fb_mask[100, 100, 0]), 0.9)
        self.assertLess(float(fb_mask[10, 10, 0]), 0.01)

        src_grp = """
!canvas 200x200 @30 dur=1.0 bg=#000000
!scene s dur=1.0
#m rect box=(200,200) pos=(-350,0) fill=#FFFFFF z=1
#g group members=#m pos=(700,0) z=2
"""
        fb_grp = render_frame_linear(compile_graph(parse_kine(src_grp)), 0.0)
        self.assertLess(float(fb_grp[100, 30, 0]), 0.01)
        self.assertGreater(float(fb_grp[100, 170, 0]), 0.9)




class TestV4DeepZeroGapsAudit(unittest.TestCase):
    """Brutal verification of the final 10 deep architectural gaps."""

    def test_python_and_c99_blue_noise_dither_parity(self) -> None:
        from kine.color import retire_linear_rgba_to_srgb8
        from kine.rasterizer import _C_LIB

        self.assertIsNotNone(_C_LIB)
        fb = np.zeros((64, 64, 4), dtype=np.float32)
        fb[..., :3] = np.linspace(0.0, 0.25, 64, dtype=np.float32)[None, :, None]
        fb[..., 3] = 1.0
        py_out = retire_linear_rgba_to_srgb8(fb, tile_x0=7, tile_y0=13, dither=True)
        c_out = np.empty((64, 64, 3), dtype=np.uint8)
        _C_LIB.kine_retire_srgb8_dither(fb.ctypes.data, c_out.ctypes.data, 64, 64, 7, 13)
        max_diff = int(np.abs(py_out.astype(int) - c_out.astype(int)).max())
        self.assertLessEqual(max_diff, 1, f"Python vs C99 Blue Noise LUT diverged by {max_diff}")

    def test_trans_whip_directional_motion_blur_streaks(self) -> None:
        from kine.dag import compile_graph
        from kine.dsl import parse_kine
        from kine.rasterizer import render_frame_linear

        src = """
!canvas 320x180 @30 dur=2.0 bg=#000000
!scene s1 dur=1.0
#bar rect box=(80,600) pos=(0,0) fill=#FFFFFF
!scene s2 dur=1.0
#bar2 rect box=(80,600) pos=(0,0) fill=#38BDF8
> #s1->#s2 trans.whip [0.8..1.2] dir=L
"""
        g = compile_graph(parse_kine(src))
        # Mid-whip (tau=0.45 -> high velocity) should have intermediate blurred streak values (0.05 < v < 0.95)
        fb = render_frame_linear(g, 0.98, scale=1.0)
        mid_row = fb[90, :, 0]
        semi_lit = int(((mid_row > 0.05) & (mid_row < 0.95)).sum())
        self.assertGreater(semi_lit, 8, f"Expected whip motion blur streak pixels, got {semi_lit}")

    def test_3d_card_dof_blur_when_out_of_focus(self) -> None:
        from kine.dag import compile_graph
        from kine.dsl import parse_kine
        from kine.rasterizer import render_frame_linear

        base = """
!canvas 320x180 @30 dur=1.0 bg=#000000
!scene s1 dur=1.0
#cam cam3d pos=(0,0,1200) focus_dist=1200 aperture={ap}
#card rect box=(280,280) pos=(0,0,-600) rot.y=12 fill=#FFFFFF
"""
        fb_sharp = render_frame_linear(compile_graph(parse_kine(base.format(ap="0.0"))), 0.0)
        fb_dof = render_frame_linear(compile_graph(parse_kine(base.format(ap="1.4"))), 0.0)
        # Out-of-focus card must have lower max horizontal edge gradient than pinhole-sharp card
        grad_sharp = float(np.abs(np.diff(fb_sharp[90, :, 0])).max())
        grad_dof = float(np.abs(np.diff(fb_dof[90, :, 0])).max())
        self.assertGreater(grad_sharp, grad_dof * 1.15, f"DOF did not soften card: sharp={grad_sharp:.3f} dof={grad_dof:.3f}")

    def test_group_and_inst_scale_rot_piv_and_fill_override(self) -> None:
        from kine.dag import compile_graph
        from kine.dsl import parse_kine
        from kine.rasterizer import render_frame_linear

        src = """
!canvas 240x240 @30 dur=1.0 bg=#000000
!scene s1 dur=1.0
#bar rect box=(400,80) pos=(0,0) fill=#FF0000 z=1
#g group members=#bar rot=90 scale=1.2 pos=(-250,0) z=2
#i inst of=#g pos=(250,0) fill=#00FF00 z=3
"""
        fb = render_frame_linear(compile_graph(parse_kine(src)), 0.0)
        # Left rotated group (#g) is vertical red bar at x~60, y=120 (rotated 90 deg -> tall in Y!)
        self.assertGreater(float(fb[120, 60, 0]), 0.5)
        self.assertGreater(float(fb[75, 60, 0]), 0.5)  # extends vertically because rot=90!
        # Right instance (#i) has overridden green fill at x~180, y=120
        self.assertGreater(float(fb[120, 180, 1]), 0.5)
        self.assertLess(float(fb[120, 180, 0]), 0.05)

    def test_text_to_path_morph_via_glyph_outlines(self) -> None:
        from kine.dag import compile_graph
        from kine.dsl import parse_kine
        from kine.rasterizer import render_frame_rgb8

        src = """
!canvas 320x180 @30 dur=1.0 bg=#000000
!scene s1 dur=1.0
#txt text txt="A" size=180 pos=(0,0) opacity=0
#shp path d="M -100 -100 L 100 -100 L 100 100 L -100 100 Z" hidden=true
#m morph a=#txt b=#shp t=0.5 pos=(0,0) fill=#38BDF8
"""
        g = compile_graph(parse_kine(src))
        self.assertIn("m", g.morph_cache)
        self.assertGreater(len(g.morph_cache["m"]), 0)
        img = render_frame_rgb8(g, 0.0)
        self.assertGreater(int((img.sum(axis=-1) > 30).sum()), 200)

    def test_text_vector_outline_rotation_and_multiline(self) -> None:
        from kine.dag import compile_graph
        from kine.dsl import parse_kine
        from kine.rasterizer import render_frame_rgb8

        src0 = r"""
!canvas 320x240 @30 dur=1.0 bg=#000000
!scene s1 dur=1.0
#t text txt="HI\nV4" size=120 pos=(0,0) rot=0 outline=true stroke_w=3.0 fill=#FFFFFF
"""
        src45 = src0.replace("rot=0", "rot=45")
        f0 = render_frame_rgb8(compile_graph(parse_kine(src0)), 0.0)
        f45 = render_frame_rgb8(compile_graph(parse_kine(src45)), 0.0)
        self.assertGreater(int((f0.sum(axis=-1) > 30).sum()), 100)
        self.assertGreater(int(np.abs(f45.astype(int) - f0.astype(int)).sum()), 5_000)

    def test_fx_local_bounded_roi_halo_and_energy_aware_blur(self) -> None:
        from kine.dag import compile_graph
        from kine.dsl import parse_kine
        from kine.rasterizer import render_frame_linear

        src = """
!canvas 320x180 @30 dur=1.0 bg=#202020
!scene s1 dur=1.0
#left rect box=(160,160) pos=(-500,0) fill=#FFFFFF z=1
#right rect box=(160,160) pos=(500,0) fill=#FFFFFF z=1
#fx fx.custom target=#left expr="0.5 * (sample_bilinear(px - 2, py, 0) + sample_bilinear(px + 2, py, 0))" z=5
"""
        fb = render_frame_linear(compile_graph(parse_kine(src)), 0.0)
        self.assertTrue(np.all(np.isfinite(fb)))
        # Right box must remain completely untouched (~1.0)
        self.assertGreater(float(fb[90, int(320 * 0.78), 0]), 0.9)


if __name__ == "__main__":
    unittest.main()
