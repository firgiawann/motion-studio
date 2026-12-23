"""3-Tier Clean-Room Training Pipeline for KINE-PULSE v1.0 (CPU-Only, Zero PyTorch)."""
from __future__ import annotations

import math
import os
import sys
import time
from pathlib import Path
from typing import Dict, List, Tuple

import cv2
import numpy as np

REPO = Path("/working_dir/c_761a703d7be92cf8/artifacts/kine_inspect/kine-engine-v5.4-tp")
sys.path.insert(0, str(REPO))

from kine.curves import CurveSpec, eval_curve, synthesize_universal_curve
from kine.temporal.pulse_model import (
    BOUNDARY_TYPES,
    CURVE_FAMILIES,
    DEFAULT_PULSE_WEIGHTS_PATH,
    KinePulseEngine,
    _sigmoid,
    _softmax,
    compute_boundary_frame_features,
    estimate_camera_homography_8dof,
    estimate_psf_motion_blur,
    extract_appearance_descriptor,
)

DATA_DIR = Path("/tmp/kine_pulse_work/data")
# STRICT ZERO-LEAKAGE SPLIT
TRAIN_VIDEOS = ["vtest.avi", "one_by_one.mp4", "tree.avi", "car_detection.mp4", "face_walking.mp4", "worker_zone.mp4", "bottle_det.mp4", "store_aisle.mp4"]
EVAL_ONLY_VIDEOS = ["big_buck_bunny_1080.mp4", "Megamind.avi", "people_det.mp4", "head_pose.mp4"]


def load_video_clip(path: Path, max_frames: int = 80, start: int = 0, size: Tuple[int, int] = (240, 135)) -> List[np.ndarray]:
    cap = cv2.VideoCapture(str(path))
    cap.set(cv2.CAP_PROP_POS_FRAMES, start)
    frames = []
    for _ in range(max_frames):
        ok, bgr = cap.read()
        if not ok:
            break
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        if rgb.shape[1] != size[0] or rgb.shape[0] != size[1]:
            rgb = cv2.resize(rgb, size, interpolation=cv2.INTER_AREA)
        frames.append(rgb)
    cap.release()
    return frames


def calibrate_real_noise_stats(train_clips: List[List[np.ndarray]]) -> Dict[str, float]:
    """Measure empirical homography reprojection error & anisotropy from real live-action train videos."""
    errs = []
    anis = []
    for clip in train_clips:
        for i in range(0, min(len(clip) - 1, 20), 2):
            h = estimate_camera_homography_8dof(clip[i], clip[i + 1])
            if h["conf"] > 0.2:
                errs.append(h["reproj_err"])
            psf = estimate_psf_motion_blur(clip[i], h["dx_px"], h["dy_px"])
            anis.append(psf["anisotropy"])
    med_err = float(np.median(errs)) if errs else 0.65
    p90_err = float(np.percentile(errs, 90)) if errs else 1.8
    return {
        "med_reproj_err": round(med_err, 4),
        "p90_reproj_err": round(p90_err, 4),
        "med_anisotropy": round(float(np.median(anis)) if anis else 0.2, 4),
    }


def sample_tier1_trajectories(
    n_samples: int,
    noise_med: float,
    seed: int = 123,
    n_steps: int = 32,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Generate exact KINE v5.4 analytical trajectories with calibrated live-action noise, VFR drops & blur."""
    rng = np.random.default_rng(seed)
    X = np.zeros((n_samples, n_steps, 12), dtype=np.float32)
    y_cls = np.zeros((n_samples,), dtype=np.int64)
    # [peak_at_norm, sharpness_norm, overshoot_norm, shutter_norm]
    y_reg = np.zeros((n_samples, 4), dtype=np.float32)
    eng = KinePulseEngine()

    for i in range(n_samples):
        fam = int(rng.choice([0, 1, 2, 3, 4], p=[0.10, 0.08, 0.44, 0.20, 0.18]))
        dur = float(rng.uniform(0.18, 1.2))
        n_obs = int(rng.integers(10, 38))
        # VFR / non-uniform timestamps
        raw_t = np.sort(rng.uniform(0.0, 1.0, size=n_obs))
        raw_t[0] = 0.0
        raw_t[-1] = 1.0
        # Simulate occasional occlusion gap (dropped frames)
        if n_obs > 14 and rng.random() < 0.35:
            g0 = int(rng.integers(2, n_obs - 6))
            gw = int(rng.integers(2, 5))
            keep = np.ones(n_obs, dtype=bool)
            keep[g0:g0 + gw] = False
            raw_t = raw_t[keep]
        times = raw_t * dur

        shutter_deg = float(rng.uniform(90.0, 270.0))
        pk_t, sh_t, ov_t = 0.35, 0.55, 0.0

        if fam == 0:  # linear
            spec = CurveSpec("linear", (), "lin")
            pk_t, sh_t, ov_t = 0.5, 0.15, 0.0
        elif fam == 1:  # step
            spec = CurveSpec("step", (), "step")
            pk_t, sh_t, ov_t = 0.1, 0.95, 0.0
        elif fam == 2:  # universal 4-axis
            on_c = str(rng.choice(["weighted", "impulse", "anticipation", "steady"]))
            pk_t = float(rng.uniform(0.12, 0.80))
            sh_t = float(rng.uniform(0.20, 0.92))
            if rng.random() < 0.22:
                ov_t = float(rng.uniform(0.06, 0.35))
                st_s = f"overshoot({ov_t:.3f})"
            else:
                st_s = str(rng.choice(["stop", "glide"]))
            spec = synthesize_universal_curve(on_c, pk_t, sh_t, st_s)
        elif fam == 3:  # spring
            settle = float(rng.uniform(0.62, 0.96))
            ov_t = float(rng.uniform(0.08, 0.40))
            spec = CurveSpec("spring", (settle, ov_t), "sp")
            pk_t, sh_t = 0.22, settle
        else:  # bezier
            x1 = float(rng.uniform(0.08, 0.65))
            x2 = float(rng.uniform(0.08, 0.85))
            y1 = float(rng.uniform(-0.32, 0.95))
            y2 = float(rng.uniform(0.45, 1.35))
            spec = CurveSpec("bezier", (x1, y1, x2, y2), "bz")
            pk_t = float(np.clip(0.5 * (x1 + 1.0 - x2), 0.1, 0.9))
            sh_t = float(np.clip(1.0 - 0.8 * x1, 0.15, 0.95))
            ov_t = max(0.0, y2 - 1.0)

        span = float(rng.uniform(120.0, 900.0)) * (1.0 if rng.random() > 0.5 else -1.0)
        v0 = float(rng.uniform(-300.0, 300.0))
        ps = np.empty(len(times), dtype=np.float64)
        vs = np.empty(len(times), dtype=np.float64)
        for k, tau in enumerate(raw_t):
            j = eval_curve(spec, float(tau))
            ps[k] = v0 + span * j.p
            vs[k] = (span / dur) * j.v

        # Calibrated anisotropic noise (grows along velocity vector under heavy motion blur!)
        smear = np.abs(vs) * (shutter_deg / 360.0) * (1.0 / 60.0)
        base_n = max(0.4, noise_med * float(rng.uniform(0.5, 2.8)))
        sig_pos = np.sqrt(base_n ** 2 + (0.16 * smear) ** 2)
        noisy_p = ps + rng.normal(0.0, sig_pos)
        noisy_v = vs + rng.normal(0.0, np.maximum(8.0, 0.06 * np.abs(vs)))

        X[i] = eng.build_trajectory_tokens(times, noisy_p, vel_psf=noisy_v, sigma_pos=sig_pos, n_steps=n_steps)
        y_cls[i] = fam
        y_reg[i] = np.array([
            np.clip((pk_t - 0.1) / 0.8, 0.0, 1.0),
            np.clip((sh_t - 0.15) / 0.80, 0.0, 1.0),
            np.clip(ov_t / 0.45, 0.0, 1.0),
            np.clip((shutter_deg - 90.0) / 180.0, 0.0, 1.0),
        ], dtype=np.float32)

    return X, y_cls, y_reg


def train_lru_ssm(
    eng: KinePulseEngine,
    X_tr: np.ndarray,
    y_cls_tr: np.ndarray,
    y_reg_tr: np.ndarray,
    X_val: np.ndarray,
    y_cls_val: np.ndarray,
    y_reg_val: np.ndarray,
    epochs: int = 16,
    batch_size: int = 64,
    lr: float = 4e-3,
) -> Dict[str, float]:
    """Full analytical BPTT + AdamW training of the Unified 4-Layer 1D-LRU SSM on CPU."""
    lru = eng.lru
    # Feature normalization
    mean = X_tr.mean(axis=(0, 1))
    std = X_tr.std(axis=(0, 1))
    std = np.where(std < 1e-5, 1.0, std)
    lru.x_mean = mean.astype(np.float32)
    lru.x_std = std.astype(np.float32)

    Xtn = ((X_tr - lru.x_mean) / lru.x_std).astype(np.float32)
    Xvn = ((X_val - lru.x_mean) / lru.x_std).astype(np.float32)

    # Closed-Form Ridge Warm-Start on mean-pooled features for rapid convergence
    X_pool = Xtn.mean(axis=1)
    eng.ridge.fit(X_pool, y_reg_tr, lam=1.0)

    # AdamW state
    params = lru.get_param_dict()
    # Skip standardization stats from optimizer
    opt_keys = [k for k in params.keys() if k not in ("x_mean", "x_std")]
    m = {k: np.zeros_like(params[k]) for k in opt_keys}
    v = {k: np.zeros_like(params[k]) for k in opt_keys}
    step = 0
    rng = np.random.default_rng(77)
    N = Xtn.shape[0]
    best_acc = 0.0
    best_state = None

    for ep in range(epochs):
        t_ep = time.perf_counter()
        perm = rng.permutation(N)
        cur_lr = lr * 0.5 * (1.0 + math.cos(math.pi * ep / max(1, epochs)))
        ep_loss = 0.0
        nb = 0
        for s in range(0, N, batch_size):
            bi = perm[s:s + batch_size]
            xb = Xtn[bi]
            yc = y_cls_tr[bi]
            yr = y_reg_tr[bi]
            B = float(len(bi))

            out, cache = lru.forward(xb)
            probs = out["probs"]
            reg = out["reg"]
            lv = out["log_var"]

            # Multi-task loss: CE (curve family) + Heteroscedastic NLL (curve params + uncertainty)
            ce = float(-np.mean(np.log(np.clip(probs[np.arange(len(bi)), yc], 1e-7, 1.0))))
            reg_err2 = np.mean((reg - yr) ** 2, axis=-1, keepdims=True)
            inv_var = np.exp(-lv)
            nll = float(np.mean(0.5 * (inv_var * reg_err2 + lv)))
            loss = ce + 0.5 * nll

            # Gradients at heads
            d_logits = probs.copy()
            d_logits[np.arange(len(bi)), yc] -= 1.0
            d_logits /= B

            # reg: sigmoid derivative
            d_reg = (0.5 * inv_var * (reg - yr) / float(yr.shape[1])) * reg * (1.0 - reg) / B
            d_lv = (0.5 * 0.5 * (1.0 - inv_var * reg_err2)) / B

            pooled = cache["pooled"]
            grads: Dict[str, np.ndarray] = {}
            grads["cls_W"] = d_logits.T @ pooled
            grads["cls_b"] = d_logits.sum(axis=0)
            grads["reg_W"] = d_reg.T @ pooled
            grads["reg_b"] = d_reg.sum(axis=0)
            grads["lv_W"] = d_lv.T @ pooled
            grads["lv_b"] = d_lv.sum(axis=0)

            d_pooled = d_logits @ lru.cls_W + d_reg @ lru.reg_W + d_lv @ lru.lv_W
            d_model = lru.d_model
            Bsz, T, _ = cache["h_shape"]
            dh = np.broadcast_to(d_pooled[:, :d_model][:, None, :] / float(T), (Bsz, T, d_model)).copy()
            dh[:, -1, :] += d_pooled[:, d_model:]

            for li in range(lru.n_layers - 1, -1, -1):
                dh, lgrads = lru.layers[li].backward(dh, cache["layer_caches"][li])
                for k, g in lgrads.items():
                    grads[f"L{li}_{k}"] = g

            d_pre = dh * cache["h_act_g"]
            grads["in_W"] = np.einsum("btd,bti->di", d_pre, xb)
            grads["in_b"] = d_pre.sum(axis=(0, 1))

            # AdamW update
            step += 1
            b1, b2, eps, wd = 0.9, 0.999, 1e-8, 1e-4
            pdict = lru.get_param_dict()
            for k in opt_keys:
                g = np.clip(grads[k], -5.0, 5.0)
                if k.endswith("_W") or k.endswith("_re") or k.endswith("_im"):
                    g = g + wd * pdict[k]
                m[k] = b1 * m[k] + (1.0 - b1) * g
                v[k] = b2 * v[k] + (1.0 - b2) * (g * g)
                mh = m[k] / (1.0 - b1 ** step)
                vh = v[k] / (1.0 - b2 ** step)
                pdict[k] -= cur_lr * mh / (np.sqrt(vh) + eps)
            lru.load_param_dict(pdict)

            ep_loss += loss
            nb += 1

        # Validation
        vo, _ = lru.forward(Xvn)
        v_acc = float(np.mean(np.argmax(vo["probs"], axis=-1) == y_cls_val))
        v_mae = float(np.mean(np.abs(vo["reg"] - y_reg_val)))
        if v_acc >= best_acc:
            best_acc = v_acc
            best_state = {k: v.copy() for k, v in lru.get_param_dict().items()}
        dt_ep = time.perf_counter() - t_ep
        if True:
            print(f"  [1D-LRU] ep={ep+1:02d}/{epochs} loss={ep_loss/nb:.4f} val_acc={v_acc*100:.2f}% val_reg_MAE={v_mae:.4f} ({dt_ep:.1f}s)")

    if best_state is not None:
        lru.load_param_dict(best_state)
    vo, _ = lru.forward(Xvn)
    final_acc = float(np.mean(np.argmax(vo["probs"], axis=-1) == y_cls_val))
    final_mae = float(np.mean(np.abs(vo["reg"] - y_reg_val)))
    return {"val_cls_acc": final_acc, "val_reg_mae": final_mae}


def _apply_directional_blur(img: np.ndarray, dx: float, dy: float) -> np.ndarray:
    mag = int(max(3, min(45, round(math.hypot(dx, dy) * 0.5))))
    if mag % 2 == 0:
        mag += 1
    k = np.zeros((mag, mag), dtype=np.float32)
    ang = math.atan2(dy, dx)
    cx, cy = mag // 2, mag // 2
    for s in np.linspace(-mag * 0.45, mag * 0.45, mag * 2):
        ix = int(round(cx + s * math.cos(ang)))
        iy = int(round(cy + s * math.sin(ang)))
        if 0 <= ix < mag and 0 <= iy < mag:
            k[iy, ix] = 1.0
    ks = float(k.sum())
    if ks > 0:
        k /= ks
    return cv2.filter2D(img, -1, k)


def _pan_image(img: np.ndarray, dx: float, dy: float) -> np.ndarray:
    h, w = img.shape[:2]
    M = np.array([[1.0, 0.0, dx], [0.0, 1.0, dy]], dtype=np.float32)
    return cv2.warpAffine(img, M, (w, h), borderMode=cv2.BORDER_REFLECT_101)


def build_boundary_dataset(
    clips: List[List[np.ndarray]],
    n_seqs: int = 80,
    seq_len: int = 28,
    seed: int = 202,
) -> Tuple[np.ndarray, np.ndarray]:
    """Build Tier-2 real live-action composite boundary sequences:
    0: none, 1: whip_pan (same scene), 2: trans_whip (cross-scene), 3: hard_cut, 4: micro_flash.
    """
    rng = np.random.default_rng(seed)
    X_list = []
    y_list = []
    for _ in range(n_seqs):
        c1_idx = int(rng.integers(0, len(clips)))
        c1 = clips[c1_idx]
        c2_idx = (c1_idx + int(rng.integers(1, len(clips)))) % len(clips)
        c2 = clips[c2_idx]
        s1 = int(rng.integers(0, max(1, len(c1) - seq_len - 1)))
        s2 = int(rng.integers(0, max(1, len(c2) - seq_len - 1)))

        ev_type = int(rng.choice([0, 1, 2, 3, 4], p=[0.10, 0.22, 0.24, 0.24, 0.20]))
        ev_t = int(rng.integers(8, seq_len - 8))
        frames = [c1[min(len(c1) - 1, s1 + t)].copy() for t in range(seq_len)]
        labels = np.zeros((seq_len,), dtype=np.int64)
        flux = np.abs(rng.normal(0.15, 0.08, size=(seq_len,))).astype(np.float32)

        if ev_type == 1:  # whip_pan (same scene, huge pan + blur)
            sign = 1.0 if rng.random() > 0.5 else -1.0
            for k in range(3):
                tk = ev_t + k
                dx = sign * float(rng.uniform(32.0, 68.0))
                frames[tk] = _apply_directional_blur(_pan_image(frames[tk], dx * (k + 1) * 0.4, 0.0), dx, 0.0)
                labels[tk] = 1
                flux[tk] += float(rng.uniform(0.8, 2.2))
        elif ev_type == 2:  # trans_whip (whip blur into DIFFERENT scene!)
            sign = 1.0 if rng.random() > 0.5 else -1.0
            for t in range(ev_t + 1, seq_len):
                frames[t] = c2[min(len(c2) - 1, s2 + t)].copy()
            for k in range(3):
                tk = ev_t + k - 1
                dx = sign * float(rng.uniform(35.0, 72.0))
                frames[tk] = _apply_directional_blur(_pan_image(frames[tk], dx * 0.5, 0.0), dx, 0.0)
                labels[tk] = 2
                flux[tk] += float(rng.uniform(1.4, 3.2))
        elif ev_type == 3:  # hard_cut (instant jump to different scene)
            for t in range(ev_t, seq_len):
                frames[t] = c2[min(len(c2) - 1, s2 + t)].copy()
            labels[ev_t] = 3
            flux[ev_t] += float(rng.uniform(0.6, 1.8))
        elif ev_type == 4:  # micro_flash (1-2 frame bright spike, same scene)
            for k in range(int(rng.integers(1, 4))):
                tk = ev_t + k
                boost = float(rng.uniform(90.0, 175.0))
                frames[tk] = np.clip(frames[tk].astype(np.float32) + boost, 0, 255).astype(np.uint8)
                labels[tk] = 4
                flux[tk] += float(rng.uniform(0.7, 2.0))

        # Slight compression artifact simulation (JPEG Q=55..85)
        if rng.random() < 0.7:
            q = int(rng.integers(55, 85))
            frames = [
                cv2.cvtColor(cv2.imdecode(cv2.imencode(".jpg", cv2.cvtColor(f, cv2.COLOR_RGB2BGR), [int(cv2.IMWRITE_JPEG_QUALITY), q])[1], cv2.IMREAD_COLOR), cv2.COLOR_BGR2RGB)
                for f in frames
            ]

        cams = [{"dx_px": 0.0, "dy_px": 0.0, "log_zoom": 0.0, "inlier_ratio": 1.0}]
        for t in range(1, seq_len):
            cams.append(estimate_camera_homography_8dof(frames[t - 1], frames[t]))
        feats = compute_boundary_frame_features(frames, cams, audio_flux=flux)
        X_list.append(feats)
        y_list.append(labels)

    return np.concatenate(X_list, axis=0), np.concatenate(y_list, axis=0)


def build_reid_dataset(clips: List[List[np.ndarray]], n_pairs: int = 2400, seed: int = 303) -> Tuple[np.ndarray, np.ndarray]:
    """Build real appearance + kinematic Re-ID pairs across long occlusion gaps (15..45 frames)."""
    rng = np.random.default_rng(seed)
    X = np.zeros((n_pairs, 8), dtype=np.float32)
    y = np.zeros((n_pairs,), dtype=np.int64)
    for i in range(n_pairs):
        is_pos = (i % 2 == 0)
        clip_a = clips[int(rng.integers(0, len(clips)))]
        ta = int(rng.integers(0, max(1, len(clip_a) - 35)))
        h, w = clip_a[0].shape[:2]
        bw = float(rng.uniform(28, 64))
        bh = float(rng.uniform(28, 64))
        cx_a = float(rng.uniform(-w * 0.3, w * 0.3))
        cy_a = float(rng.uniform(-h * 0.3, h * 0.3))
        da = extract_appearance_descriptor(clip_a[ta], cx_a, cy_a, bw, bh)

        gap = int(rng.integers(15, 42))
        if is_pos:
            # Same object after long occlusion with mild lighting/scale/jitter
            tb = min(len(clip_a) - 1, ta + min(4, gap // 10))
            jitter_img = np.clip(clip_a[tb].astype(np.float32) * float(rng.uniform(0.85, 1.15)) + float(rng.uniform(-10, 10)), 0, 255).astype(np.uint8)
            db = extract_appearance_descriptor(
                jitter_img,
                cx_a + float(rng.uniform(-6, 6)),
                cy_a + float(rng.uniform(-6, 6)),
                bw * float(rng.uniform(0.85, 1.18)),
                bh * float(rng.uniform(0.85, 1.18)),
            )
            maha_dist = float(rng.uniform(0.1, 2.2))
            vel_cos = float(rng.uniform(0.45, 1.0))
            y[i] = 1
        else:
            if rng.random() < 0.65:
                # HARD NEGATIVE: SAME VIDEO, nearby frame, shifted crop (mimics adjacent similar object!)
                tb = min(len(clip_a) - 1, ta + int(rng.integers(1, 10)))
                cx_b = cx_a + float(rng.uniform(26.0, 72.0)) * (1.0 if rng.random() > 0.5 else -1.0)
                cy_b = cy_a + float(rng.uniform(-25.0, 25.0))
                db = extract_appearance_descriptor(clip_a[tb], cx_b, cy_b, bw * float(rng.uniform(0.85, 1.18)), bh * float(rng.uniform(0.85, 1.18)))
                maha_dist = float(rng.uniform(0.9, 5.2))
                vel_cos = float(rng.uniform(-0.4, 0.88))
            else:
                clip_b = clips[int(rng.integers(0, len(clips)))]
                tb = int(rng.integers(0, len(clip_b)))
                cx_b = float(rng.uniform(-w * 0.3, w * 0.3))
                cy_b = float(rng.uniform(-h * 0.3, h * 0.3))
                db = extract_appearance_descriptor(clip_b[tb], cx_b, cy_b, bw * float(rng.uniform(0.7, 1.4)), bh * float(rng.uniform(0.7, 1.4)))
                maha_dist = float(rng.uniform(1.5, 8.5))
                vel_cos = float(rng.uniform(-1.0, 0.55))
            y[i] = 0

        cos_sim = float(np.dot(da, db))
        l1_diff = float(np.mean(np.abs(da - db)))
        asp_diff = float(abs(rng.normal(0.08 if is_pos else 0.35, 0.08)))
        area_diff = float(abs(rng.normal(0.10 if is_pos else 0.42, 0.10)))
        X[i] = np.array([
            cos_sim, l1_diff, asp_diff, area_diff,
            min(10.0, maha_dist), vel_cos, gap / 60.0, cos_sim * vel_cos,
        ], dtype=np.float32)

    return X, y


def main() -> None:
    t0 = time.perf_counter()
    print("=== KINE-PULSE v1.0 — 3-TIER CLEAN-ROOM CPU TRAINING ===")
    train_clips = [load_video_clip(DATA_DIR / fn, max_frames=85) for fn in TRAIN_VIDEOS]
    print(f"Loaded {len(train_clips)} train-pool live-action videos (zero leakage from eval pool).")

    # Empirical noise calibration from real live-action videos
    noise_stats = calibrate_real_noise_stats(train_clips)
    print(f"Empirical Tier-2 Noise Calibration: {noise_stats}")

    eng = KinePulseEngine()

    # Tier-1 Signal-Space (calibrated with empirical live-action noise)
    t1 = time.perf_counter()
    X_tr, yc_tr, yr_tr = sample_tier1_trajectories(10000, noise_med=noise_stats["med_reproj_err"], seed=101)
    X_va, yc_va, yr_va = sample_tier1_trajectories(2000, noise_med=noise_stats["med_reproj_err"], seed=999)
    print(f"Tier-1 Signal-Space generated: train={X_tr.shape}, val={X_va.shape} ({time.perf_counter()-t1:.1f}s)")

    print(f"Training Unified 4-Layer 1D-LRU SSM ({eng.lru.param_count():,} params) via full BPTT + AdamW...")
    t_lru = time.perf_counter()
    lru_metrics = train_lru_ssm(eng, X_tr, yc_tr, yr_tr, X_va, yc_va, yr_va, epochs=10, batch_size=128, lr=4e-3)
    print(f"  -> 1D-LRU done in {time.perf_counter()-t_lru:.1f}s | {lru_metrics}")

    # Tier-2 Real Live-Action Composite Boundary Head
    print("Building Tier-2 live-action Boundary dataset (whip_pan vs trans_whip vs hard_cut vs micro_flash)...")
    t_b = time.perf_counter()
    Xb_tr, yb_tr = build_boundary_dataset(train_clips, n_seqs=400, seq_len=28, seed=202)
    Xb_va, yb_va = build_boundary_dataset(train_clips, n_seqs=60, seq_len=28, seed=555)
    # Inverse-frequency class weights to handle rare boundary events fairly
    counts = np.bincount(yb_tr, minlength=len(BOUNDARY_TYPES)).astype(np.float32)
    cw = np.power(counts.sum() / np.maximum(1.0, counts), 0.35)
    cw /= cw.mean()
    eng.boundary_mlp.fit(Xb_tr, yb_tr, epochs=90, batch_size=128, lr=5e-3, binary=False, class_weights=cw, seed=11)
    bp = np.argmax(eng.boundary_mlp.predict_proba(Xb_va, binary=False), axis=-1)
    b_acc = float(np.mean(bp == yb_va))
    ev_mask = yb_va > 0
    b_ev_recall = float(np.mean(bp[ev_mask] == yb_va[ev_mask])) if ev_mask.any() else 0.0
    print(f"  -> Boundary MLP done in {time.perf_counter()-t_b:.1f}s | val_acc={b_acc*100:.2f}% event_recall={b_ev_recall*100:.2f}% counts={counts.astype(int).tolist()}")

    # Edge-Affinity Re-ID MLP
    print("Building & training Edge-Affinity Re-ID MLP (long occlusion >15 frames)...")
    t_r = time.perf_counter()
    Xr_tr, yr_tr_r = build_reid_dataset(train_clips, n_pairs=8000, seed=303)
    Xr_va, yr_va_r = build_reid_dataset(train_clips, n_pairs=1200, seed=777)
    eng.reid_mlp.fit(Xr_tr, yr_tr_r, epochs=75, batch_size=128, lr=4e-3, binary=True, seed=22)
    rp = (eng.reid_mlp.predict_proba(Xr_va, binary=True) >= 0.5).astype(np.int64)
    r_acc = float(np.mean(rp == yr_va_r))
    print(f"  -> Re-ID MLP done in {time.perf_counter()-t_r:.1f}s | val_acc={r_acc*100:.2f}%")

    # Quantize & save INT8 compact bundle directly into KINE repo!
    size_bytes = eng.save_int8(DEFAULT_PULSE_WEIGHTS_PATH)
    total_s = time.perf_counter() - t0
    print(f"\nSAVED INT8 MODEL: {DEFAULT_PULSE_WEIGHTS_PATH}")
    print(f"  Size: {size_bytes/1024:.1f} KB ({size_bytes/(1024*1024):.3f} MB)")
    print(f"  Total CPU Wall-Clock (Data + Calibration + Training + INT8 Export): {total_s:.1f}s")


if __name__ == "__main__":
    main()
