"""ANC-1000 Aspect-Neutral Coordinate System, 2.5D/3D Vertical-FOV Camera,
so(3) Lie-Algebra Rotations, 4D Sutherland-Hodgman Frustum Clipping,
3x3 Planar Card Homography, and Hybrid Painter's + Local BSP Depth Sorting.

Implements KINE-SSA v4 spatial invariants:
- ANC-1000: Origin (0,0) at canvas center, +Y up, height = 1000 units, width = 1000 * (W/H).
- Symbolic edges: canvas.left, canvas.right, canvas.top, canvas.bottom, safe_area.*.
- Single terminal 26.6 fixed-point snap: P_26_6 = floor((P_anc * H * 64 + 500) / 1000).
- 3D Camera intrinsics anchored strictly to Vertical FOV (FOV_y): f_anc1000 = 500 / tan(FOV_y / 2).
- Continuous Perspective-to-Orthographic Dolly-Zoom blend (gamma in [0, 1]) for honest 3D charts.
- so(3) exponential/logarithm maps for gimbal-lock-free additive 3D rotations.
- 4D Homogeneous Sutherland-Hodgman frustum clipping + 3x3 planar homography + hybrid BSP sorter.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np


@dataclass(frozen=True)
class CanvasSpec:
    width: int = 1920
    height: int = 1080
    fps: int = 60

    @property
    def aspect(self) -> float:
        return self.width / float(self.height)

    @property
    def anc_width(self) -> float:
        return 1000.0 * self.aspect

    @property
    def anc_height(self) -> float:
        return 1000.0

    @property
    def left(self) -> float:
        return -500.0 * self.aspect

    @property
    def right(self) -> float:
        return 500.0 * self.aspect

    @property
    def top(self) -> float:
        return 500.0

    @property
    def bottom(self) -> float:
        return -500.0

    def safe_area(self, profile: str = "title") -> Tuple[float, float, float, float]:
        """Return (left, bottom, right, top) in ANC-1000 for title/action/shorts safe zones."""
        if profile == "shorts" or self.aspect < 1.0:
            return (self.left + 45.0, self.bottom + 210.0, self.right - 95.0, self.top - 120.0)
        if profile == "action":
            mx = 0.05 * self.anc_width
            my = 0.05 * self.anc_height
            return (self.left + mx, self.bottom + my, self.right - mx, self.top - my)
        mx = 0.08 * self.anc_width
        my = 0.08 * self.anc_height
        return (self.left + mx, self.bottom + my, self.right - mx, self.top - my)

    def symbolic_constants(self) -> Dict[str, float]:
        """Symbolic layout constants resolvable in KINE-SSA DSL expressions."""
        sl, sb, sr, st = self.safe_area("title")
        return {
            "canvas.left": self.left,
            "canvas.right": self.right,
            "canvas.top": self.top,
            "canvas.bottom": self.bottom,
            "canvas.width": self.anc_width,
            "canvas.height": self.anc_height,
            "safe.left": sl,
            "safe.bottom": sb,
            "safe.right": sr,
            "safe.top": st,
        }

    def anc_to_px_26_6(self, anc_x: float, anc_y: float) -> Tuple[int, int]:
        """Single terminal snap from ANC-1000 rational space to 26.6 subpixel integers."""
        px_x_anc = anc_x + 500.0 * self.aspect
        px_y_anc = 500.0 - anc_y
        x_26_6 = math.floor((px_x_anc * self.height * 64.0 + 500.0) / 1000.0)
        y_26_6 = math.floor((px_y_anc * self.height * 64.0 + 500.0) / 1000.0)
        return (x_26_6, y_26_6)

    def anc_to_px(self, anc_x: float, anc_y: float) -> Tuple[float, float]:
        x26, y26 = self.anc_to_px_26_6(anc_x, anc_y)
        return (x26 / 64.0, y26 / 64.0)

    def anc_len_to_px(self, anc_len: float) -> float:
        return (anc_len * self.height) / 1000.0

    def px_len_to_anc(self, px_len: float) -> float:
        return (px_len * 1000.0) / float(self.height)


# =========================================================================
# so(3) Lie-Algebra 3D Rotations (Gimbal-Lock-Free Additive 3D Tracks)
# =========================================================================

def so3_exp(omega_rad: Tuple[float, float, float]) -> np.ndarray:
    """Exponential map so(3) -> SO(3) via exact Rodrigues' formula."""
    wx, wy, wz = float(omega_rad[0]), float(omega_rad[1]), float(omega_rad[2])
    theta = math.sqrt(wx * wx + wy * wy + wz * wz)
    K = np.array(
        [[0.0, -wz, wy], [wz, 0.0, -wx], [-wy, wx, 0.0]],
        dtype=np.float64,
    )
    I = np.eye(3, dtype=np.float64)
    if theta < 1e-7:
        return I + K + 0.5 * (K @ K)
    s = math.sin(theta) / theta
    c = (1.0 - math.cos(theta)) / (theta * theta)
    return I + s * K + c * (K @ K)


def so3_log(R: np.ndarray) -> Tuple[float, float, float]:
    """Logarithm map SO(3) -> so(3) axis-angle vector in radians."""
    tr = float(np.trace(R))
    cos_t = max(-1.0, min(1.0, 0.5 * (tr - 1.0)))
    theta = math.acos(cos_t)
    if theta < 1e-7:
        return (
            0.5 * float(R[2, 1] - R[1, 2]),
            0.5 * float(R[0, 2] - R[2, 0]),
            0.5 * float(R[1, 0] - R[0, 1]),
        )
    s = theta / (2.0 * math.sin(theta))
    return (
        s * float(R[2, 1] - R[1, 2]),
        s * float(R[0, 2] - R[2, 0]),
        s * float(R[1, 0] - R[0, 1]),
    )


def so3_compose_additive(
    base_deg: Tuple[float, float, float],
    deltas_deg: Sequence[Tuple[float, float, float]],
) -> np.ndarray:
    """Compose base 3D rotation with additive so(3) impulse rotations without gimbal lock."""
    R = so3_exp(tuple(math.radians(a) for a in base_deg))
    for d in deltas_deg:
        R = so3_exp(tuple(math.radians(a) for a in d)) @ R
    return R


# =========================================================================
# 4D Homogeneous Sutherland-Hodgman Frustum Clipping
# =========================================================================

def _clip_plane_4d(poly: List[np.ndarray], plane_idx: int, sign: float) -> List[np.ndarray]:
    """Clip homogeneous polygon against sign * coord[plane_idx] + w >= 0."""
    if not poly:
        return []
    out: List[np.ndarray] = []
    n = len(poly)
    for i in range(n):
        a = poly[i]
        b = poly[(i + 1) % n]
        da = sign * float(a[plane_idx]) + float(a[3])
        db = sign * float(b[plane_idx]) + float(b[3])
        if da >= 0.0:
            out.append(a)
            if db < 0.0:
                denom = da - db
                t = da / denom if abs(denom) > 1e-12 else 0.0
                out.append(a + t * (b - a))
        elif db >= 0.0:
            denom = da - db
            t = da / denom if abs(denom) > 1e-12 else 0.0
            out.append(a + t * (b - a))
    return out


def clip_polygon_frustum_4d(verts_clip: np.ndarray) -> np.ndarray:
    """Exact 4D homogeneous Sutherland-Hodgman frustum clipping against all 6 planes (-w <= x,y,z <= w)."""
    poly = [verts_clip[i].astype(np.float64) for i in range(verts_clip.shape[0])]
    for axis in (0, 1, 2):
        poly = _clip_plane_4d(poly, axis, +1.0)
        poly = _clip_plane_4d(poly, axis, -1.0)
        if not poly:
            return np.zeros((0, 4), dtype=np.float64)
    return np.stack(poly, axis=0)


# =========================================================================
# 2.5D/3D Camera & Planar Card Homography
# =========================================================================

@dataclass
class Camera3D:
    """2.5D/3D Camera anchored strictly to Vertical FOV (FOV_y) in ANC-1000."""

    pos_x: float = 0.0
    pos_y: float = 0.0
    pos_z: float = 1200.0
    yaw_deg: float = 0.0
    pitch_deg: float = 0.0
    roll_deg: float = 0.0
    fov_y_deg: float = 45.24  # Yields f_anc1000 ~= 1200.0 -> 1:1 pixel plane at z=0 when pos_z=1200
    focus_dist: float = 1200.0
    aperture_fstop: float = 0.0  # 0 = infinite DOF (sharp)
    ortho_gamma: float = 1.0  # 1.0 = full perspective, -> 0.0 = orthographic dolly-zoom
    near_anc: float = 20.0
    far_anc: float = 20000.0

    @property
    def focal_anc1000(self) -> float:
        base_f = 500.0 / math.tan(math.radians(self.fov_y_deg) * 0.5)
        g = max(1e-4, min(1.0, self.ortho_gamma))
        return base_f / g

    @property
    def effective_pos_z(self) -> float:
        g = max(1e-4, min(1.0, self.ortho_gamma))
        return self.pos_z / g

    def view_matrix(self) -> np.ndarray:
        """4x4 world-to-camera matrix (right-handed, camera looks down -Z)."""
        yaw = math.radians(self.yaw_deg)
        pitch = math.radians(self.pitch_deg)
        roll = math.radians(self.roll_deg)

        cy, sy = math.cos(-yaw), math.sin(-yaw)
        cp, sp = math.cos(-pitch), math.sin(-pitch)
        cr, sr = math.cos(-roll), math.sin(-roll)

        ry = np.array([[cy, 0, sy, 0], [0, 1, 0, 0], [-sy, 0, cy, 0], [0, 0, 0, 1]], dtype=np.float64)
        rx = np.array([[1, 0, 0, 0], [0, cp, -sp, 0], [0, sp, cp, 0], [0, 0, 0, 1]], dtype=np.float64)
        rz = np.array([[cr, -sr, 0, 0], [sr, cr, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]], dtype=np.float64)
        t = np.array(
            [
                [1, 0, 0, -self.pos_x],
                [0, 1, 0, -self.pos_y],
                [0, 0, 1, -self.effective_pos_z],
                [0, 0, 0, 1],
            ],
            dtype=np.float64,
        )
        return rz @ rx @ ry @ t

    def projection_matrix(self, aspect: float) -> np.ndarray:
        """4x4 OpenGL-style clip-space projection matrix anchored to FOV_y."""
        f_anc = self.focal_anc1000
        fy = f_anc / 500.0
        fx = fy / max(1e-6, aspect)
        n = self.near_anc
        f = self.far_anc
        return np.array(
            [
                [fx, 0.0, 0.0, 0.0],
                [0.0, fy, 0.0, 0.0],
                [0.0, 0.0, -(f + n) / (f - n), -2.0 * f * n / (f - n)],
                [0.0, 0.0, -1.0, 0.0],
            ],
            dtype=np.float64,
        )

    def project_points(self, pts_anc: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Project (N, 3) ANC-1000 points -> (screen_x_anc, screen_y_anc, depth_d)."""
        v = self.view_matrix()
        n = pts_anc.shape[0]
        hom = np.ones((n, 4), dtype=np.float64)
        hom[:, :3] = pts_anc
        eye = hom @ v.T
        d = -eye[:, 2]
        safe_d = np.where(d > 1e-3, d, 1e-3)
        f = self.focal_anc1000
        sx = f * (eye[:, 0] / safe_d)
        sy = f * (eye[:, 1] / safe_d)
        return (sx, sy, d)

    def circle_of_confusion_anc(self, depth_d: np.ndarray) -> np.ndarray:
        if self.aperture_fstop <= 0.0:
            return np.zeros_like(depth_d, dtype=np.float64)
        f = self.focal_anc1000
        d0 = max(1.0, self.focus_dist / max(1e-4, self.ortho_gamma))
        safe_d = np.maximum(depth_d, 1.0)
        coc = np.abs((f * f / (self.aperture_fstop * max(1.0, d0 - f))) * ((safe_d - d0) / safe_d))
        return coc

    def chart_perspective_error(self, delta_z_anc: float) -> float:
        dist = max(1e-3, self.effective_pos_z)
        return abs(delta_z_anc) / dist


def compute_card_homography(
    cam: Camera3D,
    canvas: CanvasSpec,
    pos_x: float,
    pos_y: float,
    pos_z: float,
    rot_x_deg: float,
    rot_y_deg: float,
    rot_z_deg: float,
    w_anc: float,
    h_anc: float,
    src_w: int,
    src_h: int,
) -> Optional[Tuple[np.ndarray, Tuple[int, int, int, int], np.ndarray, float]]:
    """Compute exact 3x3 inverse homography (screen px -> src card px) for a 3D oriented card.

    Returns (h_inv_f32_9, (x0, y0, x1, y1), clipped_screen_poly, center_depth) or None if culled.
    """
    R = so3_exp((math.radians(rot_x_deg), math.radians(rot_y_deg), math.radians(rot_z_deg)))
    hw = 0.5 * w_anc
    hh = 0.5 * h_anc
    # 4 card corners in local ANC-1000: TL, TR, BR, BL (matching src pixel (0,0), (W,0), (W,H), (0,H))
    local_corners = np.array(
        [
            [-hw, +hh, 0.0],
            [+hw, +hh, 0.0],
            [+hw, -hh, 0.0],
            [-hw, -hh, 0.0],
        ],
        dtype=np.float64,
    )
    world_corners = (local_corners @ R.T) + np.array([pos_x, pos_y, pos_z], dtype=np.float64)

    # 4D homogeneous frustum clipping
    V = cam.view_matrix()
    P = cam.projection_matrix(canvas.aspect)
    VP = P @ V
    hom = np.ones((4, 4), dtype=np.float64)
    hom[:, :3] = world_corners
    clip_verts = hom @ VP.T
    clipped = clip_polygon_frustum_4d(clip_verts)
    if clipped.shape[0] < 3:
        return None

    # Compute screen pixel bbox from clipped frustum polygon
    ndc_x = clipped[:, 0] / clipped[:, 3]
    ndc_y = clipped[:, 1] / clipped[:, 3]
    scr_x = (ndc_x + 1.0) * 0.5 * canvas.width
    scr_y = (1.0 - ndc_y) * 0.5 * canvas.height
    x0 = max(0, int(math.floor(float(np.min(scr_x)))) - 2)
    y0 = max(0, int(math.floor(float(np.min(scr_y)))) - 2)
    x1 = min(canvas.width, int(math.ceil(float(np.max(scr_x)))) + 2)
    y1 = min(canvas.height, int(math.ceil(float(np.max(scr_y)))) + 2)
    if x0 >= x1 or y0 >= y1:
        return None

    # Build exact 3x3 forward homography H: src_px (u, v, 1) -> screen_px (x, y, w)
    # Using basis vectors of card in world space:
    # P_world(u, v) = P_TL + (u/src_w)*(P_TR - P_TL) + (v/src_h)*(P_BL - P_TL)
    p_tl = world_corners[0]
    du_world = (world_corners[1] - world_corners[0]) / max(1.0, float(src_w))
    dv_world = (world_corners[3] - world_corners[0]) / max(1.0, float(src_h))

    # Map world -> clip -> screen pixel homogeneous coordinates:
    # S_x = 0.5*W*(clip_x + clip_w), S_y = 0.5*H*(clip_w - clip_y), S_w = clip_w
    S = np.array(
        [
            [0.5 * canvas.width, 0.0, 0.0, 0.5 * canvas.width],
            [0.0, -0.5 * canvas.height, 0.0, 0.5 * canvas.height],
            [0.0, 0.0, 0.0, 1.0],
        ],
        dtype=np.float64,
    )
    M_world_to_scr = S @ VP  # 3x4
    col_u = M_world_to_scr @ np.array([du_world[0], du_world[1], du_world[2], 0.0])
    col_v = M_world_to_scr @ np.array([dv_world[0], dv_world[1], dv_world[2], 0.0])
    col_0 = M_world_to_scr @ np.array([p_tl[0], p_tl[1], p_tl[2], 1.0])
    H = np.column_stack([col_u, col_v, col_0])
    det = float(np.linalg.det(H))
    if abs(det) < 1e-12:
        return None
    H_inv = np.linalg.inv(H).astype(np.float32).reshape(9)

    center_eye = V @ np.array([pos_x, pos_y, pos_z, 1.0], dtype=np.float64)
    center_depth = float(-center_eye[2])
    poly_scr = np.column_stack([scr_x, scr_y])
    return (H_inv, (x0, y0, x1, y1), poly_scr, center_depth)


@dataclass
class Card3DSortItem:
    entity_id: str
    center: np.ndarray   # (3,) eye-space center
    normal: np.ndarray   # (3,) eye-space unit normal
    z_min: float         # min eye depth d = -z_eye
    z_max: float         # max eye depth d = -z_eye


def sort_cards_bsp(items: List[Card3DSortItem]) -> List[str]:
    """Hybrid Painter's + Local BSP plane-test depth sorter (back-to-front draw order).

    Non-overlapping depth intervals sort in O(N log N) by mean depth; overlapping
    intervals use exact half-space plane classification (local BSP) to resolve tilt overlap.
    """
    if len(items) <= 1:
        return [it.entity_id for it in items]

    # Sort descending by mean depth (farther objects drawn first)
    ordered = sorted(items, key=lambda it: 0.5 * (it.z_min + it.z_max), reverse=True)
    # Local pairwise BSP swap pass for overlapping z-intervals
    n = len(ordered)
    for _ in range(n):
        swapped = False
        for i in range(n - 1):
            a = ordered[i]
            b = ordered[i + 1]
            # Check if depth intervals overlap
            if a.z_min < b.z_max and b.z_min < a.z_max:
                # Test if b's center is behind a's plane relative to camera at origin (0,0,0)
                n_a = a.normal
                # Ensure normal faces camera
                if float(np.dot(n_a, -a.center)) < 0.0:
                    n_a = -n_a
                side_b = float(np.dot(n_a, b.center - a.center))
                if side_b < -1e-4:
                    # b is actually behind a -> b must be drawn BEFORE a
                    ordered[i], ordered[i + 1] = b, a
                    swapped = True
        if not swapped:
            break
    return [it.entity_id for it in ordered]
