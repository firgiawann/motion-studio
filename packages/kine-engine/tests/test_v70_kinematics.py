"""Comprehensive unit, numerical edge-case, and CLI tests for KINE Engine v7.0 Kinematics Tracker."""

from __future__ import annotations

import json
import math
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import List, Tuple

import numpy as np

from kine import __version__
from kine.temporal.kinematics_tracker import (
    compare_impulse_sharpness,
    estimate_camera_4dof_logpolar,
    extract_object_5dof,
    hungarian_min_cost,
    invert_speed_graph_segment,
    savitzky_golay_1d,
    segment_keyframes_1d,
    track_video_kinematics,
)
from kine.temporal.video_analyzer import analyze_video_frames_to_tp
from kine.visual_hunter import TIER_1_SUSPECTS, hunt_differential_frames


def _make_textured_canvas(h: int = 160, w: int = 240, seed: int = 42) -> np.ndarray:
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    base = (
        0.35 * np.sin(xx * 0.14 + 0.3) * np.cos(yy * 0.11 - 0.2)
        + 0.25 * np.sin((xx + yy) * 0.09)
        + 0.20 * np.cos((xx - 1.3 * yy) * 0.17)
        + 0.15 * rng.standard_normal((h, w))
    )
    norm = np.clip((base - base.min()) / max(1e-6, base.max() - base.min()), 0.0, 1.0)
    rgb = np.stack([norm * 220.0 + 15.0, norm * 190.0 + 30.0, norm * 240.0 + 10.0], axis=-1)
    return np.clip(rgb, 0, 255).astype(np.uint8)


def _warp_4dof_rgb(
    img: np.ndarray,
    dx: float = 0.0,
    dy: float = 0.0,
    zoom: float = 1.0,
    rot_deg: float = 0.0,
) -> np.ndarray:
    h, w, _ = img.shape
    cy, cx = (h - 1) * 0.5, (w - 1) * 0.5
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    rad = math.radians(rot_deg)
    c, s = math.cos(rad), math.sin(rad)
    u = (xx - cx - dx) / max(1e-6, zoom)
    v = (yy - cy - dy) / max(1e-6, zoom)
    xs = cx + (c * u + s * v)
    ys = cy + (-s * u + c * v)

    x0 = np.clip(np.floor(xs).astype(np.int32), 0, w - 1)
    y0 = np.clip(np.floor(ys).astype(np.int32), 0, h - 1)
    x1 = np.clip(x0 + 1, 0, w - 1)
    y1 = np.clip(y0 + 1, 0, h - 1)
    fx = np.clip(xs - x0, 0.0, 1.0)[..., None]
    fy = np.clip(ys - y0, 0.0, 1.0)[..., None]

    f = img.astype(np.float64)
    out = (
        f[y0, x0] * (1.0 - fx) * (1.0 - fy)
        + f[y0, x1] * fx * (1.0 - fy)
        + f[y1, x0] * (1.0 - fx) * fy
        + f[y1, x1] * fx * fy
    )
    return np.clip(out, 0, 255).astype(np.uint8)


def _draw_rotated_rect(
    canvas: np.ndarray,
    cx: float,
    cy: float,
    rw: float,
    rh: float,
    rot_deg: float,
    color: Tuple[int, int, int],
    opacity: float = 1.0,
) -> np.ndarray:
    h, w, _ = canvas.shape
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    rad = math.radians(-rot_deg)
    c, s = math.cos(rad), math.sin(rad)
    xr = c * (xx - cx) - s * (yy - cy)
    yr = s * (xx - cx) + c * (yy - cy)
    mask = (np.abs(xr) <= rw * 0.5) & (np.abs(yr) <= rh * 0.5)
    out = canvas.astype(np.float64).copy()
    col = np.array(color, dtype=np.float64)
    out[mask] = out[mask] * (1.0 - opacity) + col * opacity
    return np.clip(out, 0, 255).astype(np.uint8)


class TestKineV70Kinematics(unittest.TestCase):
    def test_version_is_7_0_0(self) -> None:
        self.assertGreaterEqual(int(__version__.split(".")[0]), 7)
        self.assertIn("SUSPECT_OVER_SMOOTHED_IMPULSE", TIER_1_SUSPECTS)

    def test_stage1_logpolar_4dof_camera_accuracy_and_edge_cases(self) -> None:
        base = _make_textured_canvas(160, 240, seed=11)
        warped = _warp_4dof_rgb(base, dx=9.5, dy=-6.25, zoom=1.08, rot_deg=5.0)
        res = estimate_camera_4dof_logpolar(base, warped, max_dim=160)
        self.assertTrue(all(math.isfinite(float(v)) for v in res.values()))
        self.assertLess(abs(res["dx_px"] - 9.5), 2.5)
        self.assertLess(abs(res["dy_px"] - (-6.25)), 2.5)
        self.assertLess(abs(res["zoom_scale"] - 1.08), 0.06)
        self.assertLess(abs(res["rot_deg"] - 5.0), 3.0)

        # Flat solid frames must never produce NaN/Inf
        flat = np.full((64, 64, 3), 128, dtype=np.uint8)
        res_flat = estimate_camera_4dof_logpolar(flat, flat)
        self.assertTrue(all(math.isfinite(float(v)) for v in res_flat.values()))
        self.assertEqual(res_flat["dx_px"], 0.0)
        self.assertEqual(res_flat["dy_px"], 0.0)
        self.assertEqual(res_flat["zoom_scale"], 1.0)

    def test_stage2_hungarian_exact_optimality_rectangular(self) -> None:
        cost = np.array(
            [
                [10.0, 2.0, 8.0, 9.0],
                [3.0, 9.0, 7.0, 1.0],
                [8.0, 6.0, 2.0, 5.0],
            ],
            dtype=np.float64,
        )
        pairs = hungarian_min_cost(cost)
        self.assertEqual(len(pairs), 3)
        total = sum(cost[r, c] for r, c in pairs)
        self.assertAlmostEqual(total, 5.0, places=6)

        self.assertEqual(hungarian_min_cost(np.zeros((0, 3))), [])
        self.assertEqual(hungarian_min_cost(np.zeros((3, 0))), [])

    def test_stage2_kalman_6d_and_occlusion_crossing(self) -> None:
        bg = np.full((120, 180, 3), 20, dtype=np.uint8)
        frames: List[np.ndarray] = []
        for i in range(18):
            f = bg.copy()
            ax = 25.0 + i * 7.5
            bx = 155.0 - i * 7.5
            if i not in (8, 9):
                f = _draw_rotated_rect(f, ax, 45.0, 24.0, 14.0, 0.0, (235, 60, 60), 1.0)
            f = _draw_rotated_rect(f, bx, 75.0, 24.0, 14.0, 0.0, (50, 220, 235), 1.0)
            frames.append(f)

        rep = track_video_kinematics(frames, fps=30.0)
        self.assertEqual(rep["kine_version"], "7.0.0")
        self.assertGreaterEqual(len(rep["objects"]), 2)
        long_tracks = [o for o in rep["objects"] if o["frame_count"] >= 14]
        self.assertGreaterEqual(len(long_tracks), 2)

    def test_stage3_5dof_rotation_scale_opacity_extraction(self) -> None:
        bg = np.full((120, 160, 3), 30, dtype=np.uint8)
        f1 = _draw_rotated_rect(bg, 80.0, 60.0, 46.0, 18.0, 32.0, (240, 200, 40), opacity=0.9)
        f2 = _draw_rotated_rect(bg, 80.0, 60.0, 46.0, 18.0, 32.0, (240, 200, 40), opacity=0.35)
        mask1 = np.mean(np.abs(f1.astype(np.float64) - bg.astype(np.float64)), axis=2) > 10.0
        mask2 = np.mean(np.abs(f2.astype(np.float64) - bg.astype(np.float64)), axis=2) > 10.0
        obs1 = extract_object_5dof(f1, bg, mask1, frame_idx=0, t_sec=0.0)
        obs2 = extract_object_5dof(f2, bg, mask2, frame_idx=1, t_sec=1.0 / 30.0)
        self.assertAlmostEqual(obs1.px, 0.0, delta=1.5)
        self.assertAlmostEqual(obs1.py, 0.0, delta=1.5)
        self.assertLess(abs(abs(obs1.rot_deg) - 32.0), 4.0)
        self.assertGreater(obs1.opacity, obs2.opacity)

    def test_stage4_savitzky_golay_and_4_rule_keyframe_splitting(self) -> None:
        fps = 30.0
        t = np.arange(90, dtype=np.float64) / fps
        x = np.zeros_like(t)
        for i in range(len(t)):
            if i < 15:
                x[i] = 0.0
            elif i <= 40:
                u = (i - 15) / 25.0
                x[i] = 100.0 * (3 * u * u - 2 * u * u * u)
            elif i <= 55:
                x[i] = 100.0
            elif i <= 80:
                u = (i - 55) / 25.0
                x[i] = 100.0 - 60.0 * (3 * u * u - 2 * u * u * u)
            else:
                x[i] = 40.0

        xs, vx, ax = savitzky_golay_1d(x, window=7, polyorder=3, dt=1.0 / fps)
        self.assertEqual(len(xs), len(x))
        self.assertTrue(np.all(np.isfinite(xs)))
        self.assertTrue(np.all(np.isfinite(vx)))
        self.assertTrue(np.all(np.isfinite(ax)))

        segs = segment_keyframes_1d(t, x)
        moving_segs = [(i0, i1, k) for (i0, i1, k) in segs if abs(x[i1] - x[i0]) > 20.0]
        self.assertGreaterEqual(len(moving_segs), 2)
        self.assertGreater(x[moving_segs[0][1]] - x[moving_segs[0][0]], 50.0)
        self.assertLess(x[moving_segs[-1][1]] - x[moving_segs[-1][0]], -30.0)

    def test_stage5_speed_graph_inversion_snappy_vs_floaty_and_overshoot(self) -> None:
        fps = 30.0
        n = 31
        t = np.arange(n, dtype=np.float64) / fps
        u = np.linspace(0.0, 1.0, n)

        y_snap = 100.0 * (1.0 - np.power(2.0, -10.0 * u))
        inv_snap = invert_speed_graph_segment(t, y_snap)
        self.assertGreater(inv_snap["gamma"], 2.0)
        self.assertLess(inv_snap["peak_at"], 0.35)
        self.assertEqual(inv_snap["onset"], "snap")

        y_lin = 100.0 * u
        inv_lin = invert_speed_graph_segment(t, y_lin)
        self.assertLess(inv_lin["gamma"], 1.4)
        self.assertEqual(inv_lin["onset"], "steady")

        y_over = 100.0 * (1.0 - np.exp(-3.0 * u) * np.cos(1.6 * math.pi * u))
        inv_over = invert_speed_graph_segment(t, y_over)
        self.assertTrue(inv_over["settle"].startswith("overshoot"))
        self.assertGreater(inv_over["overshoot_amp"], 0.03)

        y_smooth = 100.0 * (3 * u * u - 2 * u * u * u)
        imp = compare_impulse_sharpness(y_snap, y_smooth, t)
        self.assertTrue(imp["over_smoothed"])
        self.assertLess(imp["gamma_ratio"], 0.65)

    def test_visual_hunter_emits_tier1_over_smoothed_impulse(self) -> None:
        base = _make_textured_canvas(96, 144, seed=7)
        n = 25
        u = np.linspace(0.0, 1.0, n)
        ref_dx = 40.0 * (1.0 - np.power(2.0, -10.0 * u))
        out_dx = 40.0 * u
        ref_frames = [_warp_4dof_rgb(base, dx=float(d)) for d in ref_dx]
        out_frames = [_warp_4dof_rgb(base, dx=float(d)) for d in out_dx]
        sigs = hunt_differential_frames(ref_frames, out_frames, fps=30.0)
        codes = {s.code for s in sigs}
        self.assertIn("SUSPECT_OVER_SMOOTHED_IMPULSE", codes)
        for s in sigs:
            if s.code == "SUSPECT_OVER_SMOOTHED_IMPULSE":
                self.assertIn(s.code, TIER_1_SUSPECTS)

    def test_video_analyzer_emits_cam_py_on_vertical_pan(self) -> None:
        base = _make_textured_canvas(120, 160, seed=19)
        frames = [_warp_4dof_rgb(base, dx=0.0, dy=float(i * 2.5)) for i in range(16)]
        res = analyze_video_frames_to_tp(frames, fps=30.0)
        cam_chans = {tr.chan for tr in res.tp_program.tracks if tr.target_id == "cam"}
        self.assertIn("py", cam_chans)

    def test_cli_track_kinematics_subprocess(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            mp4_path = td_path / "sample.mp4"
            out_json = td_path / "kinematics.json"
            bg = np.full((120, 160, 3), 24, dtype=np.uint8)
            raw_bytes = bytearray()
            for i in range(18):
                fr = _draw_rotated_rect(bg, 25.0 + i * 6.5, 60.0, 24.0, 20.0, 0.0, (239, 68, 68), 1.0)
                raw_bytes.extend(fr.tobytes())
            cmd_gen = [
                "ffmpeg", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
                "-s", "160x120", "-r", "30", "-i", "pipe:0",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", str(mp4_path),
            ]
            subprocess.run(cmd_gen, input=bytes(raw_bytes), check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

            proc = subprocess.run(
                [
                    sys.executable, "-m", "kine.cli", "track-kinematics",
                    str(mp4_path), "-o", str(out_json), "--max-width", "160",
                ],
                check=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            data = json.loads(proc.stdout)
            self.assertEqual(data["kine_version"], "7.0.0")
            self.assertTrue(out_json.exists())
            self.assertGreaterEqual(data["frames"], 15)
            self.assertGreaterEqual(len(data["objects"]), 1)


if __name__ == "__main__":
    unittest.main()
