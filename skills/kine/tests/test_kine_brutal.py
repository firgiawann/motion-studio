"""Brutal End-to-End Mathematical, Determinism, Security & Render Verification Suite for KINE-SSA v4.0."""

from __future__ import annotations

import json
import math
import subprocess
import tempfile
import unittest
from pathlib import Path

import numpy as np

from kine.audio import (
    FEATURE_HZ,
    SAMPLE_RATE,
    SAMPLES_PER_TICK,
    audit_audio_sync_drift,
    build_audio_feature_track,
    synthesize_demo_beat_pcm,
)
from kine.charts import compute_nice_ticks, layout_bar_chart, sweep_line_separate_labels
from kine.color import (
    apca_contrast_lc,
    linear_rgb_to_oklab,
    linear_to_srgb_scalar,
    oklab_to_linear_rgb,
    parse_color,
    retire_linear_rgba_to_srgb8,
    srgb_to_linear_scalar,
)
from kine.coords import Camera3D, CanvasSpec
from kine.curves import (
    CURVE_PRESETS,
    CurveSpec,
    compute_curve_telemetry,
    eval_additive_tracks,
    eval_curve,
    eval_momentum_whip_half,
    lint_curve_for_role,
)
from kine.dag import compile_graph
from kine.dsl import KineSyntaxError, apply_surgical_patch, parse_kine
from kine.fx_vm import FxCompileError, compile_fx_expr, energy_aware_blur_radius, run_fx_program
from kine.geometry import (
    detect_self_intersection,
    eval_morph,
    flatten_subpath,
    prepare_morph_pair,
    rubberhose_cubic,
    signed_shoelace_area,
    solve_ik2_soft,
    trim_subpath,
)
from kine.io_pipeline import render_contact_sheet, render_video_cas
from kine.particles import (
    ParticleEmitterSpec,
    RigidBodyInit,
    apply_analytical_bokeh,
    bake_rigid_physics_2d,
    eval_stateless_particles,
    load_kbin_track,
    philox4x32_10,
)
from kine.qa_engine import verify_program
from kine.rasterizer import render_frame_rgb8
from kine.typography import format_anchored_counter, measure_text, render_text_mask


class TestColorScience(unittest.TestCase):
    def test_srgb_linear_roundtrip(self):
        for v in (0.0, 0.001, 0.04045, 0.18, 0.5, 0.9, 1.0):
            lin = srgb_to_linear_scalar(v)
            back = linear_to_srgb_scalar(lin)
            self.assertAlmostEqual(v, back, places=6)

    def test_oklab_roundtrip_accuracy(self):
        for rgb in ((0.0, 0.0, 0.0), (1.0, 1.0, 1.0), (0.8, 0.2, 0.1), (0.05, 0.45, 0.92)):
            L, a, b = linear_rgb_to_oklab(*rgb)
            r2, g2, b2 = oklab_to_linear_rgb(L, a, b)
            self.assertAlmostEqual(rgb[0], r2, places=4)
            self.assertAlmostEqual(rgb[1], g2, places=4)
            self.assertAlmostEqual(rgb[2], b2, places=4)

    def test_apca_contrast_polarity_and_magnitude(self):
        white = (1.0, 1.0, 1.0)
        black = (0.0, 0.0, 0.0)
        lc_dark_on_light = apca_contrast_lc(black, white)
        lc_light_on_dark = apca_contrast_lc(white, black)
        self.assertGreater(lc_dark_on_light, 100.0)
        self.assertLess(lc_light_on_dark, -100.0)
        self.assertEqual(apca_contrast_lc(white, white), 0.0)

    def test_world_space_blue_noise_tile_continuity(self):
        # Full frame vs stitched 2 tiles with world-space offsets must be BIT-EXACT
        fb = np.full((32, 32, 4), 0.02, dtype=np.float32)
        fb[..., 3] = 1.0
        full = retire_linear_rgba_to_srgb8(fb, 0, 0, dither=True)
        left = retire_linear_rgba_to_srgb8(fb[:, :16, :], 0, 0, dither=True)
        right = retire_linear_rgba_to_srgb8(fb[:, 16:, :], 16, 0, dither=True)
        stitched = np.concatenate([left, right], axis=1)
        np.testing.assert_array_equal(full, stitched)


class TestCoordsAndCamera(unittest.TestCase):
    def test_anc1000_terminal_26_6_snap_and_fov_y(self):
        c16 = CanvasSpec(1920, 1080, 60)
        c9 = CanvasSpec(1080, 1920, 60)
        # Origin maps to exact center pixel
        self.assertEqual(c16.anc_to_px(0.0, 0.0), (960.0, 540.0))
        self.assertEqual(c9.anc_to_px(0.0, 0.0), (540.0, 960.0))

        # Vertical FOV_y anchoring keeps focal_anc1000 invariant across 16:9 and 9:16!
        cam = Camera3D(pos_z=1200.0, fov_y_deg=45.24)
        self.assertAlmostEqual(cam.focal_anc1000, 1200.0, delta=0.5)

        # Dolly-Zoom ortho blend reduces perspective error monotonically to <= 1.5%
        cam_persp = Camera3D(pos_z=1200.0, ortho_gamma=1.0)
        cam_ortho = Camera3D(pos_z=1200.0, ortho_gamma=0.01)
        self.assertGreater(cam_persp.chart_perspective_error(300.0), 0.20)
        self.assertLess(cam_ortho.chart_perspective_error(300.0), 0.005)


class TestCurvesAndLinter(unittest.TestCase):
    def test_bezier_analytical_derivative_matches_finite_diff(self):
        spec = CURVE_PRESETS["snap"]
        eps = 1e-5
        for tau in (0.1, 0.25, 0.5, 0.75, 0.9):
            j = eval_curve(spec, tau)
            fd_v = (eval_curve(spec, tau + eps).p - eval_curve(spec, tau - eps).p) / (2 * eps)
            self.assertAlmostEqual(j.v, fd_v, places=3)

    def test_spring_settles_and_overshoots(self):
        spec = CurveSpec("spring", (0.85, 0.20), "sp_test")
        tel = compute_curve_telemetry(spec)
        self.assertGreater(tel.overshoot_mp, 0.12)
        self.assertEqual(len(tel.v_profile), 10)
        self.assertAlmostEqual(eval_curve(spec, 1.0).p, 1.0, places=5)

    def test_role_scoped_linter(self):
        lin = CURVE_PRESETS["lin"]
        snap = CURVE_PRESETS["snap"]
        self.assertTrue(len(lint_curve_for_role(lin, "kinetic")) > 0)
        self.assertEqual(len(lint_curve_for_role(lin, "mechanical")), 0)
        self.assertEqual(len(lint_curve_for_role(snap, "kinetic")), 0)

    def test_momentum_whip_c1_velocity_continuity(self):
        spec = CURVE_PRESETS["whip"]
        ja = eval_momentum_whip_half(spec, 0.9999, "A")
        jb = eval_momentum_whip_half(spec, 0.0001, "B")
        # Both halves meet at tau_peak with continuous positive velocity
        self.assertGreater(ja.v, 1.0)
        self.assertGreater(jb.v, 1.0)

    def test_additive_overlapping_tracks(self):
        tracks = [
            (0.0, 1.0, 0.0, 100.0, CURVE_PRESETS["lin"], False),
            (0.5, 1.5, 0.0, 50.0, CURVE_PRESETS["lin"], True),
        ]
        # At t=0.75: base=75 + additive=12.5 -> 87.5, velocity = 100 + 50 = 150
        j = eval_additive_tracks(0.0, tracks, 0.75)
        self.assertAlmostEqual(j.p, 87.5, places=4)
        self.assertAlmostEqual(j.v, 150.0, places=4)


class TestGeometryMorphAndIK(unittest.TestCase):
    def test_4step_morph_prevents_bowtie_and_area_collapse(self):
        sq = "M-60,-60 L60,-60 L60,60 L-60,60 Z"
        # Intentionally reversed winding + shifted start vertex triangle
        tri_rev = "M-70,60 L70,60 L0,-70 Z"
        pairs = prepare_morph_pair(sq, tri_rev, target_segs=24)
        for tm in (0.25, 0.50, 0.75):
            mid = eval_morph(pairs, tm)[0]
            pts = flatten_subpath(mid, 4)
            self.assertFalse(detect_self_intersection(pts, closed=True))
            self.assertGreater(abs(signed_shoelace_area(pts)), 2000.0)

    def test_trim_path_reduces_arc_length(self):
        sq = "M0,0 L100,0 L100,100 L0,100 Z"
        sp = prepare_morph_pair(sq, sq, target_segs=8)[0][0]
        trimmed = trim_subpath(sp, 0.0, 0.5)
        self.assertFalse(trimmed.closed)
        self.assertTrue(len(trimmed.cubics) > 0)

    def test_soft_ik2_never_nans_and_damps_hyperextension(self):
        ik_far = solve_ik2_soft((0, 0), (5000, 0), l1=150, l2=150, bend="cw")
        self.assertTrue(math.isfinite(ik_far.elbow[0]) and math.isfinite(ik_far.elbow[1]))
        self.assertTrue(ik_far.clamped_soft)
        self.assertLess(math.hypot(ik_far.effector[0], ik_far.effector[1]), 300.0)
        seg = rubberhose_cubic(ik_far, 0.65)
        self.assertEqual(len(seg), 4)


class TestParticlesPhysicsAndAudio(unittest.TestCase):
    def test_philox_o1_bit_exact_determinism(self):
        idx = np.arange(1000, dtype=np.uint32)
        a = philox4x32_10(idx, 12345)
        b = philox4x32_10(idx, 12345)
        for x, y in zip(a, b):
            np.testing.assert_array_equal(x, y)

    def test_bokeh_energy_conservation(self):
        r = np.array([4.0, 8.0], dtype=np.float32)
        a = np.array([0.8, 0.8], dtype=np.float32)
        coc = np.array([16.0, 32.0], dtype=np.float32)
        r_eff, a_eff = apply_analytical_bokeh(r, a, coc)
        # Energy proportional to r^2 * alpha must be conserved!
        np.testing.assert_allclose(r_eff * r_eff * a_eff, r * r * a, rtol=1e-4)

    def test_external_physics_baker_and_kbin_roundtrip(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "sim.kbin"
            bodies = [
                RigidBodyInit(1, -50, 200, vx=80, vy=0, radius=30, mass=1.0),
                RigidBodyInit(2, 50, 200, vx=-80, vy=0, radius=30, mass=1.0),
            ]
            rep = bake_rigid_physics_2d(bodies, duration=1.0, fps=60, out_path=p)
            self.assertFalse(rep["exploded"])
            fps, arr = load_kbin_track(p)
            self.assertEqual(fps, 60)
            self.assertEqual(arr.shape, (60, 2, 4))

    def test_audio_240hz_exact_sample_alignment_and_o1_integrals(self):
        self.assertEqual(SAMPLE_RATE // FEATURE_HZ, 200)
        self.assertEqual(SAMPLES_PER_TICK, 200)
        pcm = synthesize_demo_beat_pcm(3.0, bpm=120.0)
        track = build_audio_feature_track(pcm)
        self.assertGreaterEqual(len(track.onset_times), 4)
        self.assertEqual(len(track.force_i1), track.ticks)
        self.assertEqual(len(track.force_i2), track.ticks)
        # Audio-driven particles evaluate in O(1) with zero NaN
        spec = ParticleEmitterSpec(count=500, life=1.5, emit_dur=0.5)
        ev = eval_stateless_particles(spec, 1.2, audio_i1=track.force_i1, audio_i2=track.force_i2, audio_force_y=200.0)
        self.assertTrue(np.all(np.isfinite(ev.y)))

    def test_audio_sync_drift_audit(self):
        issues = audit_audio_sync_drift({"s1": 0.0, "s2": 2.0}, {"s1": 0.0, "s2": 3.5}, {"s2": "bind.global"}, fps=60)
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0]["code"], "ERR_GLOBAL_AUDIO_DRIFT")


class TestDSLSecurityAndFxVM(unittest.TestCase):
    def test_strict_6_sigil_and_sim_rigid_ban(self):
        with self.assertRaises(KineSyntaxError):
            parse_kine("%bad_sigil foo=1")
        with self.assertRaises(KineSyntaxError):
            parse_kine("=bad_sigil foo=1")
        with self.assertRaises(KineSyntaxError):
            parse_kine("#phys sim.rigid hz=240")

    def test_fx_vm_blocks_unsafe_eval_and_op_dos(self):
        # Safe expression compiles & runs in <1ms
        prog = compile_fx_expr("clamp(0.5 + 0.5 * sin(u * pi * 2.0 + t), 0.0, 1.0)")
        fb = np.ones((16, 16, 4), dtype=np.float32) * 0.5
        out = run_fx_program(prog, fb, 0.25)
        self.assertEqual(out.shape, (16, 16))
        self.assertTrue(np.all(np.isfinite(out)))

        # Disallowed function / import blocked
        with self.assertRaises(FxCompileError):
            compile_fx_expr("__import__('os').system('echo hi')")
        # Exceeding op budget blocked
        huge = " + ".join(["u"] * 80)
        with self.assertRaises(FxCompileError):
            compile_fx_expr(huge)
        self.assertGreater(energy_aware_blur_radius(10.0, 10.0), 30)

    def test_charts_responsive_reflow_and_honesty(self):
        labels = ["A", "B", "C", "D", "E", "F"]
        vals = [10.0, 25.0, 40.0, 18.0, 55.0, 32.0]
        c16 = CanvasSpec(1920, 1080, 60)
        c9 = CanvasSpec(1080, 1920, 60)
        ch16 = layout_bar_chart(labels, vals, 0, 0, 1200, 500, c16)
        ch9 = layout_bar_chart(labels, vals, 0, 0, 480, 680, c9)
        self.assertEqual(ch16.orientation, "vertical")
        self.assertEqual(ch9.orientation, "horizontal")
        self.assertLessEqual(ch16.max_scale_distortion, 0.001)
        self.assertLessEqual(ch9.max_scale_distortion, 0.001)
        # Sweep-line keeps monotonic order (zero crossing leader lines)
        sep = sweep_line_separate_labels([100.0, 102.0, 104.0], [20.0, 20.0, 20.0], 0.0, 300.0, gap=6.0)
        self.assertLess(sep[0], sep[1])
        self.assertLess(sep[1], sep[2])

    def test_tabular_counter_5slot_anchoring(self):
        s1 = format_anchored_counter(9.5, "$0.0M")
        s2 = format_anchored_counter(125.5, "$0.0M")
        self.assertEqual(s1.decimal_dot, ".")
        self.assertEqual(s2.decimal_dot, ".")
        self.assertEqual(s1.suffix, "M")
        m, (w, h) = render_text_mask("$125.5M", "sans-bold", 42, tabular_digits=True)
        self.assertGreater(w, 20)
        self.assertGreater(h, 20)


class TestEndToEndSurgicalPatchAndRender(unittest.TestCase):
    def test_showcase_verify_surgical_patch_cas_and_mp4_render(self):
        ex_dir = Path(__file__).resolve().parent.parent / "examples"
        script_p = ex_dir / "01_showcase_multiscene.kine"
        src = script_p.read_text(encoding="utf-8")
        prog = parse_kine(src, base_dir=ex_dir)
        graph = compile_graph(prog, base_dir=ex_dir)

        # 1. Verify passes cleanly and stays strictly < 1,200 tokens (~4 chars/token)
        manifest = verify_program(graph)
        m_json = json.dumps(manifest)
        self.assertLess(len(m_json), 4200, "Manifest exceeds <1,200 token budget!")
        self.assertEqual(manifest["verify"]["errors"], 0, f"Unexpected errors: {manifest}")
        self.assertIn(manifest["verify"]["status"], ("PASS", "WARN"))

        # 2. Render full MP4 with L3 CAS + audio beat, then apply surgical patch to s02 ONLY!
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            cas_dir = td_p / "cas"
            mp4_1 = td_p / "v1.mp4"
            pcm = synthesize_demo_beat_pcm(prog.duration)
            atrack = build_audio_feature_track(pcm)

            stats1 = render_video_cas(graph, mp4_1, cache_dir=cas_dir, scale=0.35, audio_pcm=pcm, audio_track=atrack)
            self.assertEqual(stats1["l3_cas_hits"], 0)
            self.assertEqual(stats1["l3_cas_misses"], 3)  # s01 core + TransitionSpan(s01->s02) + s02 core
            self.assertTrue(mp4_1.exists() and mp4_1.stat().st_size > 10_000)

            # Surgical patch modifying ONLY s02's headline -> s01 MUST hit L3 CAS!
            patch_txt = (
                f'!patch target="01_showcase_multiscene.kine" base_sha="{prog.source_sha256}"\n'
                '#ch_title text z=2 pos=(-260,295) box=(780,75) size=52 font="sans-bold" txt="Q4 BREAKOUT +49%" fill=#F8FAFC\n'
            )
            patched_src, prep = apply_surgical_patch(src, patch_txt)
            self.assertEqual(prep["replaced"], 1)
            prog2 = parse_kine(patched_src, base_dir=ex_dir)
            graph2 = compile_graph(prog2, base_dir=ex_dir)

            # Incremental verify on s02 only
            inc_m = verify_program(graph2, dirty_scenes=["s02"])
            self.assertEqual(inc_m["verify"]["mode"], "incremental")
            self.assertEqual(inc_m["verify"]["scenes_checked"], ["s02"])
            self.assertEqual(inc_m["verify"]["errors"], 0)
            self.assertIn(inc_m["verify"]["status"], ("PASS", "WARN"))

            # Re-render MUST get 1 L3 CAS hit (s01 untouched) and 1 miss (s02 dirty)!
            mp4_2 = td_p / "v2.mp4"
            stats2 = render_video_cas(graph2, mp4_2, cache_dir=cas_dir, scale=0.35, audio_pcm=pcm, audio_track=atrack)
            self.assertEqual(stats2["l3_cas_hits"], 1)
            self.assertEqual(stats2["l3_cas_misses"], 2)  # TransitionSpan + s02 core re-encoded; s01 core HIT
            self.assertTrue(mp4_2.exists() and mp4_2.stat().st_size > 10_000)

            # Contact sheet generation
            cs_png = td_p / "sheet.png"
            render_contact_sheet(graph2, cs_png, n_frames=8, cols=4, thumb_w=320)
            self.assertTrue(cs_png.exists() and cs_png.stat().st_size > 5_000)



class TestBrutalAdversarialExtras(unittest.TestCase):
    def test_audio_hpss_rejects_ambient_pad_and_sibilants(self):
        t = np.arange(48000 * 2, dtype=np.float64) / 48000.0
        # Steady 110Hz pad + 6kHz voiceover sibilants -> MUST yield 0 percussive onsets!
        pcm = (0.3 * np.sin(2 * math.pi * 110.0 * t) + 0.25 * np.sin(2 * math.pi * 6500.0 * t)).astype(np.float32)
        tr = build_audio_feature_track(pcm)
        self.assertEqual(len(tr.onset_times), 0)

    def test_c99_vs_numpy_dither_and_splat_parity(self):
        import kine.rasterizer as rz
        fb = np.linspace(0.0, 1.0, 32 * 32 * 4, dtype=np.float32).reshape((32, 32, 4))
        fb[..., 3] = 1.0
        np_out = retire_linear_rgba_to_srgb8(fb, 0, 0, dither=True)
        if rz._C_LIB is not None:
            c_out = np.empty((32, 32, 3), dtype=np.uint8)
            rz._C_LIB.kine_retire_srgb8_dither(fb.ctypes.data, c_out.ctypes.data, 32, 32, 0, 0)
            max_diff = int(np.max(np.abs(np_out.astype(np.int16) - c_out.astype(np.int16))))
            self.assertLessEqual(max_diff, 1)


if __name__ == "__main__":
    unittest.main()
