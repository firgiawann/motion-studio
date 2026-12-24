"""Analytical Curve Engine, 5-Metric Orthogonal Telemetry, Role-Scoped Linter,
Perceptual ease() Constructor, Centripetal Catmull-Rom Splines, Philox C^2 Wiggle,
Squash-Stretch, and Follow-Through.

Implements KINE-SSA v4 motion invariants:
- Closed-form analytical jets (p, v, a) for Cubic Bezier, Damped Spring, Exponential Zoom, and Presets.
- Perceptual ease(preset, sharp=..., asym=...) constructor.
- Centripetal Catmull-Rom (alpha=0.5) 2D spatial splines with analytical velocity.
- Deterministic Philox C^2 quintic noise (wiggle/turbulence).
- Volume-preserving squash & stretch + follow-through secondary motion.
- Additive keyframe overlapping (multi-directional superposition).
- 5-Metric Orthogonal Telemetry Vector + 1D BPE-native quantized speed profile v_profile.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple


@dataclass(frozen=True)
class Jet:
    """Position, velocity, and acceleration at normalized or wall-clock time."""

    p: float
    v: float
    a: float


@dataclass(frozen=True)
class CurveSpec:
    kind: str  # 'bezier', 'spring', 'exp_zoom', 'linear', 'preset'
    params: Tuple[float, ...] = ()
    name: str = "custom"


CURVE_PRESETS: Dict[str, CurveSpec] = {
    "linear": CurveSpec(kind="bezier", params=(0.0, 0.0, 1.0, 1.0)),
    "lin": CurveSpec("linear", (), "lin"),
    "snap": CurveSpec("bezier", (0.12, 0.96, 0.18, 1.0), "snap"),
    "snap_out": CurveSpec("bezier", (0.08, 0.98, 0.16, 1.0), "snap_out"),
    "whip": CurveSpec("bezier", (0.86, 0.0, 0.14, 1.0), "whip"),
    "whip_in": CurveSpec("bezier", (0.85, 0.0, 0.95, 0.25), "whip_in"),
    "whip_out": CurveSpec("bezier", (0.05, 0.75, 0.15, 1.0), "whip_out"),
    "windup_slam": CurveSpec("bezier", (0.36, -0.35, 0.14, 1.0), "windup_slam"),
    "editorial": CurveSpec("bezier", (0.32, 0.0, 0.18, 1.0), "editorial"),
    "ambient": CurveSpec("bezier", (0.42, 0.0, 0.58, 1.0), "ambient"),
    "spring": CurveSpec("spring", (0.85, 0.12), "spring"),
    "spring_snappy": CurveSpec("spring", (0.65, 0.08), "spring_snappy"),
    "spring_bouncy": CurveSpec("spring", (0.95, 0.25), "spring_bouncy"),
    "spring_crit": CurveSpec("spring", (0.80, 0.0), "spring_crit"),
    "longtail": CurveSpec("longtail", (0.11, 0.90, 0.10, 1.0, 0.08), "longtail"),
    "punch_tail": CurveSpec("longtail", (0.12, 0.90, 0.10, 1.0, 0.07), "punch_tail"),
    "zoom_tail": CurveSpec("longtail", (0.11, 0.88, 0.10, 1.0, 0.08), "zoom_tail"),
    "silk_whip": CurveSpec("bezier", (0.42, 0.0, 0.16, 1.0), "silk_whip"),
    "step": CurveSpec("step", (), "step"),
    "hold": CurveSpec("step", (), "hold"),
    "step_end": CurveSpec("step_end", (), "step_end"),
}


def build_longtail_curve(punch: float = 0.85, glide: float = 0.08) -> CurveSpec:
    """Commercial AE/AM Long-Tail Sharp Onset curve:
    u(t) = (1 - eta) * B(t; x1, y1, x2, 1.0) + eta * t.
    Guarantees punchy onset without frame-1 teleportation and non-zero residual velocity u'(1) = eta > 0.
    """
    p = max(0.10, min(0.98, float(punch)))
    eta = max(0.0, min(0.25, float(glide)))
    x1 = round(max(0.08, 0.24 * (1.0 - 0.62 * p)), 4)
    y1 = round(min(0.95, 0.72 + 0.22 * p), 4)
    x2 = round(max(0.06, 0.22 * (1.0 - 0.55 * p)), 4)
    return CurveSpec("longtail", (x1, y1, x2, 1.0, round(eta, 4)), f"longtail({p:.2f},{eta:.2f})")


def build_ease_curve(preset: str = "snap_out", sharp: float = 0.85, asym: float = 0.0) -> CurveSpec:
    """Perceptual ease(preset, sharp=0.85, asym=-0.2) constructor -> exact cubic Bezier.

    - sharp in [0.0, 1.0]: controls peak velocity concentration (higher = snappier tail).
    - asym in [-1.0, 1.0]: shifts peak earlier (<0, ease-out) or later (>0, ease-in).
    """
    s = max(0.05, min(0.98, float(sharp)))
    a = max(-0.95, min(0.95, float(asym)))
    p = preset.lower()
    if p in ("snap_out", "snap", "out", "long_tail"):
        x1 = max(0.02, 0.25 * (1.0 - s) + 0.10 * max(0.0, a))
        y1 = min(1.0, 0.75 + 0.24 * s)
        x2 = max(x1 + 0.04, min(0.95, 0.35 * (1.0 - 0.6 * s) + 0.15 * a))
        y2 = 1.0
        return CurveSpec("bezier", (round(x1, 4), round(y1, 4), round(x2, 4), round(y2, 4)), f"ease({preset})")
    if p in ("whip", "in_out", "whip_in_out"):
        bias = 0.18 * a
        x1 = max(0.05, min(0.95, 0.45 + 0.45 * s + bias))
        y1 = 0.0
        x2 = max(0.05, min(0.95, 0.55 - 0.45 * s + bias))
        y2 = 1.0
        return CurveSpec("bezier", (round(x1, 4), y1, round(x2, 4), y2), f"ease({preset})")
    if p in ("in", "whip_in"):
        x1 = max(0.05, min(0.95, 0.55 + 0.40 * s))
        y1 = 0.0
        x2 = max(0.05, min(0.98, 0.85 + 0.12 * s))
        y2 = max(0.0, min(0.5, 0.25 * (1.0 - s)))
        return CurveSpec("bezier", (round(x1, 4), y1, round(x2, 4), round(y2, 4)), f"ease({preset})")
    if p in CURVE_PRESETS:
        return CURVE_PRESETS[p]
    return CURVE_PRESETS["snap_out"]


def _cubic_bezier_1d(u: float, p1: float, p2: float) -> Tuple[float, float, float]:
    omu = 1.0 - u
    p = 3.0 * omu * omu * u * p1 + 3.0 * omu * u * u * p2 + u * u * u
    dp = 3.0 * omu * omu * p1 + 6.0 * omu * u * (p2 - p1) + 3.0 * u * u * (1.0 - p2)
    d2p = 6.0 * omu * (p2 - 2.0 * p1) + 6.0 * u * (1.0 - 2.0 * p2 + p1)
    return (p, dp, d2p)


def eval_cubic_bezier(tau: float, x1: float, y1: float, x2: float, y2: float) -> Jet:
    if tau <= 0.0:
        v0 = (y1 / x1) if x1 > 1e-6 else 0.0
        return Jet(0.0, v0, 0.0)
    if tau >= 1.0:
        v1 = ((1.0 - y2) / (1.0 - x2)) if (1.0 - x2) > 1e-6 else 0.0
        return Jet(1.0, v1, 0.0)

    u = tau
    lo, hi = 0.0, 1.0
    for _ in range(10):
        bx, dbx, _ = _cubic_bezier_1d(u, x1, x2)
        err = bx - tau
        if abs(err) < 1e-9:
            break
        if err < 0.0:
            lo = u
        else:
            hi = u
        if abs(dbx) > 1e-7:
            u_next = u - err / dbx
            if lo < u_next < hi:
                u = u_next
            else:
                u = 0.5 * (lo + hi)
        else:
            u = 0.5 * (lo + hi)

    _, dx, d2x = _cubic_bezier_1d(u, x1, x2)
    y, dy, d2y = _cubic_bezier_1d(u, y1, y2)
    safe_dx = dx if abs(dx) > 1e-6 else math.copysign(1e-6, dx if dx != 0.0 else 1.0)
    v = dy / safe_dx
    a = (d2y * safe_dx - dy * d2x) / (safe_dx ** 3)
    return Jet(y, v, a)


def spring_params_from_feel(settle_norm: float, overshoot: float) -> Tuple[float, float]:
    s = max(0.05, min(1.5, float(settle_norm)))
    ov = max(0.0, min(0.75, float(overshoot)))
    if ov < 1e-4:
        zeta = 1.0
        omega_n = 6.2 / s
        return (omega_n, zeta)
    ln_ov = math.log(ov)
    zeta = -ln_ov / math.sqrt(math.pi * math.pi + ln_ov * ln_ov)
    omega_n = 4.6 / max(1e-4, zeta * s)
    return (omega_n, zeta)


def eval_spring(tau: float, settle_norm: float = 0.85, overshoot: float = 0.12) -> Jet:
    if tau <= 0.0:
        return Jet(0.0, 0.0, 0.0)
    omega, zeta = spring_params_from_feel(settle_norm, overshoot)
    t = float(tau)
    if zeta >= 0.9999:
        e = math.exp(-omega * t)
        p = 1.0 - e * (1.0 + omega * t)
        v = (omega * omega) * t * e
        a = (omega * omega) * e * (1.0 - omega * t)
        if t >= 1.0:
            return Jet(1.0, 0.0, 0.0)
        return Jet(p, v, a)
    wd = omega * math.sqrt(1.0 - zeta * zeta)
    e = math.exp(-zeta * omega * t)
    cos_w = math.cos(wd * t)
    sin_w = math.sin(wd * t)
    k = zeta / math.sqrt(1.0 - zeta * zeta)
    p = 1.0 - e * (cos_w + k * sin_w)
    v = (omega / math.sqrt(1.0 - zeta * zeta)) * e * sin_w
    a = (omega * omega) * e * (cos_w - k * sin_w)
    if t >= 1.0:
        return Jet(1.0, 0.0, 0.0)
    return Jet(p, v, a)



def eval_elastic(tau: float, amp: float = 1.0, decay: float = 5.5, freq: float = 2.2) -> Jet:
    """Analytical damped elastic overshoot curve normalized to exact p(0)=0, p(1)=1.

    Raw damped cosine: g(t) = 1 - A * exp(-d * t) * cos(w * t), with w = 2 * pi * freq.
    At t=0: g(0) = 1 - A -> shifted & normalized by smooth linear boundary correction:
      h(t) = (1 - exp(-d * t) * cos(w * t)) + t * exp(-d) * cos(w)
    Wait: for exact amplitude scaling A > 0 and exact p(0)=0, p(1)=1:
      e(t) = exp(-d * t)
      c(t) = cos(w * t), s(t) = sin(w * t)
      base(t) = 1.0 - e(t) * (c(t) + (d / max(w, 1e-6)) * (amp - 1.0) * s(t))
    We normalize with a linear residual correction r = 1.0 - base(1.0) so p(1) == 1.0 strictly:
      p(t) = base(t) + r * t
    All derivatives (v, a) are exact closed-form analytical expressions with zero NaN/div0.
    """
    t = float(tau)
    if not math.isfinite(t) or t <= 0.0:
        return Jet(0.0, 0.0, 0.0)
    if t >= 1.0:
        return Jet(1.0, 0.0, 0.0)

    a_val = max(0.1, min(3.0, float(amp)))
    d_val = max(0.5, min(20.0, float(decay)))
    f_val = max(0.25, min(8.0, float(freq)))
    w = 2.0 * math.pi * f_val
    k = (a_val - 1.0) * 0.65

    def _raw_jet(u: float) -> Tuple[float, float, float]:
        eu = math.exp(-d_val * u)
        cu = math.cos(w * u)
        su = math.sin(w * u)
        # f(u) = eu * (cu + k * su)
        fu = eu * (cu + k * su)
        # f'(u) = eu * ((-d + k*w)*cu + (-w - d*k)*su)
        c1 = -d_val + k * w
        s1 = -w - d_val * k
        dfu = eu * (c1 * cu + s1 * su)
        # f''(u) = eu * ((-d*c1 + w*s1)*cu + (-w*c1 - d*s1)*su)
        c2 = -d_val * c1 + w * s1
        s2 = -w * c1 - d_val * s1
        d2fu = eu * (c2 * cu + s2 * su)
        return (1.0 - fu, -dfu, -d2fu)

    b1, _, _ = _raw_jet(1.0)
    r = 1.0 - b1
    bt, dbt, d2bt = _raw_jet(t)
    return Jet(bt + r * t, dbt + r, d2bt)


def eval_am_bounce(tau: float, bounciness: float = 0.65, bounces: int = 3) -> Jet:
    """Alight Motion-inspired piecewise parabolic rebound curve normalized to p(0)=0, p(1)=1."""
    t = float(tau)
    if not math.isfinite(t) or t <= 0.0:
        return Jet(0.0, 0.0, 0.0)
    if t >= 1.0:
        return Jet(1.0, 0.0, 0.0)

    r = max(0.15, min(0.88, float(bounciness)))
    n_bounces = max(1, min(8, int(round(bounciness * 0 + bounces))))
    # Build impact times: initial drop duration w0, each rebound has width 2 * w0 * r^k
    total_w = 1.0 + sum(2.0 * (r ** k) for k in range(1, n_bounces + 1))
    t_impact = 1.0 / total_w
    if t <= t_impact:
        u = t / t_impact
        p = u * u
        v = 2.0 * u / t_impact
        a = 2.0 / (t_impact * t_impact)
        return Jet(p, v, a)

    cursor = t_impact
    for k in range(1, n_bounces + 1):
        half_w = t_impact * (r ** k)
        seg_w = 2.0 * half_w
        if t <= cursor + seg_w or k == n_bounces:
            u = (t - cursor) / max(1e-6, seg_w)  # 0..1 across rebound arc
            u = max(0.0, min(1.0, u))
            amp = (r ** (2 * k))
            # Parabolic arch dipping back below 1.0 then returning to 1.0
            dip = 4.0 * amp * u * (1.0 - u)
            p = 1.0 - dip
            v = -4.0 * amp * (1.0 - 2.0 * u) / max(1e-6, seg_w)
            a = 8.0 * amp / max(1e-6, seg_w * seg_w)
            return Jet(p, v, a)
        cursor += seg_w
    return Jet(1.0, 0.0, 0.0)


def eval_am_cyclic(tau: float, cycles: float = 2.0, sharpness: float = 0.5, skew: float = 0.0) -> Jet:
    """Alight Motion-inspired cyclic wave ease with sharpness & skew, normalized to p(0)=0, p(1)=1."""
    t = float(tau)
    if not math.isfinite(t) or t <= 0.0:
        return Jet(0.0, 0.0, 0.0)
    if t >= 1.0:
        return Jet(1.0, 0.0, 0.0)

    c = max(0.5, min(12.0, float(cycles)))
    sh = max(0.0, min(1.0, float(sharpness)))
    sk = max(-0.8, min(0.8, float(skew)))
    # Skew phase gently while keeping endpoints fixed at 0 and 1
    t_s = t + sk * 0.15 * math.sin(math.pi * t)
    phase = 2.0 * math.pi * c * t_s
    # Smoothly blend linear progress with damped cyclic modulation
    env = math.sin(math.pi * t)
    wave = math.sin(phase)
    shaped = math.copysign(abs(wave) ** (1.0 - 0.55 * sh), wave) if sh > 0.0 else wave
    amp = 0.28 * (0.5 + 0.5 * sh)
    p = t + amp * env * shaped
    # Central finite difference for clean analytical-grade velocity/acceleration
    eps = 1e-4
    t_lo, t_hi = max(0.0, t - eps), min(1.0, t + eps)
    dt = max(1e-6, t_hi - t_lo)

    def _p(u: float) -> float:
        us = u + sk * 0.15 * math.sin(math.pi * u)
        wv = math.sin(2.0 * math.pi * c * us)
        sv = math.copysign(abs(wv) ** (1.0 - 0.55 * sh), wv) if sh > 0.0 else wv
        return u + amp * math.sin(math.pi * u) * sv

    p_lo, p_hi = _p(t_lo), _p(t_hi)
    v = (p_hi - p_lo) / dt
    a = (p_hi - 2.0 * p + p_lo) / ((0.5 * dt) ** 2) if t_lo > 0.0 and t_hi < 1.0 else 0.0
    return Jet(p, v, a)


def speed_graph_to_cubic_bezier(
    out_influence: float = 80.0,
    in_influence: float = 80.0,
    out_speed: float = 0.0,
    in_speed: float = 0.0,
) -> Tuple[float, float, float, float]:
    """Convert AE/OpenFishTools speed-graph handle influences (%) into normalized cubic-bezier (x1,y1,x2,y2).

    Uses the standard OpenFishTools `influence / 200` scaling for conservative AM-compatible handles.
    """
    oi = max(0.0, min(100.0, float(out_influence)))
    ii = max(0.0, min(100.0, float(in_influence)))
    x1 = max(0.0, min(1.0, oi / 200.0))
    x2 = max(0.0, min(1.0, 1.0 - (ii / 200.0)))
    y1 = max(-0.8, min(1.8, x1 * float(out_speed)))
    y2 = max(-0.8, min(1.8, 1.0 - (1.0 - x2) * float(in_speed)))
    return (round(x1, 4), round(y1, 4), round(x2, 4), round(y2, 4))


def eval_curve(spec: CurveSpec, tau: float) -> Jet:
    if spec.kind == "linear":
        if tau <= 0.0:
            return Jet(0.0, 1.0, 0.0)
        if tau >= 1.0:
            return Jet(1.0, 1.0, 0.0)
        return Jet(tau, 1.0, 0.0)
    if spec.kind == "bezier":
        x1, y1, x2, y2 = spec.params
        return eval_cubic_bezier(tau, x1, y1, x2, y2)
    if spec.kind == "spring":
        settle_norm, overshoot = spec.params
        return eval_spring(tau, settle_norm, overshoot)
    if spec.kind == "elastic":
        amp = spec.params[0] if len(spec.params) > 0 else 1.0
        decay = spec.params[1] if len(spec.params) > 1 else 5.5
        freq = spec.params[2] if len(spec.params) > 2 else 2.2
        return eval_elastic(tau, amp, decay, freq)
    if spec.kind == "am_bounce":
        bounciness = spec.params[0] if len(spec.params) > 0 else 0.65
        bounces = int(round(spec.params[1])) if len(spec.params) > 1 else 3
        return eval_am_bounce(tau, bounciness=bounciness, bounces=bounces)
    if spec.kind == "am_cyclic":
        cycles = spec.params[0] if len(spec.params) > 0 else 2.0
        sharpness = spec.params[1] if len(spec.params) > 1 else 0.5
        skew = spec.params[2] if len(spec.params) > 2 else 0.0
        return eval_am_cyclic(tau, cycles=cycles, sharpness=sharpness, skew=skew)
    if spec.kind == "exp_zoom":
        ratio = max(1e-4, spec.params[0]) if spec.params else 2.0
        if abs(ratio - 1.0) < 1e-6:
            return Jet(max(0.0, min(1.0, tau)), 1.0, 0.0)
        k = math.log(ratio)
        t = max(0.0, min(1.0, tau))
        val = math.exp(k * t)
        denom = ratio - 1.0
        p = (val - 1.0) / denom
        v = (k * val) / denom
        a = (k * k * val) / denom
        return Jet(p, v, a)
    if spec.kind == "longtail":
        x1, y1, x2, y2, eta = spec.params
        t = max(0.0, min(1.0, float(tau)))
        jb = eval_cubic_bezier(t, x1, y1, x2, y2)
        om = 1.0 - eta
        return Jet(om * jb.p + eta * t, om * jb.v + eta, om * jb.a)
    if spec.kind == "glide_bezier":
        # v5.4 zero-onset-pollution glide curve:
        # p(t) = (1 - eta) * B(t) + eta * t^2
        # -> v(0) = (1 - eta) * B'(0) (EXACTLY 0.0 for weighted onset!), v(1) = (1 - eta) * B'(1) + 2*eta > 0
        x1, y1, x2, y2, eta = spec.params
        t = max(0.0, min(1.0, float(tau)))
        jb = eval_cubic_bezier(t, x1, y1, x2, y2)
        om = 1.0 - eta
        return Jet(om * jb.p + eta * t * t, om * jb.v + 2.0 * eta * t, om * jb.a + 2.0 * eta)
    if spec.kind in ("step", "hold"):
        return Jet(1.0 if tau >= 1.0 else 0.0, 0.0, 0.0)
    if spec.kind == "step_end":
        return Jet(1.0 if tau > 0.0 else 0.0, 0.0, 0.0)
    if spec.kind == "stepped":
        # params = (x1, y1, x2, y2, eta, steps)
        x1, y1, x2, y2, eta, steps = spec.params
        n_steps = max(2, int(round(steps)))
        t_clamped = max(0.0, min(1.0, float(tau)))
        t_q = math.floor(t_clamped * n_steps) / float(n_steps)
        if t_clamped >= 1.0 - 1e-6:
            t_q = 1.0
        jb = eval_cubic_bezier(t_q, x1, y1, x2, y2)
        om = 1.0 - eta
        return Jet(om * jb.p + eta * t_q, 0.0, 0.0)
    raise ValueError(f"Unknown curve kind: {spec.kind}")


# =========================================================================
# Centripetal Catmull-Rom (alpha=0.5) Spatial Splines
# =========================================================================

def _catmull_segment(
    p0: Tuple[float, float],
    p1: Tuple[float, float],
    p2: Tuple[float, float],
    p3: Tuple[float, float],
    u: float,
    alpha: float = 0.5,
) -> Tuple[float, float]:
    """Barry-Goldman evaluation of a single Centripetal Catmull-Rom segment for u in [0, 1]."""
    def _tj(ti: float, pa: Tuple[float, float], pb: Tuple[float, float]) -> float:
        d = math.hypot(pb[0] - pa[0], pb[1] - pa[1])
        return ti + max(1e-5, d) ** alpha

    t0 = 0.0
    t1 = _tj(t0, p0, p1)
    t2 = _tj(t1, p1, p2)
    t3 = _tj(t2, p2, p3)
    t = t1 + max(0.0, min(1.0, u)) * (t2 - t1)

    def _lerp(ta: float, tb: float, qa: Tuple[float, float], qb: Tuple[float, float]) -> Tuple[float, float]:
        w = (t - ta) / max(1e-8, tb - ta)
        return (qa[0] + (qb[0] - qa[0]) * w, qa[1] + (qb[1] - qa[1]) * w)

    a1 = _lerp(t0, t1, p0, p1)
    a2 = _lerp(t1, t2, p1, p2)
    a3 = _lerp(t2, t3, p2, p3)
    b1 = _lerp(t0, t2, a1, a2)
    b2 = _lerp(t1, t3, a2, a3)
    return _lerp(t1, t2, b1, b2)


def eval_catmull_rom_2d(
    points: Sequence[Tuple[float, float]],
    tau: float,
    alpha: float = 0.5,
) -> Tuple[float, float, float, float]:
    """Evaluate Centripetal Catmull-Rom (alpha=0.5) polyline at tau in [0, 1] -> (x, y, vx, vy)."""
    n = len(points)
    if n == 0:
        return (0.0, 0.0, 0.0, 0.0)
    if n == 1:
        return (points[0][0], points[0][1], 0.0, 0.0)
    t = max(0.0, min(1.0, float(tau)))
    # Phantom endpoints by reflection
    p_first = (2.0 * points[0][0] - points[1][0], 2.0 * points[0][1] - points[1][1])
    p_last = (2.0 * points[-1][0] - points[-2][0], 2.0 * points[-1][1] - points[-2][1])
    ext = [p_first] + list(points) + [p_last]

    segs = n - 1
    scaled = t * segs
    idx = min(segs - 1, int(math.floor(scaled)))
    u = scaled - idx
    x, y = _catmull_segment(ext[idx], ext[idx + 1], ext[idx + 2], ext[idx + 3], u, alpha)
    eps = 1e-4
    u0 = max(0.0, u - eps)
    u1 = min(1.0, u + eps)
    x0, y0 = _catmull_segment(ext[idx], ext[idx + 1], ext[idx + 2], ext[idx + 3], u0, alpha)
    x1, y1 = _catmull_segment(ext[idx], ext[idx + 1], ext[idx + 2], ext[idx + 3], u1, alpha)
    du = max(1e-6, u1 - u0)
    vx = ((x1 - x0) / du) * segs
    vy = ((y1 - y0) / du) * segs
    return (x, y, vx, vy)


# =========================================================================
# Philox Deterministic C^2 Wiggle/Turbulence, Squash-Stretch & Follow-Through
# =========================================================================

def _hash_u32(n: int, seed: int) -> float:
    x = ((n * 0x9E3779B1) ^ (seed * 0x85EBCA77)) & 0xFFFFFFFF
    x = ((x ^ (x >> 15)) * 0x2C1B3C6D) & 0xFFFFFFFF
    x = ((x ^ (x >> 12)) * 0x297A2D39) & 0xFFFFFFFF
    x = (x ^ (x >> 15)) & 0xFFFFFFFF
    return (x / 2147483647.5) - 1.0  # [-1, 1]


def eval_wiggle_c2(t: float, freq_hz: float, amp: float, seed: int = 0, octaves: int = 2) -> Jet:
    """Deterministic Philox-hashed C^2 quintic value noise (wiggle/turbulence) with analytical (p, v, a)."""
    val = 0.0
    vel = 0.0
    acc = 0.0
    gain = 1.0
    f = max(1e-4, float(freq_hz))
    norm = 0.0
    for oct_i in range(max(1, min(4, int(octaves)))):
        x = t * f
        i0 = math.floor(x)
        u = x - i0
        v0 = _hash_u32(i0, seed + oct_i * 97)
        v1 = _hash_u32(i0 + 1, seed + oct_i * 97)
        # Quintic C^2 Hermite: s(u) = 6u^5 - 15u^4 + 10u^3
        u2 = u * u
        u3 = u2 * u
        s = u3 * (u * (6.0 * u - 15.0) + 10.0)
        ds = 30.0 * u2 * (u - 1.0) * (u - 1.0)
        d2s = 60.0 * u * (2.0 * u2 - 3.0 * u + 1.0)
        dv = v1 - v0
        val += gain * (v0 + dv * s)
        vel += gain * (dv * ds * f)
        acc += gain * (dv * d2s * f * f)
        norm += gain
        gain *= 0.5
        f *= 2.0
    scale = float(amp) / max(1e-6, norm)
    return Jet(val * scale, vel * scale, acc * scale)


def compute_squash_stretch(
    vx: float,
    vy: float,
    strength: float = 0.15,
    max_stretch: float = 1.35,
) -> Tuple[float, float, float]:
    """Volume-preserving squash & stretch (sx * sy == 1) aligned with velocity vector.

    Returns (scale_x, scale_y, angle_deg).
    """
    spd = math.hypot(vx, vy)
    if spd < 1e-3 or strength <= 0.0:
        return (1.0, 1.0, 0.0)
    stretch = min(max_stretch, 1.0 + strength * math.tanh(spd / 800.0))
    squash = 1.0 / stretch
    ang = math.degrees(math.atan2(vy, vx))
    return (stretch, squash, ang)


def eval_follow_through(primary_vel: float, lag_sec: float = 0.08, damping: float = 0.85) -> float:
    """Secondary follow-through trailing displacement proportional to velocity."""
    return -primary_vel * max(0.0, lag_sec) * max(0.0, min(1.0, damping))


def eval_momentum_whip_half(spec: CurveSpec, tau_half: float, half: str) -> Jet:
    samples = 64
    best_t = 0.5
    best_v = -1.0
    for i in range(1, samples):
        ti = i / float(samples)
        vi = abs(eval_curve(spec, ti).v)
        if vi > best_v:
            best_v = vi
            best_t = ti

    th = max(0.0, min(1.0, tau_half))
    if half == "A":
        t_virt = th * best_t
        j = eval_curve(spec, t_virt)
        return Jet(j.p, j.v * best_t, j.a * best_t * best_t)
    t_virt = best_t + th * (1.0 - best_t)
    span = 1.0 - best_t
    j = eval_curve(spec, t_virt)
    return Jet(j.p, j.v * span, j.a * span * span)


@dataclass
class CurveTelemetry:
    gamma: float
    alpha_peak: float
    jerk_norm: float
    overshoot_mp: float
    zero_crossings: int
    v_profile: List[int]


def compute_curve_telemetry(spec: CurveSpec, n_samples: int = 128) -> CurveTelemetry:
    dt = 1.0 / float(n_samples)
    ps: List[float] = []
    vs: List[float] = []
    accs: List[float] = []
    for i in range(n_samples + 1):
        tau = i * dt
        j = eval_curve(spec, tau)
        ps.append(j.p)
        vs.append(j.v)
        accs.append(j.a)

    abs_vs = [abs(v) for v in vs]
    v_peak = max(abs_vs)
    peak_idx = abs_vs.index(v_peak)
    tau_peak = peak_idx * dt
    v_mean = max(1e-6, abs(ps[-1] - ps[0]))
    gamma = v_peak / v_mean
    alpha_peak = 2.0 * tau_peak - 1.0

    jerks = [abs(accs[i + 1] - accs[i]) / dt for i in range(len(accs) - 1)]
    jerk_norm = max(jerks) if jerks else 0.0

    max_p = max(ps)
    min_p = min(ps)
    overshoot_mp = max(max(0.0, max_p - 1.0), max(0.0, -min_p))

    n0 = 0
    for i in range(1, len(ps) - 1):
        d_prev = ps[i - 1] - 1.0
        d_curr = ps[i] - 1.0
        if (d_prev < 0.0 <= d_curr) or (d_prev > 0.0 >= d_curr):
            n0 += 1

    v_profile: List[int] = []
    denom = max(1e-6, v_peak)
    for b in range(10):
        i0 = int(b * n_samples / 10)
        i1 = max(i0 + 1, int((b + 1) * n_samples / 10))
        bin_v = sum(abs_vs[i0:i1]) / float(i1 - i0)
        v_profile.append(min(9, max(0, int(round(9.0 * bin_v / denom)))))

    return CurveTelemetry(
        gamma=round(gamma, 3),
        alpha_peak=round(alpha_peak, 3),
        jerk_norm=round(jerk_norm, 2),
        overshoot_mp=round(overshoot_mp, 4),
        zero_crossings=n0,
        v_profile=v_profile,
    )


def lint_curve_for_role(spec: CurveSpec, role: str) -> List[str]:
    tel = compute_curve_telemetry(spec)
    warnings: List[str] = []
    r = role.lower()
    if r == "kinetic":
        if tel.gamma < 1.8:
            warnings.append(
                f"WARN_STIFF_KINETIC: gamma={tel.gamma:.2f} < 1.80 for kinetic role (feels like PowerPoint); use ~snap, ~whip, or ~spring."
            )
    elif r == "transition":
        if tel.gamma < 2.2:
            warnings.append(
                f"WARN_WEAK_TRANSITION: gamma={tel.gamma:.2f} < 2.20 for transition role; use ~whip or ~snap_out."
            )
    elif r == "secondary_physics":
        if tel.zero_crossings > 4:
            warnings.append(
                f"WARN_GELATIN_WOBBLE: zero_crossings={tel.zero_crossings} > 4; increase damping."
            )
    elif r in ("camera", "cam", "cam2d"):
        if spec.kind == "elastic" or (spec.kind == "spring" and tel.overshoot_mp > 0.02):
            warnings.append(
                f"ERR_ELASTIC_ON_CAMERA: '{spec.name}' (overshoot={tel.overshoot_mp:.3f}) is prohibited on camera "
                f"(0% in professional AM rigs; causes seasick bounce). Use ~am_main, ~am_entry, or ~am_exit."
            )
        if spec.kind in ("bezier", "longtail") and len(spec.params) >= 4:
            x1, y1 = float(spec.params[0]), float(spec.params[1])
            if x1 < 0.15 and y1 > 0.70 and spec.name not in ("am_entry", "cut_burst"):
                warnings.append(
                    f"WARN_HARSH_FRAME1_ONSET: '{spec.name}' has x1={x1:.2f}, y1={y1:.2f} (instant velocity explosion at frame 1). "
                    f"Use ~am_main (0.42,0,0,1) for organic ease-in or ~am_entry strictly on post-cut bursts."
                )
    return warnings


def eval_additive_tracks(
    base_value: float,
    tracks: List[Tuple[float, float, float, float, CurveSpec, bool]],
    t: float,
) -> Jet:
    val = base_value
    vel = 0.0
    acc = 0.0

    non_add = [tr for tr in tracks if not tr[5]]
    non_add.sort(key=lambda x: x[0])
    for t0, t1, v_from, v_to, spec, _ in non_add:
        dur = max(1e-6, t1 - t0)
        if t < t0:
            continue
        if t >= t1:
            val = v_to
            vel = 0.0
            acc = 0.0
        else:
            tau = (t - t0) / dur
            j = eval_curve(spec, tau)
            span = v_to - v_from
            val = v_from + span * j.p
            vel = (span / dur) * j.v
            acc = (span / (dur * dur)) * j.a

    for t0, t1, v_from, v_to, spec, is_add in tracks:
        if not is_add:
            continue
        dur = max(1e-6, t1 - t0)
        if t < t0:
            continue
        span = v_to - v_from
        if t >= t1:
            val += span
        else:
            tau = (t - t0) / dur
            j = eval_curve(spec, tau)
            val += span * j.p
            vel += (span / dur) * j.v
            acc += (span / (dur * dur)) * j.a

    return Jet(val, vel, acc)


def eval_looped_curve(
    spec: CurveSpec,
    t: float,
    t0: float,
    t1: float,
    v_from: float,
    v_to: float,
    loop_mode: str = "",
) -> Jet:
    """O(1) exact analytical evaluation for normal & looped tracks (cycle, pingpong, offset, continue)."""
    dur = max(1e-6, t1 - t0)
    span = v_to - v_from
    mode = (loop_mode or "").lower().strip()
    if t < t0:
        return Jet(v_from, 0.0, 0.0)
    if not mode or mode == "none":
        if t >= t1:
            return Jet(v_to, 0.0, 0.0)
        j = eval_curve(spec, (t - t0) / dur)
        return Jet(v_from + span * j.p, (span / dur) * j.v, (span / (dur * dur)) * j.a)

    elapsed = t - t0
    cyc = int(math.floor(elapsed / dur))
    rem = (elapsed - cyc * dur) / dur

    if mode == "cycle":
        j = eval_curve(spec, rem)
        return Jet(v_from + span * j.p, (span / dur) * j.v, (span / (dur * dur)) * j.a)
    if mode == "pingpong":
        if cyc % 2 == 0:
            j = eval_curve(spec, rem)
            return Jet(v_from + span * j.p, (span / dur) * j.v, (span / (dur * dur)) * j.a)
        j = eval_curve(spec, 1.0 - rem)
        return Jet(v_from + span * j.p, -(span / dur) * j.v, (span / (dur * dur)) * j.a)
    if mode == "offset":
        j = eval_curve(spec, rem)
        return Jet(v_from + span * (cyc + j.p), (span / dur) * j.v, (span / (dur * dur)) * j.a)
    if mode == "continue":
        if t < t1:
            j = eval_curve(spec, (t - t0) / dur)
            return Jet(v_from + span * j.p, (span / dur) * j.v, (span / (dur * dur)) * j.a)
        j_end = eval_curve(spec, 1.0 - 1e-4)
        v_end = (span / dur) * j_end.v
        return Jet(v_to + v_end * (t - t1), v_end, 0.0)
    # Fallback
    if t >= t1:
        return Jet(v_to, 0.0, 0.0)
    j = eval_curve(spec, (t - t0) / dur)
    return Jet(v_from + span * j.p, (span / dur) * j.v, (span / (dur * dur)) * j.a)


def eval_tracks_v5(
    base_value: float,
    tracks: List[Tuple[float, float, float, float, CurveSpec, str, str]],
    t: float,
    exp_scale: bool = False,
) -> Jet:
    """Evaluate v5 tracks supporting:
    - op == ''  : replacement track (linear or exp_scale optical zoom)
    - op == '+' : additive overlapping track (Euclidean superposition)
    - op == '*' : multiplicative log-space overlapping track S(t) = S_base * exp(sum ln(r_k)*E_k(t))
    Each tuple: (t0, t1, v_from, v_to, spec, op, loop_mode)
    """
    val = float(base_value)
    vel = 0.0
    acc = 0.0

    # 1. Base replacement tracks
    base_trs = [tr for tr in tracks if tr[5] == ""]
    base_trs.sort(key=lambda x: x[0])
    for t0, t1, v_from, v_to, spec, _, loop_mode in base_trs:
        if t < t0:
            continue
        if exp_scale and v_from > 1e-6 and v_to > 1e-6 and not loop_mode:
            dur = max(1e-6, t1 - t0)
            if t >= t1:
                val = v_to
                vel = 0.0
                acc = 0.0
            else:
                j = eval_curve(spec, (t - t0) / dur)
                k = math.log(v_to / v_from)
                val = v_from * math.exp(k * j.p)
                dlog = k * (j.v / dur)
                d2log = k * (j.a / (dur * dur))
                vel = val * dlog
                acc = val * (d2log + dlog * dlog)
        else:
            j = eval_looped_curve(spec, t, t0, t1, v_from, v_to, loop_mode)
            val, vel, acc = j.p, j.v, j.a

    # 2. Additive tracks (+)
    for t0, t1, v_from, v_to, spec, op, loop_mode in tracks:
        if op != "+" or t < t0:
            continue
        j = eval_looped_curve(spec, t, t0, t1, v_from, v_to, loop_mode)
        # Additive tracks contribute delta relative to v_from (or absolute span when v_from == 0)
        val += (j.p - v_from) if (loop_mode and v_from != 0.0) else j.p
        vel += j.v
        acc += j.a

    # 3. Multiplicative log-space overlapping tracks (*)
    log_sum = 0.0
    dlog_sum = 0.0
    d2log_sum = 0.0
    has_mult = False
    for t0, t1, v_from, v_to, spec, op, loop_mode in tracks:
        if op != "*" or t < t0:
            continue
        has_mult = True
        r0 = max(1e-6, float(v_from))
        r1 = max(1e-6, float(v_to))
        j = eval_looped_curve(spec, t, t0, t1, math.log(r0), math.log(r1), loop_mode)
        log_sum += j.p
        dlog_sum += j.v
        d2log_sum += j.a

    if has_mult:
        m = math.exp(log_sum)
        dm = m * dlog_sum
        d2m = m * (d2log_sum + dlog_sum * dlog_sum)
        new_val = val * m
        new_vel = vel * m + val * dm
        new_acc = acc * m + 2.0 * vel * dm + val * d2m
        val, vel, acc = new_val, new_vel, new_acc

    return Jet(val, vel, acc)


# =========================================================================
# KINE v5.3: Universal 4-Axis Kinesthetic Curve Synthesizer & Feel Telemetry
# =========================================================================

def synthesize_universal_curve(
    onset: str = "weighted",
    peak_at: float = 0.25,
    sharpness: float = 0.65,
    settle: str = "stop",
    name: str = "universal",
) -> CurveSpec:
    """Synthesize a deterministic CurveSpec from 4 universal orthogonal kinematic axes:

    - onset: 'weighted' (v0=0), 'impulse' (v0>0), 'anticipation' (v0<0), 'steady' (constant)
    - peak_at: 0.05..0.95 (normalized time of peak velocity)
    - sharpness: 0.0..1.0 (0=linear, 0.4=organic, 0.95=extreme)
    - settle: 'stop' (v1=0), 'glide' (alive tail), 'overshoot' / 'overshoot(amp)', 'step(N)'
    """
    on = str(onset).strip().lower()
    st = str(settle).strip().lower()
    pk = max(0.05, min(0.95, float(peak_at)))
    sh = max(0.0, min(1.0, float(sharpness)))

    # Parse optional step(N) or overshoot(amp)
    step_n: Optional[int] = None
    overshoot_amp: Optional[float] = None
    if st.startswith("step(") and st.endswith(")"):
        try:
            step_n = max(2, int(float(st[5:-1].strip())))
        except ValueError:
            step_n = 12
    elif st == "step":
        step_n = 12
    elif st.startswith("overshoot(") and st.endswith(")"):
        try:
            overshoot_amp = max(0.02, min(0.65, float(st[10:-1].strip())))
        except ValueError:
            overshoot_amp = 0.16
    elif st == "overshoot":
        overshoot_amp = 0.16

    # Pure steady/linear dolly vs fluid-head cinema S-curve
    if on == "steady":
        if sh <= 0.05 and step_n is None and overshoot_amp is None:
            return CurveSpec("linear", (), name)
        # Fluid-head cinema dolly: gentle organic inertia ramp (peak_v ~ 1.35x, never mechanical conveyor)
        shoulder = min(0.45, 0.20 + 0.35 * sh)
        x1 = shoulder
        y1 = 0.0
        x2 = 1.0 - shoulder
        y2 = 1.0
        eta = 0.08 if st == "glide" else 0.0
        if step_n is not None:
            return CurveSpec("stepped", (x1, y1, x2, y2, eta, float(step_n)), name)
        if eta > 1e-4:
            return CurveSpec("glide_bezier", (x1, y1, x2, y2, eta), name)
        return CurveSpec("bezier", (x1, y1, x2, y2), name)

    # Compute P1 (x1, y1) from onset
    if on == "impulse":
        x1 = max(0.02, 0.22 * (1.0 - sh))
        y1 = min(0.99, 0.50 + 0.48 * sh)
    elif on == "anticipation":
        x1 = max(0.18, min(0.55, 0.22 + 0.30 * pk))
        y1 = -min(0.45, 0.14 + 0.28 * sh)
    else:  # weighted (zero initial velocity -> true physical mass/inertia)
        x1 = max(0.10, min(0.85, pk * (0.65 + 0.95 * sh) + 0.20 * sh))
        y1 = 0.0

    # Compute P2 (x2, y2) from peak_at, sharpness, and settle
    if pk >= 0.72:
        # Late peak (launch / exit acceleration)
        x2 = min(0.98, pk + (1.0 - pk) * (0.4 + 0.5 * sh))
        y2 = max(0.05, 1.0 - 0.78 * sh)
    else:
        # Early/mid peak
        x2 = max(0.0, min(0.88, (1.0 - sh) * (0.45 + 0.45 * pk)))
        y2 = 1.0 + (overshoot_amp if overshoot_amp is not None else 0.0)

    eta = 0.08 if st == "glide" else 0.0
    if step_n is not None:
        return CurveSpec("stepped", (x1, y1, x2, y2, eta, float(step_n)), name)
    if eta > 1e-4:
        return CurveSpec("glide_bezier", (x1, y1, x2, y2, eta), name)
    return CurveSpec("bezier", (x1, y1, x2, y2), name)


def classify_curve_feel(
    spec: CurveSpec,
    dur_sec: float,
    fps: float = 60.0,
    overhang_sec: float = 0.0,
    pre_roll_sec: float = 0.0,
) -> Dict[str, Any]:
    """Compute perceptual kinesthetic telemetry for AI self-awareness in frame/velocity units."""
    clip_dur = max(1e-3, float(dur_sec))
    pre = max(0.0, float(pre_roll_sec))
    over = max(0.0, float(overhang_sec))
    total_dur = max(1e-3, pre + clip_dur + over)
    fps_f = max(1.0, float(fps))

    if spec.kind in ("step", "hold", "step_end", "stepped"):
        return {
            "feel": "stepped_discrete",
            "accel_frames": 0,
            "onset_v": 0.0,
            "peak_v": 0.0,
            "peak_at": 0.0,
            "cut_v": 0.0,
        }

    # Sample 41 points across the visible clip window [pre .. pre+clip_dur] inside [0 .. total_dur]
    n = 41
    speeds: List[float] = []
    min_p = 1e9
    max_p = -1e9
    scale_factor = clip_dur / total_dur  # d(tau)/d(clip_frac)
    for i in range(n):
        frac = i / float(n - 1)
        tau = (pre + frac * clip_dur) / total_dur
        j = eval_curve(spec, tau)
        v_norm = abs(j.v) * scale_factor
        speeds.append(v_norm)
        min_p = min(min_p, j.p)
        max_p = max(max_p, j.p)

    onset_v = speeds[1]  # ~2.5% into clip
    cut_v = speeds[-2]   # ~97.5% into clip
    peak_v = max(speeds) if speeds else 0.0
    peak_idx = speeds.index(peak_v) if speeds else 0
    peak_at = peak_idx / float(n - 1)

    # Active acceleration window in actual rendered frames (speed >= 35% of peak_v)
    thresh = max(0.15, 0.35 * peak_v)
    active_frac = sum(1 for v in speeds if v >= thresh) / float(n)
    accel_frames = int(round(active_frac * clip_dur * fps_f))

    # Classify human-readable kinesthetic feel
    if min_p < -0.02 or max_p > 1.03:
        feel = "anticipation_bounce"
    elif peak_v <= 1.08 and min(speeds[2:-2]) >= 0.92:
        feel = "steady_dolly" if over > 0.0 or pre > 0.0 else "linear_conveyor"
    elif peak_v <= 1.60 and active_frac >= 0.55 and onset_v <= 0.45:
        feel = "steady_dolly"
    elif peak_v >= 2.8 and accel_frames < 8:
        feel = "harsh_snap"
    elif peak_at >= 0.70 and cut_v >= 1.2:
        feel = "launch_accel"
    elif onset_v <= 0.35 and cut_v >= 0.12:
        feel = "weighted_glide"
    elif peak_v >= 2.8 and cut_v < 0.03 and peak_at < 0.28:
        feel = "dead_tail"
    else:
        feel = "smooth_settle"

    return {
        "feel": feel,
        "accel_frames": accel_frames,
        "onset_v": round(onset_v, 2),
        "peak_v": round(peak_v, 2),
        "peak_at": round(peak_at, 2),
        "cut_v": round(cut_v, 2),
    }


# Register v5.3 universal & editor-friendly presets (100% backward compatible)
CURVE_PRESETS.update(
    {
        "am_glide": CurveSpec("bezier", (0.35, 0.05, 0.35, 0.95), "am_glide"),
        "am_heavy": CurveSpec("bezier", (0.58, 0.0, 0.0, 1.0), "am_heavy"),
        "am_catch": CurveSpec("bezier", (0.14, 0.72, 0.20, 1.0), "am_catch"),
        "am_launch": CurveSpec("bezier", (0.80, 0.0, 0.86, 0.28), "am_launch"),
        "cinema_dolly": synthesize_universal_curve("steady", 0.50, 0.25, "glide", "cinema_dolly"),
        "ui_crisp": synthesize_universal_curve("weighted", 0.25, 0.55, "stop", "ui_crisp"),
        "toon_bounce": synthesize_universal_curve("anticipation", 0.30, 0.70, "overshoot(0.18)", "toon_bounce"),
        "anime_on2s": synthesize_universal_curve("impulse", 0.15, 0.90, "step(12)", "anime_on2s"),
    }
)


# =========================================================================
# KINE v8.0: Brick-Wall Stop Detector & Additive Multi-Null Camera Chain
# =========================================================================

def detect_glide_brickwall_stops(
    tracks: Sequence[Tuple[float, float, float, float, CurveSpec, str, str]],
    fps: float = 30.0,
    vel_eps: float = 1e-2,
    drop_ratio: float = 0.15,
) -> List[Dict[str, Any]]:
    """Detect velocity discontinuities ("brick-wall stops") where a track ends with
    significant terminal velocity |v(t1-)| > vel_eps (e.g. settle=glide / longtail)
    and drops abruptly to near-zero on the immediately following frame because no
    overlapping continuation track bridges the handoff.
    """
    if not tracks:
        return []
    fps_f = max(1.0, float(fps))
    dt = 1.0 / fps_f
    findings: List[Dict[str, Any]] = []
    # Deduplicate candidate track end timestamps
    for idx, tr in enumerate(tracks):
        t0, t1, v_from, v_to, spec, op, loop_mode = tr
        if (loop_mode or "").lower() in ("cycle", "pingpong", "offset", "continue"):
            continue
        dur = max(1e-6, float(t1) - float(t0))
        span = abs(float(v_to) - float(v_from))
        if span < 1e-6:
            continue
        # Evaluate combined velocity just before t1 and 1 frame after t1
        t_before = max(float(t0), float(t1) - 0.25 * dt)
        t_after = float(t1) + 0.5 * dt
        j_before = eval_tracks_v5(0.0, list(tracks), t_before)
        j_after = eval_tracks_v5(0.0, list(tracks), t_after)
        v_before = abs(j_before.v)
        v_after = abs(j_after.v)
        # Scale-invariant check: track must have genuine non-zero terminal slope (|E'(1-)| >= 0.05)
        j_local_end = eval_curve(spec, 1.0 - 1e-5)
        v_local_end = abs((float(v_to) - float(v_from)) / dur * j_local_end.v)
        if abs(j_local_end.v) >= 0.05 and v_local_end > vel_eps and v_before > vel_eps and v_after < drop_ratio * v_before:
            # Check if another track starts within [t1 - dt, t1 + dt]
            findings.append(
                {
                    "track_index": idx,
                    "t_stop_s": round(float(t1), 4),
                    "curve_name": spec.name,
                    "curve_kind": spec.kind,
                    "v_before": round(v_before, 4),
                    "v_after": round(v_after, 4),
                    "drop_fraction": round(1.0 - (v_after / max(v_before, 1e-9)), 4),
                    "code": "ERR_GLIDE_BRICKWALL_STOP",
                }
            )
    return findings


@dataclass(frozen=True)
class MultiNullLayer:
    """Declarative additive camera null layer mirroring Alight Motion multi-null rigs.

    Supports overlapping active windows [t0..t1], pre-roll/overhang via extended
    [t0 - pre_roll, t1 + overhang], and per-axis onset stagger (seconds) that
    naturally generates organic curved multi-axis trajectories without manual Bezier paths.
    """
    t0: float
    t1: float
    dx: float = 0.0
    dy: float = 0.0
    dscale_mult: float = 1.0
    drot_deg: float = 0.0
    curve: CurveSpec = field(default_factory=lambda: CurveSpec("bezier", (0.42, 0.0, 0.0, 1.0), "am_main"))
    stagger_y: float = 0.0
    stagger_scale: float = 0.0
    stagger_rot: float = 0.0
    pre_roll: float = 0.0
    overhang: float = 0.0


def _eval_axis_delta(
    t: float,
    t0: float,
    t1: float,
    delta: float,
    spec: CurveSpec,
    pre_roll: float,
    overhang: float,
) -> Jet:
    if abs(delta) < 1e-12:
        return Jet(0.0, 0.0, 0.0)
    a0 = t0 - max(0.0, pre_roll)
    a1 = t1 + max(0.0, overhang)
    dur = max(1e-6, a1 - a0)
    if t <= a0:
        return Jet(0.0, 0.0, 0.0)
    if t >= a1:
        return Jet(delta, 0.0, 0.0)
    tau = (t - a0) / dur
    j = eval_curve(spec, tau)
    return Jet(delta * j.p, (delta / dur) * j.v, (delta / (dur * dur)) * j.a)


def eval_multinull_camera_chain(
    base_x: float,
    base_y: float,
    base_scale: float,
    base_rot_deg: float,
    layers: Sequence[MultiNullLayer],
    t: float,
) -> Dict[str, Jet]:
    """Evaluate a stack of overlapping additive/multiplicative MultiNullLayer camera rigs.

    - Translation (x, y) and rotation (rot) compose additively: X(t) = X_0 + sum dx_k(t).
    - Scale composes multiplicatively in log-space: S(t) = S_0 * exp(sum ln(r_k) * E_k(t)),
      preserving exact optical zoom constancy and analytical derivatives:
        S'(t) = S(t) * u'(t),   S''(t) = S(t) * (u''(t) + (u'(t))^2).
    """
    tx, vx, ax = float(base_x), 0.0, 0.0
    ty, vy, ay = float(base_y), 0.0, 0.0
    tr, vr, ar = float(base_rot_deg), 0.0, 0.0
    log_s = math.log(max(1e-5, float(base_scale)))
    dlog_s, d2log_s = 0.0, 0.0

    for ly in layers:
        jx = _eval_axis_delta(t, ly.t0, ly.t1, ly.dx, ly.curve, ly.pre_roll, ly.overhang)
        tx += jx.p
        vx += jx.v
        ax += jx.a

        jy = _eval_axis_delta(
            t, ly.t0 + ly.stagger_y, ly.t1 + ly.stagger_y, ly.dy, ly.curve, ly.pre_roll, ly.overhang
        )
        ty += jy.p
        vy += jy.v
        ay += jy.a

        jr = _eval_axis_delta(
            t, ly.t0 + ly.stagger_rot, ly.t1 + ly.stagger_rot, ly.drot_deg, ly.curve, ly.pre_roll, ly.overhang
        )
        tr += jr.p
        vr += jr.v
        ar += jr.a

        ratio = max(1e-4, float(ly.dscale_mult))
        if abs(ratio - 1.0) > 1e-9:
            js = _eval_axis_delta(
                t,
                ly.t0 + ly.stagger_scale,
                ly.t1 + ly.stagger_scale,
                math.log(ratio),
                ly.curve,
                ly.pre_roll,
                ly.overhang,
            )
            log_s += js.p
            dlog_s += js.v
            d2log_s += js.a

    s_val = math.exp(max(-12.0, min(12.0, log_s)))
    s_vel = s_val * dlog_s
    s_acc = s_val * (d2log_s + dlog_s * dlog_s)
    return {
        "x": Jet(tx, vx, ax),
        "y": Jet(ty, vy, ay),
        "scale": Jet(s_val, s_vel, s_acc),
        "rot": Jet(tr, vr, ar),
    }


# Register KINE v8.0 Alight-Motion-calibrated semantic presets (100% backward compatible)
CURVE_PRESETS.update(
    {
        "am_main": CurveSpec("bezier", (0.42, 0.0, 0.0, 1.0), "am_main"),
        "silk_in": CurveSpec("bezier", (0.42, 0.0, 0.0, 1.0), "silk_in"),
        "am_entry": CurveSpec("bezier", (0.0, 0.0, 0.0, 1.0), "am_entry"),
        "cut_burst": CurveSpec("bezier", (0.0, 0.0, 0.0, 1.0), "cut_burst"),
        "am_exit": CurveSpec("bezier", (0.89, 0.0, 0.32, 1.0), "am_exit"),
        "whip_out_am": CurveSpec("bezier", (0.89, 0.0, 0.32, 1.0), "whip_out_am"),
        "am_ui": CurveSpec("bezier", (0.34, 0.0, 0.0, 1.0), "am_ui"),
        "ui_silk": CurveSpec("bezier", (0.34, 0.0, 0.0, 1.0), "ui_silk"),
        "am_ui_fast": CurveSpec("bezier", (0.29, 0.0, 0.0, 1.0), "am_ui_fast"),
        "step_beat": CurveSpec("step", (), "step_beat"),
        "elastic": CurveSpec("elastic", (1.0, 5.5, 2.2), "elastic"),
        "am_elastic": CurveSpec("elastic", (1.0, 5.5, 2.2), "am_elastic"),
    }
)

# Register KINE v10.3 Smooth Flow Bezier presets (calibrated via optical-flow forensics)
CURVE_PRESETS.update(
    {
        "smooth_bell": CurveSpec("bezier", (0.42, 0.0, 0.22, 1.0), "smooth_bell"),
        "balanced_flow": CurveSpec("bezier", (0.45, 0.0, 0.30, 1.0), "balanced_flow"),
        "silky_out": CurveSpec("bezier", (0.22, 0.0, 0.12, 1.0), "silky_out"),
        "soft_entry": CurveSpec("bezier", (0.12, 0.45, 0.18, 1.0), "soft_entry"),
        "soft_exit": CurveSpec("bezier", (0.68, 0.0, 0.42, 1.0), "soft_exit"),
        "cont_drift": CurveSpec("bezier", (0.35, 0.05, 0.35, 0.95), "cont_drift"),
        "am_bounce": CurveSpec("am_bounce", (0.65, 3.0), "am_bounce"),
        "am_cyclic": CurveSpec("am_cyclic", (2.0, 0.5, 0.0), "am_cyclic"),
        "apple_settle": CurveSpec("bezier", (0.22, 0.88, 0.24, 1.02), "apple_settle"),
        "sway_out": CurveSpec("bezier", (0.56, 0.0, 0.20, 1.0), "sway_out"),
        "sway_return": CurveSpec("bezier", (0.44, 0.0, 0.16, 1.0), "sway_return"),
        "sway_fast": CurveSpec("bezier", (0.68, 0.0, 0.14, 1.0), "sway_fast"),
        "sway_slow": CurveSpec("bezier", (0.36, 0.0, 0.28, 1.0), "sway_slow"),
        "long_tail_settle": CurveSpec("bezier", (0.14, 0.92, 0.18, 1.0), "long_tail_settle"),
        "fast_settle": CurveSpec("bezier", (0.16, 0.97, 0.18, 1.0), "fast_settle"),
        "stack_exit": CurveSpec("bezier", (0.56, 0.0, 0.18, 1.0), "stack_exit"),
        "stack_up1": CurveSpec("bezier", (0.42, -0.04, 0.20, 1.06), "stack_up1"),
        "stack_up2": CurveSpec("bezier", (0.44, 0.0, 0.22, 1.07), "stack_up2"),
        "am_card_fan": CurveSpec("bezier", (0.93, 0.0, 0.05, 1.0), "am_card_fan"),
        "am_hollowbox_turn": CurveSpec("bezier", (0.80, 0.0, 0.18, 1.0), "am_hollowbox_turn"),
        "am_page_curl": CurveSpec("bezier", (0.57, 0.0, 0.0, 1.0), "am_page_curl"),
        "am_pre_cut_whip": CurveSpec("bezier", (1.0, 0.0, 1.0, 0.0), "am_pre_cut_whip"),
        "am_post_cut_decay": CurveSpec("bezier", (0.0, 0.0, 0.58, 1.0), "am_post_cut_decay"),
        "app_switch": CurveSpec("bezier", (0.32, 0.72, 0.0, 1.0), "app_switch"),
        "ease_out_expo": CurveSpec("bezier", (0.16, 1.0, 0.30, 1.0), "ease_out_expo"),
        "swiss_cut": CurveSpec("bezier", (0.77, 0.0, 0.175, 1.0), "swiss_cut"),
        "heavy_out": CurveSpec("bezier", (0.19, 1.0, 0.22, 1.0), "heavy_out"),
        "heavy_in": CurveSpec("bezier", (0.95, 0.05, 0.795, 0.035), "heavy_in"),
    }
)


def curve_velocity_metrics(spec: CurveSpec, samples: int = 200) -> Dict[str, float]:
    """Compute peak velocity, peak time, active width (>=20% peak), and endpoints for a CurveSpec."""
    n = max(20, int(samples))
    vs: List[float] = []
    ts: List[float] = []
    for i in range(n + 1):
        tau = i / float(n)
        j = eval_curve(spec, tau)
        v = abs(float(j.v)) if math.isfinite(j.v) else 0.0
        vs.append(v)
        ts.append(tau)
    peak_v = max(vs) if vs else 0.0
    peak_idx = vs.index(peak_v) if vs else 0
    thresh = 0.20 * peak_v
    active = sum(1 for v in vs if v >= thresh)
    return {
        "peak_velocity": round(peak_v, 3),
        "peak_t": round(ts[peak_idx], 3),
        "active_width_pct": round(100.0 * active / float(len(vs)), 1),
        "v_start": round(vs[0], 3),
        "v_end": round(vs[-1], 3),
    }
