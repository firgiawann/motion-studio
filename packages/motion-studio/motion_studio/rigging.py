"""Camera Rigging, Analytical Variable-Tempo Pendulum Sway & Zero-Black-Canvas Overscan."""
from __future__ import annotations

import math
import subprocess
from pathlib import Path
from typing import Callable, Dict, Sequence, Tuple

from kine.curves import CURVE_PRESETS, eval_curve


def clamp01(x: float) -> float:
    return 0.0 if x <= 0.0 else (1.0 if x >= 1.0 else x)


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def quad_arc(
    x0: float, y0: float, xc: float, yc: float, x1: float, y1: float, u: float
) -> Tuple[float, float]:
    m = 1.0 - u
    return (
        m * m * x0 + 2.0 * m * u * xc + u * u * x1,
        m * m * y0 + 2.0 * m * u * yc + u * u * y1,
    )


def eval_keyframe_linear(kfs: Sequence[Tuple[float, float]], t: float) -> float:
    if not kfs:
        return 0.0
    if t <= kfs[0][0]:
        return float(kfs[0][1])
    for i in range(len(kfs) - 1):
        t0, v0 = kfs[i]
        t1, v1 = kfs[i + 1]
        if t <= t1:
            span = max(1e-6, t1 - t0)
            return lerp(float(v0), float(v1), clamp01((t - t0) / span))
    return float(kfs[-1][1])


def integrate_piecewise_linear(kfs: Sequence[Tuple[float, float]], t: float) -> float:
    """Exact C1-continuous analytical integral of a piecewise-linear speed curve from kfs[0][0] to t."""
    if not kfs or t <= kfs[0][0]:
        return 0.0
    area = 0.0
    for i in range(len(kfs) - 1):
        t0, v0 = float(kfs[i][0]), float(kfs[i][1])
        t1, v1 = float(kfs[i + 1][0]), float(kfs[i + 1][1])
        if t <= t0:
            break
        if t >= t1:
            area += 0.5 * (v0 + v1) * (t1 - t0)
        else:
            dt = t - t0
            vt = lerp(v0, v1, dt / max(1e-6, t1 - t0))
            area += 0.5 * (v0 + vt) * dt
            return area
    last_t, last_v = float(kfs[-1][0]), float(kfs[-1][1])
    if t > last_t:
        area += last_v * (t - last_t)
    return area


def eval_dynamic_pendulum(
    t: float,
    speed_kfs: Sequence[Tuple[float, float]],
    presence_kfs: Sequence[Tuple[float, float]],
    base_half_cycle_sec: float = 0.82,
    amp_x: float = 18.0,
    amp_y: float = 6.0,
    amp_roll_deg: float = 1.6,
    amp_yaw_deg: float = 2.4,
) -> Dict[str, float]:
    """Evaluate C1-continuous variable-tempo non-linear PoV pendulum sway."""
    speed = eval_keyframe_linear(speed_kfs, t)
    presence = clamp01(eval_keyframe_linear(presence_kfs, t))
    phase = integrate_piecewise_linear(speed_kfs, t) / max(1e-4, base_half_cycle_sec)
    stroke_idx = int(math.floor(phase))
    u = phase - stroke_idx
    going_right = (stroke_idx % 2) == 0

    base_spec = CURVE_PRESETS["sway_out" if going_right else "sway_return"]
    e_base = eval_curve(base_spec, u).p
    if speed > 1.0:
        w = clamp01((speed - 1.0) / 1.15)
        e_val = lerp(e_base, eval_curve(CURVE_PRESETS["sway_fast"], u).p, w)
    elif speed < 1.0:
        w = clamp01((1.0 - speed) / 0.70)
        e_val = lerp(e_base, eval_curve(CURVE_PRESETS["sway_slow"], u).p, w)
    else:
        e_val = e_base

    signed = lerp(-1.0, 1.0, e_val) if going_right else lerp(1.0, -1.0, e_val)
    arc_lift = math.sin(u * math.pi)
    return {
        "tx": round(signed * amp_x * presence, 4),
        "ty": round(-arc_lift * amp_y * presence, 4),
        "roll_deg": round(signed * amp_roll_deg * presence, 4),
        "yaw_deg": round(-signed * amp_yaw_deg * presence, 4),
        "speed": round(speed, 4),
        "presence": round(presence, 4),
    }


def compute_min_safe_zoom(
    width: float,
    height: float,
    tx: float = 0.0,
    ty: float = 0.0,
    roll_deg: float = 0.0,
    yaw_deg: float = 0.0,
    pitch_deg: float = 0.0,
    perspective: float = 1180.0,
    dof_blur_px: float = 0.0,
    margin: float = 0.026,
) -> float:
    """Exact 4-corner inverse-ray overscan zoom guarantee (zero black border leakage)."""
    hw, hh = width * 0.5, height * 0.5
    p = max(100.0, float(perspective))
    rz = math.radians(roll_deg)
    ry = math.radians(yaw_deg)
    rx = math.radians(pitch_deg)
    cz, sz = math.cos(rz), math.sin(rz)
    cy, sy = math.cos(ry), math.sin(ry)
    cx, sx = math.cos(rx), math.sin(rx)

    # Rotation matrix R = Ry * Rx * Rz (columns are rotated basis vectors of the plane)
    r00 = cy * cz + sy * sx * sz
    r01 = -cy * sz + sy * sx * cz
    r10 = cx * sz
    r11 = cx * cz
    r20 = -sy * cz + cy * sx * sz
    r21 = sy * sz + cy * sx * cz

    min_zoom = 1.0
    for sx_sign in (-1.0, 1.0):
        for sy_sign in (-1.0, 1.0):
            vx = sx_sign * hw - tx
            vy = sy_sign * hh - ty
            # Solve projection: vx = p * (r00*u + r01*v) / (p - (r20*u + r21*v))
            a11 = p * r00 + vx * r20
            a12 = p * r01 + vx * r21
            a21 = p * r10 + vy * r20
            a22 = p * r11 + vy * r21
            det = a11 * a22 - a12 * a21
            if abs(det) < 1e-6:
                continue
            u = (vx * p * a22 - vy * p * a12) / det
            v = (a11 * vy * p - a21 * vx * p) / det
            zx = abs(u) / max(1.0, hw)
            zy = abs(v) / max(1.0, hh)
            min_zoom = max(min_zoom, zx, zy)

    blur_guard = (4.5 * max(0.0, dof_blur_px)) / max(1.0, min(width, height))
    return round(min_zoom * (1.0 + margin) + blur_guard, 5)


def make_muffled_outro_audio(
    src: str | Path,
    dst: str | Path,
    fade_sec: float = 2.5,
    cutoff_hz: int = 680,
) -> Path:
    """Apply a smooth low-pass muffled fade-out over the final `fade_sec` seconds via ffmpeg."""
    src_p, dst_p = Path(src), Path(dst)
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nk=1:nw=1", str(src_p)],
        capture_output=True, text=True, check=True,
    )
    dur = float(probe.stdout.strip())
    st = max(0.0, dur - fade_sec)
    af = f"lowpass=f={cutoff_hz}:poles=2:enable='gte(t,{st:.3f})',afade=t=out:st={st:.3f}:d={fade_sec:.3f}:curve=qsin"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i", str(src_p), "-af", af, "-c:a", "aac", "-b:a", "192k", str(dst_p)],
        check=True,
    )
    return dst_p
