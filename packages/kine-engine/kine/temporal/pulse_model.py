"""KINE-PULSE v1.0: Multi-Rate Event-Gated Perception, Unified 1D-LRU (Diagonal SSM),
Closed-Form Ridge Warm-Start, Edge-Affinity Re-ID MLP, and Amortized Mahalanobis-Huber-LM
Inverse-Physics Solver for KINE Engine v5.4-TP.

Zero mandatory external dependencies beyond core KINE v5.4 (numpy >= 1.24, Pillow >= 10.0).
Optional acceleration automatically uses OpenCV (cv2) when installed, with pure-NumPy fallbacks.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from kine.curves import CurveSpec, Jet, eval_curve, synthesize_universal_curve

try:
    import cv2 as _cv2  # type: ignore
except ImportError:  # pragma: no cover
    _cv2 = None


PULSE_SCHEMA_VERSION = "1.0"
CURVE_FAMILIES: Tuple[str, ...] = ("linear", "step", "universal", "spring", "bezier")
BOUNDARY_TYPES: Tuple[str, ...] = ("none", "whip_pan", "trans_whip", "hard_cut", "micro_flash")


# ==============================================================================
# 1. TIER-0 PERCEPTION: 8-DOF HOMOGRAPHY, PSF BLUR SENSOR, M_FIX & APPEARANCE
# ==============================================================================

def _to_gray_f32(frame_rgb: np.ndarray) -> np.ndarray:
    arr = np.asarray(frame_rgb, dtype=np.float32)
    if arr.ndim == 3:
        return 0.299 * arr[..., 0] + 0.587 * arr[..., 1] + 0.114 * arr[..., 2]
    return arr


def compute_sharp_edge_fix_mask(frame_rgb: np.ndarray, flow_mag: Optional[np.ndarray] = None) -> np.ndarray:
    """Detect sharp high-frequency screen-space text/UI regions (`M_fix`) for clean `M_bg` masking."""
    gray = _to_gray_f32(frame_rgb)
    gx = np.zeros_like(gray)
    gy = np.zeros_like(gray)
    gx[:, 1:-1] = 0.5 * (gray[:, 2:] - gray[:, :-2])
    gy[1:-1, :] = 0.5 * (gray[2:, :] - gray[:-2, :])
    grad = np.hypot(gx, gy)
    thresh = max(18.0, float(np.percentile(grad, 92)))
    sharp = grad >= thresh
    if flow_mag is not None and flow_mag.shape == sharp.shape:
        sharp = sharp & (flow_mag < 1.2)
    return sharp


def estimate_camera_homography_8dof(
    frame_a: np.ndarray,
    frame_b: np.ndarray,
    bg_mask: Optional[np.ndarray] = None,
) -> Dict[str, float]:
    """Two-Pass IRLS/RANSAC camera decomposition returning pan, zoom (log-scale), rotation, and confidence.

    Separates global camera motion (8-DoF homography / 6-DoF affine) from local foreground objects.
    Falls back to pure-NumPy 2D FFT phase correlation if OpenCV or keypoints are insufficient.
    """
    ga = _to_gray_f32(frame_a)
    gb = _to_gray_f32(frame_b)
    h, w = ga.shape[:2]

    if _cv2 is not None and h >= 24 and w >= 24:
        mask_u8 = None
        if bg_mask is not None and bg_mask.shape == (h, w):
            mask_u8 = (bg_mask.astype(np.uint8) * 255)
        ua = np.clip(ga, 0, 255).astype(np.uint8)
        ub = np.clip(gb, 0, 255).astype(np.uint8)
        pts_a = _cv2.goodFeaturesToTrack(
            ua, maxCorners=180, qualityLevel=0.015, minDistance=8, mask=mask_u8, blockSize=5
        )
        if pts_a is not None and len(pts_a) >= 8:
            pts_b, st, _err = _cv2.calcOpticalFlowPyrLK(
                ua, ub, pts_a, None, winSize=(21, 21), maxLevel=3,
                criteria=(_cv2.TERM_CRITERIA_EPS | _cv2.TERM_CRITERIA_COUNT, 20, 0.03),
            )
            ok = (st.reshape(-1) == 1)
            pa = pts_a[ok].reshape(-1, 2)
            pb = pts_b[ok].reshape(-1, 2)
            if len(pa) >= 6:
                # Pass 1: RANSAC affine/partial-affine for robust pan+zoom+rot
                M, inliers = _cv2.estimateAffinePartial2D(
                    pa, pb, method=_cv2.RANSAC, ransacReprojThreshold=2.5, maxIters=200, confidence=0.98
                )
                if M is not None and inliers is not None and int(inliers.sum()) >= 5:
                    inl = inliers.reshape(-1).astype(bool)
                    inlier_ratio = float(inl.mean())
                    # Decompose similarity transform around image center
                    cx, cy = 0.5 * w, 0.5 * h
                    a00, a01, tx = float(M[0, 0]), float(M[0, 1]), float(M[0, 2])
                    a10, a11, ty = float(M[1, 0]), float(M[1, 1]), float(M[1, 2])
                    scale = max(0.5, min(2.0, math.hypot(a00, a10)))
                    rot_rad = math.atan2(a10, a00)
                    # Center-relative translation
                    ncx = a00 * cx + a01 * cy + tx
                    ncy = a10 * cx + a11 * cy + ty
                    dx = ncx - cx
                    dy = ncy - cy
                    # Check residual spread for parallax detection
                    pred = (pa[inl] @ M[:, :2].T) + M[:, 2]
                    res = np.hypot(*(pred - pb[inl]).T)
                    med_err = float(np.median(res))
                    # Optional 8-DoF homography check when residual is structured
                    persp = 0.0
                    if len(pa[inl]) >= 12 and med_err > 0.6:
                        H, hinl = _cv2.findHomography(pa, pb, _cv2.RANSAC, 3.0)
                        if H is not None and hinl is not None:
                            persp = float(math.hypot(H[2, 0] * w, H[2, 1] * h))
                    return {
                        "dx_px": round(dx, 4),
                        "dy_px": round(dy, 4),
                        "zoom_scale": round(scale, 6),
                        "log_zoom": round(math.log(max(1e-4, scale)), 6),
                        "rot_deg": round(math.degrees(rot_rad), 4),
                        "persp_norm": round(min(2.0, persp), 5),
                        "inlier_ratio": round(inlier_ratio, 4),
                        "reproj_err": round(med_err, 4),
                        "conf": round(max(0.0, min(1.0, inlier_ratio * math.exp(-0.25 * med_err))), 4),
                    }

    # Pure-NumPy 2D FFT phase correlation fallback
    step = max(1, min(h, w) // 160)
    a_s = ga[::step, ::step]
    b_s = gb[::step, ::step]
    hs, ws = a_s.shape
    if hs < 8 or ws < 8:
        return {
            "dx_px": 0.0, "dy_px": 0.0, "zoom_scale": 1.0, "log_zoom": 0.0,
            "rot_deg": 0.0, "persp_norm": 0.0, "inlier_ratio": 0.0, "reproj_err": 99.0, "conf": 0.0,
        }
    # v7.0: Pure-NumPy 4-DoF Log-Polar FFT rotation/zoom + inverse-warped sub-pixel translation
    from .kinematics_tracker import estimate_camera_4dof_logpolar

    res4 = estimate_camera_4dof_logpolar(frame_a, frame_b, max_dim=160)
    conf = float(res4.get("conf", 0.0))
    return {
        "dx_px": round(float(res4.get("dx_px", 0.0)), 4),
        "dy_px": round(float(res4.get("dy_px", 0.0)), 4),
        "zoom_scale": round(float(res4.get("zoom_scale", 1.0)), 6),
        "log_zoom": round(float(res4.get("log_zoom", 0.0)), 6),
        "rot_deg": round(float(res4.get("rot_deg", 0.0)), 4),
        "persp_norm": 0.0,
        "inlier_ratio": round(max(0.0, min(1.0, conf * 2.5)), 4),
        "reproj_err": round(max(0.0, (1.0 - min(1.0, conf)) * 3.0), 4),
        "conf": round(max(0.0, min(1.0, conf)), 4),
    }


def estimate_psf_motion_blur(
    frame_rgb: np.ndarray,
    vx_hint: float = 0.0,
    vy_hint: float = 0.0,
    shutter_angle_deg: float = 180.0,
) -> Dict[str, float]:
    """Estimate directional PSF motion blur anisotropy as a sub-frame velocity sensor.

    Uses structure-tensor eigenvalue ratio and directional gradient attenuation.
    Returns smear_len_px, unit direction (ux, uy), implied velocity (vx_psf, vy_psf),
    and anisotropic covariance axes (sigma_par, sigma_perp).
    """
    gray = _to_gray_f32(frame_rgb)
    h, w = gray.shape[:2]
    if h < 8 or w < 8:
        return {
            "smear_len_px": 0.0, "ux": 1.0, "uy": 0.0,
            "vx_psf": 0.0, "vy_psf": 0.0, "anisotropy": 0.0,
            "sigma_par": 0.8, "sigma_perp": 0.8,
        }

    gx = np.zeros_like(gray)
    gy = np.zeros_like(gray)
    gx[:, 1:-1] = 0.5 * (gray[:, 2:] - gray[:, :-2])
    gy[1:-1, :] = 0.5 * (gray[2:, :] - gray[:-2, :])

    jxx = float(np.mean(gx * gx))
    jyy = float(np.mean(gy * gy))
    jxy = float(np.mean(gx * gy))
    trace = jxx + jyy
    disc = math.sqrt(max(0.0, (jxx - jyy) ** 2 + 4.0 * jxy * jxy))
    lam1 = 0.5 * (trace + disc)
    lam2 = 0.5 * (trace - disc)
    anisotropy = (lam1 - lam2) / max(1e-6, lam1 + lam2)

    # Motion blur attenuates gradients ALONG the motion direction -> motion axis is eigenvector of lam2
    speed_hint = math.hypot(vx_hint, vy_hint)
    if speed_hint > 1.5:
        ux = vx_hint / speed_hint
        uy = vy_hint / speed_hint
    else:
        angle_grad = 0.5 * math.atan2(2.0 * jxy, jxx - jyy)
        angle_motion = angle_grad + 0.5 * math.pi
        ux = math.cos(angle_motion)
        uy = math.sin(angle_motion)

    # Directional gradient drop vs orthogonal gradient estimates blur extent
    shutter_frac = max(0.15, min(0.95, shutter_angle_deg / 360.0))
    smear_est = 0.0
    if speed_hint > 1.5:
        smear_est = speed_hint * shutter_frac
    elif anisotropy > 0.35 and lam1 > 20.0:
        smear_est = max(0.0, (anisotropy - 0.35) * 40.0)

    vx_psf = smear_est * ux / shutter_frac if smear_est > 0.5 else vx_hint
    vy_psf = smear_est * uy / shutter_frac if smear_est > 0.5 else vy_hint

    # Anisotropic covariance: grows along motion axis under heavy smear
    sigma_perp = 0.65
    sigma_par = math.sqrt(0.65 ** 2 + (0.18 * smear_est) ** 2)

    return {
        "smear_len_px": round(smear_est, 4),
        "ux": round(ux, 5),
        "uy": round(uy, 5),
        "vx_psf": round(vx_psf, 4),
        "vy_psf": round(vy_psf, 4),
        "anisotropy": round(anisotropy, 5),
        "sigma_par": round(sigma_par, 4),
        "sigma_perp": round(sigma_perp, 4),
    }


def extract_appearance_descriptor(
    frame_rgb: np.ndarray,
    cx: float,
    cy: float,
    bw: float,
    bh: float,
) -> np.ndarray:
    """Fast 24-dim appearance token (YUV color stats + radial gradient + shape) for Re-ID EMA bank."""
    arr = np.asarray(frame_rgb, dtype=np.float32)
    h, w = arr.shape[:2]
    # Convert KINE Y-up centered coords to image pixels
    px = cx + 0.5 * w
    py = 0.5 * h - cy
    x0 = max(0, int(round(px - 0.5 * bw)))
    x1 = min(w, int(round(px + 0.5 * bw)))
    y0 = max(0, int(round(py - 0.5 * bh)))
    y1 = min(h, int(round(py + 0.5 * bh)))
    if x1 <= x0 + 1 or y1 <= y0 + 1:
        return np.zeros(40, dtype=np.float32)

    patch = arr[y0:y1, x0:x1] / 255.0
    if patch.ndim == 2:
        patch = np.repeat(patch[..., None], 3, axis=-1)

    r, g, b = patch[..., 0], patch[..., 1], patch[..., 2]
    y_ch = 0.299 * r + 0.587 * g + 0.114 * b
    u_ch = -0.14713 * r - 0.28886 * g + 0.436 * b
    v_ch = 0.615 * r - 0.51499 * g - 0.10001 * b

    # 3x3 color mean/std (6 dims) + 3-channel coarse hist (12 dims) + shape/grad (6 dims) = 24
    mean_std = np.array([
        float(y_ch.mean()), float(y_ch.std()),
        float(u_ch.mean()), float(u_ch.std()),
        float(v_ch.mean()), float(v_ch.std()),
    ], dtype=np.float32)

    hy, _ = np.histogram(y_ch, bins=4, range=(0.0, 1.0))
    hu, _ = np.histogram(u_ch, bins=4, range=(-0.5, 0.5))
    hv, _ = np.histogram(v_ch, bins=4, range=(-0.5, 0.5))
    norm = max(1.0, float(patch.shape[0] * patch.shape[1]))
    hists = np.concatenate([hy, hu, hv]).astype(np.float32) / norm

    # Edge energy
    gx = np.abs(np.diff(y_ch, axis=1)).mean() if y_ch.shape[1] > 1 else 0.0
    gy = np.abs(np.diff(y_ch, axis=0)).mean() if y_ch.shape[0] > 1 else 0.0
    aspect = bw / max(1.0, bh)
    area_n = (bw * bh) / max(1.0, float(w * h))
    # Inner vs outer luma contrast
    ph, pw = y_ch.shape
    iy0, iy1 = ph // 4, max(ph // 4 + 1, (3 * ph) // 4)
    ix0, ix1 = pw // 4, max(pw // 4 + 1, (3 * pw) // 4)
    inner = float(y_ch[iy0:iy1, ix0:ix1].mean())
    edge_stats = np.array([
        float(gx), float(gy), math.tanh(0.5 * math.log(max(1e-3, aspect))),
        math.sqrt(max(0.0, area_n)), inner, inner - float(y_ch.mean()),
    ], dtype=np.float32)

    # 2x2 spatial quadrant YUV means (12 dims) + 4-quadrant luma std (4 dims) -> total 40-dim spatial-aware descriptor!
    my = max(1, ph // 2)
    mx = max(1, pw // 2)
    quads = [
        (y_ch[:my, :mx], u_ch[:my, :mx], v_ch[:my, :mx]),
        (y_ch[:my, mx:], u_ch[:my, mx:], v_ch[:my, mx:]),
        (y_ch[my:, :mx], u_ch[my:, :mx], v_ch[my:, :mx]),
        (y_ch[my:, mx:], u_ch[my:, mx:], v_ch[my:, mx:]),
    ]
    q_feats = []
    for qy, qu, qv in quads:
        if qy.size > 0:
            q_feats.extend([float(qy.mean()), float(qu.mean()), float(qv.mean()), float(qy.std())])
        else:
            q_feats.extend([0.0, 0.0, 0.0, 0.0])
    desc = np.concatenate([mean_std, hists, edge_stats, np.array(q_feats, dtype=np.float32)]).astype(np.float32)
    nrm = float(np.linalg.norm(desc))
    if nrm > 1e-6:
        desc /= nrm
    return desc


def compute_boundary_frame_features(
    frames_rgb: Sequence[np.ndarray],
    cam_shifts: Sequence[Dict[str, float]],
    audio_flux: Optional[Sequence[float]] = None,
) -> np.ndarray:
    """Extract compact [T, 16] frame-level token matrix for Audio-Visual Boundary Head (`trans.whip` vs `whip_pan`)."""
    n = len(frames_rgb)
    feats = np.zeros((n, 16), dtype=np.float32)
    if n == 0:
        return np.zeros((0, 48), dtype=np.float32)

    # Tiny global embeddings (8x6 grid mean RGB downsampled -> 144D normalized)
    embeds = []
    lumas = []
    sharpness = []
    for f in frames_rgb:
        arr = np.asarray(f, dtype=np.float32) / 255.0
        g = _to_gray_f32(arr)
        lumas.append(float(g.mean()))
        lap = np.zeros_like(g)
        if g.shape[0] >= 3 and g.shape[1] >= 3:
            lap[1:-1, 1:-1] = (
                -4.0 * g[1:-1, 1:-1] + g[:-2, 1:-1] + g[2:, 1:-1] + g[1:-1, :-2] + g[1:-1, 2:]
            )
        sharpness.append(float(np.var(lap)))
        if _cv2 is not None:
            small = _cv2.resize(arr, (8, 6), interpolation=_cv2.INTER_AREA)
        else:
            ys = np.linspace(0, arr.shape[0] - 1, 6).astype(int)
            xs = np.linspace(0, arr.shape[1] - 1, 8).astype(int)
            small = arr[np.ix_(ys, xs)]
        vec = small.reshape(-1).astype(np.float32)
        vnorm = float(np.linalg.norm(vec))
        embeds.append(vec / max(1e-6, vnorm))

    emb = np.stack(embeds, axis=0)
    luma_arr = np.array(lumas, dtype=np.float32)
    sharp_arr = np.array(sharpness, dtype=np.float32)
    sharp_med = max(1e-6, float(np.median(sharp_arr)))

    for t in range(n):
        c = cam_shifts[t] if t < len(cam_shifts) else {}
        spd = math.hypot(float(c.get("dx_px", 0.0)), float(c.get("dy_px", 0.0)))
        log_z = float(c.get("log_zoom", 0.0))
        inlier = float(c.get("inlier_ratio", 0.0))

        # Cosine distance across adjacent frame and +/- 4..6 frame windows (crucial for whip-cut vs whip-pan!)
        t_prev = max(0, t - 1)
        t_m4 = max(0, t - 4)
        t_p4 = min(n - 1, t + 4)
        t_m6 = max(0, t - 6)
        t_p6 = min(n - 1, t + 6)
        cos_adj = float(1.0 - np.dot(emb[t_prev], emb[t]))
        cos_w4 = float(1.0 - np.dot(emb[t_m4], emb[t_p4]))
        cos_w6 = float(1.0 - np.dot(emb[t_m6], emb[t_p6]))
        # Similarity of t with pre vs post window
        cos_pre_t = float(1.0 - np.dot(emb[t_m4], emb[t]))
        cos_post_t = float(1.0 - np.dot(emb[t], emb[t_p4]))

        luma_d = float(luma_arr[t] - luma_arr[t_prev])
        w_lumas = luma_arr[max(0, t - 4):min(n, t + 5)]
        luma_spike = float(luma_arr[t] - float(np.median(w_lumas)))
        sharp_ratio = float(sharp_arr[t] / sharp_med)
        flux = float(audio_flux[t]) if (audio_flux is not None and t < len(audio_flux)) else 0.0

        # Local frame diff energy
        f_prev = _to_gray_f32(frames_rgb[t_prev])
        f_cur = _to_gray_f32(frames_rgb[t])
        mad = float(np.mean(np.abs(f_cur - f_prev)) / 255.0)
        # Pixel intensity std change
        std_d = float(abs(f_cur.std() - f_prev.std()) / 255.0)

        feats[t] = np.array([
            min(5.0, spd / 20.0),
            min(2.0, abs(log_z) * 10.0),
            inlier,
            cos_adj,
            cos_w4,
            cos_w6,
            cos_pre_t,
            cos_post_t,
            luma_d,
            luma_spike,
            min(4.0, sharp_ratio),
            math.log1p(sharp_ratio),
            mad,
            std_d,
            min(5.0, flux),
            float(min(1.0, spd / 50.0)) * cos_w6,  # Whip-cut interaction feature
        ], dtype=np.float32)

    # Build 3-frame temporal context [t-1, t, t+1] -> [T, 48] so model sees whip-edge vs isolated hard_cut!
    ctx = np.zeros((n, 48), dtype=np.float32)
    for t in range(n):
        tp = max(0, t - 1)
        tn = min(n - 1, t + 1)
        ctx[t, :16] = feats[tp]
        ctx[t, 16:32] = feats[t]
        ctx[t, 32:48] = feats[tn]
    return ctx


def consolidate_boundary_predictions(preds: List[Dict[str, Any]], whip_radius: int = 2) -> List[Dict[str, Any]]:
    """Temporal hysteresis post-processing: suppresses spurious hard_cut labels adjacent to a trans_whip."""
    n = len(preds)
    if n == 0:
        return preds
    out = [dict(p) for p in preds]
    whip_frames = {i for i, p in enumerate(out) if p["label"] == "trans_whip"}
    for i, p in enumerate(out):
        if p["label"] == "hard_cut":
            if any(abs(i - wf) <= whip_radius for wf in whip_frames):
                p["label"] = "trans_whip"
                p["hysteresis_merged"] = True
    return out


class FrozenONNXEmbedder:
    """Optional Tier-1 Frozen ONNX visual backbone (e.g. MobileNetV2/RepViT) via onnxruntime CPU."""

    def __init__(self, onnx_path: Path) -> None:
        import onnxruntime as ort  # type: ignore
        self.sess = ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])
        self.in_name = self.sess.get_inputs()[0].name
        self.out_name = self.sess.get_outputs()[0].name

    def embed_patch(self, rgb: np.ndarray) -> np.ndarray:
        if _cv2 is not None:
            img = _cv2.resize(rgb, (224, 224), interpolation=_cv2.INTER_LINEAR).astype(np.float32) / 255.0
        else:
            ys = np.linspace(0, rgb.shape[0] - 1, 224).astype(int)
            xs = np.linspace(0, rgb.shape[1] - 1, 224).astype(int)
            img = rgb[np.ix_(ys, xs)].astype(np.float32) / 255.0
        mean = np.array([0.485, 0.456, 0.406], dtype=np.float32)
        std = np.array([0.229, 0.224, 0.225], dtype=np.float32)
        img = (img - mean) / std
        x = np.transpose(img, (2, 0, 1))[None, :, :, :]
        vec = self.sess.run([self.out_name], {self.in_name: x})[0].reshape(-1).astype(np.float32)
        nrm = float(np.linalg.norm(vec))
        return vec / max(1e-6, nrm)


# ==============================================================================
# 2. CLOSED-FORM RIDGE WARM-START (CPU <15s)
# ==============================================================================

@dataclass
class ClosedFormRidge:
    W: np.ndarray = field(default_factory=lambda: np.zeros((1, 1), dtype=np.float32))
    b: np.ndarray = field(default_factory=lambda: np.zeros((1,), dtype=np.float32))
    x_mean: np.ndarray = field(default_factory=lambda: np.zeros((1,), dtype=np.float32))
    x_std: np.ndarray = field(default_factory=lambda: np.ones((1,), dtype=np.float32))

    def fit(self, X: np.ndarray, Y: np.ndarray, lam: float = 1e-2) -> "ClosedFormRidge":
        Xf = np.asarray(X, dtype=np.float64)
        Yf = np.asarray(Y, dtype=np.float64)
        if Yf.ndim == 1:
            Yf = Yf[:, None]
        self.x_mean = Xf.mean(axis=0).astype(np.float32)
        std = Xf.std(axis=0)
        std = np.where(std < 1e-6, 1.0, std)
        self.x_std = std.astype(np.float32)
        Xn = (Xf - self.x_mean) / self.x_std
        ones = np.ones((Xn.shape[0], 1), dtype=np.float64)
        Xa = np.hstack([Xn, ones])
        reg = lam * np.eye(Xa.shape[1], dtype=np.float64)
        reg[-1, -1] = 0.0  # Do not regularize bias
        sol = np.linalg.solve(Xa.T @ Xa + reg, Xa.T @ Yf)
        self.W = sol[:-1].astype(np.float32)
        self.b = sol[-1].astype(np.float32)
        return self

    def predict(self, X: np.ndarray) -> np.ndarray:
        Xn = (np.asarray(X, dtype=np.float32) - self.x_mean) / self.x_std
        return Xn @ self.W + self.b


# ==============================================================================
# 3. UNIFIED 1D-LRU (DIAGONAL LINEAR RECURRENT UNIT / SSM) — PURE NUMPY + BPTT
# ==============================================================================

def _sigmoid(x: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.clip(x, -30.0, 30.0)))


def _softmax(x: np.ndarray, axis: int = -1) -> np.ndarray:
    z = x - np.max(x, axis=axis, keepdims=True)
    e = np.exp(z)
    return e / np.maximum(np.sum(e, axis=axis, keepdims=True), 1e-12)


def _gelu(x: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    # Tanh approximation with exact derivative
    c = math.sqrt(2.0 / math.pi)
    u = c * (x + 0.044715 * x * x * x)
    th = np.tanh(np.clip(u, -15.0, 15.0))
    y = 0.5 * x * (1.0 + th)
    du = c * (1.0 + 3.0 * 0.044715 * x * x)
    dy = 0.5 * (1.0 + th) + 0.5 * x * (1.0 - th * th) * du
    return y.astype(np.float32), dy.astype(np.float32)


class LRULayer:
    """Single diagonal complex Linear Recurrent Unit (LRU) block with residual gated MLP.

    State update:
        h_t = lambda * h_{t-1} + gamma * (B @ x_t)
        y_t = Re(C @ h_t) + D * x_t
    where lambda = exp(-exp(nu_log) + i * exp(theta_log)), guaranteed |lambda| < 1.
    """

    def __init__(self, d_model: int, d_state: int, seed: int = 0) -> None:
        rng = np.random.default_rng(seed)
        self.d_model = d_model
        self.d_state = d_state

        # Stable initialization in ring r in [0.6, 0.99]
        u1 = rng.uniform(0.60, 0.98, size=(d_state,))
        u2 = rng.uniform(0.0, 1.0, size=(d_state,))
        r_log = np.log(-np.log(u1))
        theta_log = np.log(np.maximum(1e-3, 2.0 * math.pi * u2 * 0.25))

        s_in = 1.0 / math.sqrt(d_model)
        s_st = 1.0 / math.sqrt(2 * d_state)
        self.params: Dict[str, np.ndarray] = {
            "nu_log": r_log.astype(np.float32),
            "theta_log": theta_log.astype(np.float32),
            "B_re": (rng.standard_normal((d_state, d_model)) * s_in).astype(np.float32),
            "B_im": (rng.standard_normal((d_state, d_model)) * s_in).astype(np.float32),
            "C_re": (rng.standard_normal((d_model, d_state)) * s_st).astype(np.float32),
            "C_im": (rng.standard_normal((d_model, d_state)) * s_st).astype(np.float32),
            "D": np.ones((d_model,), dtype=np.float32) * 0.5,
            "W_out": (rng.standard_normal((d_model, d_model)) * s_in).astype(np.float32),
            "b_out": np.zeros((d_model,), dtype=np.float32),
        }

    def forward(self, x: np.ndarray) -> Tuple[np.ndarray, Dict[str, Any]]:
        """x: [B, T, D_model] -> y: [B, T, D_model]."""
        Bsz, T, D = x.shape
        N = self.d_state
        p = self.params

        neg_exp_nu = -np.exp(np.clip(p["nu_log"], -6.0, 2.5))
        theta = np.exp(np.clip(p["theta_log"], -6.0, 2.5))
        r = np.exp(neg_exp_nu)
        lam_re = (r * np.cos(theta)).astype(np.float32)
        lam_im = (r * np.sin(theta)).astype(np.float32)
        gamma = np.sqrt(np.maximum(1e-6, 1.0 - r * r)).astype(np.float32)

        # Input projection for all timesteps at once: [B, T, N]
        u_re = x @ p["B_re"].T
        u_im = x @ p["B_im"].T
        gu_re = u_re * gamma[None, None, :]
        gu_im = u_im * gamma[None, None, :]

        h_re = np.zeros((Bsz, T, N), dtype=np.float32)
        h_im = np.zeros((Bsz, T, N), dtype=np.float32)
        prev_re = np.zeros((Bsz, N), dtype=np.float32)
        prev_im = np.zeros((Bsz, N), dtype=np.float32)
        for t in range(T):
            cur_re = lam_re * prev_re - lam_im * prev_im + gu_re[:, t, :]
            cur_im = lam_re * prev_im + lam_im * prev_re + gu_im[:, t, :]
            h_re[:, t, :] = cur_re
            h_im[:, t, :] = cur_im
            prev_re, prev_im = cur_re, cur_im

        # Output: Re(C @ h_t) + D * x
        z = (h_re @ p["C_re"].T - h_im @ p["C_im"].T) + x * p["D"][None, None, :]
        act, act_grad = _gelu(z)
        out = act @ p["W_out"].T + p["b_out"][None, None, :] + x  # Residual

        cache = {
            "x": x, "u_re": u_re, "u_im": u_im,
            "h_re": h_re, "h_im": h_im,
            "lam_re": lam_re, "lam_im": lam_im, "r": r, "theta": theta,
            "gamma": gamma, "neg_exp_nu": neg_exp_nu,
            "act": act, "act_grad": act_grad,
        }
        return out, cache

    def backward(self, dout: np.ndarray, cache: Dict[str, Any]) -> Tuple[np.ndarray, Dict[str, np.ndarray]]:
        Bsz, T, D = dout.shape
        N = self.d_state
        p = self.params
        x = cache["x"]
        act = cache["act"]
        act_grad = cache["act_grad"]
        h_re, h_im = cache["h_re"], cache["h_im"]
        u_re, u_im = cache["u_re"], cache["u_im"]
        lam_re, lam_im = cache["lam_re"], cache["lam_im"]
        r, theta, gamma = cache["r"], cache["theta"], cache["gamma"]
        neg_exp_nu = cache["neg_exp_nu"]

        grads: Dict[str, np.ndarray] = {}
        d_act = dout @ p["W_out"]
        grads["W_out"] = np.einsum("btd,bte->de", dout, act)
        grads["b_out"] = dout.sum(axis=(0, 1))

        dz = d_act * act_grad
        grads["D"] = (dz * x).sum(axis=(0, 1))
        grads["C_re"] = np.einsum("btd,btn->dn", dz, h_re)
        grads["C_im"] = -np.einsum("btd,btn->dn", dz, h_im)

        dh_out_re = dz @ p["C_re"]
        dh_out_im = -(dz @ p["C_im"])

        dgu_re = np.zeros((Bsz, T, N), dtype=np.float32)
        dgu_im = np.zeros((Bsz, T, N), dtype=np.float32)
        d_lam_re = np.zeros((N,), dtype=np.float32)
        d_lam_im = np.zeros((N,), dtype=np.float32)

        next_re = np.zeros((Bsz, N), dtype=np.float32)
        next_im = np.zeros((Bsz, N), dtype=np.float32)
        for t in range(T - 1, -1, -1):
            cur_dre = dh_out_re[:, t, :] + next_re
            cur_dim = dh_out_im[:, t, :] + next_im
            dgu_re[:, t, :] = cur_dre
            dgu_im[:, t, :] = cur_dim
            if t > 0:
                pr = h_re[:, t - 1, :]
                pi = h_im[:, t - 1, :]
                d_lam_re += (cur_dre * pr + cur_dim * pi).sum(axis=0)
                d_lam_im += (-cur_dre * pi + cur_dim * pr).sum(axis=0)
            next_re = lam_re * cur_dre + lam_im * cur_dim
            next_im = -lam_im * cur_dre + lam_re * cur_dim

        d_gamma = (dgu_re * u_re + dgu_im * u_im).sum(axis=(0, 1))
        du_re = dgu_re * gamma[None, None, :]
        du_im = dgu_im * gamma[None, None, :]

        grads["B_re"] = np.einsum("btn,btd->nd", du_re, x)
        grads["B_im"] = np.einsum("btn,btd->nd", du_im, x)

        d_r = d_lam_re * np.cos(theta) + d_lam_im * np.sin(theta) - d_gamma * (r / np.maximum(1e-5, gamma))
        d_theta = -d_lam_re * r * np.sin(theta) + d_lam_im * r * np.cos(theta)
        # nu_log -> r = exp(-exp(nu_log)) -> dr/dnu_log = r * neg_exp_nu
        grads["nu_log"] = (d_r * r * neg_exp_nu).astype(np.float32)
        grads["theta_log"] = (d_theta * theta).astype(np.float32)

        dx = dout + dz * p["D"][None, None, :] + du_re @ p["B_re"] + du_im @ p["B_im"]
        return dx.astype(np.float32), grads


class Unified1DLRUSSM:
    """Unified 4-Layer 1D-LRU (Diagonal SSM) trained purely on CPU in NumPy.

    Heads:
      - Structural Amortizer (curve family [5], curve params [4]: peak_at, sharpness, overshoot, shutter_norm,
        log_var heteroscedastic uncertainty [1])
      - Per-frame changepoint probability [T, 1]
    """

    def __init__(self, d_in: int = 12, d_model: int = 48, d_state: int = 32, n_layers: int = 4, seed: int = 42) -> None:
        self.d_in = d_in
        self.d_model = d_model
        self.d_state = d_state
        self.n_layers = n_layers
        rng = np.random.default_rng(seed)

        self.in_W = (rng.standard_normal((d_model, d_in)) / math.sqrt(d_in)).astype(np.float32)
        self.in_b = np.zeros((d_model,), dtype=np.float32)
        self.layers = [LRULayer(d_model, d_state, seed=seed + 101 + i) for i in range(n_layers)]

        # Sequence-level structural amortizer head (5 classes + 4 continuous + 1 log_var)
        self.cls_W = (rng.standard_normal((len(CURVE_FAMILIES), d_model * 2)) / math.sqrt(d_model * 2)).astype(np.float32)
        self.cls_b = np.zeros((len(CURVE_FAMILIES),), dtype=np.float32)
        self.reg_W = (rng.standard_normal((4, d_model * 2)) / math.sqrt(d_model * 2)).astype(np.float32)
        self.reg_b = np.array([0.3, 0.6, 0.05, 0.5], dtype=np.float32)
        self.lv_W = (rng.standard_normal((1, d_model * 2)) / math.sqrt(d_model * 2)).astype(np.float32)
        self.lv_b = np.array([-2.0], dtype=np.float32)

        # Feature standardization stats
        self.x_mean = np.zeros((d_in,), dtype=np.float32)
        self.x_std = np.ones((d_in,), dtype=np.float32)

    def param_count(self) -> int:
        total = self.in_W.size + self.in_b.size
        total += self.cls_W.size + self.cls_b.size + self.reg_W.size + self.reg_b.size + self.lv_W.size + self.lv_b.size
        for lay in self.layers:
            total += sum(v.size for v in lay.params.values())
        return int(total)

    def forward(self, x_seq: np.ndarray) -> Tuple[Dict[str, np.ndarray], Dict[str, Any]]:
        """x_seq: [B, T, d_in] (normalized)."""
        h = x_seq @ self.in_W.T + self.in_b[None, None, :]
        h, h_act_g = _gelu(h)
        caches = []
        for lay in self.layers:
            h, c = lay.forward(h)
            caches.append(c)
        # Pool: mean + last state captures both global profile and end settle/overshoot
        h_mean = h.mean(axis=1)
        h_last = h[:, -1, :]
        pooled = np.concatenate([h_mean, h_last], axis=-1)

        logits = pooled @ self.cls_W.T + self.cls_b[None, :]
        probs = _softmax(logits, axis=-1)
        reg = _sigmoid(pooled @ self.reg_W.T + self.reg_b[None, :])
        log_var = np.clip(pooled @ self.lv_W.T + self.lv_b[None, :], -6.0, 2.0)

        out = {"logits": logits, "probs": probs, "reg": reg, "log_var": log_var}
        cache = {"x_seq": x_seq, "h_act_g": h_act_g, "layer_caches": caches, "pooled": pooled, "h_shape": h.shape}
        return out, cache

    def get_param_dict(self) -> Dict[str, np.ndarray]:
        d: Dict[str, np.ndarray] = {
            "in_W": self.in_W, "in_b": self.in_b,
            "cls_W": self.cls_W, "cls_b": self.cls_b,
            "reg_W": self.reg_W, "reg_b": self.reg_b,
            "lv_W": self.lv_W, "lv_b": self.lv_b,
            "x_mean": self.x_mean, "x_std": self.x_std,
        }
        for i, lay in enumerate(self.layers):
            for k, v in lay.params.items():
                d[f"L{i}_{k}"] = v
        return d

    def load_param_dict(self, d: Dict[str, np.ndarray]) -> None:
        self.in_W = d["in_W"].astype(np.float32)
        self.in_b = d["in_b"].astype(np.float32)
        self.cls_W = d["cls_W"].astype(np.float32)
        self.cls_b = d["cls_b"].astype(np.float32)
        self.reg_W = d["reg_W"].astype(np.float32)
        self.reg_b = d["reg_b"].astype(np.float32)
        self.lv_W = d["lv_W"].astype(np.float32)
        self.lv_b = d["lv_b"].astype(np.float32)
        self.x_mean = d["x_mean"].astype(np.float32)
        self.x_std = d["x_std"].astype(np.float32)
        for i, lay in enumerate(self.layers):
            for k in list(lay.params.keys()):
                lay.params[k] = d[f"L{i}_{k}"].astype(np.float32)

    def predict_sequence(self, x_seq_raw: np.ndarray) -> Dict[str, Any]:
        xn = ((np.asarray(x_seq_raw, dtype=np.float32) - self.x_mean) / np.maximum(1e-5, self.x_std))[None, :, :]
        out, _ = self.forward(xn)
        probs = out["probs"][0]
        reg = out["reg"][0]
        lv = float(out["log_var"][0, 0])
        cls_idx = int(np.argmax(probs))
        return {
            "family": CURVE_FAMILIES[cls_idx],
            "family_probs": {CURVE_FAMILIES[i]: round(float(probs[i]), 4) for i in range(len(CURVE_FAMILIES))},
            "peak_at": float(0.1 + 0.8 * reg[0]),
            "sharpness": float(0.15 + 0.80 * reg[1]),
            "overshoot": float(0.45 * reg[2]),
            "shutter_angle_deg": float(90.0 + 180.0 * reg[3]),
            "sigma_pred": float(math.exp(0.5 * lv)),
        }


class TinyMLP:
    """Compact 2-layer MLP trained in pure NumPy (used for Audio-Visual Boundary Head & Re-ID Edge-Affinity)."""

    def __init__(self, d_in: int, d_hidden: int, d_out: int, seed: int = 7) -> None:
        rng = np.random.default_rng(seed)
        self.d_in = d_in
        self.d_hidden = d_hidden
        self.d_out = d_out
        self.W1 = (rng.standard_normal((d_hidden, d_in)) * math.sqrt(2.0 / d_in)).astype(np.float32)
        self.b1 = np.zeros((d_hidden,), dtype=np.float32)
        self.W2 = (rng.standard_normal((d_out, d_hidden)) * math.sqrt(2.0 / d_hidden)).astype(np.float32)
        self.b2 = np.zeros((d_out,), dtype=np.float32)
        self.x_mean = np.zeros((d_in,), dtype=np.float32)
        self.x_std = np.ones((d_in,), dtype=np.float32)

    def forward(self, X: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        h_pre = X @ self.W1.T + self.b1[None, :]
        h, h_g = _gelu(h_pre)
        logits = h @ self.W2.T + self.b2[None, :]
        return logits, h, h_g

    def fit(
        self,
        X: np.ndarray,
        y: np.ndarray,
        epochs: int = 40,
        batch_size: int = 128,
        lr: float = 4e-3,
        weight_decay: float = 1e-4,
        binary: bool = False,
        seed: int = 7,
        class_weights: Optional[np.ndarray] = None,
    ) -> List[float]:
        rng = np.random.default_rng(seed)
        Xf = np.asarray(X, dtype=np.float32)
        self.x_mean = Xf.mean(axis=0)
        std = Xf.std(axis=0)
        self.x_std = np.where(std < 1e-6, 1.0, std).astype(np.float32)
        Xn = (Xf - self.x_mean) / self.x_std
        N = Xn.shape[0]

        params = {"W1": self.W1, "b1": self.b1, "W2": self.W2, "b2": self.b2}
        m = {k: np.zeros_like(v) for k, v in params.items()}
        v = {k: np.zeros_like(v) for k, v in params.items()}
        step = 0
        losses: List[float] = []

        for ep in range(epochs):
            idx = rng.permutation(N)
            ep_loss = 0.0
            n_b = 0
            cur_lr = lr * 0.5 * (1.0 + math.cos(math.pi * ep / max(1, epochs)))
            for s in range(0, N, batch_size):
                bi = idx[s:s + batch_size]
                xb = Xn[bi]
                yb = y[bi]
                B = float(len(bi))
                logits, h, h_g = self.forward(xb)

                if binary:
                    p = _sigmoid(logits[:, 0])
                    yb_f = yb.astype(np.float32)
                    loss = float(-np.mean(yb_f * np.log(np.clip(p, 1e-7, 1.0)) + (1.0 - yb_f) * np.log(np.clip(1.0 - p, 1e-7, 1.0))))
                    dlog = ((p - yb_f) / B)[:, None]
                else:
                    p = _softmax(logits, axis=-1)
                    yb_i = yb.astype(np.int64)
                    cw = np.ones((len(bi),), dtype=np.float32)
                    if class_weights is not None:
                        cw = class_weights[yb_i].astype(np.float32)
                    loss = float(-np.mean(cw * np.log(np.clip(p[np.arange(len(bi)), yb_i], 1e-7, 1.0))))
                    dlog = p.copy()
                    dlog[np.arange(len(bi)), yb_i] -= 1.0
                    dlog *= (cw[:, None] / B)

                dW2 = dlog.T @ h + weight_decay * params["W2"]
                db2 = dlog.sum(axis=0)
                dh = (dlog @ params["W2"]) * h_g
                dW1 = dh.T @ xb + weight_decay * params["W1"]
                db1 = dh.sum(axis=0)

                grads = {"W1": dW1, "b1": db1, "W2": dW2, "b2": db2}
                step += 1
                b1, b2, eps = 0.9, 0.999, 1e-8
                for k in params:
                    g = np.clip(grads[k], -5.0, 5.0)
                    m[k] = b1 * m[k] + (1.0 - b1) * g
                    v[k] = b2 * v[k] + (1.0 - b2) * (g * g)
                    mh = m[k] / (1.0 - b1 ** step)
                    vh = v[k] / (1.0 - b2 ** step)
                    params[k] -= cur_lr * mh / (np.sqrt(vh) + eps)

                ep_loss += loss
                n_b += 1
            losses.append(ep_loss / max(1, n_b))
        return losses

    def predict_proba(self, X: np.ndarray, binary: bool = False) -> np.ndarray:
        Xn = (np.asarray(X, dtype=np.float32) - self.x_mean) / np.maximum(1e-6, self.x_std)
        logits, _, _ = self.forward(Xn)
        if binary:
            return _sigmoid(logits[:, 0])
        return _softmax(logits, axis=-1)

    def get_param_dict(self, prefix: str) -> Dict[str, np.ndarray]:
        return {
            f"{prefix}_W1": self.W1, f"{prefix}_b1": self.b1,
            f"{prefix}_W2": self.W2, f"{prefix}_b2": self.b2,
            f"{prefix}_x_mean": self.x_mean, f"{prefix}_x_std": self.x_std,
        }

    def load_param_dict(self, d: Dict[str, np.ndarray], prefix: str) -> None:
        self.W1 = d[f"{prefix}_W1"].astype(np.float32)
        self.b1 = d[f"{prefix}_b1"].astype(np.float32)
        self.W2 = d[f"{prefix}_W2"].astype(np.float32)
        self.b2 = d[f"{prefix}_b2"].astype(np.float32)
        self.x_mean = d[f"{prefix}_x_mean"].astype(np.float32)
        self.x_std = d[f"{prefix}_x_std"].astype(np.float32)


# ==============================================================================
# 4. INT8 QUANTIZATION & COMPACT .NPZ PACKAGING
# ==============================================================================

def _quantize_dict_int8(tensors: Dict[str, np.ndarray]) -> Dict[str, np.ndarray]:
    packed: Dict[str, np.ndarray] = {}
    for k, v in tensors.items():
        arr = np.asarray(v, dtype=np.float32)
        if arr.size >= 64 and not k.endswith(("x_mean", "x_std", "nu_log", "theta_log", "_b", "b_out", "b1", "b2")):
            max_abs = float(np.max(np.abs(arr)))
            scale = max(1e-8, max_abs / 127.0)
            q = np.clip(np.round(arr / scale), -127, 127).astype(np.int8)
            packed[f"q:{k}"] = q
            packed[f"s:{k}"] = np.array([scale], dtype=np.float32)
        else:
            packed[f"f:{k}"] = arr.astype(np.float16 if arr.size >= 64 else np.float32)
    return packed


def _dequantize_dict_int8(packed: Dict[str, np.ndarray]) -> Dict[str, np.ndarray]:
    out: Dict[str, np.ndarray] = {}
    for k in packed.keys():
        if k.startswith("q:"):
            base = k[2:]
            scale = float(packed[f"s:{base}"][0])
            out[base] = packed[k].astype(np.float32) * scale
        elif k.startswith("f:"):
            out[k[2:]] = packed[k].astype(np.float32)
    return out


# ==============================================================================
# 5. DETERMINISTIC MICRO-SOLVER: VARPRO + MAHALANOBIS-HUBER-LM + BIC GATING
# ==============================================================================

def _huber_weight(r_abs: float, delta: float) -> float:
    if r_abs <= delta:
        return 1.0
    return delta / max(1e-8, r_abs)


def solve_curve_varpro_huber_lm(
    times_sec: Sequence[float],
    values: Sequence[float],
    vel_psf: Optional[Sequence[float]] = None,
    sigma_pos: Optional[Sequence[float]] = None,
    warm_start: Optional[Dict[str, Any]] = None,
    lam_vel: float = 0.28,
    bic_threshold: float = 6.0,
) -> Dict[str, Any]:
    """Amortized Variable-Projection + Mahalanobis-Huber-LM curve solver on KINE `eval_curve()` `Jet(p,v,a)`.

    Features:
      - Anisotropic positional weighting via `sigma_pos` (reduces smear centroid pull under heavy blur)
      - Velocity PSF constraint `vel_psf` (preserves peak whip acceleration!)
      - Variable Projection closed-form solution for endpoints (v0, v1)
      - BIC gating (delta_BIC > 6.0) + velocity sign-flip test to distinguish real elastic overshoot from flow jitter
    """
    n = len(times_sec)
    if n < 2:
        return {
            "curve_raw": "~lin", "spec": CurveSpec("linear", (), "lin"),
            "rmse_norm": 0.0, "bic_gain": 0.0, "is_overshoot_real": False,
            "v0": float(values[0]) if n == 1 else 0.0,
            "v1": float(values[-1]) if n == 1 else 0.0,
        }

    t_arr = np.asarray(times_sec, dtype=np.float64)
    y_arr = np.asarray(values, dtype=np.float64)
    t0 = float(t_arr[0])
    t1 = float(t_arr[-1])
    dur = max(1e-6, t1 - t0)
    taus = np.clip((t_arr - t0) / dur, 0.0, 1.0)

    span_raw = float(y_arr[-1] - y_arr[0])
    if abs(span_raw) < 1e-4:
        return {
            "curve_raw": "~lin", "spec": CurveSpec("linear", (), "lin"),
            "rmse_norm": 0.0, "bic_gain": 0.0, "is_overshoot_real": False,
            "v0": float(y_arr[0]), "v1": float(y_arr[-1]),
        }

    # Weights from anisotropic covariance (1 / sigma_par^2)
    if sigma_pos is not None and len(sigma_pos) == n:
        sig = np.maximum(0.25, np.asarray(sigma_pos, dtype=np.float64))
        w_pos = 1.0 / (sig * sig)
    else:
        w_pos = np.ones((n,), dtype=np.float64)
    w_pos /= max(1e-8, float(np.mean(w_pos)))

    # Velocity PSF normalized observations (in normalized curve units dy/dtau)
    has_vel = vel_psf is not None and len(vel_psf) == n
    v_obs_norm = None
    if has_vel:
        v_obs_norm = np.asarray(vel_psf, dtype=np.float64) * dur / span_raw

    ys_norm = (y_arr - y_arr[0]) / span_raw
    # Step / instantaneous discontinuity check
    diffs = np.abs(np.diff(ys_norm))
    if len(diffs) >= 2 and float(diffs.max()) > 0.85 and int(np.sum(diffs > 0.08)) <= 1:
        return {
            "curve_raw": "~step", "spec": CurveSpec("step", (), "step"),
            "rmse_norm": 0.0, "bic_gain": 12.0, "is_overshoot_real": False,
            "v0": float(y_arr[0]), "v1": float(y_arr[-1]),
        }

    # Detect coherent overshoot vs flow jitter using run-length + velocity sign-flip
    max_y = float(np.max(ys_norm))
    min_y = float(np.min(ys_norm))
    coherent_ov = False
    if max_y > 1.045:
        over_idx = np.where(ys_norm > 1.03)[0]
        # Require >= 2 consecutive samples OR coherent velocity sign flip
        consec = any(over_idx[i + 1] - over_idx[i] == 1 for i in range(len(over_idx) - 1))
        sign_flip = False
        if v_obs_norm is not None and len(v_obs_norm) >= 4:
            tail = v_obs_norm[max(1, n // 2):]
            sign_flip = bool(np.any(tail > 0.15) and np.any(tail < -0.15))
        coherent_ov = consec or sign_flip
    has_anticipation = bool(min_y < -0.045 and int(np.sum(ys_norm < -0.03)) >= 2)

    def _varpro_eval(spec: CurveSpec, use_huber: bool = True) -> Tuple[float, float, float, float]:
        """Solve closed-form weighted (v0, v1) via Variable Projection and return (cost, rmse_norm, v0, v1)."""
        ps = np.empty((n,), dtype=np.float64)
        vs = np.empty((n,), dtype=np.float64)
        for i in range(n):
            j: Jet = eval_curve(spec, float(taus[i]))
            ps[i] = j.p
            vs[i] = j.v

        # Initial VarPro linear solve for [v0, span] where y(t) = v0 + span * p(t)
        w = w_pos.copy()
        v0_est, sp_est = float(y_arr[0]), span_raw
        delta_p = 1.5 * max(0.015, abs(span_raw) * 0.04)
        for _ in range(3):
            A00 = float(np.sum(w))
            A01 = float(np.sum(w * ps))
            A11 = float(np.sum(w * ps * ps))
            b0 = float(np.sum(w * y_arr))
            b1 = float(np.sum(w * ps * y_arr))
            det = A00 * A11 - A01 * A01
            if det > 1e-12:
                v0_est = (A11 * b0 - A01 * b1) / det
                sp_est = (A00 * b1 - A01 * b0) / det
            if not use_huber:
                break
            res = np.abs(v0_est + sp_est * ps - y_arr)
            hw = np.array([_huber_weight(float(r), delta_p) for r in res], dtype=np.float64)
            w = w_pos * hw

        # Normalized residuals
        err_p = (v0_est + sp_est * ps - y_arr) / span_raw
        h_p = np.array([
            0.5 * r * r if abs(r) <= 0.08 else 0.08 * (abs(r) - 0.04)
            for r in (err_p * np.sqrt(w_pos))
        ], dtype=np.float64)
        cost = float(np.sum(h_p))
        rmse_n = float(math.sqrt(np.mean(err_p * err_p)))

        if has_vel and v_obs_norm is not None:
            scale_ratio = sp_est / span_raw
            err_v = (vs * scale_ratio - v_obs_norm)
            h_v = np.array([
                0.5 * r * r if abs(r) <= 0.45 else 0.45 * (abs(r) - 0.225)
                for r in err_v
            ], dtype=np.float64)
            cost += lam_vel * float(np.sum(h_v))
        return cost, rmse_n, v0_est, v0_est + sp_est

    # 1. Baseline non-overshoot candidate pool seeded by 1D-LRU warm-start
    base_candidates: List[Tuple[str, CurveSpec, int]] = [
        ("~lin", CurveSpec("linear", (), "lin"), 1),
    ]
    pk_seeds = [0.18, 0.28, 0.42, 0.60, 0.78]
    sh_seeds = [0.30, 0.60, 0.85]
    if warm_start is not None:
        pk_w = float(np.clip(warm_start.get("peak_at", 0.3), 0.10, 0.90))
        sh_w = float(np.clip(warm_start.get("sharpness", 0.6), 0.15, 0.95))
        pk_seeds = [pk_w] + pk_seeds
        sh_seeds = [sh_w] + sh_seeds

    onset_opts = ["a"] if has_anticipation else ["w", "i", "s"]
    on_full = {"w": "weighted", "i": "impulse", "a": "anticipation", "s": "steady"}
    for on_c in onset_opts:
        for pk in pk_seeds[:5]:
            for sh in sh_seeds[:3]:
                for st_c in ("s", "g"):
                    st_f = "stop" if st_c == "s" else "glide"
                    spec = synthesize_universal_curve(on_full[on_c], pk, sh, st_f)
                    raw = f"~u({on_c},{int(round(pk*1000))},{int(round(sh*1000))},{st_c})"
                    base_candidates.append((raw, spec, 3))

    best_base = ("~lin", CurveSpec("linear", (), "lin"), 1, 1e9, 1e9, float(y_arr[0]), float(y_arr[-1]))
    for raw, spec, k_par in base_candidates:
        c, rn, v0_e, v1_e = _varpro_eval(spec)
        if c < best_base[3]:
            best_base = (raw, spec, k_par, c, rn, v0_e, v1_e)

    # Local continuous refinement (coordinate Huber-LM polish) on top non-overshoot universal curve
    best_raw, best_spec, best_k, best_cost, best_rmse, best_v0, best_v1 = best_base
    if best_raw.startswith("~u("):
        inner = best_raw[3:-1].split(",")
        on_c, pk_m, sh_m, st_c = inner[0], int(inner[1]), int(inner[2]), inner[3]
        st_f = "stop" if st_c == "s" else "glide"
        pk, sh = pk_m / 1000.0, sh_m / 1000.0
        for step_pk, step_sh in ((0.06, 0.08), (0.025, 0.04), (0.01, 0.015)):
            for dpk, dsh in ((-step_pk, 0), (step_pk, 0), (0, -step_sh), (0, step_sh)):
                npk = float(np.clip(pk + dpk, 0.08, 0.92))
                nsh = float(np.clip(sh + dsh, 0.10, 0.96))
                cand_s = synthesize_universal_curve(on_full[on_c], npk, nsh, st_f)
                c, rn, v0_e, v1_e = _varpro_eval(cand_s)
                if c < best_cost:
                    pk, sh = npk, nsh
                    best_cost, best_rmse, best_v0, best_v1 = c, rn, v0_e, v1_e
                    best_spec = cand_s
                    best_raw = f"~u({on_c},{int(round(pk*1000))},{int(round(sh*1000))},{st_c})"

    # 2. Overshoot / spring candidate pool with BIC gating (prevents jitter -> fake spring!)
    bic_gain = 0.0
    is_ov_real = False
    if coherent_ov:
        ov_est = float(np.clip(max_y - 1.0, 0.06, 0.45))
        if warm_start is not None and float(warm_start.get("overshoot", 0.0)) > 0.05:
            ov_est = 0.5 * (ov_est + float(warm_start["overshoot"]))
        ov_cands: List[Tuple[str, CurveSpec, int]] = []
        for st_m in (620, 760, 880, 960):
            for ov_m in (max(60, int(round((ov_est - 0.06) * 1000))), int(round(ov_est * 1000)), min(450, int(round((ov_est + 0.06) * 1000)))):
                ov_cands.append((f"~sp({st_m},{ov_m})", CurveSpec("spring", (st_m / 1000.0, ov_m / 1000.0), "sp"), 3))
        for pk_m in (220, 320, 450):
            ov_m = int(round(ov_est * 1000))
            ov_cands.append((
                f"~u(w,{pk_m},720,o({ov_m}))",
                synthesize_universal_curve("weighted", pk_m / 1000.0, 0.72, f"overshoot({ov_est:.3f})"),
                4,
            ))

        best_ov = None
        for raw, spec, k_par in ov_cands:
            c, rn, v0_e, v1_e = _varpro_eval(spec)
            if best_ov is None or c < best_ov[3]:
                best_ov = (raw, spec, k_par, c, rn, v0_e, v1_e)

        if best_ov is not None:
            # BIC comparison on normalized variance with Huber robustness
            sigma_n = max(1e-3, best_rmse)
            bic_base = n * math.log(sigma_n * sigma_n) + best_k * math.log(max(2, n))
            bic_ov = n * math.log(max(1e-6, best_ov[4] * best_ov[4])) + best_ov[2] * math.log(max(2, n))
            bic_gain = bic_base - bic_ov
            if bic_gain > bic_threshold:
                best_raw, best_spec, best_k, best_cost, best_rmse, best_v0, best_v1 = best_ov
                is_ov_real = True

    return {
        "curve_raw": best_raw,
        "spec": best_spec,
        "rmse_norm": round(best_rmse, 5),
        "bic_gain": round(bic_gain, 3),
        "is_overshoot_real": is_ov_real,
        "v0": round(best_v0, 4),
        "v1": round(best_v1, 4),
    }


# ==============================================================================
# 6. UNIFIED KINE-PULSE v1.0 RUNTIME BUNDLE (LOAD / SAVE / DEFAULT PATH)
# ==============================================================================

DEFAULT_PULSE_WEIGHTS_PATH = Path(__file__).resolve().parent / "weights" / "kine_pulse_v1_int8.npz"


class KinePulseEngine:
    """Loaded KINE-PULSE v1.0 runtime containing:
      - Unified 4-Layer 1D-LRU (Structural Amortizer)
      - Closed-Form Ridge Warm-Start
      - Audio-Visual Boundary Head (`none`, `whip_pan`, `trans_whip`, `hard_cut`, `micro_flash`)
      - Edge-Affinity Re-ID MLP (long occlusion >15 frames)
    """

    def __init__(self, d_model: int = 96, d_state: int = 64) -> None:
        self.lru = Unified1DLRUSSM(d_in=12, d_model=d_model, d_state=d_state, n_layers=4)
        self.boundary_mlp = TinyMLP(d_in=48, d_hidden=96, d_out=len(BOUNDARY_TYPES))
        self.reid_mlp = TinyMLP(d_in=8, d_hidden=64, d_out=1)
        self.ridge = ClosedFormRidge()
        self.metadata: Dict[str, Any] = {"schema": PULSE_SCHEMA_VERSION, "trained": False}

    def save_int8(self, path: Path) -> int:
        tensors: Dict[str, np.ndarray] = {}
        for k, v in self.lru.get_param_dict().items():
            tensors[f"lru_{k}"] = v
        tensors.update(self.boundary_mlp.get_param_dict("bnd"))
        tensors.update(self.reid_mlp.get_param_dict("reid"))
        tensors["rdg_W"] = self.ridge.W
        tensors["rdg_b"] = self.ridge.b
        tensors["rdg_x_mean"] = self.ridge.x_mean
        tensors["rdg_x_std"] = self.ridge.x_std

        packed = _quantize_dict_int8(tensors)
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(str(path), **packed)
        return int(path.stat().st_size)

    @classmethod
    def load_int8(cls, path: Optional[Path] = None) -> "KinePulseEngine":
        p = Path(path) if path is not None else DEFAULT_PULSE_WEIGHTS_PATH
        if not p.exists():
            raise FileNotFoundError(f"KINE-PULSE weights not found: {p}")
        data = np.load(str(p), allow_pickle=False)
        raw = {k: data[k] for k in data.files}
        tensors = _dequantize_dict_int8(raw)

        lru_d = {k[4:]: v for k, v in tensors.items() if k.startswith("lru_")}
        d_model = int(lru_d["in_W"].shape[0])
        d_state = int(lru_d["L0_nu_log"].shape[0])
        eng = cls(d_model=d_model, d_state=d_state)
        eng.lru.load_param_dict(lru_d)
        eng.boundary_mlp.load_param_dict(tensors, "bnd")
        eng.reid_mlp.load_param_dict(tensors, "reid")
        eng.ridge.W = tensors["rdg_W"]
        eng.ridge.b = tensors["rdg_b"]
        eng.ridge.x_mean = tensors["rdg_x_mean"]
        eng.ridge.x_std = tensors["rdg_x_std"]
        eng.metadata["trained"] = True
        eng.metadata["weights_path"] = str(p)
        eng.metadata["weights_bytes"] = int(p.stat().st_size)
        return eng

    def predict_boundaries(self, frame_feats: np.ndarray) -> List[Dict[str, Any]]:
        if frame_feats.shape[0] == 0:
            return []
        probs = self.boundary_mlp.predict_proba(frame_feats, binary=False)
        out: List[Dict[str, Any]] = []
        for t in range(probs.shape[0]):
            idx = int(np.argmax(probs[t]))
            out.append({
                "frame_idx": t,
                "label": BOUNDARY_TYPES[idx],
                "conf": round(float(probs[t, idx]), 4),
                "probs": {BOUNDARY_TYPES[i]: round(float(probs[t, i]), 4) for i in range(len(BOUNDARY_TYPES))},
            })
        return consolidate_boundary_predictions(out, whip_radius=2)

    def score_reid_pair(self, feat_vec: np.ndarray) -> float:
        x = np.asarray(feat_vec, dtype=np.float32).reshape(1, -1)
        return float(self.reid_mlp.predict_proba(x, binary=True)[0])

    def build_trajectory_tokens(
        self,
        times_sec: Sequence[float],
        values: Sequence[float],
        vel_psf: Optional[Sequence[float]] = None,
        sigma_pos: Optional[Sequence[float]] = None,
        n_steps: int = 32,
    ) -> np.ndarray:
        """Resample any variable-length 1D trajectory into fixed [n_steps, 12] KINE-PULSE tokens."""
        t_arr = np.asarray(times_sec, dtype=np.float64)
        y_arr = np.asarray(values, dtype=np.float64)
        if len(t_arr) < 2:
            return np.zeros((n_steps, 12), dtype=np.float32)

        t0, t1 = float(t_arr[0]), float(t_arr[-1])
        dur = max(1e-6, t1 - t0)
        taus = (t_arr - t0) / dur
        span = float(y_arr[-1] - y_arr[0])
        if abs(span) < 1e-6:
            span = 1.0
        ys = (y_arr - y_arr[0]) / span

        grid = np.linspace(0.0, 1.0, n_steps)
        yg = np.interp(grid, taus, ys)
        dg = np.gradient(yg, grid)
        ag = np.gradient(dg, grid)

        if vel_psf is not None and len(vel_psf) == len(t_arr):
            v_norm = np.asarray(vel_psf, dtype=np.float64) * dur / span
            vg = np.interp(grid, taus, v_norm)
        else:
            vg = dg.copy()

        if sigma_pos is not None and len(sigma_pos) == len(t_arr):
            sg = np.interp(grid, taus, np.asarray(sigma_pos, dtype=np.float64))
        else:
            sg = np.full((n_steps,), 0.65, dtype=np.float64)

        # Observation density / gap indicator
        dt_norm = np.diff(taus, prepend=taus[0])
        dt_g = np.interp(grid, taus, dt_norm)
        max_abs_v = max(1e-4, float(np.max(np.abs(dg))))
        v_rel = dg / max_abs_v
        y_over = np.maximum(0.0, yg - 1.0)
        y_anti = np.minimum(0.0, yg)
        vel_sign_flip = np.zeros_like(grid)
        vel_sign_flip[1:] = ((vg[1:] * vg[:-1]) < 0.0).astype(np.float64)

        tok = np.stack([
            yg,
            np.clip(dg, -15.0, 15.0),
            np.clip(ag, -60.0, 60.0),
            np.clip(vg, -15.0, 15.0),
            np.clip(vg - dg, -10.0, 10.0),
            v_rel,
            np.clip(sg, 0.0, 10.0),
            np.clip(dt_g * 10.0, 0.0, 5.0),
            y_over,
            y_anti,
            vel_sign_flip,
            grid,
        ], axis=-1).astype(np.float32)
        return tok

    def fit_trajectory(
        self,
        times_sec: Sequence[float],
        values: Sequence[float],
        vel_psf: Optional[Sequence[float]] = None,
        sigma_pos: Optional[Sequence[float]] = None,
    ) -> Dict[str, Any]:
        toks = self.build_trajectory_tokens(times_sec, values, vel_psf=vel_psf, sigma_pos=sigma_pos, n_steps=32)
        warm = self.lru.predict_sequence(toks)
        solved = solve_curve_varpro_huber_lm(
            times_sec, values, vel_psf=vel_psf, sigma_pos=sigma_pos, warm_start=warm
        )
        solved["warm_start"] = warm
        return solved
