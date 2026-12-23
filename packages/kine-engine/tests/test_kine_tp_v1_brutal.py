"""Brutal End-to-End Verification Suite for KINE-TP v1.0 Temporal-Perceptual DSL & Runtime."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from kine.cli import main as cli_main
from kine.dag import compile_graph
from kine.io_pipeline import parse_kine_with_audio
from kine.rasterizer import render_frame_rgb8
from kine.temporal import (
    KineTPSyntaxError,
    SubFrameRuntime,
    analyze_video_frames_to_tp,
    apply_tp_surgical_patch,
    canonical_sha256,
    canonicalize_tp,
    compile_tp_to_kine_program,
    compile_tp_to_kine_ssa,
    compute_closed_loop_diff,
    compute_sign_aware_kinesthetic_profile,
    decompile_kine_to_tp,
    detect_stagger_patterns,
    detect_temporal_anomalies,
    dms_to_sec,
    estimate_global_camera_shift,
    export_tp_to_json_timeline,
    fit_trajectory_to_curve,
    generate_perceptual_sidecars,
    import_json_timeline_to_tp,
    parse_kine_tp,
    parse_tp_curve,
    sec_to_dms,
    strip_ephemeral_sidecars,
    validate_tp_program,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
SHOWCASE_KTP = REPO_ROOT / "examples" / "06_kine_tp_v1_showcase.ktp"
SHOWCASE_KINE_V53 = REPO_ROOT / "examples" / "05_v53_universal_kinesthetics.kine"


class TestKineTPParserAndGuardrails(unittest.TestCase):
    """Test parser, !tb 10k math, signed per-mille curves, loop flags, and hard guardrails."""

    def test_dms_conversion_precision(self) -> None:
        self.assertEqual(dms_to_sec(1), 0.0001)
        self.assertEqual(dms_to_sec(214), 0.0214)
        self.assertEqual(dms_to_sec(12000), 1.2)
        self.assertEqual(sec_to_dms(1.2), 12000)
        self.assertEqual(sec_to_dms(0.0214), 214)

    def test_parse_showcase_ktp_and_canonical_hash_invariance(self) -> None:
        src = SHOWCASE_KTP.read_text(encoding="utf-8")
        prog = parse_kine_tp(src)
        self.assertEqual(prog.width, 1920)
        self.assertEqual(prog.height, 1080)
        self.assertEqual(prog.fps, 60)
        self.assertEqual(prog.dur_dms, 12000)
        self.assertEqual(len(prog.scenes), 2)
        self.assertGreaterEqual(len(prog.tracks), 7)
        self.assertEqual(len(prog.transitions), 1)
        self.assertIn("whip", prog.transitions[0].kind)

        # Sidecar invariance: stripping or altering sidecars MUST yield identical canonical_sha256
        stripped = strip_ephemeral_sidecars(src)
        self.assertEqual(canonical_sha256(src), canonical_sha256(stripped))
        mutated_sidecar = src.replace("o:M84,T#2@1420", "o:M99,O#2")
        self.assertEqual(canonical_sha256(src), canonical_sha256(mutated_sidecar))

        # Whitespace invariance in Canonical Core (Guardrail 4)
        extra_spaces = src.replace(">214..+3200 #3.px = -520>640", ">214..+3200   #3.px   =   -520>640")
        self.assertEqual(canonical_sha256(src), canonical_sha256(extra_spaces))

    def test_signed_permille_and_bz4_curves(self) -> None:
        c_bz = parse_tp_curve("~bz(360,-350,140,1000)")
        self.assertEqual(c_bz.kind, "bezier")
        self.assertAlmostEqual(c_bz.params[1], -0.35, places=6)

        c_bz4 = parse_tp_curve("~bz4(120,0,50,10000)")
        self.assertEqual(c_bz4.kind, "bezier")
        self.assertAlmostEqual(c_bz4.params[0], 0.012, places=6)

        c_u = parse_tp_curve("~u(w,220,880,g)")
        self.assertIn(c_u.kind, ("glide_bezier", "bezier", "curve"))

        c_sp = parse_tp_curve("~sp(780,180)")
        self.assertEqual(c_sp.kind, "spring")

        c_ez = parse_tp_curve("~ez(1500)")
        self.assertEqual(c_ez.kind, "exp_zoom")
        self.assertAlmostEqual(c_ez.params[0], 1.5, places=6)

        # Out-of-bounds y1/y2 must fail
        with self.assertRaises(KineTPSyntaxError):
            parse_tp_curve("~bz(300,-900,100,1000)")

    def test_hard_guardrails_reject_illegal_constructs(self) -> None:
        # 1. Frame index reference [F:12] in track interval is strictly forbidden
        bad_frame_ref = """!tb 10k
!c 1280x720@60 5000 #000000
!s s1 5000
#1 rect (0,0) box=(100,100) fill=#FFFFFF
>[F:12]..[F:24] #1.px = 0>100 ~lin
"""
        with self.assertRaises(KineTPSyntaxError):
            parse_kine_tp(bad_frame_ref)

        # 2. sim.rigid is strictly forbidden to preserve O(1) seek
        bad_sim = """!tb 10k
!c 1280x720@60 5000 #000000
!s s1 5000
#1 sim.rigid (0,0)
"""
        with self.assertRaises(KineTPSyntaxError):
            parse_kine_tp(bad_sim)

        # 3. ~step forbidden on additive '+' operator (caught at parse time!)
        bad_step_add = """!tb 10k
!c 1280x720@60 5000 #000000
!s s1 5000
#1 rect (0,0) box=(100,100) fill=#FFFFFF
>0..1000 #1.px + 0>100 ~step
"""
        with self.assertRaises(KineTPSyntaxError):
            parse_kine_tp(bad_step_add)

        # 4. ~step forbidden on SO(3) rotation channel (caught at parse time!)
        bad_step_rot = """!tb 10k
!c 1280x720@60 5000 #000000
!s s1 5000
#1 rect (0,0) box=(100,100) fill=#FFFFFF
>0..1000 #1.r = 0>90 ~step
"""
        with self.assertRaises(KineTPSyntaxError):
            parse_kine_tp(bad_step_rot)

        # 5. Parent hierarchy cycle rejected by validator
        bad_cycle = """!tb 10k
!c 1280x720@60 5000 #000000
!s s1 5000
#1 null (0,0) parent=#2
#2 null (0,0) parent=#1
"""
        tp_cyc = parse_kine_tp(bad_cycle)
        rep_cyc = validate_tp_program(tp_cyc)
        self.assertEqual(rep_cyc["status"], "FAIL")
        self.assertTrue(any("CYCLE" in i["code"] for i in rep_cyc["issues"]))

    def test_edge_cases_zero_duration_overlap_and_negative_duration(self) -> None:
        # Zero-duration ~step is valid (instant state switch); zero-duration continuous warns;
        # overlapping '=' base tracks warn; negative duration errors.
        edge_src = """!tb 10k
!c 1280x720@60 5000 #000000
!s s1 5000
#1 rect (0,0) box=(100,100) fill=#FFFFFF
>1000..1000 #1.o = 0>1 ~step
>1500..1500 #1.px = 0>50 ~lin
>2000..3500 #1.px = 50>150 ~lin
>2500..4000 #1.px = 100>200 ~lin
"""
        tp = parse_kine_tp(edge_src)
        rep = validate_tp_program(tp)
        self.assertIn(rep["status"], ("PASS", "WARN"))
        self.assertEqual(rep["errors"], 0)
        warn_codes = {w["code"] for w in rep["issues"] if w["severity"] == "WARN"}
        self.assertTrue(any("ZERO" in c for c in warn_codes), f"Expected zero-dur warning in {warn_codes}")
        self.assertTrue(any("OVERLAP" in c for c in warn_codes), f"Expected overlap warning in {warn_codes}")

        neg_src = """!tb 10k
!c 1280x720@60 5000 #000000
!s s1 5000
#1 rect (0,0) box=(100,100) fill=#FFFFFF
>3000..1000 #1.px = 0>100 ~lin
"""
        # Negative duration caught either at parse time or validation time
        try:
            tp_neg = parse_kine_tp(neg_src)
            rep_neg = validate_tp_program(tp_neg)
            self.assertEqual(rep_neg["status"], "FAIL")
        except KineTPSyntaxError:
            pass


class TestKineTPSurgicalPatchAndCompilation(unittest.TestCase):
    """Test surgical !patch/#e.p:op@t0 disambiguation, round-trip compilation, and rendering."""

    def test_surgical_patch_disambiguates_same_t0_operators(self) -> None:
        base = """!tb 10k
!c 1280x720@60 6000 #000000
!s s1 6000
#1 rect (0,0) box=(100,100) fill=#38BDF8
>1000..+2000 #1.px = 0>200 ~lin
>1000..+2000 #1.px + 0>40 ~u(w,300,700,s) %p
"""
        sha = canonical_sha256(base)
        patch = f"""!patch base_sha={sha}
!del #1.px:+@1000
>1000..+2000 #1.px = 0>320 ~bz(420,0,0,1000)
"""
        patched, rep = apply_tp_surgical_patch(base, patch)
        self.assertEqual(rep["deleted"], 1)
        self.assertEqual(rep["replaced"], 1)
        tp_after = parse_kine_tp(patched)
        self.assertEqual(len(tp_after.tracks), 1)
        self.assertEqual(tp_after.tracks[0].op, "=")
        self.assertAlmostEqual(float(tp_after.tracks[0].v_to), 320.0)

        # Stale base_sha must fail cleanly
        bad_patch = "!patch base_sha=0000000000000000\n!del #1.px:=@1000\n"
        with self.assertRaises((ValueError, KineTPSyntaxError)):
            apply_tp_surgical_patch(base, bad_patch)

    def test_compile_showcase_render_and_subframe_runtime(self) -> None:
        src = SHOWCASE_KTP.read_text(encoding="utf-8")
        tp_prog = parse_kine_tp(src)
        kine_ssa = compile_tp_to_kine_ssa(tp_prog)
        self.assertTrue(kine_ssa.startswith("// Compiled from KINE-TP v1.0"))
        self.assertIn("!canvas 1920x1080@60", kine_ssa)
        self.assertIn("!scene s1", kine_ssa)

        kine_prog = compile_tp_to_kine_program(tp_prog)
        graph = compile_graph(kine_prog)

        # Render 2 real frames to verify zero runtime/rasterizer errors
        rgb0 = render_frame_rgb8(graph, 0.15, scale=0.25)
        rgb1 = render_frame_rgb8(graph, 0.95, scale=0.25)
        self.assertEqual(rgb0.shape, (270, 480, 3))
        self.assertEqual(rgb1.shape, (270, 480, 3))
        self.assertGreater(float(np.mean(np.abs(rgb1.astype(np.float32) - rgb0.astype(np.float32)))), 0.1)

        # O(1) SubFrameRuntime exact 0.1ms evaluation
        rt = SubFrameRuntime(graph)
        st_a = rt.evaluate_at_dms(1420)
        st_b = rt.evaluate_at_dms(1425)  # 0.5ms later (sub-frame!)
        self.assertIn("3", st_a)
        self.assertIn("3", st_b)
        self.assertNotAlmostEqual(st_a["3"].pos_x, st_b["3"].pos_x, places=3)

        # Ephemeral perceptual sidecar generation: motion blur M<S>, tunneling T#2, checkpoints
        checkpoints, sidecars = generate_perceptual_sidecars(tp_prog, graph)
        self.assertGreaterEqual(len(checkpoints), 2)
        self.assertGreaterEqual(len(sidecars), 5)

        # Verify sign-aware kinesthetic profile catches anticipation (-) and overshoot (+M)
        _vp1, _g1, suf_antic = compute_sign_aware_kinesthetic_profile(parse_tp_curve("~bz(360,-350,140,1000)"))
        self.assertEqual(suf_antic, "-", f"Expected '-' anticipation suffix, got {suf_antic!r}")

        _vp2, _g2, suf_over = compute_sign_aware_kinesthetic_profile(parse_tp_curve("~sp(780,180)"))
        self.assertTrue(suf_over.startswith("+"), f"Expected '+M' overshoot suffix, got {suf_over!r}")

        # Verify fast ball #3 triggers motion blur M<S> sidecar (Guardrail 3)
        ball_track_sc = [sc for sc in sidecars.values() if any(ev.kind == "M" for ev in sc.optical)]
        self.assertGreaterEqual(len(ball_track_sc), 1, "Expected shutter-180 motion blur M<S> sidecar on fast motion")

    def test_decompile_existing_kine_v53_showcase(self) -> None:
        src_kine = SHOWCASE_KINE_V53.read_text(encoding="utf-8")
        kine_prog, _, audio_track = parse_kine_with_audio(src_kine, base_dir=SHOWCASE_KINE_V53.parent)
        graph = compile_graph(kine_prog, base_dir=SHOWCASE_KINE_V53.parent)
        tp_prog, tp_text = decompile_kine_to_tp(kine_prog, graph=graph, include_sidecars=True, audio_track=audio_track)
        self.assertEqual(tp_prog.width, kine_prog.width)
        self.assertEqual(tp_prog.height, kine_prog.height)
        self.assertGreaterEqual(len(tp_prog.scenes), 1)
        # Decompiled .ktp must cleanly re-parse!
        reparsed = parse_kine_tp(tp_text)
        self.assertEqual(canonical_sha256(tp_text), canonical_sha256(canonicalize_tp(reparsed, include_sidecars=False)))

    def test_bidirectional_json_keyframe_timeline_roundtrip(self) -> None:
        src = SHOWCASE_KTP.read_text(encoding="utf-8")
        tp_prog = parse_kine_tp(src)
        kine_prog = compile_tp_to_kine_program(tp_prog)
        graph = compile_graph(kine_prog)

        exported = export_tp_to_json_timeline(tp_prog, graph=graph, sample_fps=30)
        self.assertEqual(exported["schema"], "kine-tp-timeline-v1.0")
        self.assertIn("sampled_keyframes", exported)
        self.assertGreater(len(exported["sampled_keyframes"]), 10)

        imported_tp = import_json_timeline_to_tp(exported)
        self.assertEqual(imported_tp.width, tp_prog.width)
        self.assertEqual(imported_tp.dur_dms, tp_prog.dur_dms)
        self.assertEqual(len(imported_tp.tracks), len(tp_prog.tracks))
        self.assertEqual(
            canonical_sha256(canonicalize_tp(tp_prog, include_sidecars=False)),
            canonical_sha256(canonicalize_tp(imported_tp, include_sidecars=False)),
        )


class TestExternalVideoAnalyzerAndAnomalies(unittest.TestCase):
    """Test frame-by-frame external video analyzer, curve fitter, stagger, anomalies, and ;DIFF."""

    def test_temporal_anomaly_detector(self) -> None:
        h, w = 64, 96
        frames = []
        ts = []
        for i in range(12):
            img = np.full((h, w, 3), 20, dtype=np.uint8)
            x = 10 + i * 6
            img[24:40, x:x + 12] = (230, 180, 40)
            frames.append(img)
            ts.append(i / 30.0)

        # Inject frozen duplicate frames (indices 4, 5, 6 identical)
        frames[5] = frames[4].copy()
        frames[6] = frames[4].copy()
        # Inject flash spike at frame 9
        frames[9] = np.full((h, w, 3), 250, dtype=np.uint8)
        # Inject dropped-frame timestamp gap between 7 and 8
        for j in range(8, 12):
            ts[j] += 0.12

        anomalies = detect_temporal_anomalies(frames, fps=30.0, timestamps_sec=ts)
        codes = {a.code for a in anomalies}
        self.assertTrue(any("DROP" in c or "GAP" in c for c in codes), f"Expected dropped frame in {codes}")
        self.assertTrue(any("DUP" in c or "FREEZE" in c or "STILL" in c for c in codes), f"Expected duplicate frame in {codes}")
        self.assertTrue(any("FLASH" in c or "CUT" in c or "SPIKE" in c for c in codes), f"Expected flash/cut in {codes}")

    def test_external_video_frame_by_frame_reconstruction_and_closed_loop_diff(self) -> None:
        h, w = 120, 160
        fps = 30.0
        n_frames = 24
        frames = []
        for i in range(n_frames):
            t = i / (n_frames - 1)
            # Smooth ease-out cubic trajectory for a bright square
            p = 1.0 - (1.0 - t) ** 3
            cx = int(round(28 + p * 96))
            cy = 60
            img = np.full((h, w, 3), 14, dtype=np.uint8)
            img[cy - 10:cy + 10, cx - 10:cx + 10] = (245, 200, 40)
            frames.append(img)

        res = analyze_video_frames_to_tp(frames, fps=fps)
        self.assertEqual(len(res.camera_dx_per_frame), n_frames)
        self.assertIn("!tb 10k", res.tp_source)
        # Reconstructed .ktp must parse cleanly
        parsed = parse_kine_tp(res.tp_source)
        self.assertGreaterEqual(len(parsed.tracks), 1)

        # Self closed-loop diff must report zero diffs (MATCH)
        diff = compute_closed_loop_diff(parsed, parsed)
        self.assertEqual(diff["status"], "MATCH")
        self.assertEqual(diff["diff_count"], 0)

    def test_camera_shift_curve_fit_and_stagger_detection(self) -> None:
        # Phase correlation camera pan test
        h, w = 96, 128
        rng = np.random.default_rng(42)
        tex = rng.integers(30, 220, size=(h, w, 3), dtype=np.uint8)
        shifted = np.roll(np.roll(tex, shift=7, axis=1), shift=-3, axis=0)
        dx, dy, conf = estimate_global_camera_shift(tex, shifted)
        self.assertGreater(conf, 0.2)
        self.assertAlmostEqual(dx, 7.0, delta=1.5)
        self.assertAlmostEqual(dy, -3.0, delta=1.5)

        # Curve fitter on ease-out samples
        u = np.linspace(0.0, 1.0, 25)
        vals = 100.0 + 300.0 * (1.0 - (1.0 - u) ** 3)
        _curve_raw, _curve_spec, rmse = fit_trajectory_to_curve(u, vals)
        self.assertLess(rmse, 0.05)

        # Stagger pattern detection (3 entities staggered by 600 dms = 60ms)
        stagger_src = """!tb 10k
!c 1280x720@60 6000 #000000
!s s1 6000
#1 rect (0,0) box=(60,60) fill=#FFFFFF
#2 rect (0,100) box=(60,60) fill=#FFFFFF
#3 rect (0,200) box=(60,60) fill=#FFFFFF
>1000..+1500 #1.px = -100>100 ~bz(420,0,0,1000)
>1600..+1500 #2.px = -100>100 ~bz(420,0,0,1000)
>2200..+1500 #3.px = -100>100 ~bz(420,0,0,1000)
"""
        stagger_tp = parse_kine_tp(stagger_src)
        groups = detect_stagger_patterns(stagger_tp.tracks)
        self.assertGreaterEqual(len(groups), 1)
        self.assertEqual(groups[0]["stagger_dms"], 600)


class TestKineTPCLISubcommands(unittest.TestCase):
    """End-to-end CLI smoke tests for all tp-* subcommands."""

    def test_cli_tp_pipeline(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            out_kine = td / "compiled.kine"
            out_ktp = td / "decompiled.ktp"
            out_json = td / "timeline.json"
            out_rt = td / "roundtrip.ktp"
            patch_file = td / "fix.patch.ktp"
            out_patched = td / "patched.ktp"

            self.assertEqual(cli_main(["tp-validate", str(SHOWCASE_KTP)]), 0)
            self.assertEqual(cli_main(["tp-compile", str(SHOWCASE_KTP), "-o", str(out_kine)]), 0)
            self.assertTrue(out_kine.exists())

            self.assertEqual(cli_main(["tp-decompile", str(out_kine), "-o", str(out_ktp)]), 0)
            self.assertTrue(out_ktp.exists())

            self.assertEqual(
                cli_main(["tp-export-json", str(SHOWCASE_KTP), "-o", str(out_json), "--sample-fps", "30"]),
                0,
            )
            self.assertTrue(out_json.exists())
            data = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertEqual(data["schema"], "kine-tp-timeline-v1.0")

            self.assertEqual(cli_main(["tp-import-json", str(out_json), "-o", str(out_rt)]), 0)
            self.assertTrue(out_rt.exists())

            sha = canonical_sha256(SHOWCASE_KTP.read_text(encoding="utf-8"))
            patch_file.write_text(
                f"!patch base_sha={sha}\n>8000..+3000 #6.s = 0.85>1.10 ~u(w,250,750,g) >800\n",
                encoding="utf-8",
            )
            self.assertEqual(
                cli_main(["tp-patch", str(SHOWCASE_KTP), str(patch_file), "-o", str(out_patched)]),
                0,
            )
            self.assertIn("0.85>1.1", out_patched.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
