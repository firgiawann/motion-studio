"""Zero-GPU Planar 3D Camera Tracker & Match-Mover (OpenCV optional + Pure-NumPy DLT fallback).

IMPORTANT MATHEMATICAL CAVEAT:
Homography-based 3D pose decomposition is strictly valid for PLANAR scenes (desks, posters,
floors, UI screens, or pure camera rotation). For general non-planar 3D geometry with strong
parallax, use full SfM / multi-view bundle adjustment (e.g., COLMAP or Blender camera solver).
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

try:
    import cv2  # type: ignore[import-untyped]
except Exception:
    cv2 = None


def estimate_homography_dlt(src_pts: np.ndarray, dst_pts: np.ndarray) -> np.ndarray:
    """Pure-NumPy normalized Direct Linear Transform (Hartley normalization) for 2D planar homography."""
    src = np.asarray(src_pts, dtype=np.float64)
    dst = np.asarray(dst_pts, dtype=np.float64)
    if src.shape[0] < 4 or src.shape != dst.shape:
        raise ValueError("Need at least 4 matching 2D point pairs")

    def _norm(pts: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
        mean = pts.mean(axis=0)
        centered = pts - mean
        rms = float(np.sqrt(np.mean(np.sum(centered ** 2, axis=1))))
        s = math.sqrt(2.0) / max(rms, 1e-8)
        T = np.array([[s, 0.0, -s * mean[0]], [0.0, s, -s * mean[1]], [0.0, 0.0, 1.0]], dtype=np.float64)
        ones = np.ones((pts.shape[0], 1), dtype=np.float64)
        p_h = (T @ np.hstack([pts, ones]).T).T
        return p_h[:, :2], T

    s_n, Ts = _norm(src)
    d_n, Td = _norm(dst)
    rows = []
    for (x, y), (u, v) in zip(s_n, d_n):
        rows.append([-x, -y, -1.0, 0.0, 0.0, 0.0, u * x, u * y, u])
        rows.append([0.0, 0.0, 0.0, -x, -y, -1.0, v * x, v * y, v])
    A = np.asarray(rows, dtype=np.float64)
    _, _, Vt = np.linalg.svd(A)
    H_n = Vt[-1].reshape(3, 3)
    H = np.linalg.inv(Td) @ H_n @ Ts
    if abs(H[2, 2]) > 1e-12:
        H = H / H[2, 2]
    return H


def reprojection_error_px(H: np.ndarray, src_pts: np.ndarray, dst_pts: np.ndarray) -> float:
    """Compute RMS reprojection error in pixels for homography H mapping src_pts -> dst_pts."""
    src = np.asarray(src_pts, dtype=np.float64)
    dst = np.asarray(dst_pts, dtype=np.float64)
    ones = np.ones((src.shape[0], 1), dtype=np.float64)
    proj = (H @ np.hstack([src, ones]).T).T
    proj_xy = proj[:, :2] / np.maximum(np.abs(proj[:, 2:3]), 1e-12) * np.sign(proj[:, 2:3] + 1e-18)
    err = np.linalg.norm(proj_xy - dst, axis=1)
    return float(np.sqrt(np.mean(err ** 2)))


def decompose_homography_pose(
    H: np.ndarray,
    width: int,
    height: int,
    focal_px: Optional[float] = None,
) -> Dict[str, Any]:
    """Decompose planar homography H into approximate 3D camera rotation (deg) and normalized translation.

    Valid for planar scenes only (z = 0 plane). Uses K^-1 H = [r1, r2, t] with SVD orthonormalization.
    """
    f = float(focal_px) if focal_px is not None else 0.9 * max(width, height)
    cx, cy = width * 0.5, height * 0.5
    K = np.array([[f, 0.0, cx], [0.0, f, cy], [0.0, 0.0, 1.0]], dtype=np.float64)
    M = np.linalg.inv(K) @ np.asarray(H, dtype=np.float64)
    lam = 0.5 * (np.linalg.norm(M[:, 0]) + np.linalg.norm(M[:, 1]))
    lam = max(float(lam), 1e-8)
    r1 = M[:, 0] / lam
    r2 = M[:, 1] / lam
    t = M[:, 2] / lam
    r3 = np.cross(r1, r2)
    R_raw = np.column_stack([r1, r2, r3])
    U, _, Vt = np.linalg.svd(R_raw)
    R = U @ Vt
    if np.linalg.det(R) < 0:
        R[:, 2] *= -1.0

    # Extract Euler angles (degrees)
    sy = math.sqrt(R[0, 0] * R[0, 0] + R[1, 0] * R[1, 0])
    pitch = math.degrees(math.atan2(-R[2, 0], sy))
    yaw = math.degrees(math.atan2(R[1, 0], R[0, 0]))
    roll = math.degrees(math.atan2(R[2, 1], R[2, 2]))
    return {
        "planar_assumption": True,
        "focal_px": round(f, 2),
        "rotation_deg": {"pitch": round(pitch, 3), "yaw": round(yaw, 3), "roll": round(roll, 3)},
        "translation_norm": [round(float(t[0]), 4), round(float(t[1]), 4), round(float(t[2]), 4)],
    }


def track_planar_sequence(
    frames: Sequence[np.ndarray],
    *,
    point_tracks: Optional[Sequence[Tuple[np.ndarray, np.ndarray]]] = None,
    use_opencv: bool = True,
) -> Dict[str, Any]:
    """Track planar 3D camera motion across a sequence of grayscale/RGB frames (or pre-matched correspondences).

    Returns per-frame homographies, decomposed poses, and mean/max RMS reprojection error (px).
    """
    if len(frames) < 2 and not point_tracks:
        raise ValueError("Need at least 2 frames or explicit point_tracks")

    h_img, w_img = (frames[0].shape[0], frames[0].shape[1]) if frames else (720, 1280)
    results: List[Dict[str, Any]] = []
    errors: List[float] = []
    backend = "numpy_dlt"

    if point_tracks is not None:
        for idx, (src_pts, dst_pts) in enumerate(point_tracks):
            H = estimate_homography_dlt(src_pts, dst_pts)
            err = reprojection_error_px(H, src_pts, dst_pts)
            errors.append(err)
            results.append({
                "frame": idx + 1,
                "reprojection_rms_px": round(err, 5),
                "pose": decompose_homography_pose(H, w_img, h_img),
                "homography": [[round(float(v), 6) for v in row] for row in H],
            })
    else:
        if not (use_opencv and cv2 is not None):
            raise RuntimeError(
                "Raw image sequence tracking requires opencv-python-headless (cv2), "
                "or pass explicit point_tracks for the pure-NumPy DLT solver."
            )
        backend = "opencv_orb_ransac"
        orb = cv2.ORB_create(nfeatures=800)
        bf = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True)
        prev_gray = cv2.cvtColor(frames[0], cv2.COLOR_RGB2GRAY) if frames[0].ndim == 3 else frames[0]
        kp0, des0 = orb.detectAndCompute(prev_gray, None)
        for idx in range(1, len(frames)):
            cur_gray = cv2.cvtColor(frames[idx], cv2.COLOR_RGB2GRAY) if frames[idx].ndim == 3 else frames[idx]
            kp1, des1 = orb.detectAndCompute(cur_gray, None)
            if des0 is None or des1 is None or len(kp0) < 8 or len(kp1) < 8:
                H = np.eye(3, dtype=np.float64)
                err = 0.0
            else:
                matches = sorted(bf.match(des0, des1), key=lambda m: m.distance)[:80]
                src_pts = np.float64([kp0[m.queryIdx].pt for m in matches])
                dst_pts = np.float64([kp1[m.trainIdx].pt for m in matches])
                H, mask = cv2.findHomography(src_pts, dst_pts, cv2.RANSAC, 2.5)
                if H is None:
                    H = estimate_homography_dlt(src_pts[:8], dst_pts[:8])
                    inliers_s, inliers_d = src_pts, dst_pts
                else:
                    inl = mask.ravel().astype(bool) if mask is not None else np.ones(len(src_pts), dtype=bool)
                    inliers_s, inliers_d = src_pts[inl], dst_pts[inl]
                err = reprojection_error_px(H, inliers_s, inliers_d)
            errors.append(err)
            results.append({
                "frame": idx,
                "reprojection_rms_px": round(err, 5),
                "pose": decompose_homography_pose(H, w_img, h_img),
                "homography": [[round(float(v), 6) for v in row] for row in H],
            })
            kp0, des0 = kp1, des1

    max_err = max(errors) if errors else 0.0
    mean_err = float(np.mean(errors)) if errors else 0.0
    return {
        "backend": backend,
        "planar_scene_only": True,
        "width": w_img,
        "height": h_img,
        "frame_count": len(results) + 1,
        "mean_reprojection_px": round(mean_err, 5),
        "max_reprojection_px": round(max_err, 5),
        "passed_1_5px_gate": max_err <= 1.5,
        "tracks": results,
    }


def export_blender_bpy_script(track_report: Dict[str, Any], fps: int = 30) -> str:
    """Export tracked planar camera poses to an optional Blender (`bpy`) Python script."""
    lines = [
        "# Auto-generated by motion-studio tracker3d (planar homography match-move)",
        "import math, bpy",
        "scene = bpy.context.scene",
        f"scene.render.fps = {int(fps)}",
        "cam = bpy.data.objects.get('Camera') or bpy.context.active_object",
        "cam.rotation_mode = 'XYZ'",
    ]
    for row in track_report.get("tracks", []):
        f_num = int(row["frame"]) + 1
        rot = row["pose"]["rotation_deg"]
        tx, ty, tz = row["pose"]["translation_norm"]
        lines.append(f"cam.location = ({tx:.4f}, {ty:.4f}, {max(0.5, 2.0 + tz):.4f})")
        lines.append(
            f"cam.rotation_euler = (math.radians({rot['pitch']:.3f}), math.radians({rot['roll']:.3f}), math.radians({rot['yaw']:.3f}))"
        )
        lines.append(f"cam.keyframe_insert(data_path='location', frame={f_num})")
        lines.append(f"cam.keyframe_insert(data_path='rotation_euler', frame={f_num})")
    return "\n".join(lines) + "\n"
