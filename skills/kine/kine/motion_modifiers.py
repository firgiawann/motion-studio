"""KINE Engine v9.0 — AbsentMotion-Ported Procedural Move/Transform & Phase Integrator.

Exact mathematical ports of AbsentMotion v5.6.5 (`shared/cpp/motion.cpp`):
- Simpson's Rule exact phase-continuous integration (`simpson_phase_integral`) so
  animating `frequency`, `speed`, or `rpm` never causes phase-jumps or backwards motion.
- 3D Simplex Noise (`simplex_noise_3d`) for deterministic organic motion (`autoshake`,
  `randomdisplace`).
- Full Move/Transform procedural modifiers:
  `oscillate` (angle / Z-depth / circular orbit), `swing`, `autoshake` (with `zshake`),
  `randomdisplace`, `randomjitter` (with `zjitter`), `pulsesize`, `spin`,
  `scaleassist` (X, Y, both, inverse XY volume-preserving), `timequant`, and
  `eval_beat_envelope` (synced to `kine/audio.py` 240Hz beat grid or BPM).

Zero external dependencies beyond Python stdlib + NumPy. 100% deterministic & NaN-safe.
"""
from __future__ import annotations

import math
from typing import Callable, Dict, List, Optional, Sequence, Tuple

TAU = 2.0 * math.pi


def _fin(val: float, fallback: float = 0.0) -> float:
    try:
        v = float(val)
        return v if math.isfinite(v) else fallback
    except (TypeError, ValueError):
        return fallback


def _mix64(x: int) -> int:
    """SplitMix64 deterministic hash matching AbsentMotion `motion.cpp::Mix`."""
    z = (x & 0xFFFFFFFFFFFFFFFF) + 0x9E3779B97F4A7C15
    z &= 0xFFFFFFFFFFFFFFFF
    z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & 0xFFFFFFFFFFFFFFFF
    z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & 0xFFFFFFFFFFFFFFFF
    return (z ^ (z >> 31)) & 0xFFFFFFFFFFFFFFFF


def _unit_hash(seed: int, k: int) -> float:
    """Deterministic uniform [0, 1) value for integer index `k`."""
    h = _mix64((seed & 0xFFFFFFFFFFFFFFFF) ^ _mix64(k & 0xFFFFFFFFFFFFFFFF))
    return (h >> 11) * (1.0 / 9007199254740992.0)


def _wave(cycles: float, wave_type: str = "sine") -> float:
    """Evaluate periodic wave in [-1, 1]: `sine` or `triangle`."""
    c = _fin(cycles, 0.0)
    if str(wave_type).lower() in ("triangle", "tri", "1"):
        frac = (c - math.floor(c))
        if frac < 0.25:
            return 4.0 * frac
        if frac < 0.75:
            return 2.0 - 4.0 * frac
        return 4.0 * frac - 4.0
    return math.sin(TAU * c)


def simpson_phase_integral(
    rate_fn: Callable[[float], float],
    t_end: float,
    breakpoints: Optional[Sequence[float]] = None,
    subdivisions: int = 8,
) -> float:
    """Exact composite Simpson's rule phase integral `int_0^{t_end} rate_fn(s) ds`.

    Ported from AbsentMotion `motion.cpp::Integral()`: splits integration intervals
    at every keyframe breakpoint so piecewise-smooth animated `frequency`, `speed`,
    or `rpm` tracks produce 100% phase-continuous motion with zero phase-jump.
    """
    t = _fin(t_end, 0.0)
    if abs(t) < 1e-12:
        return 0.0
    sign = 1.0 if t >= 0.0 else -1.0
    t_abs = abs(t)
    marks: List[float] = [0.0, t_abs]
    if breakpoints:
        for bp in breakpoints:
            b = _fin(bp, -1.0)
            if 0.0 < b < t_abs:
                marks.append(b)
    marks.sort()
    # Deduplicate close marks
    uniq: List[float] = [marks[0]]
    for m in marks[1:]:
        if m - uniq[-1] > 1e-9:
            uniq.append(m)

    n = max(2, int(subdivisions))
    if n % 2 != 0:
        n += 1

    total = 0.0
    eps_in = max(1e-9, t_abs * 1e-6)
    for i in range(len(uniq) - 1):
        a0 = uniq[i]
        b0 = uniq[i + 1]
        span = b0 - a0
        if span <= 1e-12:
            continue
        h = span / n
        inset = min(eps_in, h * 0.25)
        fa = _fin(rate_fn(sign * (a0 + inset)), 0.0)
        fb = _fin(rate_fn(sign * (b0 - inset)), 0.0)
        part = fa + fb
        for k in range(1, n):
            w = 4.0 if (k % 2 == 1) else 2.0
            part += w * _fin(rate_fn(sign * (a0 + k * h)), 0.0)
        total += part * (h / 3.0)
    return sign * total


# --- Exact 3D Simplex Noise (Gustavson / AbsentMotion `motion.cpp::Simplex3`) ---
_GRAD3: Tuple[Tuple[int, int, int], ...] = (
    (1, 1, 0), (-1, 1, 0), (1, -1, 0), (-1, -1, 0),
    (1, 0, 1), (-1, 0, 1), (1, 0, -1), (-1, 0, -1),
    (0, 1, 1), (0, -1, 1), (0, 1, -1), (0, -1, -1),
)
_PERM_BASE: Tuple[int, ...] = (
    151, 160, 137, 91, 90, 15, 131, 13, 201, 95, 96, 53, 194, 233, 7, 225,
    140, 36, 103, 30, 69, 142, 8, 99, 37, 240, 21, 10, 23, 190, 6, 148,
    247, 120, 234, 75, 0, 26, 197, 62, 94, 252, 219, 203, 117, 35, 11, 32,
    57, 177, 33, 88, 237, 149, 56, 87, 174, 20, 125, 136, 171, 168, 68, 175,
    74, 165, 71, 134, 139, 48, 27, 166, 77, 146, 158, 231, 83, 111, 229, 122,
    60, 211, 133, 230, 220, 105, 92, 41, 55, 46, 245, 40, 244, 102, 143, 54,
    65, 25, 63, 161, 1, 216, 80, 73, 209, 76, 132, 187, 208, 89, 18, 169,
    200, 196, 135, 130, 116, 188, 159, 86, 164, 100, 109, 198, 173, 186, 3, 64,
    52, 217, 226, 250, 124, 123, 5, 202, 38, 147, 118, 126, 255, 82, 85, 212,
    207, 206, 59, 227, 47, 16, 58, 17, 182, 189, 28, 42, 223, 183, 170, 213,
    119, 248, 152, 2, 44, 154, 163, 70, 221, 153, 101, 155, 167, 43, 172, 9,
    129, 22, 39, 253, 19, 98, 108, 110, 79, 113, 224, 232, 178, 185, 112, 104,
    218, 246, 97, 228, 251, 34, 242, 193, 238, 210, 144, 12, 191, 179, 162, 241,
    81, 51, 145, 235, 249, 14, 239, 107, 49, 192, 214, 31, 181, 199, 106, 157,
    184, 84, 204, 176, 115, 121, 50, 45, 127, 4, 150, 254, 138, 236, 205, 93,
    222, 114, 67, 29, 24, 72, 243, 141, 128, 195, 78, 66, 215, 61, 156, 180,
)
_PERM: Tuple[int, ...] = _PERM_BASE + _PERM_BASE
_PERM12: Tuple[int, ...] = tuple(p % 12 for p in _PERM)
_F3 = 1.0 / 3.0
_G3 = 1.0 / 6.0


def simplex_noise_3d(x: float, y: float, z: float) -> float:
    """Deterministic 3D Simplex Noise in [-1, 1] matching AbsentMotion `Simplex3`."""
    xin = _fin(x, 0.0)
    yin = _fin(y, 0.0)
    zin = _fin(z, 0.0)
    s = (xin + yin + zin) * _F3
    i = math.floor(xin + s)
    j = math.floor(yin + s)
    k = math.floor(zin + s)
    t = (i + j + k) * _G3
    x0 = xin - (i - t)
    y0 = yin - (j - t)
    z0 = zin - (k - t)

    if x0 >= y0:
        if y0 >= z0:
            i1, j1, k1, i2, j2, k2 = 1, 0, 0, 1, 1, 0
        elif x0 >= z0:
            i1, j1, k1, i2, j2, k2 = 1, 0, 0, 1, 0, 1
        else:
            i1, j1, k1, i2, j2, k2 = 0, 0, 1, 1, 0, 1
    else:
        if y0 < z0:
            i1, j1, k1, i2, j2, k2 = 0, 0, 1, 0, 1, 1
        elif x0 < z0:
            i1, j1, k1, i2, j2, k2 = 0, 1, 0, 0, 1, 1
        else:
            i1, j1, k1, i2, j2, k2 = 0, 1, 0, 1, 1, 0

    x1, y1, z1 = x0 - i1 + _G3, y0 - j1 + _G3, z0 - k1 + _G3
    x2, y2, z2 = x0 - i2 + 2.0 * _G3, y0 - j2 + 2.0 * _G3, z0 - k2 + 2.0 * _G3
    x3, y3, z3 = x0 - 1.0 + 3.0 * _G3, y0 - 1.0 + 3.0 * _G3, z0 - 1.0 + 3.0 * _G3

    ii, jj, kk = i & 255, j & 255, k & 255
    n = 0.0
    for cx, cy, cz, gi in (
        (x0, y0, z0, _PERM12[ii + _PERM[jj + _PERM[kk]]]),
        (x1, y1, z1, _PERM12[ii + i1 + _PERM[jj + j1 + _PERM[kk + k1]]]),
        (x2, y2, z2, _PERM12[ii + i2 + _PERM[jj + j2 + _PERM[kk + k2]]]),
        (x3, y3, z3, _PERM12[ii + 1 + _PERM[jj + 1 + _PERM[kk + 1]]]),
    ):
        t0 = 0.6 - cx * cx - cy * cy - cz * cz
        if t0 > 0.0:
            g = _GRAD3[gi]
            t2 = t0 * t0
            n += (t2 * t2) * (g[0] * cx + g[1] * cy + g[2] * cz)
    return max(-1.0, min(1.0, 32.0 * n))


# --- Procedural Move/Transform Evaluators ---

def eval_oscillate(
    t: float,
    direction: str = "angle",
    angle_deg: float = 0.0,
    frequency: float = 2.0,
    magnitude: float = 25.0,
    wave: str = "sine",
    phase: float = 0.0,
    freq_fn: Optional[Callable[[float], float]] = None,
    breakpoints: Optional[Sequence[float]] = None,
) -> Tuple[float, float, float]:
    """Evaluate AbsentMotion `oscillate` -> `(dx, dy, dz)`.

    Supports `direction`:
    - `'angle'` (linear back-and-forth along `angle_deg`)
    - `'depth'` / `'z'` (oscillate along Z depth)
    - `'orbit'` (circular 2D orbit of radius `magnitude`)
    """
    cycles = (
        simpson_phase_integral(freq_fn, t, breakpoints)
        if freq_fn is not None
        else _fin(frequency, 2.0) * _fin(t, 0.0)
    ) + _fin(phase, 0.0)
    mag = _fin(magnitude, 0.0)
    dmode = str(direction).lower()
    if dmode in ("depth", "z"):
        return 0.0, 0.0, _wave(cycles, wave) * mag
    if dmode == "orbit":
        a = TAU * cycles + math.radians(_fin(angle_deg, 0.0))
        return math.cos(a) * mag, math.sin(a) * mag, 0.0
    w = _wave(cycles, wave) * mag
    rad = math.radians(_fin(angle_deg, 0.0))
    return math.cos(rad) * w, math.sin(rad) * w, 0.0


def eval_swing(
    t: float,
    frequency: float = 1.0,
    angle1: float = -15.0,
    angle2: float = 15.0,
    phase: float = 0.0,
    wave: str = "sine",
    freq_fn: Optional[Callable[[float], float]] = None,
    breakpoints: Optional[Sequence[float]] = None,
) -> float:
    """Evaluate AbsentMotion `swing` -> rotation delta in degrees."""
    cycles = (
        simpson_phase_integral(freq_fn, t, breakpoints)
        if freq_fn is not None
        else _fin(frequency, 1.0) * _fin(t, 0.0)
    ) + _fin(phase, 0.0)
    u = 0.5 * (_wave(cycles, wave) + 1.0)
    a1 = _fin(angle1, -15.0)
    a2 = _fin(angle2, 15.0)
    return a1 + (a2 - a1) * u


def eval_autoshake(
    t: float,
    magnitude: float = 25.0,
    frequency: float = 4.0,
    evolution: float = 0.0,
    seed: float = 0.0,
    angle_deg: float = 0.0,
    slack: float = 0.0,
    zshake: float = 0.0,
    freq_fn: Optional[Callable[[float], float]] = None,
    breakpoints: Optional[Sequence[float]] = None,
) -> Tuple[float, float, float, float]:
    """Evaluate AbsentMotion `autoshake` -> `(dx, dy, dz, drot_deg)`.

    Uses phase-integrated 3D Simplex noise so animating `frequency` stays smooth,
    plus directional bias (`angle_deg` & `slack`) and optional `zshake`.
    """
    phase_t = (
        simpson_phase_integral(freq_fn, t, breakpoints)
        if freq_fn is not None
        else _fin(frequency, 4.0) * _fin(t, 0.0)
    )
    mag = _fin(magnitude, 0.0)
    evo = _fin(evolution, 0.0)
    sd = _fin(seed, 0.0) * 7.919 + 0.5
    nx = simplex_noise_3d(phase_t, sd, evo)
    ny = simplex_noise_3d(phase_t, sd + 101.37, evo + 13.7)
    nz = simplex_noise_3d(phase_t, sd + 202.74, evo + 27.4)
    nr = simplex_noise_3d(phase_t * 0.75, sd + 304.11, evo + 41.1)

    sl = max(0.0, min(1.0, _fin(slack, 0.0)))
    if sl > 1e-6:
        rad = math.radians(_fin(angle_deg, 0.0))
        ca, sa = math.cos(rad), math.sin(rad)
        # Blend isotropic shake with directional axis along angle_deg
        dx = ((1.0 - sl) * nx + sl * (nx * ca)) * mag
        dy = ((1.0 - sl) * ny + sl * (nx * sa)) * mag
    else:
        dx = nx * mag
        dy = ny * mag
    dz = nz * _fin(zshake, 0.0)
    drot = nr * min(12.0, abs(mag) * 0.08)
    return dx, dy, dz, drot


def eval_random_displace(
    t: float,
    magnitude: float = 40.0,
    speed: float = 1.0,
    evolution: float = 0.0,
    seed: float = 0.0,
    scatter: float = 0.5,
    speed_fn: Optional[Callable[[float], float]] = None,
    breakpoints: Optional[Sequence[float]] = None,
) -> Tuple[float, float]:
    """Evaluate AbsentMotion `randomdisplace` -> `(dx, dy)` smooth wandering."""
    p = (
        simpson_phase_integral(speed_fn, t, breakpoints)
        if speed_fn is not None
        else _fin(speed, 1.0) * _fin(t, 0.0)
    )
    mag = _fin(magnitude, 0.0)
    sc = max(0.1, _fin(scatter, 0.5))
    sd = _fin(seed, 0.0) * 7.919 + 0.5
    evo = _fin(evolution, 0.0)
    dx = simplex_noise_3d(p * sc, sd, evo) * mag
    dy = simplex_noise_3d(p * sc, sd + 101.37, evo + 19.3) * mag
    return dx, dy


def eval_random_jitter(
    t: float,
    angle_deg: float = 0.0,
    frequency: float = 12.0,
    magnitude: float = 20.0,
    seed: float = 0.0,
    slack: float = 0.0,
    zjitter: float = 0.0,
) -> Tuple[float, float, float]:
    """Evaluate AbsentMotion `randomjitter` -> discrete snappy jumps `(dx, dy, dz)`."""
    freq = max(0.0, _fin(frequency, 12.0))
    step_idx = int(math.floor(_fin(t, 0.0) * freq))
    s_int = int(round(_fin(seed, 0.0) * 1000.0)) + 17
    u0 = _unit_hash(s_int, step_idx * 3) * 2.0 - 1.0
    u1 = _unit_hash(s_int, step_idx * 3 + 1) * 2.0 - 1.0
    u2 = _unit_hash(s_int, step_idx * 3 + 2) * 2.0 - 1.0
    mag = _fin(magnitude, 0.0)
    sl = max(0.0, min(1.0, _fin(slack, 0.0)))
    rad = math.radians(_fin(angle_deg, 0.0))
    ca, sa = math.cos(rad), math.sin(rad)
    # Primary jitter along angle_deg, perpendicular jitter controlled by slack
    dx = (u0 * ca - u1 * sa * sl) * mag
    dy = (u0 * sa + u1 * ca * sl) * mag
    dz = u2 * _fin(zjitter, 0.0)
    return dx, dy, dz


def eval_pulse_size(
    t: float,
    frequency: float = 2.0,
    shrink: float = 0.9,
    grow: float = 1.1,
    phase: float = 0.0,
    wave: str = "sine",
    freq_fn: Optional[Callable[[float], float]] = None,
    breakpoints: Optional[Sequence[float]] = None,
) -> float:
    """Evaluate AbsentMotion `pulsesize` -> multiplicative scale factor."""
    cycles = (
        simpson_phase_integral(freq_fn, t, breakpoints)
        if freq_fn is not None
        else _fin(frequency, 2.0) * _fin(t, 0.0)
    ) + _fin(phase, 0.0)
    u = 0.5 * (_wave(cycles, wave) + 1.0)
    s_lo = max(0.01, _fin(shrink, 0.9))
    s_hi = max(0.01, _fin(grow, 1.1))
    return s_lo + (s_hi - s_lo) * u


def eval_spin(
    t: float,
    rpm: float = 30.0,
    rpm_fn: Optional[Callable[[float], float]] = None,
    breakpoints: Optional[Sequence[float]] = None,
) -> float:
    """Evaluate AbsentMotion `spin` -> continuous rotation delta in degrees."""
    if rpm_fn is not None:
        revs = simpson_phase_integral(lambda s: _fin(rpm_fn(s), 0.0) / 60.0, t, breakpoints)
        return revs * 360.0
    return (_fin(rpm, 0.0) / 60.0) * 360.0 * _fin(t, 0.0)


def eval_scale_assist(
    axis: str = "xy_inv",
    scale: float = 1.0,
    damp: float = 1.0,
) -> Tuple[float, float]:
    """Evaluate AbsentMotion `scaleassist` -> `(sx_mul, sy_mul)`.

    - `'x'`: scale X only
    - `'y'`: scale Y only
    - `'both'` / `'xy'`: uniform scale X & Y
    - `'xy_inv'` / `'volume'`: volume-preserving squash & stretch (`sx = s, sy = 1 / s^damp`)
    """
    s = max(0.05, min(20.0, _fin(scale, 1.0)))
    d = max(0.0, min(2.0, _fin(damp, 1.0)))
    mode = str(axis).lower()
    if mode == "x":
        return s, 1.0
    if mode == "y":
        return 1.0, s
    if mode in ("both", "xy"):
        return s, s
    # Volume-preserving inverse axis
    inv = s ** (-d)
    return s, max(0.05, min(20.0, inv))


def eval_time_quant(t: float, target_fps: float = 12.0) -> float:
    """Evaluate AbsentMotion `timequant` (posterize time / stop-motion)."""
    fps = _fin(target_fps, 0.0)
    if fps <= 0.0:
        return _fin(t, 0.0)
    return math.floor(_fin(t, 0.0) * fps) / fps


def eval_beat_envelope(
    t: float,
    beat_times: Optional[Sequence[float]] = None,
    bpm: float = 120.0,
    decay: float = 0.25,
    offset: float = 0.0,
) -> Tuple[float, int]:
    """Compute beat-reactive impulse envelope in [0, 1] and beat index.

    Uses explicit `beat_times` from `kine/audio.py::AudioFeatureTrack` if provided;
    otherwise falls back to exact BPM grid.
    """
    t_eff = _fin(t, 0.0) - _fin(offset, 0.0)
    dec = max(0.01, _fin(decay, 0.25))
    if beat_times:
        best_dt = None
        beat_idx = 0
        for idx, bt in enumerate(beat_times):
            dt = t_eff - _fin(bt, 0.0)
            if dt >= 0.0 and (best_dt is None or dt < best_dt):
                best_dt = dt
                beat_idx = idx
        if best_dt is None:
            return 0.0, 0
        return math.exp(-best_dt / dec), beat_idx
    period = 60.0 / max(1.0, _fin(bpm, 120.0))
    if t_eff < 0.0:
        return 0.0, 0
    beat_idx = int(math.floor(t_eff / period))
    dt = t_eff - beat_idx * period
    return math.exp(-dt / dec), beat_idx


def apply_move_modifiers_dict(
    props: Dict[str, object],
    t_local: float,
    beat_times: Optional[Sequence[float]] = None,
) -> Dict[str, float]:
    """Compute cumulative `(dx, dy, dz, drot_deg, sx_mul, sy_mul)` from any
    AbsentMotion Move/Transform properties declared on an entity or camera.
    """
    dx = dy = dz = drot = 0.0
    sx_mul = sy_mul = 1.0

    # 1. Oscillate
    if _fin(props.get("osc_mag", 0.0), 0.0) != 0.0:
        odx, ody, odz = eval_oscillate(
            t_local,
            direction=str(props.get("osc_dir", "angle")),
            angle_deg=_fin(props.get("osc_angle", 0.0), 0.0),
            frequency=_fin(props.get("osc_freq", 2.0), 2.0),
            magnitude=_fin(props.get("osc_mag", 0.0), 0.0),
            wave=str(props.get("osc_wave", "sine")),
            phase=_fin(props.get("osc_phase", 0.0), 0.0),
        )
        dx += odx
        dy += ody
        dz += odz

    # 2. Swing
    if _fin(props.get("swing_freq", 0.0), 0.0) > 0.0 and (
        "swing_a1" in props or "swing_a2" in props or "swing_amp" in props
    ):
        amp = _fin(props.get("swing_amp", 0.0), 0.0)
        a1 = _fin(props.get("swing_a1", -amp), -amp)
        a2 = _fin(props.get("swing_a2", amp), amp)
        drot += eval_swing(
            t_local,
            frequency=_fin(props.get("swing_freq", 1.0), 1.0),
            angle1=a1,
            angle2=a2,
            phase=_fin(props.get("swing_phase", 0.0), 0.0),
            wave=str(props.get("swing_wave", "sine")),
        )

    # 3. Auto-Shake (supports both canonical `autoshake_*` and shorthand `shake_*` aliases)
    _as_mag = _fin(props.get("autoshake_mag", props.get("shake_mag", 0.0)), 0.0)
    if _as_mag != 0.0:
        sdx, sdy, sdz, srot = eval_autoshake(
            t_local,
            magnitude=_as_mag,
            frequency=_fin(props.get("autoshake_freq", props.get("shake_freq", 4.0)), 4.0),
            evolution=_fin(props.get("autoshake_evo", props.get("shake_evo", 0.0)), 0.0),
            seed=_fin(props.get("autoshake_seed", props.get("shake_seed", 0.0)), 0.0),
            angle_deg=_fin(props.get("autoshake_angle", props.get("shake_angle", 0.0)), 0.0),
            slack=_fin(props.get("autoshake_slack", props.get("shake_slack", 0.0)), 0.0),
            zshake=_fin(props.get("autoshake_z", props.get("shake_z", 0.0)), 0.0),
        )
        dx += sdx
        dy += sdy
        dz += sdz
        drot += srot

    # 4. Random Displace
    if _fin(props.get("rand_disp_mag", 0.0), 0.0) != 0.0:
        rdx, rdy = eval_random_displace(
            t_local,
            magnitude=_fin(props.get("rand_disp_mag", 0.0), 0.0),
            speed=_fin(props.get("rand_disp_speed", 1.0), 1.0),
            evolution=_fin(props.get("rand_disp_evo", 0.0), 0.0),
            seed=_fin(props.get("rand_disp_seed", 0.0), 0.0),
            scatter=_fin(props.get("rand_disp_scatter", 0.5), 0.5),
        )
        dx += rdx
        dy += rdy

    # 5. Random Jitter
    if _fin(props.get("jitter_mag", 0.0), 0.0) != 0.0:
        jdx, jdy, jdz = eval_random_jitter(
            t_local,
            angle_deg=_fin(props.get("jitter_angle", 0.0), 0.0),
            frequency=_fin(props.get("jitter_freq", 12.0), 12.0),
            magnitude=_fin(props.get("jitter_mag", 0.0), 0.0),
            seed=_fin(props.get("jitter_seed", 0.0), 0.0),
            slack=_fin(props.get("jitter_slack", 0.0), 0.0),
            zjitter=_fin(props.get("jitter_z", 0.0), 0.0),
        )
        dx += jdx
        dy += jdy
        dz += jdz

    # 6. Pulse Size
    if _fin(props.get("pulse_freq", 0.0), 0.0) > 0.0 and (
        "pulse_shrink" in props or "pulse_grow" in props
    ):
        ps = eval_pulse_size(
            t_local,
            frequency=_fin(props.get("pulse_freq", 2.0), 2.0),
            shrink=_fin(props.get("pulse_shrink", 0.9), 0.9),
            grow=_fin(props.get("pulse_grow", 1.1), 1.1),
            phase=_fin(props.get("pulse_phase", 0.0), 0.0),
            wave=str(props.get("pulse_wave", "sine")),
        )
        sx_mul *= ps
        sy_mul *= ps

    # 7. Spin
    if _fin(props.get("spin_rpm", 0.0), 0.0) != 0.0:
        drot += eval_spin(t_local, rpm=_fin(props.get("spin_rpm", 0.0), 0.0))

    # 8. Scale Assist
    if "scale_assist" in props:
        asx, asy = eval_scale_assist(
            axis=str(props.get("scale_assist_axis", "xy_inv")),
            scale=_fin(props.get("scale_assist", 1.0), 1.0),
            damp=_fin(props.get("scale_assist_damp", 1.0), 1.0),
        )
        sx_mul *= asx
        sy_mul *= asy

    # 9. Beat-Reactive Move (beatshake / beatzoom / beatrotate)
    bpm = _fin(props.get("beat_bpm", 120.0), 120.0)
    decay = _fin(props.get("beat_decay", 0.22), 0.22)
    offset = _fin(props.get("beat_offset", 0.0), 0.0)
    if (
        _fin(props.get("beat_shake", 0.0), 0.0) != 0.0
        or _fin(props.get("beat_zoom", 0.0), 0.0) != 0.0
        or _fin(props.get("beat_rotate", 0.0), 0.0) != 0.0
    ):
        env, bidx = eval_beat_envelope(t_local, beat_times=beat_times, bpm=bpm, decay=decay, offset=offset)
        bs = _fin(props.get("beat_shake", 0.0), 0.0)
        if bs != 0.0:
            ang = _unit_hash(7919, bidx) * TAU
            dx += math.cos(ang) * bs * env
            dy += math.sin(ang) * bs * env
        bz = _fin(props.get("beat_zoom", 0.0), 0.0)
        if bz != 0.0:
            zmul = max(0.05, 1.0 + bz * env)
            sx_mul *= zmul
            sy_mul *= zmul
        br = _fin(props.get("beat_rotate", 0.0), 0.0)
        if br != 0.0:
            sign = 1.0 if (bidx % 2 == 0) else -1.0
            drot += sign * br * env

    return {
        "dx": dx,
        "dy": dy,
        "dz": dz,
        "drot": drot,
        "sx_mul": sx_mul,
        "sy_mul": sy_mul,
    }
