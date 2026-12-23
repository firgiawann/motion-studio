"""KINE Engine v10.3.0 Verification Suite:
1. Fixed `am_glide` & 6 Smooth Flow Bezier presets (math + 3-way DSL/PY/TS parity).
2. Ergonomic `make_cam3d`, `dolly_z`, `add_roll`, `set_dof`, and Z-Depth Auditor (`audit_z_depth` / `auditZDepth`).
3. Optical Flow Velocity Profile Auditor (`kine/flow_audit.py` & `kine flow-audit` CLI).
"""

from __future__ import annotations

import numpy as np

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from kine.curves import CURVE_PRESETS, curve_velocity_metrics
from kine.dsl import parse_kine
from kine.dag import compile_graph
from kine.flow_audit import audit_video_flow, compare_video_flow, recommend_smooth_curve
from kine.py_sdk import KineScene, curves, fx, make_cam3d
from kine.ts_bridge import load_kine_source

ROOT = Path(__file__).resolve().parent.parent


class TestV103SmoothCurves(unittest.TestCase):
    def test_am_glide_fixed_and_distinct_from_am_main(self):
        m_main = curve_velocity_metrics(CURVE_PRESETS["am_main"])
        m_glide = curve_velocity_metrics(CURVE_PRESETS["am_glide"])
        self.assertGreater(m_main["peak_velocity"], 4.0)
        self.assertLess(m_main["active_width_pct"], 40.0)
        # Fixed am_glide must be smooth continuous drift (~2.0x peak, >70% active width)
        self.assertLess(m_glide["peak_velocity"], 2.2)
        self.assertGreater(m_glide["active_width_pct"], 70.0)
        self.assertEqual(CURVE_PRESETS["am_glide"].params, CURVE_PRESETS["cont_drift"].params)

    def test_six_smooth_flow_presets_calibrated(self):
        expected = {
            "smooth_bell": (2.4, 3.0, 50.0),
            "balanced_flow": (2.1, 2.7, 55.0),
            "silky_out": (2.6, 3.3, 45.0),
            "soft_entry": (3.4, 4.5, 30.0),
            "soft_exit": (2.4, 3.1, 50.0),
            "cont_drift": (1.8, 2.2, 70.0),
        }
        for name, (lo_v, hi_v, min_w) in expected.items():
            self.assertIn(name, CURVE_PRESETS)
            m = curve_velocity_metrics(CURVE_PRESETS[name])
            self.assertGreaterEqual(m["peak_velocity"], lo_v, f"{name}: {m}")
            self.assertLessEqual(m["peak_velocity"], hi_v, f"{name}: {m}")
            self.assertGreaterEqual(m["active_width_pct"], min_w, f"{name}: {m}")

    def test_three_way_dsl_py_ts_smooth_curve_parity(self):
        # Python SDK
        sc = KineScene((320, 180), dur=2.0, fps=30, bg="#FFFFFF")
        cam = make_cam3d(sc, pos=(0, 0, 1200), fov=45.0)
        cam.dolly_z((0.0, 1.2), -300, curve=curves.smooth_bell)
        cam.dolly_z((0.7, 2.0), +250, curve=curves.balanced_flow)
        cam.add_roll((0.0, 1.0), 6.0, curve=curves.silky_out)
        cam.add_roll((0.8, 2.0), -6.0, curve=curves.cont_drift)
        sc.rect("bg", pos=(0, 0, -400), box=(600, 400), fill="#F8FAFC")
        sc.text("hero", pos=(0, 0, 0), txt="Smooth", size=40, fill="#111111")
        sc.rrect("fg", pos=(80, -20, 220), box=(100, 60), r=12, fill="#38BDF8")
        kine_py = sc.to_kine()
        for cname in ("~smooth_bell", "~balanced_flow", "~silky_out", "~cont_drift"):
            self.assertIn(cname, kine_py)
        prog = parse_kine(kine_py)
        graph = compile_graph(prog)
        self.assertGreaterEqual(len(graph.program.scenes), 1)

        # TypeScript SDK parity via Node.js
        with tempfile.TemporaryDirectory() as td:
            ts_file = Path(td) / "test_v103.ts"
            ts_file.write_text(
                f'''
import {{ KineScene, curves, makeCam3D }} from "{(ROOT / "ts_sdk" / "kine_sdk.ts").as_posix()}";
const sc = new KineScene({{ size: [320, 180], dur: 2.0, fps: 30, bg: "#FFFFFF" }});
const cam = makeCam3D(sc, {{ pos: [0, 0, 1200], fov: 45 }});
cam.dollyZ([0.0, 1.2], -300, curves.smoothBell);
cam.dollyZ([0.7, 2.0], 250, curves.balancedFlow);
cam.addRoll([0.0, 1.0], 6, curves.softEntry);
cam.addRoll([0.8, 2.0], -6, curves.softExit);
sc.rect("bg", {{ pos: [0, 0, -400], box: [600, 400], fill: "#F8FAFC" }});
sc.text("hero", {{ pos: [0, 0, 0], txt: "Smooth", size: 40, fill: "#111111" }});
sc.rrect("fg", {{ pos: [80, -20, 220], box: [100, 60], r: 12, fill: "#38BDF8" }});
const zrep = sc.auditZDepth();
if (!zrep.passed) throw new Error("TS auditZDepth failed: " + JSON.stringify(zrep));
export default sc;
''',
                encoding="utf-8",
            )
            kine_ts = load_kine_source(ts_file)
            for cname in ("~smooth_bell", "~balanced_flow", "~soft_entry", "~soft_exit"):
                self.assertIn(cname, kine_ts)
            compile_graph(parse_kine(kine_ts))


class TestV103ZDepthAuditor(unittest.TestCase):
    def test_detects_flat_z0_cam2d_mistake(self):
        sc = KineScene((640, 360), dur=2.0, fps=30)
        sc.use_camera_2d()
        sc.rect("a", pos=(0, 0), box=(100, 100), fill="#FFFFFF")
        sc.rect("b", pos=(50, 50), box=(100, 100), fill="#FF0000")
        sc.text("c", pos=(-50, 0), txt="Flat", size=32, fill="#000000")
        rep = sc.audit_z_depth()
        self.assertFalse(rep.passed)
        self.assertEqual(rep.camera_kind, "cam2d")
        self.assertEqual(rep.flat_z0_nodes, 3)
        self.assertTrue(any("WARN_CAM2D_FLAT_WORLD" in w for w in rep.warnings))
        self.assertTrue(any("WARN_FLAT_Z0_SCENE" in w for w in rep.warnings))

    def test_passes_true_3d_z_depth_scene(self):
        sc = KineScene((640, 360), dur=2.0, fps=30)
        cam = make_cam3d(sc, pos=(0, 0, 1200), fov=45.0, focus_dist=1200.0, aperture=2.8)
        cam.dolly_z((0.0, 2.0), -250, curve=curves.smooth_bell)
        sc.rect("bg", pos=(0, 0, -450), box=(1200, 800), fill="#FFFFFF")
        sc.text("hero", pos=(0, 0, 0), txt="Hero", size=48, fill="#111111")
        sc.rrect("fg", pos=(120, -40, 240), box=(160, 100), r=16, fill="#38BDF8")
        rep = sc.audit_z_depth()
        self.assertTrue(rep.passed, f"Expected pass, got {rep}")
        self.assertEqual(rep.camera_kind, "cam3d")
        self.assertEqual(rep.z_min, -450.0)
        self.assertEqual(rep.z_max, 240.0)
        self.assertEqual(rep.z_span, 690.0)


class TestV103OpticalFlowAudit(unittest.TestCase):
    def test_recommend_smooth_curve_classifier(self):
        self.assertEqual(recommend_smooth_curve([0.1] * 10), "hold_static")
        self.assertEqual(recommend_smooth_curve([12.0, 12.5, 11.8, 12.2, 12.1, 11.9, 12.4, 12.0, 12.3, 12.1]), "cont_drift")
        self.assertEqual(recommend_smooth_curve([35.0, 28.0, 18.0, 12.0, 9.0, 7.0, 6.0, 5.0, 4.5, 4.0]), "soft_entry")
        self.assertEqual(recommend_smooth_curve([3.0, 4.0, 5.0, 6.0, 8.0, 11.0, 15.0, 22.0, 30.0, 38.0]), "soft_exit")
        self.assertEqual(recommend_smooth_curve([2.0, 5.0, 10.0, 20.0, 36.0, 34.0, 18.0, 9.0, 5.0, 3.0]), "smooth_bell")

    def test_end_to_end_flow_audit_and_cli(self):
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            # Render a smooth 1.0s (30-frame) 3D cam3d video with continuous motion
            sc_ref = KineScene((320, 180), dur=1.0, fps=30, bg="#111827")
            cam_r = make_cam3d(sc_ref, pos=(0, 0, 1100), fov=45.0)
            cam_r.add_pan((0.0, 1.0), dx=520, dz=-260, curve=curves.cont_drift)
            sc_ref.rrect("card1", pos=(-80, 0, -100), box=(460, 300), r=12, fill="#38BDF8")
            sc_ref.rrect("card2", pos=(60, 20, 120), box=(380, 260), r=12, fill="#F59E0B")
            ref_kine = tdp / "ref.kine"
            ref_mp4 = tdp / "ref.mp4"
            ref_kine.write_text(sc_ref.to_kine(), encoding="utf-8")

            # Render a harsh/dead-stop candidate (moves in 0.15s then stops dead for 0.85s)
            sc_cand = KineScene((320, 180), dur=1.0, fps=30, bg="#111827")
            cam_c = make_cam3d(sc_cand, pos=(0, 0, 1100), fov=45.0)
            cam_c.add_pan((0.0, 0.15), dx=520, dz=-260, curve=curves.am_main)
            sc_cand.rrect("card1", pos=(-80, 0, -100), box=(460, 300), r=12, fill="#38BDF8")
            sc_cand.rrect("card2", pos=(60, 20, 120), box=(380, 260), r=12, fill="#F59E0B")
            cand_kine = tdp / "cand.kine"
            cand_mp4 = tdp / "cand.mp4"
            cand_kine.write_text(sc_cand.to_kine(), encoding="utf-8")

            for src_f, out_f in ((ref_kine, ref_mp4), (cand_kine, cand_mp4)):
                proc = subprocess.run(
                    [sys.executable, "-m", "kine", "render", str(src_f), "-o", str(out_f), "--workers", "1"],
                    cwd=str(ROOT),
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(proc.returncode, 0, f"Render failed: {proc.stderr}")

            # 1. Single-video flow audit
            rep = audit_video_flow(ref_mp4, block_size=10)
            self.assertEqual(rep["total_frames"], 30)
            self.assertEqual(len(rep["blocks"]), 3)
            self.assertEqual(rep["blocks"][0]["label"], "B01_I1")
            self.assertEqual(rep["blocks"][2]["label"], "B01_I3")

            # 2. Compare smooth ref vs harsh/dead-stop candidate
            cmp = compare_video_flow(ref_mp4, cand_mp4, block_size=10)
            self.assertEqual(cmp["mode"], "compare")
            self.assertGreater(cmp["candidate_summary"]["dead_frames"], cmp["reference_summary"]["dead_frames"])
            self.assertGreater(cmp["warning_count"], 0)

            # 3. CLI `kine flow-audit`
            out_json = tdp / "flow_report.json"
            cli_proc = subprocess.run(
                [sys.executable, "-m", "kine", "flow-audit", str(ref_mp4), str(cand_mp4), "-o", str(out_json)],
                cwd=str(ROOT),
                capture_output=True,
                text=True,
            )
            self.assertEqual(cli_proc.returncode, 0, f"CLI flow-audit failed: {cli_proc.stderr}")
            loaded = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertEqual(loaded["mode"], "compare")




class TestCam3DZeroZAndGridProjection(unittest.TestCase):
    """Regression tests for v10.3.0 Batch 2: pos_z==0 entities and grid MUST project via cam3d."""

    def test_pos_z_zero_entity_moves_and_scales_with_cam3d(self):
        from kine.rasterizer import render_frame_rgb8 as render_frame

        sc = KineScene((320, 240), dur=1.0, fps=10, bg="#000000")
        cam = make_cam3d(sc, pos=(0, 0, 1200), fov=50.0)
        sc.rect("r", pos=(0, 0, 0), box=(120, 120), fill="#FFFFFF")
        cam.add_pan((0.0, 1.0), dx=300, dy=0, curve="linear")
        cam.dolly_z((0.0, 1.0), -600, curve="linear")

        prog = parse_kine(sc.to_kine())
        graph = compile_graph(prog)
        f0 = render_frame(graph, 0.0)
        f1 = render_frame(graph, 1.0)

        m0 = f0[..., 0] > 128
        m1 = f1[..., 0] > 128
        self.assertGreater(int(m0.sum()), 100, "Rect must be visible at t=0")
        self.assertGreater(int(m1.sum()), 100, "Rect must be visible at t=1")

        ys0, xs0 = np.where(m0)
        ys1, xs1 = np.where(m1)
        # Camera moved +300 in X -> rect at pos_z=0 must shift LEFT on screen (smaller x)
        self.assertLess(float(xs1.mean()), float(xs0.mean()) - 30.0,
                        f"pos_z=0 rect froze instead of panning with cam3d! x0={xs0.mean():.1f}, x1={xs1.mean():.1f}")
        # Camera dollied 1200 -> 600 -> rect must appear significantly larger (height grows ~2x)
        h0 = float(ys0.max() - ys0.min())
        h1 = float(ys1.max() - ys1.min())
        self.assertGreater(h1, h0 * 1.4,
                           f"pos_z=0 rect did not scale with cam3d dolly! h0={h0:.1f}, h1={h1:.1f}")

    def test_grid_entity_projects_with_cam3d(self):
        from kine.rasterizer import render_frame_rgb8 as render_frame

        sc = KineScene((320, 240), dur=1.0, fps=10, bg="#000000")
        cam = make_cam3d(sc, pos=(0, 0, 1200), fov=50.0)
        sc.node("g", "grid", pos=(0, 0, 0), cols=6, rows=4, fill="#FFFFFF", stroke_w=4)
        cam.add_pan((0.0, 1.0), dx=250, dy=150, curve="linear")
        cam.add_roll((0.0, 1.0), 25.0, curve="linear")

        prog = parse_kine(sc.to_kine())
        graph = compile_graph(prog)
        f0 = render_frame(graph, 0.0)
        f1 = render_frame(graph, 1.0)

        diff = float(np.mean(np.abs(f1.astype(np.float32) - f0.astype(np.float32))))
        self.assertGreater(diff, 3.0,
                           f"Grid entity froze under cam3d pan+roll! mean_abs_diff={diff:.3f}")

    def test_fixed_hud_stays_pinned_under_cam3d(self):
        from kine.rasterizer import render_frame_rgb8 as render_frame

        sc = KineScene((320, 240), dur=1.0, fps=10, bg="#000000")
        cam = make_cam3d(sc, pos=(0, 0, 1200), fov=50.0)
        sc.rect("hud", pos=(0, 0), box=(80, 80), fill="#FF0000", fixed=True)
        cam.add_pan((0.0, 1.0), dx=400, dy=200, curve="linear")

        prog = parse_kine(sc.to_kine())
        graph = compile_graph(prog)
        f0 = render_frame(graph, 0.0)
        f1 = render_frame(graph, 1.0)
        diff = float(np.mean(np.abs(f1.astype(np.float32) - f0.astype(np.float32))))
        self.assertLess(diff, 0.01, f"fixed=true HUD should stay pinned under cam3d, diff={diff}")


if __name__ == "__main__":
    unittest.main()
