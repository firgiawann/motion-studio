"""KINE Engine v9.1.0 — Windowed 30fps Preview Render & Complex-Moment Inspector (`kine/preview_render.py`).

Provides surgical, full-30fps windowed visual verification (`kine preview-render`)
so AI agents and directors can inspect every frame of complex moments (transitions,
high-velocity motion, 3D flips, Copy Background masks, path curves, heavy FX)
without attention dilution across hundreds of full-duration frames.

Activated in BOTH modes:
  - When `-deactive verify, hunter` is active: MANDATORY safety net before final render.
  - When `verify` / `hunter` are active: ON-DEMAND precision 30fps inspection tool.
  - Only deactivated when explicitly targeted (`-deactive preview-render` or `-deactive all`).
"""

from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .dag import CompiledGraph, compile_graph, evaluate_scene_frame
from .deactive import (
    deactivated_response,
    get_deactivated_modules,
    is_module_deactivated,
)
from .dsl import parse_kine
from .ts_bridge import load_kine_source
from .rasterizer import render_frame_rgb8


# =============================================================================
# 1. Data Structures
# =============================================================================


@dataclass(frozen=True)
class PreviewFrameSpec:
    """Single deterministic frame sample in a preview-render lattice."""

    index: int
    t_sec: float
    is_preroll: bool


@dataclass(frozen=True)
class ComplexWindow:
    """Detected high-complexity timeline window ranked for 30fps preview-render."""

    t_start: float
    t_end: float
    peak_t: float
    score: float
    reasons: Tuple[str, ...]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "t_start": round(self.t_start, 4),
            "t_end": round(self.t_end, 4),
            "range": f"{self.t_start:.2f}s..{self.t_end:.2f}s",
            "peak_t": round(self.peak_t, 4),
            "score": round(self.score, 4),
            "reasons": list(self.reasons),
        }


@dataclass
class PreviewRenderResult:
    """Structured output returned by `run_preview_render`."""

    status: str
    t_req_start: float
    t_req_end: float
    pre_roll_sec: float
    t_actual_start: float
    t_actual_end: float
    fps: float
    frame_count: int
    preroll_frame_count: int
    target_frame_count: int
    grid_path: Optional[str] = None
    mp4_path: Optional[str] = None
    meta_path: Optional[str] = None
    attention_dilution_warning: bool = False
    deactive_verify_hunter_active: bool = False
    mandatory_for_ai: bool = False
    active_entities: List[str] = field(default_factory=list)
    active_fx: List[str] = field(default_factory=list)
    frame_telemetry: List[Dict[str, Any]] = field(default_factory=list)
    anomalies: Dict[str, List[int]] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "status": self.status,
            "t_req_start": round(self.t_req_start, 4),
            "t_req_end": round(self.t_req_end, 4),
            "pre_roll_sec": round(self.pre_roll_sec, 4),
            "t_actual_start": round(self.t_actual_start, 4),
            "t_actual_end": round(self.t_actual_end, 4),
            "fps": round(self.fps, 3),
            "frame_count": self.frame_count,
            "preroll_frame_count": self.preroll_frame_count,
            "target_frame_count": self.target_frame_count,
            "grid_path": self.grid_path,
            "mp4_path": self.mp4_path,
            "meta_path": self.meta_path,
            "attention_dilution_warning": self.attention_dilution_warning,
            "deactive_verify_hunter_active": self.deactive_verify_hunter_active,
            "mandatory_for_ai": self.mandatory_for_ai,
            "active_entities": self.active_entities,
            "active_fx": self.active_fx,
            "anomalies": self.anomalies,
            "frame_telemetry": self.frame_telemetry,
        }


# =============================================================================
# 2. Pure Mathematical Parsing, Lattice & Patch-MAD Kernels
# =============================================================================

_TIME_TOKEN_RE = re.compile(r"^\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+))\s*(ms|s)?\s*$", re.I)


def parse_time_token(tok: str) -> float:
    """Parse a single time literal ('1.4s', '1400ms', '2.3') into finite seconds."""
    m = _TIME_TOKEN_RE.match(str(tok))
    if not m:
        raise ValueError(f"Invalid time token: {tok!r}")
    val = float(m.group(1))
    if not math.isfinite(val):
        raise ValueError(f"Non-finite time value: {tok!r}")
    unit = (m.group(2) or "s").lower()
    return val / 1000.0 if unit == "ms" else val


def parse_time_range(range_str: str) -> Tuple[float, float]:
    """Parse a range specification ('1.4s..2.3s', '1.4-2.3', '1400ms..2300ms')."""
    s = str(range_str).strip()
    if ".." in s:
        parts = s.split("..", 1)
    elif "-" in s and not s.startswith("-"):
        parts = s.split("-", 1)
    else:
        t = parse_time_token(s)
        return (t, t)
    if len(parts) != 2:
        raise ValueError(f"Invalid time range: {range_str!r}")
    t0 = parse_time_token(parts[0])
    t1 = parse_time_token(parts[1])
    if t0 > t1:
        t0, t1 = t1, t0
    return (t0, t1)


def build_preview_lattice(
    t_req_start: float,
    t_req_end: float,
    duration: float,
    pre_roll_sec: float = 0.4,
    fps: float = 30.0,
) -> Tuple[float, float, List[PreviewFrameSpec]]:
    """Build exact deterministic 30fps (or custom fps) frame lattice with pre-roll.

    Mathematical guarantees:
      - Finite inputs only (raises ValueError on NaN/Inf).
      - Clamps `t_actual_start = max(0.0, min(dur, t0 - pre_roll))`
        and `t_actual_end = max(t_actual_start, min(dur, t1))`.
      - Exact step count `N = max(1, floor((t_end - t_start) * fps + 1e-9) + 1)`.
      - Monotonic `t_k = min(t_end, t_start + k / fps)` with zero floating drift.
    """
    for name, v in (
        ("t_req_start", t_req_start),
        ("t_req_end", t_req_end),
        ("duration", duration),
        ("pre_roll_sec", pre_roll_sec),
        ("fps", fps),
    ):
        if not math.isfinite(float(v)):
            raise ValueError(f"{name} must be finite, got {v!r}")

    dur = max(0.0, float(duration))
    eff_fps = max(1.0, min(120.0, float(fps)))
    eff_pre = max(0.0, float(pre_roll_sec))

    r0 = max(0.0, min(dur, float(t_req_start)))
    r1 = max(r0, min(dur, float(t_req_end)))
    t_start = max(0.0, r0 - eff_pre)
    t_end = max(t_start, r1)

    span = t_end - t_start
    n_frames = max(1, int(math.floor(span * eff_fps + 1e-9)) + 1)
    dt = 1.0 / eff_fps

    lattice: List[PreviewFrameSpec] = []
    for k in range(n_frames):
        tk = min(t_end, t_start + k * dt)
        # Ensure last frame lands cleanly inside [0, dur] without exceeding dur
        tk = max(0.0, min(dur, tk))
        is_pre = tk < (r0 - 1e-6)
        lattice.append(PreviewFrameSpec(index=k, t_sec=tk, is_preroll=is_pre))
    return t_start, t_end, lattice


def compute_patch_mad_8x4(frame_a: np.ndarray, frame_b: np.ndarray) -> Tuple[float, float]:
    """Compute exact vectorized 8x4 spatial Patch-MAD in [0, 1] range.

    Returns `(mean_mad, max_patch_mad)` with zero division-by-zero risk.
    """
    a = np.asarray(frame_a, dtype=np.float32) * (1.0 / 255.0)
    b = np.asarray(frame_b, dtype=np.float32) * (1.0 / 255.0)
    if a.shape != b.shape or a.size == 0:
        return (0.0, 0.0)
    diff = np.mean(np.abs(a[..., :3] - b[..., :3]), axis=-1)
    h, w = diff.shape
    gh = min(4, max(1, h))
    gw = min(8, max(1, w))
    # Crop to exact multiples of (gh, gw) for fast reshape
    ch = (h // gh) * gh
    cw = (w // gw) * gw
    if ch == 0 or cw == 0:
        val = float(np.mean(diff))
        return (val, val)
    sub = diff[:ch, :cw].reshape(gh, ch // gh, gw, cw // gw)
    patch_means = np.mean(sub, axis=(1, 3))
    return (float(np.mean(patch_means)), float(np.max(patch_means)))


def _is_frame_blank(frame_rgb8: np.ndarray) -> bool:
    """Detect completely uniform / single-color blank frames (std < 0.25 in 0..255)."""
    arr = np.asarray(frame_rgb8, dtype=np.float32)
    if arr.size == 0:
        return True
    return float(np.std(arr[..., :3])) < 0.25


# =============================================================================
# 3. Deterministic Complex-Moment Auto-Detector
# =============================================================================


def _scene_bounds(graph: CompiledGraph, sc: Any) -> Tuple[float, float]:
    sid = getattr(sc, "id", None)
    chunks = getattr(graph, "chunks", None)
    if isinstance(chunks, dict) and sid in chunks:
        ch = chunks[sid]
        st_c = float(getattr(ch, "start_time", getattr(ch, "t_start", 0.0)))
        en_c = st_c + float(getattr(ch, "duration", 0.0))
        return (st_c, en_c)
    st = float(getattr(sc, "start_sec", getattr(sc, "start", getattr(sc, "at", 0.0))) or 0.0)
    en = getattr(sc, "end_sec", getattr(sc, "end", None))
    if en is None:
        en = st + float(getattr(sc, "dur_sec", getattr(sc, "dur", 0.0)) or 0.0)
    return (st, float(en))


def _iter_scenes_sorted(graph: CompiledGraph) -> List[Any]:
    raw = getattr(graph.program, "scenes", None)
    if not raw:
        return []
    items = list(raw.values()) if isinstance(raw, dict) else list(raw)
    items.sort(key=lambda sc: _scene_bounds(graph, sc)[0])
    return items


def _scene_for_time(graph: CompiledGraph, t: float) -> Optional[str]:
    scenes = _iter_scenes_sorted(graph)
    if not scenes:
        return None
    for sc in scenes:
        sc_start, sc_end = _scene_bounds(graph, sc)
        if sc_start <= t < sc_end:
            return sc.id
    return scenes[-1].id


def detect_complex_windows(
    graph: CompiledGraph,
    sample_dt: float = 0.05,
    max_windows: int = 5,
    max_window_sec: float = 1.6,
    min_window_sec: float = 0.4,
    sort_by: str = "time",
) -> List[ComplexWindow]:
    """Identify and rank the most complex timeline windows for 30fps preview-render.

    Pure kinematic & structural energy model (zero pixel leakage, deterministic):
      C(t) = 1.60 * E_trans(t) + 1.00 * ln(1 + E_kin(t))
           + 0.85 * E_fx(t) + 0.35 * E_crowd(t)
    """
    dur = float(getattr(graph.program, "duration", 0.0))
    if not math.isfinite(dur) or dur <= 1e-6:
        return []
    dt = max(0.01, min(0.25, float(sample_dt)))
    n_steps = max(2, int(math.ceil(dur / dt)) + 1)
    times = np.linspace(0.0, dur, n_steps, dtype=np.float64)

    # Pre-collect scene boundaries & transition intervals
    scenes = _iter_scenes_sorted(graph)
    boundaries: List[float] = []
    for idx in range(1, len(scenes)):
        boundaries.append(_scene_bounds(graph, scenes[idx])[0])
    trans_intervals: List[Tuple[float, float]] = []
    for tr in getattr(graph.program, "transitions", []):
        t0 = float(getattr(tr, "t_start", getattr(tr, "start", 0.0)))
        t1 = float(getattr(tr, "t_end", getattr(tr, "end", t0)))
        trans_intervals.append((min(t0, t1), max(t0, t1)))

    scores = np.zeros(n_steps, dtype=np.float64)
    reasons_at: List[set] = [set() for _ in range(n_steps)]
    prev_rot: Dict[str, Tuple[float, float, float]] = {}

    for i, t in enumerate(times):
        tf = float(t)
        rset = reasons_at[i]

        # 1. Transition & cut density
        e_trans = 0.0
        for b in boundaries:
            d = tf - b
            g = math.exp(-0.5 * (d / 0.18) ** 2)
            if g > 0.25:
                e_trans = max(e_trans, g)
                rset.add("scene_transition")
        for ta, tb in trans_intervals:
            if ta - 0.10 <= tf <= tb + 0.10:
                e_trans = max(e_trans, 1.25)
                rset.add("explicit_transition")

        # 2. Evaluate DAG entities at time tf
        sid = _scene_for_time(graph, tf)
        ents = []
        if sid is not None:
            res = evaluate_scene_frame(graph, tf, scene_id=sid)
            # evaluate_scene_frame returns (cam3d, entities) or entities list
            if isinstance(res, tuple):
                for item in res:
                    if isinstance(item, list):
                        ents = item
                        break
            elif isinstance(res, list):
                ents = res

        e_kin = 0.0
        e_fx = 0.0
        non_bg = 0
        cur_rot: Dict[str, Tuple[float, float, float]] = {}

        for ent in ents:
            if getattr(ent, "opacity", 1.0) <= 1e-4:
                continue
            kind = str(getattr(ent, "kind", ""))
            role = str(getattr(ent, "props", {}).get("role", ""))
            props = getattr(ent, "props", {})

            if kind.startswith("fx."):
                if kind in ("fx.dots", "fx.dots2", "fx.grid", "fx.grid2"):
                    e_fx += 0.10
                elif kind in ("fx.deepglow", "fx.turbulentdisplace", "fx.liquidglass", "fx.chromaticzoomblur", "fx.puppetwarp", "fx.pagecurl", "fx.flip3"):
                    e_fx += 0.65
                    rset.add("heavy_fx")
                else:
                    e_fx += 0.35
                if props.get("mask") or props.get("matte"):
                    e_fx += 0.85
                    rset.add("scoped_mask_copy_bg")
                continue

            if role != "bg":
                non_bg += 1

            vx = float(getattr(ent, "vel_x", 0.0))
            vy = float(getattr(ent, "vel_y", 0.0))
            spd = math.hypot(vx, vy)
            if spd > 180.0:
                e_kin += spd / 600.0
                rset.add("high_velocity_motion")

            rx = float(getattr(ent, "rot_x", 0.0))
            ry = float(getattr(ent, "rot_y", 0.0))
            rz = float(getattr(ent, "rot_deg", 0.0))
            eid = str(getattr(ent, "id", ""))
            cur_rot[eid] = (rx, ry, rz)
            _tx_mod = min(abs(rx) % 180.0, 180.0 - (abs(rx) % 180.0))
            _ty_mod = min(abs(ry) % 180.0, 180.0 - (abs(ry) % 180.0))
            if _tx_mod > 2.0 or _ty_mod > 2.0:
                e_fx += 0.55
                rset.add("3d_flip")
            if eid in prev_rot and i > 0:
                prx, pry, prz = prev_rot[eid]
                d3d = (abs(rx - prx) + abs(ry - pry)) / max(1e-3, dt)
                d2d = abs(rz - prz) / max(1e-3, dt)
                if d3d > 25.0:
                    e_kin += d3d / 180.0
                    rset.add("3d_flip")
                if d2d > 60.0:
                    e_kin += d2d / 360.0

            if props.get("pin"):
                e_kin += 0.45
                rset.add("move_along_path")
            if any(
                float(props.get(k, 0.0) or 0.0) != 0.0
                for k in ("osc_mag", "swing_freq", "autoshake_mag", "shake_mag", "jitter_mag")
            ):
                e_kin += 0.35
                rset.add("procedural_modifier")

        prev_rot = cur_rot
        e_crowd = max(0.0, (non_bg - 3) / 6.0)
        if non_bg >= 6:
            rset.add("multi_layer_crowd")

        scores[i] = 1.60 * e_trans + 1.00 * math.log1p(max(0.0, e_kin)) + 0.85 * e_fx + 0.35 * e_crowd

    # Adaptive local-peak extraction with safe zero-variance fallback
    mean_s = float(np.mean(scores))
    std_s = float(np.std(scores))
    thresh = max(0.45, mean_s + 0.15 * std_s) if std_s > 1e-6 else max(0.35, mean_s * 0.90)

    # Find all local maxima above threshold so distinct complex events are never merged away
    peak_indices: List[int] = []
    for i in range(n_steps):
        if scores[i] < thresh:
            continue
        left_ok = (i == 0) or (scores[i] >= scores[i - 1])
        right_ok = (i == n_steps - 1) or (scores[i] >= scores[i + 1])
        if left_ok and right_ok:
            peak_indices.append(i)

    if not peak_indices:
        peak_indices = [int(np.argmax(scores))]

    half_steps = max(2, int(round((0.5 * min_window_sec) / dt)))
    raw_spans: List[Tuple[int, int]] = []
    for pk in peak_indices:
        a = pk
        while a > 0 and scores[a - 1] >= max(0.30, 0.55 * scores[pk]) and (times[pk] - times[a - 1]) <= 0.5 * max_window_sec:
            a -= 1
        b = pk
        while b < n_steps - 1 and scores[b + 1] >= max(0.30, 0.55 * scores[pk]) and (times[b + 1] - times[pk]) <= 0.5 * max_window_sec:
            b += 1
        a = min(a, max(0, pk - half_steps))
        b = max(b, min(n_steps - 1, pk + half_steps))
        raw_spans.append((a, b))

    # Convert spans to bounded windows centered around local peaks
    candidates: List[ComplexWindow] = []
    for a, b in raw_spans:
        seg = scores[a : b + 1]
        pk_local = a + int(np.argmax(seg))
        peak_t = float(times[pk_local])
        peak_score = float(scores[pk_local])

        w0 = float(times[a])
        w1 = float(times[b])
        if (w1 - w0) < min_window_sec:
            half = 0.5 * min_window_sec
            w0 = max(0.0, peak_t - half)
            w1 = min(dur, peak_t + half)
        if (w1 - w0) > max_window_sec:
            half = 0.5 * max_window_sec
            w0 = max(0.0, peak_t - half)
            w1 = min(dur, peak_t + half)

        merged_reasons: set = set()
        for j in range(a, b + 1):
            merged_reasons.update(reasons_at[j])
        if not merged_reasons:
            merged_reasons.add("peak_activity")

        candidates.append(
            ComplexWindow(
                t_start=w0,
                t_end=w1,
                peak_t=peak_t,
                score=peak_score,
                reasons=tuple(sorted(merged_reasons)),
            )
        )

    # Deduplicate overlapping windows keeping higher score
    candidates.sort(key=lambda c: c.score, reverse=True)
    selected: List[ComplexWindow] = []
    for c in candidates:
        if any(not (c.t_end < s.t_start - 0.15 or c.t_start > s.t_end + 0.15) for s in selected):
            continue
        selected.append(c)
        if len(selected) >= max(1, int(max_windows)):
            break

    if sort_by == "time":
        selected.sort(key=lambda c: c.t_start)
    return selected


# =============================================================================
# 4. Grid Renderer, MP4 Encoder & Main Pipeline Entrypoint
# =============================================================================


def _build_annotated_30fps_grid(
    frames: Sequence[np.ndarray],
    lattice: Sequence[PreviewFrameSpec],
    anomalies: Dict[str, List[int]],
    cols: int = 6,
    tile_w: int = 320,
) -> Image.Image:
    """Render an annotated 30fps contact-sheet grid containing EVERY rendered frame."""
    n = len(frames)
    if n == 0:
        return Image.new("RGB", (tile_w, 180), (15, 23, 42))

    cols = max(1, min(cols, n))
    rows = int(math.ceil(n / cols))
    src_h, src_w = frames[0].shape[0], frames[0].shape[1]
    tile_h = max(32, int(round(tile_w * (src_h / max(1, src_w)))))
    header_h = 26
    pad = 6

    cell_w = tile_w + 2 * pad
    cell_h = tile_h + header_h + 2 * pad
    canvas_img = Image.new("RGB", (cols * cell_w, rows * cell_h), (11, 15, 25))
    draw = ImageDraw.Draw(canvas_img)
    font = ImageFont.load_default()

    pop_set = set(anomalies.get("hard_pop_frames", []))
    blank_set = set(anomalies.get("blank_frames", []))

    for idx, (arr, spec) in enumerate(zip(frames, lattice)):
        r = idx // cols
        c = idx % cols
        x0 = c * cell_w + pad
        y0 = r * cell_h + pad

        # Border color: Red = anomaly, Cyan = pre-roll, Emerald = target window
        if idx in blank_set or idx in pop_set:
            border_col = (244, 63, 94)
            tag = "POP" if idx in pop_set else "BLK"
        elif spec.is_preroll:
            border_col = (56, 189, 248)
            tag = "PRE"
        else:
            border_col = (16, 185, 129)
            tag = "TGT"

        draw.rectangle([x0 - 2, y0 - 2, x0 + tile_w + 1, y0 + header_h + tile_h + 1], outline=border_col, width=2)
        draw.rectangle([x0, y0, x0 + tile_w, y0 + header_h], fill=(15, 23, 42))
        label = f"#{spec.index:02d}  t={spec.t_sec:.3f}s  [{tag}]"
        draw.text((x0 + 6, y0 + 7), label, fill=(248, 250, 252), font=font)

        thumb = Image.fromarray(arr).resize((tile_w, tile_h), Image.Resampling.BILINEAR)
        canvas_img.paste(thumb, (x0, y0 + header_h))

    return canvas_img


def _encode_preview_mp4(frames: Sequence[np.ndarray], fps: float, out_mp4: Path) -> bool:
    """Encode 30fps RGB8 frames into a crisp H.264 MP4 clip via ffmpeg."""
    if not frames or shutil.which("ffmpeg") is None:
        return False
    h, w = frames[0].shape[0], frames[0].shape[1]
    # Ensure even dimensions for yuv420p
    ew = w - (w % 2)
    eh = h - (h % 2)
    if ew <= 0 or eh <= 0:
        return False

    cmd = [
        "ffmpeg",
        "-y",
        "-f", "rawvideo",
        "-vcodec", "rawvideo",
        "-pix_fmt", "rgb24",
        "-s", f"{ew}x{eh}",
        "-r", f"{fps:.6f}",
        "-i", "-",
        "-an",
        "-vcodec", "libx264",
        "-pix_fmt", "yuv420p",
        "-preset", "veryfast",
        "-crf", "18",
        str(out_mp4),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    assert proc.stdin is not None
    try:
        for fr in frames:
            sub = np.ascontiguousarray(fr[:eh, :ew, :3], dtype=np.uint8)
            proc.stdin.write(sub.tobytes())
    finally:
        proc.stdin.close()
    return proc.wait() == 0 and out_mp4.exists()


def run_preview_render(
    script_or_graph: Any,
    range_str: str,
    out_dir: Path,
    pre_roll_sec: float = 0.4,
    fps: float = 30.0,
    scale: float = 0.5,
    cols: int = 6,
    encode_mp4: bool = True,
    cli_deactive: Optional[str] = None,
) -> Dict[str, Any]:
    """Execute a full 30fps windowed preview render and return structured JSON telemetry.

    Accepts either a `.kine` file path, raw `.kine` source string, or a `CompiledGraph`.
    """
    if isinstance(script_or_graph, CompiledGraph):
        graph = script_or_graph
        program = graph.program
    else:
        p = Path(script_or_graph) if not isinstance(script_or_graph, str) or "\n" not in script_or_graph else None
        if p is not None and p.exists():
            src_text = load_kine_source(p)
        else:
            src_text = str(script_or_graph)
        program = parse_kine(src_text)
        graph = compile_graph(program)

    # Check if preview-render itself was explicitly deactivated (never disabled by verify/hunter!)
    deact_meta = is_module_deactivated("preview-render", prog=program, cli_deactive=cli_deactive)
    if deact_meta is not None:
        return deactivated_response("preview-render", deact_meta)

    deact_mods = get_deactivated_modules(prog=program, cli_deactive=cli_deactive)
    verify_or_hunter_off = ("verify" in deact_mods) or ("hunter" in deact_mods)

    t0, t1 = parse_time_range(range_str)
    dur = float(getattr(program, "duration", 0.0))
    t_actual_start, t_actual_end, lattice = build_preview_lattice(
        t_req_start=t0,
        t_req_end=t1,
        duration=dur,
        pre_roll_sec=pre_roll_sec,
        fps=fps,
    )

    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    eff_scale = max(0.15, min(1.0, float(scale)))
    frames: List[np.ndarray] = []
    telemetry: List[Dict[str, Any]] = []
    active_entities_set: set = set()
    active_fx_set: set = set()

    frozen_frames: List[int] = []
    hard_pop_frames: List[int] = []
    blank_frames: List[int] = []

    for spec in lattice:
        fr = render_frame_rgb8(graph, spec.t_sec, scale=eff_scale)
        frames.append(fr)

        sid = _scene_for_time(graph, spec.t_sec)
        if sid is not None:
            res = evaluate_scene_frame(graph, spec.t_sec, scene_id=sid)
            ents = []
            if isinstance(res, tuple):
                for item in res:
                    if isinstance(item, list):
                        ents = item
                        break
            elif isinstance(res, list):
                ents = res
            for e in ents:
                if getattr(e, "opacity", 1.0) > 1e-4:
                    if str(getattr(e, "kind", "")).startswith("fx."):
                        active_fx_set.add(f"{e.id}({e.kind})")
                    else:
                        active_entities_set.add(str(e.id))

        is_blank = _is_frame_blank(fr)
        if is_blank:
            blank_frames.append(spec.index)

        mean_mad = 0.0
        max_patch_mad = 0.0
        if len(frames) >= 2:
            mean_mad, max_patch_mad = compute_patch_mad_8x4(frames[-2], frames[-1])
            if max_patch_mad < 1e-4:
                frozen_frames.append(spec.index)
            if max_patch_mad >= 0.32:
                hard_pop_frames.append(spec.index)

        telemetry.append(
            {
                "frame": spec.index,
                "t_sec": round(spec.t_sec, 4),
                "phase": "pre_roll" if spec.is_preroll else "target",
                "mean_mad": round(mean_mad, 5),
                "max_patch_mad": round(max_patch_mad, 5),
                "blank": is_blank,
            }
        )

    anomalies = {
        "frozen_frames": frozen_frames,
        "hard_pop_frames": hard_pop_frames,
        "blank_frames": blank_frames,
    }

    grid_img = _build_annotated_30fps_grid(frames, lattice, anomalies=anomalies, cols=cols)
    grid_file = out_path / "preview_30fps_grid.png"
    grid_img.save(grid_file)

    mp4_file: Optional[Path] = None
    if encode_mp4:
        cand_mp4 = out_path / "preview_30fps.mp4"
        if _encode_preview_mp4(frames, fps=fps, out_mp4=cand_mp4):
            mp4_file = cand_mp4

    preroll_count = sum(1 for s in lattice if s.is_preroll)
    target_count = len(lattice) - preroll_count

    result = PreviewRenderResult(
        status="PASS",
        t_req_start=max(0.0, min(dur, t0)),
        t_req_end=max(0.0, min(dur, t1)),
        pre_roll_sec=max(0.0, float(pre_roll_sec)),
        t_actual_start=t_actual_start,
        t_actual_end=t_actual_end,
        fps=float(fps),
        frame_count=len(lattice),
        preroll_frame_count=preroll_count,
        target_frame_count=target_count,
        grid_path=str(grid_file),
        mp4_path=str(mp4_file) if mp4_file is not None else None,
        meta_path=str(out_path / "preview_meta.json"),
        attention_dilution_warning=(len(lattice) > 150),
        deactive_verify_hunter_active=verify_or_hunter_off,
        mandatory_for_ai=verify_or_hunter_off,
        active_entities=sorted(active_entities_set),
        active_fx=sorted(active_fx_set),
        frame_telemetry=telemetry,
        anomalies=anomalies,
    )

    meta_dict = result.to_dict()
    (out_path / "preview_meta.json").write_text(json.dumps(meta_dict, indent=2), encoding="utf-8")
    return meta_dict
