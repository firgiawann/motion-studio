"""Verify Planar 3D Tracker (<=1.5px reprojection gate), Blender export, Overscan & Pendulum Sway."""
from __future__ import annotations

import unittest

import numpy as np

from motion_studio.rigging import compute_min_safe_zoom, eval_dynamic_pendulum, integrate_piecewise_linear
from motion_studio.tracker3d import (
    cv2,
    decompose_homography_pose,
    estimate_homography_dlt,
    export_blender_bpy_script,
    reprojection_error_px,
    track_planar_sequence,
)


class TestTracker3DAndOverscan(unittest.TestCase):
    def test_numpy_dlt_synthetic_homography_under_1_5px(self) -> None:
        rng = np.random.default_rng(42)
        src = rng.uniform(low=[80, 80], high=[560, 400], size=(24, 2))
        H_true = np.array([[1.04, -0.03, 18.0], [0.025, 1.02, -11.0], [1.2e-5, -0.8e-5, 1.0]], dtype=np.float64)
        ones = np.ones((src.shape[0], 1))
        proj = (H_true @ np.hstack([src, ones]).T).T
        dst = proj[:, :2] / proj[:, 2:3] + rng.normal(0.0, 0.25, size=src.shape)

        rep = track_planar_sequence([], point_tracks=[(src, dst)], use_opencv=False)
        self.assertEqual(rep["backend"], "numpy_dlt")
        self.assertTrue(rep["planar_scene_only"])
        self.assertLessEqual(rep["max_reprojection_px"], 1.5)
        self.assertTrue(rep["passed_1_5px_gate"])

        bpy_src = export_blender_bpy_script(rep, fps=30)
        self.assertIn("cam.keyframe_insert", bpy_src)

    @unittest.skipUnless(cv2 is not None, "opencv-python-headless not installed")
    def test_opencv_orb_synthetic_planar_sequence_under_1_5px(self) -> None:
        rng = np.random.default_rng(7)
        h, w = 360, 480
        base = np.zeros((h, w), dtype=np.uint8)
        for _ in range(90):
            x, y = int(rng.integers(20, w - 20)), int(rng.integers(20, h - 20))
            r = int(rng.integers(6, 22))
            cv2.rectangle(base, (x - r, y - r), (x + r, y + r), int(rng.integers(90, 255)), -1)
        H1 = np.array([[1.0, -0.02, 12.0], [0.02, 1.0, -7.0], [0.0, 0.0, 1.0]], dtype=np.float64)
        H2 = np.array([[1.02, -0.03, 22.0], [0.03, 1.01, -13.0], [0.0, 0.0, 1.0]], dtype=np.float64)
        f1 = cv2.warpPerspective(base, H1, (w, h))
        f2 = cv2.warpPerspective(base, H2, (w, h))
        rep = track_planar_sequence([base, f1, f2], use_opencv=True)
        self.assertEqual(rep["backend"], "opencv_orb_ransac")
        self.assertLessEqual(rep["max_reprojection_px"], 1.5)
        self.assertTrue(rep["passed_1_5px_gate"])

    def test_overscan_and_pendulum_rigging(self) -> None:
        z0 = compute_min_safe_zoom(1080, 1920)
        z1 = compute_min_safe_zoom(1080, 1920, tx=25, roll_deg=4.0, yaw_deg=4.5, dof_blur_px=3.0)
        self.assertGreater(z1, z0)
        area = integrate_piecewise_linear([(0.0, 0.5), (2.0, 1.5)], 2.0)
        self.assertAlmostEqual(area, 2.0, places=5)
        sw = eval_dynamic_pendulum(1.2, [(0.0, 0.5), (2.0, 1.8)], [(0.0, 0.2), (1.0, 0.9)])
        self.assertIn("tx", sw)
        self.assertIn("yaw_deg", sw)


if __name__ == "__main__":
    unittest.main()
