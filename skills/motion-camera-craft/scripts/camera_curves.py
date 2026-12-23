#!/usr/bin/env python3
"""
Reusable Motion & Camera Craft toolkit for Python / KINE pipelines.

Provides:
- Cubic-bezier evaluator + Smooth Flow, Pendulum Sway, Fast/Slow Settle & 4.xml stack presets
- Analytical piecewise-linear speed integrator (100% C1-continuous variable-tempo phase)
- Dynamic variable-tempo non-linear PoV pendulum sway (`eval_dynamic_pendulum`)
- Exact 4-corner inverse-ray zero-black-canvas overscan (`compute_min_safe_zoom`)
- Quadratic arc helper (`quad_arc`)
- Muffled low-pass outro audio processor (`make_muffled_outro_audio` + CLI)
"""
from __future__ import annotations

import argparse
import math
import subprocess
from pathlib import Path
from typing import Callable, List, Sequence, Tuple


def clamp01(x: float) -> float:
    return 0.0 if x <= 0.0 else (1.0 if x >= 1.0 else x)


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def smoothstep(u: float) -> float:
    c = clamp01(u)
    return c * c * (3.0 - 2.0 * c)


def cubic_bezier(x1: float, y1: float, x2: float, y2: float) -> Callable[[float], float]:
    """Return a fast Newton-Raphson + bisection CSS/Remotion-compatible cubic-bezier easing function."""
    ax = 3.0 * x1 - 3.0 * x2 + 1.0
    bx = 3.0 * x2 - 6.0 * x1
    cx = 3.0 * x1

    ay = 3.0 * y1 - 3.0 * y2 + 1.0
    by = 3.0 * y2 - 6.0 * y1
    cy = 3.0 * y1

    def sample_x(t: float) -> float:
        return ((ax * t + bx) * t + cx) * t

    def sample_y(t: float) -> float:
        return ((ay * t + by) * t + cy) * t

    def sample_dx(t: float) -> float:
        return (3.0 * ax * t + 2.0 * bx) * t + cx

    def ease(u: float) -> float:
        if u <= 0.0:
            return 0.0
        if u >= 1.0:
            return 1.0
        t = u
        for _ in range(6):
            err = sample_x(t) - u
            if abs(err) < 1e-6:
                return sample_y(t)
            dx = sample_dx(t)
            if abs(dx) < 1e-6:
                break
            t = clamp01(t - err / dx)
        lo, hi = 0.0, 1.0
        t = u
        for _ in range(16):
            x = sample_x(t)
            if abs(x - u) < 1e-6:
                break
            if x < u:
                lo = t
            else:
                hi = t
            t = 0.5 * (lo + hi)
        return sample_y(t)

    return ease


# KINE Smooth Flow Bezier Presets
smooth_bell = cubic_bezier(0.42, 0.0, 0.22, 1.0)
balanced_flow = cubic_bezier(0.45, 0.0, 0.30, 1.0)
silky_out = cubic_bezier(0.22, 0.0, 0.12, 1.0)
soft_entry = cubic_bezier(0.12, 0.45, 0.18, 1.0)
soft_exit = cubic_bezier(0.68, 0.0, 0.42, 1.0)
slow_exit = cubic_bezier(0.54, 0.0, 0.32, 1.0)
cont_drift = cubic_bezier(0.35, 0.05, 0.35, 0.95)
apple_settle = cubic_bezier(0.22, 0.88, 0.24, 1.02)

# Non-Linear Pendulum Sway & Fast/Slow Dynamic Curves
sway_out_curve = cubic_bezier(0.56, 0.0, 0.20, 1.0)
sway_return_curve = cubic_bezier(0.44, 0.0, 0.16, 1.0)
sway_fast_curve = cubic_bezier(0.68, 0.0, 0.14, 1.0)
sway_slow_curve = cubic_bezier(0.36, 0.0, 0.28, 1.0)
long_tail_settle = cubic_bezier(0.14, 0.92, 0.18, 1.0)
fast_settle = cubic_bezier(0.16, 0.97, 0.18, 1.0)

# 4.xml Staggered macOS Stack Shift Curves
stack_exit = cubic_bezier(0.56, 0.0, 0.18, 1.0)
stack_up1 = cubic_bezier(0.42, -0.04, 0.20, 1.06)
stack_up2 = cubic_bezier(0.44, 0.0, 0.22, 1.07)


def quad_arc(
    x0: float, y0: float, xc: float, yc: float, x1: float, y1: float, u: float
) -> Tuple[float, float]:
    """Evaluate a 2D quadratic Bezier arc at u in [0, 1]."""
    m = 1.0 - u
    return (
        m * m * x0 + 2.0 * m * u * xc + u * u * x1,
        m * m * y0 + 2.0 * m * u * yc + u * u * y1,
    )


def eval_keyframe_linear(kfs: Sequence[Tuple[float, float]], t: float) -> float:
    if not kfs:
        return 1.0
    if t <= kfs[0][0]:
        return kfs[0][1]
    for i in range(len(kfs) - 1):
        t0, v0 = kfs[i]
        t1, v1 = kfs[i + 1]
        if t0 <= t <= t1:
            return lerp(v0, v1, clamp01((t - t0) / max(1e-5, t1 - t0)))
    return kfs[-1][1]


def integrate_piecewise_linear(kfs: Sequence[Tuple[float, float]], t: float) -> float:
    """Exact analytical integral of piecewise-linear speed keyframes for C1 phase continuity."""
    if t <= 0.0 or not kfs:
        return 0.0
    area = 0.0
    for i in range(len(kfs) - 1):
        t0, v0 = kfs[i]
        t1, v1 = kfs[i + 1]
        if t <= t0:
            break
        if t >= t1:
            area += 0.5 * (v0 + v1) * (t1 - t0)
        else:
            frac = (t - t0) / max(1e-5, t1 - t0)
            vt = lerp(v0, v1, frac)
            area += 0.5 * (v0 + vt) * (t - t0)
            break
    return area


def eval_dynamic_pendulum(
    t: float,
    bpm: float = 147.66,
    speed_kfs: Sequence[Tuple[float, float]] = ((0.0, 1.0), (60.0, 1.0)),
    beat_phase: float = 0.045,
    sway_beats: float = 4.0,
    cycle2_start: float = 13.80,
) -> dict:
    """Evaluate variable-tempo, phase-continuous non-linear PoV pendulum sway."""
    beat_sec = 60.0 / max(1e-3, bpm)
    base_half_sec = max(0.4, sway_beats * beat_sec)
    t_rel = max(0.0, t - beat_phase)
    integrated_sec = integrate_piecewise_linear(speed_kfs, t_rel)
    speed = eval_keyframe_linear(speed_kfs, t)

    phase_units = integrated_sec / base_half_sec
    cycle_idx = int(math.floor(phase_units))
    u = phase_units - cycle_idx
    going_right = (cycle_idx % 2) == 0

    base_eased = sway_out_curve(u) if going_right else sway_return_curve(u)
    if speed >= 1.0:
        fast_blend = clamp01((speed - 1.0) / 0.9)
        eased = lerp(base_eased, sway_fast_curve(u), fast_blend * 0.72)
    else:
        slow_blend = clamp01((1.0 - speed) / 0.65)
        eased = lerp(base_eased, sway_slow_curve(u), slow_blend * 0.75)

    raw_pos = lerp(-1.0, 1.0, eased) if going_right else lerp(1.0, -1.0, eased)
    amp_mod = 0.94 + 0.08 * math.sin(cycle_idx * 1.618 + 0.4)
    return {
        "pos": raw_pos * amp_mod,
        "arc_y": math.sin(eased * math.pi),
        "speed": speed,
        "is_cycle2": t >= cycle2_start,
    }


def compute_min_safe_zoom(
    tx: float,
    ty: float,
    yaw_deg: float,
    pitch_deg: float,
    roll_deg: float,
    width: float = 720.0,
    height: float = 960.0,
    dof_blur_px: float = 0.0,
    perspective: float = 1180.0,
) -> float:
    """
    Exact analytical zero-black-canvas overscan guarantee.
    Inverse-projects all 4 viewport corners through Ry(yaw)*Rx(pitch)*Rz(roll) + (tx, ty)
    and adds +2.6% sub-pixel buffer + Gaussian DoF edge-feathering guard.
    """
    ry = math.radians(yaw_deg)
    rx = math.radians(pitch_deg)
    rz = math.radians(roll_deg)

    cy, sy = math.cos(ry), math.sin(ry)
    cx, sx = math.cos(rx), math.sin(rx)
    cz, sz = math.cos(rz), math.sin(rz)

    r0x = cy * cz + sy * sx * sz
    r0y = cx * sz
    r0z = -sy * cz + cy * sx * sz

    r1x = -cy * sz + sy * sx * cz
    r1y = cx * cz
    r1z = sy * sz + cy * sx * cz

    hw = width * 0.5
    hh = height * 0.5
    corners: List[Tuple[float, float]] = [(-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh)]

    min_zoom = 1.0
    for vx, vy in corners:
        a11 = perspective * r0x + vx * r0z
        a12 = perspective * r1x + vx * r1z
        a21 = perspective * r0y + vy * r0z
        a22 = perspective * r1y + vy * r1z
        b1 = perspective * (vx - tx)
        b2 = perspective * (vy - ty)
        det = a11 * a22 - a12 * a21
        if abs(det) > 1e-6:
            us = (b1 * a22 - b2 * a12) / det
            vs = (a11 * b2 - a21 * b1) / det
            needed = max(abs(us) / hw, abs(vs) / hh)
            if needed > min_zoom:
                min_zoom = needed

    blur_guard = (dof_blur_px * 4.5) / min(width, height)
    return min_zoom * 1.026 + blur_guard


def make_muffled_outro_audio(
    src_audio: str | Path,
    dst_audio: str | Path,
    fade_sec: float = 2.5,
    cutoff_hz: int = 680,
) -> float:
    """Crossfade the final `fade_sec` of an audio track into a low-pass muffled fade-out."""
    src_p = Path(src_audio)
    dst_p = Path(dst_audio)
    dst_p.parent.mkdir(parents=True, exist_ok=True)
    probe = subprocess.run(
        [
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", str(src_p),
        ],
        capture_output=True, text=True, check=True,
    )
    dur = float(probe.stdout.strip())
    st = max(0.0, dur - fade_sec)
    xfade = min(0.8, fade_sec * 0.35)
    af = (
        f"[0:a]asplit=2[dry][wet];"
        f"[wet]lowpass=f={cutoff_hz}:poles=2,afade=t=in:st={st:.3f}:d={xfade:.3f}:curve=qsin[muf];"
        f"[dry]afade=t=out:st={st:.3f}:d={xfade:.3f}:curve=qsin[dr];"
        f"[dr][muf]amix=inputs=2:normalize=0,afade=t=out:st={st:.3f}:d={fade_sec:.3f}:curve=qsin[out]"
    )
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error", "-i", str(src_p),
            "-filter_complex", af, "-map", "[out]",
            "-c:a", "aac", "-b:a", "192k", str(dst_p),
        ],
        check=True,
    )
    return dur


def _cli() -> None:
    ap = argparse.ArgumentParser(description="Motion & Camera Craft Python helpers")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_aud = sub.add_parser("muffled-outro", help="Create muffled low-pass outro audio")
    p_aud.add_argument("src", type=Path)
    p_aud.add_argument("dst", type=Path)
    p_aud.add_argument("--fade", type=float, default=2.5)
    p_aud.add_argument("--cutoff", type=int, default=680)

    p_zoom = sub.add_parser("safe-zoom", help="Compute minimum safe overscan zoom")
    p_zoom.add_argument("--tx", type=float, default=0.0)
    p_zoom.add_argument("--ty", type=float, default=0.0)
    p_zoom.add_argument("--yaw", type=float, default=0.0)
    p_zoom.add_argument("--pitch", type=float, default=0.0)
    p_zoom.add_argument("--roll", type=float, default=0.0)
    p_zoom.add_argument("--width", type=float, default=720.0)
    p_zoom.add_argument("--height", type=float, default=960.0)
    p_zoom.add_argument("--blur", type=float, default=0.0)

    args = ap.parse_args()
    if args.cmd == "muffled-outro":
        dur = make_muffled_outro_audio(args.src, args.dst, args.fade, args.cutoff)
        print(f"[OK] Processed {dur:.2f}s muffled outro ({args.fade:.2f}s @ {args.cutoff}Hz) -> {args.dst}")
    elif args.cmd == "safe-zoom":
        z = compute_min_safe_zoom(
            args.tx, args.ty, args.yaw, args.pitch, args.roll,
            args.width, args.height, args.blur,
        )
        print(f"{z:.6f}")


if __name__ == "__main__":
    _cli()
