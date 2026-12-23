"""
KINE Engine v10.3.0 — Native Python Mode SDK (`kine/py_sdk.py`)
===============================================================
Zero-overhead native Python scene builder, pure-math kinematic auditor,
Multi-Null Overlapping Camera rig, Modular UI / Triad 3D helpers,
and 151/151 native `fx.*` typed catalog that compiles deterministically
into canonical KINE-SSA (.kine) DSL with zero subprocess overhead.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple, Union

TimeVal = Union[int, float, str]
TimeRange = Tuple[TimeVal, TimeVal]
Vec2 = Tuple[float, float]
Vec3 = Tuple[float, float, float]

# All 151 native visual `fx.*` names in KINE Engine v10.3.0 (151/151 parity with effect.md)
ALL_FX_NAMES: Tuple[str, ...] = (
    # 3D CPU-SIMD (21)
    "box3d", "cube3d", "hollowbox3d", "cylinder3d", "ellipsoid3d", "spherize3d",
    "torus3d", "pyramid3d", "octahedron3d", "heart3d", "hexprism3d", "starprism3d",
    "starpolyhedron3d", "cross3d", "ring3d", "tunnel3d", "fracture3d", "scatter3d",
    "flip3", "pagecurl", "rasterextrude",
    # Color & Light (32)
    "levels", "hsl", "colorbalance", "colortemp", "duotone", "gradientmap",
    "gradientoverlay", "highlightsshadows", "channelmixer", "channelremap", "invert",
    "colorize", "hotcolor", "posterize", "solarize", "threshold", "brightnesscontrast",
    "bumpmap", "darkglow", "lightglow", "glow", "softglow", "deepglow", "lightsweep",
    "exposure", "exposure_flash", "grade", "vignette", "chroma", "rgbsplit",
    "fourcolor", "filmgrain",
    # Distortion & Warp (26)
    "fractalwarp", "kaleidoscope", "polarcoords", "ripple", "circularripple", "bend",
    "swirl", "curl", "mirror", "pixelate", "pixelsort", "glitch", "brokenglass",
    "hextile", "viewer360", "polardisplace", "innerpinch", "wavewarp", "bulge",
    "turbulentdisplace", "liquidglass", "puppetwarp", "tiles", "tileshift", "skew",
    "stretchaxis",
    # Blur & Sharpen (15)
    "blur", "boxblur", "lensblur", "directionalblur", "motionblur", "motion_blur",
    "radialblur", "chromaticzoomblur", "spinblur", "vortexblur", "zoomstreaks",
    "linearstreaks", "sharpen", "unsharpmask", "mosaic",
    # Drawing & Edge (14)
    "innerglow", "innershadow", "outline", "edgeglow", "findedges", "emboss",
    "electricedges", "roughenedges", "cartoon", "contourlines", "ascii",
    "smoothbevel", "longshadow", "halftone",
    # Procedural & Patterns (14)
    "clouds", "voronoi", "lightning", "lensflare", "radialrays", "starfield",
    "scanlines", "stripes", "checker", "iridescence", "dots", "dots2", "grid", "grid2",
    # Matte / Mask / Key (7)
    "chromakey", "lumakey", "differencematte", "mattechoker", "mattefringe",
    "solidmatte", "crop",
    # Opacity, Wipe & Visibility (8)
    "blockdissolve", "dissolve", "feather", "flicker", "pulseopacity", "fadeinout",
    "wipe", "radialwipe",
    # Audio / Beat-Reactive (9)
    "beatshake", "beatflash", "beatpulse", "beatglow", "beatzoom", "beatchroma",
    "beatrgb", "beatblur", "beatspin",
    # Transform, Feedback & Custom Shader (5)
    "offset", "rastertransform", "videofeedback", "expr", "custom",
)


@dataclass(frozen=True)
class FxSpec:
    kind: str
    name: str
    params: Dict[str, Any]


@dataclass
class CameraTrackMeta:
    prop: str
    op: str
    t0: float
    t1: float
    from_val: float
    to_val: float
    curve: str


@dataclass
class CameraAuditReport:
    track_count: int
    overlap_pairs: int
    min_overlap_ratio: float
    dead_gaps: List[Dict[str, float]]
    short_tracks: List[Dict[str, Any]]
    net_rot_deg: float
    horizon_locked: bool
    passed: bool


@dataclass
class ZDepthAuditReport:
    camera_kind: str
    total_visual_nodes: int
    nodes_with_3d_z: int
    flat_z0_nodes: int
    flat_ratio: float
    z_min: float
    z_max: float
    z_span: float
    warnings: List[str]
    passed: bool


# ============================================================================
# Pure Mathematical & Numerical Solvers (Zero NaN / Inf / Div-by-Zero)
# ============================================================================

def assert_finite(val: Any, label: str) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise ValueError(f"KINE Python SDK numeric violation: {label} must be finite number, got {val!r}")
    f = float(val)
    if not math.isfinite(f):
        raise ValueError(f"KINE Python SDK numeric violation: {label} must be finite, got {val!r}")
    return f


def parse_time_seconds(t: TimeVal) -> float:
    if isinstance(t, (int, float)) and not isinstance(t, bool):
        return assert_finite(t, "time")
    s = str(t).strip()
    if s.endswith("ms"):
        return assert_finite(float(s[:-2]) / 1000.0, f"time({s})")
    if s.endswith("s"):
        return assert_finite(float(s[:-1]), f"time({s})")
    return assert_finite(float(s), f"time({s})")


def fmt_num(n: float) -> str:
    f = assert_finite(n, "number")
    if abs(f) < 1e-12:
        return "0"
    rounded = round(f, 6)
    if rounded == int(rounded):
        return str(int(rounded))
    return f"{rounded:.6f}".rstrip("0").rstrip(".")


def fmt_time(t: TimeVal) -> str:
    if isinstance(t, str):
        s = t.strip()
        if s.startswith("@") or s.endswith("s") or s.endswith("ms"):
            return s
        return f"{fmt_num(parse_time_seconds(s))}s"
    return f"{fmt_num(float(t))}s"


def _bezier_coord(u: float, p1: float, p2: float) -> float:
    inv = 1.0 - u
    return 3.0 * inv * inv * u * p1 + 3.0 * inv * u * u * p2 + u * u * u


def _bezier_deriv(u: float, p1: float, p2: float) -> float:
    inv = 1.0 - u
    return 3.0 * inv * inv * p1 + 6.0 * inv * u * (p2 - p1) + 3.0 * u * u * (1.0 - p2)


def solve_cubic_bezier_u(t: float, x1: float, x2: float) -> float:
    """Exact Newton-Raphson + bisection fallback cubic-bezier solver (max err < 1e-7)."""
    t = assert_finite(t, "t")
    cx1 = max(0.0, min(1.0, assert_finite(x1, "x1")))
    cx2 = max(0.0, min(1.0, assert_finite(x2, "x2")))
    if t <= 0.0:
        return 0.0
    if t >= 1.0:
        return 1.0
    u = t
    for _ in range(8):
        err = _bezier_coord(u, cx1, cx2) - t
        if abs(err) < 1e-7:
            return max(0.0, min(1.0, u))
        dx = _bezier_deriv(u, cx1, cx2)
        if abs(dx) < 1e-7:
            break
        u -= err / dx
        if u < 0.0 or u > 1.0:
            break
    lo, hi = 0.0, 1.0
    u = 0.5
    for _ in range(48):
        u = 0.5 * (lo + hi)
        val = _bezier_coord(u, cx1, cx2)
        if abs(val - t) < 1e-7:
            return u
        if val < t:
            lo = u
        else:
            hi = u
    return u


def eval_cubic_bezier(t: float, x1: float, y1: float, x2: float, y2: float) -> float:
    assert_finite(y1, "y1")
    assert_finite(y2, "y2")
    if t <= 0.0:
        return 0.0
    if t >= 1.0:
        return 1.0
    u = solve_cubic_bezier_u(t, x1, x2)
    return _bezier_coord(u, y1, y2)


def cubic_bezier_velocity(t: float, x1: float, y1: float, x2: float, y2: float) -> float:
    tc = max(1e-5, min(1.0 - 1e-5, assert_finite(t, "t")))
    u = solve_cubic_bezier_u(tc, x1, x2)
    dx = _bezier_deriv(u, max(0.0, min(1.0, x1)), max(0.0, min(1.0, x2)))
    dy = _bezier_deriv(u, y1, y2)
    safe_dx = 1e-6 if abs(dx) < 1e-6 else dx
    return dy / safe_dx


def compute_overlap_ratio(a0: float, a1: float, b0: float, b1: float) -> float:
    da = assert_finite(a1, "a1") - assert_finite(a0, "a0")
    db = assert_finite(b1, "b1") - assert_finite(b0, "b0")
    if da <= 1e-9 or db <= 1e-9:
        return 0.0
    inter = max(0.0, min(a1, b1) - max(a0, b0))
    return max(0.0, min(1.0, inter / min(da, db)))


def audit_camera_tracks(tracks: Sequence[CameraTrackMeta], min_duration_sec: float = 0.65) -> CameraAuditReport:
    sorted_tracks = sorted(tracks, key=lambda tr: tr.t0)
    dead_gaps: List[Dict[str, float]] = []
    short_tracks: List[Dict[str, Any]] = []
    overlap_pairs = 0
    min_overlap = 1.0

    active_end = sorted_tracks[0].t1 if sorted_tracks else 0.0
    for i, tr in enumerate(sorted_tracks):
        dur = tr.t1 - tr.t0
        if dur < min_duration_sec:
            short_tracks.append({"prop": tr.prop, "duration_sec": round(dur, 3)})
        if i > 0:
            prev = sorted_tracks[i - 1]
            if tr.t0 > active_end + 1e-4:
                dead_gaps.append({"t0": active_end, "t1": tr.t0, "duration_sec": round(tr.t0 - active_end, 3)})
            ov = compute_overlap_ratio(prev.t0, prev.t1, tr.t0, tr.t1)
            if ov > 0.0:
                overlap_pairs += 1
            if ov < min_overlap:
                min_overlap = ov
            if tr.t1 > active_end:
                active_end = tr.t1

    net_rot = 0.0
    for tr in sorted_tracks:
        if tr.prop in ("rot", "rot.z"):
            if tr.op == "+":
                net_rot += tr.to_val - tr.from_val
            elif tr.op == "=":
                net_rot = tr.to_val

    horizon_locked = abs(net_rot) <= 0.05
    return CameraAuditReport(
        track_count=len(sorted_tracks),
        overlap_pairs=overlap_pairs,
        min_overlap_ratio=round(min_overlap, 4),
        dead_gaps=dead_gaps,
        short_tracks=short_tracks,
        net_rot_deg=round(net_rot, 3),
        horizon_locked=horizon_locked,
        passed=(len(dead_gaps) == 0 and horizon_locked),
    )


# ============================================================================
# DSL Value Serialization
# ============================================================================

_SAFE_UNQUOTED = re.compile(r"^[#a-zA-Z0-9_.\-@/+]+$")


def _serialize_value(val: Any) -> str:
    if isinstance(val, bool):
        return "true" if val else "false"
    if isinstance(val, (int, float)):
        return fmt_num(float(val))
    if isinstance(val, (list, tuple)):
        return "(" + ",".join(_serialize_value(v) for v in val) + ")"
    s = str(val)
    if s == "":
        return '""'
    if _SAFE_UNQUOTED.match(s):
        return s
    escaped = s.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _serialize_kwargs(props: Dict[str, Any]) -> str:
    parts: List[str] = []
    for k, v in props.items():
        if v is None:
            continue
        parts.append(f"{k}={_serialize_value(v)}")
    return " ".join(parts)


# ============================================================================
# Curves & 151/151 FX Factories
# ============================================================================

class _CurvesCatalog:
    am_main = "am_main"
    am_entry = "am_entry"
    am_exit = "am_exit"
    am_ui = "am_ui"
    am_ui_fast = "am_ui_fast"
    am_glide = "am_glide"
    am_heavy = "am_heavy"
    am_launch = "am_launch"
    elastic = "elastic"
    linear = "linear"
    step_beat = "step_beat"
    whip_in = "whip_in"
    whip_out = "whip_out"
    cinema_dolly = "cinema_dolly"
    # KINE v10.3.0 Smooth Flow Bezier presets (optical-flow calibrated)
    smooth_bell = "smooth_bell"
    balanced_flow = "balanced_flow"
    silky_out = "silky_out"
    soft_entry = "soft_entry"
    soft_exit = "soft_exit"
    cont_drift = "cont_drift"

    @staticmethod
    def bezier(x1: float, y1: float, x2: float, y2: float) -> str:
        return f"bezier({fmt_num(x1)},{fmt_num(y1)},{fmt_num(x2)},{fmt_num(y2)})"

    @staticmethod
    def spring(stiffness: float = 220.0, damping: float = 18.0) -> str:
        return f"spring({fmt_num(stiffness)},{fmt_num(damping)})"


curves = _CurvesCatalog()


class _FxCatalog:
    def effect(self, name: str, **params: Any) -> FxSpec:
        if name not in ALL_FX_NAMES:
            raise ValueError(f"Unknown KINE visual effect: {name!r}. Consult effect.md for valid 151 fx.* names.")
        return FxSpec(kind=f"fx.{name}", name=name, params=dict(params))

    def all_names(self) -> Tuple[str, ...]:
        return ALL_FX_NAMES

    def __getattr__(self, name: str) -> Callable[..., FxSpec]:
        if name in ALL_FX_NAMES:
            def _factory(**params: Any) -> FxSpec:
                return FxSpec(kind=f"fx.{name}", name=name, params=dict(params))
            return _factory
        raise AttributeError(f"Unknown KINE fx.{name}")


fx = _FxCatalog()


# ============================================================================
# Core Scene Graph Nodes, Camera & Container
# ============================================================================

class KineNode:
    def __init__(self, container: "KineContainer", id: str, kind: str, **props: Any) -> None:
        self._container = container
        self.id = id[1:] if id.startswith("#") else id
        self.kind = kind
        self.props: Dict[str, Any] = dict(props)
        self._anim_lines: List[str] = []

    def set(self, key: str, val: Any) -> "KineNode":
        self.props[key] = val
        return self

    def set_blend(self, mode: str) -> "KineNode":
        self.props["blend"] = mode
        return self

    def set_mask(self, target_id: str, mode: str = "mask") -> "KineNode":
        self.props["mask"] = target_id if target_id.startswith("#") else f"#{target_id}"
        self.props["blend"] = mode
        return self

    def pin_to(self, path_id: str, *, u: Optional[float] = None, orient: Optional[bool] = None, inset: Optional[float] = None, angle: Optional[float] = None) -> "KineNode":
        self.props["pin"] = path_id if path_id.startswith("#") else f"#{path_id}"
        if u is not None:
            self.props["pin_u"] = u
        if orient is not None:
            self.props["pin_orient"] = orient
        if inset is not None:
            self.props["pin_inset"] = inset
        if angle is not None:
            self.props["pin_angle"] = angle
        return self

    def anim(
        self,
        prop: str,
        time_range: TimeRange,
        values: Tuple[Any, Any],
        curve: str = "am_main",
        *,
        op: str = "=",
        pre_roll: Optional[float] = None,
        overhang: Optional[Union[float, str]] = None,
        role: Optional[str] = None,
        **extra: Any,
    ) -> "KineNode":
        op_prefix = "+" if op == "+" else ("*" if op == "*" else "")
        t0, t1 = fmt_time(time_range[0]), fmt_time(time_range[1])
        v0, v1 = _serialize_value(values[0]), _serialize_value(values[1])
        extras = dict(extra)
        if pre_roll is not None:
            extras["pre_roll"] = fmt_num(pre_roll)
        if overhang is not None:
            extras["overhang"] = f"{fmt_num(overhang)}s" if isinstance(overhang, (int, float)) else overhang
        if role is not None:
            extras["role"] = role
        extra_str = _serialize_kwargs(extras)
        line = f"> #{self.id} {prop} {op_prefix}[{t0}..{t1}] {v0} -> {v1} ~{curve}"
        if extra_str:
            line += f" {extra_str}"
        self._anim_lines.append(line)
        return self

    def add_anim(self, prop: str, time_range: TimeRange, delta: float, curve: str = "am_main", **kw: Any) -> "KineNode":
        return self.anim(prop, time_range, (0, assert_finite(delta, f"{self.id}.{prop}.delta")), curve=curve, op="+", **kw)

    def mul_anim(self, prop: str, time_range: TimeRange, ratio: float, curve: str = "am_main", **kw: Any) -> "KineNode":
        r = assert_finite(ratio, f"{self.id}.{prop}.ratio")
        if r <= 0:
            raise ValueError(f"Multiplicative ratio for #{self.id}.{prop} must be > 0, got {r}")
        return self.anim(prop, time_range, (1.0, r), curve=curve, op="*", **kw)

    def add_fx(self, spec: FxSpec, fx_id: Optional[str] = None) -> "KineNode":
        return self._container.add_fx(fx_id or f"{self.id}_{spec.name}", spec)

    def to_lines(self) -> List[str]:
        kw = _serialize_kwargs(self.props)
        decl = f"#{self.id} {self.kind}" + (f" {kw}" if kw else "")
        return [decl, *self._anim_lines]


class KineCamera(KineNode):
    def __init__(self, container: "KineContainer", id: str = "cam", kind: str = "cam3d", **props: Any) -> None:
        super().__init__(container, id, kind, **props)
        self.tracks: List[CameraTrackMeta] = []

    def _record(self, prop: str, op: str, time_range: TimeRange, v0: float, v1: float, curve: str) -> None:
        self.tracks.append(CameraTrackMeta(
            prop=prop,
            op=op,
            t0=parse_time_seconds(time_range[0]),
            t1=parse_time_seconds(time_range[1]),
            from_val=assert_finite(v0, f"cam.{prop}.from"),
            to_val=assert_finite(v1, f"cam.{prop}.to"),
            curve=curve,
        ))

    def add_pan(self, time_range: TimeRange, *, dx: float = 0.0, dy: float = 0.0, dz: float = 0.0, curve: str = "am_main", **kw: Any) -> "KineCamera":
        if dx != 0.0:
            self.add_anim("pos.x", time_range, dx, curve=curve, **kw)
            self._record("pos.x", "+", time_range, 0.0, dx, curve)
        if dy != 0.0:
            self.add_anim("pos.y", time_range, dy, curve=curve, **kw)
            self._record("pos.y", "+", time_range, 0.0, dy, curve)
        if dz != 0.0:
            self.add_anim("pos.z", time_range, dz, curve=curve, **kw)
            self._record("pos.z", "+", time_range, 0.0, dz, curve)
        return self

    def add_zoom(self, time_range: TimeRange, ratio: float, curve: str = "am_main", **kw: Any) -> "KineCamera":
        if curve in ("elastic", "am_elastic"):
            raise ValueError("KINE Kinematics Law #2: ~elastic is strictly forbidden on #cam.")
        self.mul_anim("zoom", time_range, ratio, curve=curve, **kw)
        self._record("zoom", "*", time_range, 1.0, ratio, curve)
        return self

    def add_rot(self, time_range: TimeRange, deg: float, curve: str = "am_main", **kw: Any) -> "KineCamera":
        self.add_anim("rot", time_range, deg, curve=curve, **kw)
        self._record("rot", "+", time_range, 0.0, deg, curve)
        return self

    def dolly_z(self, time_range: TimeRange, dz: float, curve: str = "smooth_bell", **kw: Any) -> "KineCamera":
        """Additive 3D camera dolly along Z-axis (+dz pulls back / dolly-out, -dz pushes in / dolly-in)."""
        return self.add_pan(time_range, dz=dz, curve=curve, **kw)

    def add_roll(self, time_range: TimeRange, deg: float, curve: str = "smooth_bell", **kw: Any) -> "KineCamera":
        """Alias for additive camera roll (rot) with smooth_bell default."""
        return self.add_rot(time_range, deg, curve=curve, **kw)

    def set_dof(self, focus_dist: float, aperture: float = 2.8) -> "KineCamera":
        """Configure optical Depth-of-Field parameters on cam3d."""
        self.props["focus_dist"] = assert_finite(focus_dist, "cam.focus_dist")
        self.props["aperture"] = assert_finite(aperture, "cam.aperture")
        return self

    def whip_out(self, time_range: TimeRange, *, dx: float = 0.0, dy: float = 0.0, dz: float = 0.0, zoom_ratio: Optional[float] = None, overhang: float = 0.45, curve: str = "am_exit") -> "KineCamera":
        if dx != 0.0 or dy != 0.0 or dz != 0.0:
            self.add_pan(time_range, dx=dx, dy=dy, dz=dz, curve=curve, overhang=overhang)
        if zoom_ratio is not None:
            self.add_zoom(time_range, zoom_ratio, curve=curve, overhang=overhang)
        return self

    def entry_glide(self, time_range: TimeRange, *, dx: float = 0.0, dy: float = 0.0, dz: float = 0.0, zoom_ratio: Optional[float] = None, pre_roll: float = 0.2, curve: str = "am_entry") -> "KineCamera":
        if dx != 0.0 or dy != 0.0 or dz != 0.0:
            self.add_pan(time_range, dx=dx, dy=dy, dz=dz, curve=curve, pre_roll=pre_roll)
        if zoom_ratio is not None:
            self.add_zoom(time_range, zoom_ratio, curve=curve, pre_roll=pre_roll)
        return self

    def audit(self, min_duration_sec: float = 0.65) -> CameraAuditReport:
        return audit_camera_tracks(self.tracks, min_duration_sec)


class KineContainer:
    def __init__(self) -> None:
        self._nodes: List[KineNode] = []
        self._raw_lines: List[str] = []
        self._cam: Optional[KineCamera] = None

    def use_camera_2d(self, **props: Any) -> KineCamera:
        defaults = {"pos": (0, 0), "zoom": 1.0, "rot": 0}
        defaults.update(props)
        self._cam = KineCamera(self, "cam", "cam2d", **defaults)
        self._nodes.append(self._cam)
        return self._cam

    def use_camera_3d(self, **props: Any) -> KineCamera:
        defaults = {"pos": (0, 0, 1200), "fov": 45}
        defaults.update(props)
        self._cam = KineCamera(self, "cam", "cam3d", **defaults)
        self._nodes.append(self._cam)
        return self._cam

    @property
    def camera(self) -> KineCamera:
        if self._cam is None:
            return self.use_camera_3d()
        return self._cam

    def node(self, id: str, kind: str, **props: Any) -> KineNode:
        n = KineNode(self, id, kind, **props)
        self._nodes.append(n)
        return n

    def rect(self, id: str, **props: Any) -> KineNode: return self.node(id, "rect", **props)
    def rrect(self, id: str, **props: Any) -> KineNode: return self.node(id, "rect", **props)
    def circle(self, id: str, **props: Any) -> KineNode: return self.node(id, "circle", **props)
    def ellipse(self, id: str, **props: Any) -> KineNode: return self.node(id, "ellipse", **props)
    def text(self, id: str, **props: Any) -> KineNode: return self.node(id, "text", **props)
    def img(self, id: str, **props: Any) -> KineNode: return self.node(id, "img", **props)
    def path(self, id: str, **props: Any) -> KineNode: return self.node(id, "path", **props)
    def group(self, id: str, **props: Any) -> KineNode: return self.node(id, "group", **props)
    def null_node(self, id: str, **props: Any) -> KineNode: return self.node(id, "null", **props)

    def add_fx(self, id: str, spec: FxSpec) -> KineNode:
        return self.node(id, spec.kind, **spec.params)

    def raw(self, line: str) -> "KineContainer":
        self._raw_lines.append(line)
        return self

    def audit_z_depth(self, max_flat_ratio: float = 0.80) -> ZDepthAuditReport:
        """Audit 3D Z-depth distribution to prevent flat Z=0 scenes under cam3d or cam2d."""
        cam_kind = self._cam.kind if self._cam is not None else "none"
        z_vals: List[float] = []
        nodes_3d = 0
        flat_z0 = 0
        for n in self._nodes:
            if n.kind in ("cam2d", "cam3d", "null", "group") or n.kind.startswith("fx."):
                continue
            pos = n.props.get("pos")
            has_3d = False
            z_val = 0.0
            if isinstance(pos, (list, tuple)) and len(pos) >= 3:
                z_val = float(pos[2])
                has_3d = True
            elif "pos_z" in n.props:
                z_val = float(n.props["pos_z"])
                has_3d = True
            z_vals.append(z_val)
            if has_3d and abs(z_val) > 1e-6:
                nodes_3d += 1
            else:
                flat_z0 += 1

        total = len(z_vals)
        flat_ratio = (flat_z0 / float(total)) if total > 0 else 0.0
        z_min = min(z_vals) if z_vals else 0.0
        z_max = max(z_vals) if z_vals else 0.0
        z_span = z_max - z_min
        warnings: List[str] = []
        if total >= 2 and cam_kind != "cam3d":
            warnings.append(f"WARN_CAM2D_FLAT_WORLD: camera is {cam_kind!r}; use use_camera_3d() / make_cam3d() for real Z-depth perspective.")
        if total >= 2 and flat_ratio > max_flat_ratio:
            warnings.append(
                f"WARN_FLAT_Z0_SCENE: {flat_z0}/{total} ({flat_ratio*100:.1f}%) visual nodes sit at Z=0.0; distribute pos=(x, y, z) across foreground/midground/background."
            )
        if total >= 2 and z_span < 1e-3:
            warnings.append("WARN_ZERO_Z_SPAN: all visual nodes share identical Z coordinate.")
        return ZDepthAuditReport(
            camera_kind=cam_kind,
            total_visual_nodes=total,
            nodes_with_3d_z=nodes_3d,
            flat_z0_nodes=flat_z0,
            flat_ratio=round(flat_ratio, 4),
            z_min=round(z_min, 3),
            z_max=round(z_max, 3),
            z_span=round(z_span, 3),
            warnings=warnings,
            passed=(len(warnings) == 0),
        )

    def _emit_body(self) -> List[str]:
        out: List[str] = []
        for n in self._nodes:
            out.extend(n.to_lines())
        out.extend(self._raw_lines)
        return out


class KineSubScene(KineContainer):
    def __init__(self, id: str, dur: TimeVal, at: Optional[TimeVal] = None, bg: Optional[str] = None) -> None:
        super().__init__()
        self.id = id
        self.dur = dur
        self.at = at
        self.bg = bg

    def to_lines(self) -> List[str]:
        kw: Dict[str, Any] = {"dur": fmt_time(self.dur)}
        if self.at is not None:
            kw["at"] = fmt_time(self.at)
        if self.bg is not None:
            kw["bg"] = self.bg
        return [f"!scene {self.id} {_serialize_kwargs(kw)}", *self._emit_body()]


class KineScene(KineContainer):
    def __init__(self, size: Tuple[int, int], dur: TimeVal, fps: int = 30, bg: str = "#0f172a") -> None:
        super().__init__()
        assert_finite(size[0], "canvas.width")
        assert_finite(size[1], "canvas.height")
        self.size = (int(round(size[0])), int(round(size[1])))
        self.dur = dur
        self.fps = int(round(assert_finite(fps, "fps")))
        self.bg = bg
        self._directives: List[str] = []
        self._scenes: List[KineSubScene] = []

    def audio(self, path: str, **extra: Any) -> "KineScene":
        self._directives.append(f"!audio {_serialize_kwargs({'path': path, **extra})}")
        return self

    def deactive(self, targets: Sequence[str], reason: Optional[str] = None) -> "KineScene":
        r = f" reason={_serialize_value(reason)}" if reason else ""
        self._directives.append(f"!deactive {', '.join(targets)}{r}")
        return self

    def allow(self, time_or_range: str, code: str, reason: Optional[str] = None) -> "KineScene":
        r = f" reason={_serialize_value(reason)}" if reason else ""
        self._directives.append(f"!allow {time_or_range} {code}{r}")
        return self

    def scene(self, id: str, dur: TimeVal, at: Optional[TimeVal] = None, bg: Optional[str] = None) -> KineSubScene:
        sub = KineSubScene(id, dur=dur, at=at, bg=bg)
        self._scenes.append(sub)
        return sub

    def to_kine(self) -> str:
        w, h = self.size
        lines: List[str] = [
            f"!canvas {w}x{h}@{self.fps} dur={fmt_time(self.dur)} bg={self.bg}",
            *self._directives,
        ]
        body = self._emit_body()
        if body:
            if not self._scenes:
                lines.append(f"!scene main dur={fmt_time(self.dur)} bg={self.bg}")
            lines.extend(body)
        for s in self._scenes:
            lines.append("")
            lines.extend(s.to_lines())
        return "\n".join(lines) + "\n"


# ============================================================================
# Production Helpers (Modular Expanding Pill, Trail Coupling, Triad 3D)
# ============================================================================

def create_expanding_pill(
    target: KineContainer,
    id: str,
    *,
    pos: Vec2,
    collapsed_w: float,
    expanded_w: float,
    height: float,
    label: str,
    t_start: float,
    t_expand_dur: float = 0.65,
    fill: str = "#ffffff",
    label_color: str = "#111827",
    font_size: Optional[int] = None,
) -> Tuple[KineNode, KineNode]:
    r = round(height / 2.0)
    pill = target.rrect(id, pos=pos, box=(collapsed_w, height), r=r, fill=fill)
    pill.anim("box.w", (t_start, t_start + t_expand_dur), (collapsed_w, expanded_w), curve=curves.am_ui)
    lbl = target.text(
        f"{id}_lbl",
        pos=pos,
        txt=label,
        size=font_size or round(height * 0.42),
        fill=label_color,
        opacity=0,
    )
    lbl.anim("opacity", (t_start + t_expand_dur * 0.35, t_start + t_expand_dur), (0, 1), curve=curves.am_ui)
    return pill, lbl


def couple_trail_to_camera(
    trail_node: KineNode,
    cam_range: TimeRange,
    lead_fraction: float = 0.15,
    curve: str = "am_ui",
) -> KineNode:
    t0 = parse_time_seconds(cam_range[0])
    t1 = parse_time_seconds(cam_range[1])
    dur = max(0.05, t1 - t0)
    lead = max(0.0, min(0.3, assert_finite(lead_fraction, "lead_fraction")))
    trail_start = max(0.0, t0 - dur * lead * 0.5)
    trail_end = max(trail_start + 0.05, t1 - dur * lead * 0.25)
    return trail_node.anim("trim_end", (trail_start, trail_end), (0.0, 1.0), curve=curve)


def apply_triad_3d(
    target: KineContainer,
    prefix: str,
    *,
    rx: float = 14.0,
    ry: float = -18.0,
    depth: float = 10.0,
    shadow_len: float = 28.0,
) -> Tuple[KineNode, KineNode, KineNode]:
    flip = target.add_fx(f"{prefix}_flip3", fx.flip3(rx=rx, ry=ry))
    extrude = target.add_fx(f"{prefix}_extrude", fx.rasterextrude(depth=depth))
    shadow = target.add_fx(f"{prefix}_shadow", fx.longshadow(length=shadow_len, opacity=0.28))
    return flip, extrude, shadow


def make_cam3d(
    target: KineContainer,
    *,
    pos: Vec3 = (0.0, 0.0, 1200.0),
    fov: float = 45.0,
    focus_dist: Optional[float] = None,
    aperture: Optional[float] = None,
    **props: Any,
) -> KineCamera:
    """Ergonomic cam3d builder matching make_cam2d convenience with real 3D Z-depth defaults."""
    kw: Dict[str, Any] = {"pos": pos, "fov": fov}
    if focus_dist is not None:
        kw["focus_dist"] = focus_dist
    if aperture is not None:
        kw["aperture"] = aperture
    kw.update(props)
    return target.use_camera_3d(**kw)
