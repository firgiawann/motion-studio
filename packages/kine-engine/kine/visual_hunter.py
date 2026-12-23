"""KINE v6.0 Dual-Lens Visual Bug Hunter (`kine/visual_hunter.py`).

Unifies reference-free (zero-shot) and reference-guided (`--ref`) visual QA
under one 3-Tier Visual Bug Hunter architecture:

  - Lens A (Self-Consistency & Physics — ALWAYS ON, works without `--ref`):
      * Analytic checks: `ERR_FX_ONSCREEN_SPAWN`, `COLD_ENTRY_MOMENTUM`,
        `RIG_AXIS_CONFLICT`, plus full `scene_inspector.inspect_scene` findings.
      * Reference-free pixel checks: `8×4` spatial Patch-MAD self-delta
        (`|f[t] - f[t-1]|`), accidental `BLANK_FLASH`, unmasked `!scene` seam
        `HARD_CUT_SHOCK`.
      * Pre-render Micro-Hunt: renders *only* `5` frames (`t-2f..t+2f`) around
        suspect timestamps when no rendered video is supplied yet.

  - Lens B (Differential Ground-Truth — ACTIVE ONLY WITH `--ref`):
      * Phase-correlation dense optical flow centroid + divergence estimator
        (pure NumPy, zero external CV deps).
      * `ERR_UNMOTIVATED_SCENE_SPLIT`, `DIRECTION_INVERTED`, `FAKE_HARD_CUT`,
        `BLANK_FRAME_GAP`, plus `hunt_reference_video` pre-coding radar.

  - Anti-Goodhart Triage:
      * Tier 0 (Physics Invariants): hard block, `!ack` rejected.
      * Tier 1 (High-Confidence Visual Suspects): clustered into root-cause
        tickets (Top-K attention budget), each with a Minimal Visual Repro
        (MVR) PNG strip, visual stack trace, sharp falsification question,
        and anti-shortcut guardrail. Accepts content-hash `!ack sig=<sha8>`
        that auto-expires on any underlying script edit.
      * Tier 2 (Taste / Telemetry Hints): soft informational output.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image, ImageDraw

from .dag import CompiledGraph, _entity_half_extents_anc, _sanitize_float, compile_graph, evaluate_entity_at, evaluate_scene_frame
from .dsl import KineProgram, parse_kine
from .qa_engine import resolve_verify_categories
from .scene_inspector import inspect_time_range


# ---------------------------------------------------------------------------
# 3-Tier Severity Registry & Genre Weights
# ---------------------------------------------------------------------------

TIER_0_INVARIANTS = frozenset(
    {
        "ERR_SYNTAX",
        "ERR_MISSING_ASSET",
        "ERR_EMPTY_COMPARISON_RANGE",
        "ERR_FX_ONSCREEN_SPAWN",
        "ERR_Z_OCCLUDED_CONTENT",
        "ERR_LINGERING_ENTITY",
        "ERR_OVERRIDE_MISSING_REASON",
        "ERR_OVERRIDE_BUDGET_EXCEEDED",
    }
)

TIER_1_SUSPECTS = frozenset(
    {
        "HARD_CUT_SHOCK",
        "FAKE_HARD_CUT",
        "COLD_ENTRY_MOMENTUM",
        "LOCAL_POP_IMPULSE",
        "ERR_LOCAL_POP_IMPULSE",
        "WARN_ABRUPT_POP_IN",
        "WARN_ABRUPT_POP_OUT",
        "OVERLAP_GHOST",
        "ERR_OVERLAP_GHOSTING",
        "RIG_AXIS_CONFLICT",
        "BLANK_FLASH",
        "BLANK_FRAME_GAP",
        "DIRECTION_INVERTED",
        "ERR_UNMOTIVATED_SCENE_SPLIT",
        "C1_CAMERA_STALL",
        "DEAD_FREEZE",
        "SUSPECT_OVER_SMOOTHED_IMPULSE",
        "SUSPECT_OVER_SMOOTHED_WINDOW",
        "ERR_GLIDE_BRICKWALL_STOP",
        "ERR_MIRROR_EDGE_ARTIFACT",
        "ERR_ELASTIC_ON_CAMERA",
        "WARN_STATIC_BAKED_WORLD",
        "WARN_CAM_FRUSTUM_VOID",
    }
)

TIER_2_HINTS = frozenset(
    {
        "WARN_MICRO_SLOP",
        "WARN_FRUSTUM_CLIP",
        "MISSING_BLUR",
        "WARN_VISUAL_STAGNATION",
        "WARN_IMAGE_CROP_LOSS",
        "TIMING_LAG",
        "WARN_CAM_DEAD_CHANNEL",
        "WARN_HARSH_FRAME1_ONSET",
        "WARN_SHORT_SEQ_CHOP",
        "WARN_ASCII_ICON_HACK",
    }
)

# Genre weighting scales Tier 1 suspicion score without blocking creativity.
GENRE_WEIGHTS: Dict[str, Dict[str, float]] = {
    "mograph_cam": {
        "HARD_CUT_SHOCK": 1.0,
        "FAKE_HARD_CUT": 1.15,
        "COLD_ENTRY_MOMENTUM": 1.0,
        "RIG_AXIS_CONFLICT": 1.0,
        "OVERLAP_GHOST": 1.1,
        "WARN_VISUAL_STAGNATION": 0.9,
        "MISSING_BLUR": 0.85,
        "default": 1.0,
    },
    "typography_explainer": {
        "COLD_ENTRY_MOMENTUM": 0.95,
        "WARN_ABRUPT_POP_IN": 1.0,
        "WARN_MICRO_SLOP": 1.0,
        "default": 0.95,
    },
    "editorial_cinematic": {
        "HARD_CUT_SHOCK": 0.45,
        "COLD_ENTRY_MOMENTUM": 0.40,
        "WARN_VISUAL_STAGNATION": 0.15,
        "OVERLAP_GHOST": 0.35,  # slow cross-dissolves are often intentional
        "MISSING_BLUR": 0.40,
        "default": 0.80,
    },
    "data_viz": {
        "COLD_ENTRY_MOMENTUM": 0.65,
        "WARN_VISUAL_STAGNATION": 0.15,
        "WARN_MICRO_SLOP": 1.0,
        "default": 0.85,
    },
    "character_vector": {
        "RIG_AXIS_CONFLICT": 1.05,
        "COLD_ENTRY_MOMENTUM": 0.70,
        "default": 0.90,
    },
    "animecut": {
        "HARD_CUT_SHOCK": 0.35,
        "COLD_ENTRY_MOMENTUM": 0.50,
        "WARN_ABRUPT_POP_IN": 0.45,  # beat-snaps can be intentional
        "MISSING_BLUR": 0.55,
        "default": 0.85,
    },
}

_ANTI_SHORTCUT_RULES: Dict[str, str] = {
    "ERR_FX_ONSCREEN_SPAWN": "Do NOT lower opacity or hide the issue with !ack; move the initial off-screen pos/offset outside viewport bounds.",
    "COLD_ENTRY_MOMENTUM": "Do NOT slap a fake 0.05s opacity fade if the element should arrive with momentum; start from scale=0, use pre_roll, or choose onset=snap.",
    "ERR_OVERLAP_GHOSTING": "Do NOT simply delete overlap= to silence ghosting if that creates a hard cut; inspect whether both shots belong in one continuous cam2d world-space.",
    "OVERLAP_GHOST": "Do NOT delete overlap= blindly; verify on the strip whether the transition is a continuous camera move, wipe, or intentional dissolve.",
    "FAKE_HARD_CUT": "Do NOT mask the seam with !allow or crossfade; unify the continuous motion inside one !scene or cover the cut with an off-screen solid wipe.",
    "ERR_UNMOTIVATED_SCENE_SPLIT": "Do NOT keep separate !scene blocks across a continuous camera pan/zoom in the reference; merge into one world-space !scene.",
    "RIG_AXIS_CONFLICT": "Do NOT just reduce rot.y below threshold; keep the parent rig stationary during the 3D flip (or separate flip phase from exit drop).",
    "HARD_CUT_SHOCK": "Confirm on the strip whether this cut is intentional for your genre; if unintentional, add camera continuity or an off-screen wipe.",
    "BLANK_FLASH": "Check span=/opacity tails on outgoing and incoming layers so the frame is never accidentally empty between active beats.",
    "BLANK_FRAME_GAP": "Extend the outgoing tail or advance the incoming entrance so the transition matches reference visual density.",
    "DIRECTION_INVERTED": "Check the sign of cam2d pos.x/pos.y and object dx/dy deltas against the reference strip.",
    "SUSPECT_OVER_SMOOTHED_WINDOW": "Do NOT add giant whip-pans to mask floaty sections; replace ~drift stretches with overlapping ~am_main (0.42,0,0,1) segments.",
    "ERR_GLIDE_BRICKWALL_STOP": "Do NOT leave settle=glide / longtail ending in a dead gap; overlap the next track by 35%-90% or switch to ~am_main.",
    "ERR_MIRROR_EDGE_ARTIFACT": "Do NOT use edge=mirror on UI/text worlds (it mirrors text upside-down); build a full-bleed world or use fx.dots/fx.grid/OS transitions.",
    "ERR_ELASTIC_ON_CAMERA": "Remove elastic/bouncy spring curves from #cam; use ~am_main, ~am_entry, or ~am_exit (elastic is strictly for hero objects).",
    "WARN_STATIC_BAKED_WORLD": "Separate static UI chrome from live interactive elements; animate textprogress, arc, trim, toggle, or cursor while camera targets the plate.",
    "WARN_CAM_FRUSTUM_VOID": "Expand world background bounds (or add procedural fx.dots/fx.grid) so rotated/zoomed camera frustum corners never escape into void.",
    "WARN_ASCII_ICON_HACK": "Replace ASCII icon hacks ([v], [x], >>, <3) with native vector icons or proper UTF-8 glyphs.",
}

_NON_VISUAL_ROLES = frozenset({"bg", "anchor"})
_EPS = 1e-6


# ---------------------------------------------------------------------------
# Pure Mathematical Extractors (NaN / Inf / Zero-Division Safe)
# ---------------------------------------------------------------------------


def _as_float_rgb(frame: np.ndarray) -> np.ndarray:
    arr = np.asarray(frame)
    if arr.ndim == 2:
        arr = np.stack([arr, arr, arr], axis=-1)
    elif arr.ndim == 3 and arr.shape[2] >= 3:
        arr = arr[..., :3]
    else:
        raise ValueError(f"Expected 2D or 3D RGB/RGBA frame, got shape {arr.shape}")
    out = arr.astype(np.float32, copy=False)
    if out.size == 0:
        return out
    max_v = float(np.nanmax(out)) if np.any(np.isfinite(out)) else 0.0
    if max_v > 1.5:
        out = out / 255.0
    out = np.nan_to_num(out, nan=0.0, posinf=1.0, neginf=0.0)
    return np.clip(out, 0.0, 1.0)


def compute_frame_luminance_std(frame: np.ndarray) -> float:
    """Return finite Rec.709 luminance standard deviation in [0, 0.5]."""
    rgb = _as_float_rgb(frame)
    if rgb.size == 0:
        return 0.0
    luma = 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]
    val = float(np.std(luma))
    return val if math.isfinite(val) else 0.0


def compute_patch_mad_map(
    frame_a: np.ndarray,
    frame_b: np.ndarray,
    grid_x: int = 8,
    grid_y: int = 4,
) -> Tuple[float, np.ndarray, Tuple[float, float, float, float]]:
    """Vectorized spatial Patch-MAD map returning `(max_mad, grid_map, peak_box_norm)`.

    `peak_box_norm` is `(x0, y0, x1, y1)` normalized in `[0, 1]`.
    Handles non-divisible frame sizes cleanly without dropping edge pixels.
    """
    a = _as_float_rgb(frame_a)
    b = _as_float_rgb(frame_b)
    if a.shape != b.shape or a.size == 0:
        return 0.0, np.zeros((max(1, grid_y), max(1, grid_x)), dtype=np.float32), (0.0, 0.0, 1.0, 1.0)

    h, w, _ = a.shape
    gx = max(1, min(int(grid_x), w))
    gy = max(1, min(int(grid_y), h))

    diff = np.mean(np.abs(a - b), axis=2)  # H x W in [0, 1]
    ys = np.linspace(0, h, gy + 1, dtype=int)
    xs = np.linspace(0, w, gx + 1, dtype=int)

    patch_map = np.zeros((gy, gx), dtype=np.float32)
    for iy in range(gy):
        y0, y1 = ys[iy], max(ys[iy] + 1, ys[iy + 1])
        for ix in range(gx):
            x0, x1 = xs[ix], max(xs[ix] + 1, xs[ix + 1])
            patch_map[iy, ix] = float(np.mean(diff[y0:y1, x0:x1]))

    patch_map = np.nan_to_num(patch_map, nan=0.0, posinf=1.0, neginf=0.0)
    flat_idx = int(np.argmax(patch_map))
    py, px = divmod(flat_idx, gx)
    max_mad = float(patch_map[py, px])
    peak_box = (
        float(xs[px]) / float(max(1, w)),
        float(ys[py]) / float(max(1, h)),
        float(xs[px + 1]) / float(max(1, w)),
        float(ys[py + 1]) / float(max(1, h)),
    )
    return max_mad, patch_map, peak_box


def compute_dense_flow_centroid(
    prev_frame: np.ndarray,
    cur_frame: np.ndarray,
    max_dim: int = 160,
) -> Dict[str, float]:
    """Pure-NumPy phase-correlation global shift + radial divergence proxy.

    Returns `{dx, dy, speed, confidence, divergence}` in normalized pixels
    scaled back to the input frame dimensions.
    """
    a = _as_float_rgb(prev_frame)
    b = _as_float_rgb(cur_frame)
    if a.shape != b.shape or a.size == 0:
        return {"dx": 0.0, "dy": 0.0, "speed": 0.0, "confidence": 0.0, "divergence": 0.0}

    h, w, _ = a.shape
    scale = min(1.0, float(max_dim) / float(max(h, w, 1)))
    if scale < 0.999:
        nh = max(16, int(round(h * scale)))
        nw = max(16, int(round(w * scale)))
        ga = np.asarray(Image.fromarray((a * 255).astype(np.uint8)).resize((nw, nh), Image.BILINEAR), dtype=np.float32) / 255.0
        gb = np.asarray(Image.fromarray((b * 255).astype(np.uint8)).resize((nw, nh), Image.BILINEAR), dtype=np.float32) / 255.0
    else:
        nh, nw = h, w
        ga, gb = a, b

    la = 0.2126 * ga[..., 0] + 0.7152 * ga[..., 1] + 0.0722 * ga[..., 2]
    lb = 0.2126 * gb[..., 0] + 0.7152 * gb[..., 1] + 0.0722 * gb[..., 2]

    la = la - float(np.mean(la))
    lb = lb - float(np.mean(lb))
    std_a = float(np.std(la))
    std_b = float(np.std(lb))
    if std_a < 1e-4 or std_b < 1e-4:
        return {"dx": 0.0, "dy": 0.0, "speed": 0.0, "confidence": 0.0, "divergence": 0.0}

    win_y = np.hanning(nh)[:, None]
    win_x = np.hanning(nw)[None, :]
    win = (win_y * win_x).astype(np.float32)

    fa = np.fft.rfft2(la * win)
    fb = np.fft.rfft2(lb * win)
    cross = fb * np.conj(fa)
    mag = np.abs(cross)
    norm_cross = cross / np.maximum(mag, 1e-7)
    corr = np.fft.irfft2(norm_cross, s=(nh, nw))
    corr = np.nan_to_num(corr, nan=0.0, posinf=0.0, neginf=0.0)

    peak_idx = int(np.argmax(corr))
    py, px = divmod(peak_idx, nw)
    peak_val = float(corr[py, px])
    mean_abs = float(np.mean(np.abs(corr))) + _EPS
    snr = peak_val / mean_abs
    conf = float(np.clip((snr - 2.0) / 14.0, 0.0, 1.0))

    dy_s = float(py if py <= nh // 2 else py - nh)
    dx_s = float(px if px <= nw // 2 else px - nw)
    inv_scale = 1.0 / max(scale, _EPS)
    dx = dx_s * inv_scale
    dy = dy_s * inv_scale
    speed = math.hypot(dx, dy)

    # Radial divergence proxy from center-vs-outer quadrant energy shift (scale/zoom)
    cy, cx = nh // 2, nw // 2
    yy, xx = np.ogrid[:nh, :nw]
    rad = np.sqrt((yy - cy) ** 2 + (xx - cx) ** 2)
    r_max = max(1.0, math.hypot(cy, cx))
    inner = rad < 0.45 * r_max
    outer = rad >= 0.45 * r_max
    ea_in = float(np.mean(np.abs(la[inner]))) + _EPS
    eb_in = float(np.mean(np.abs(lb[inner]))) + _EPS
    ea_out = float(np.mean(np.abs(la[outer]))) + _EPS
    eb_out = float(np.mean(np.abs(lb[outer]))) + _EPS
    ratio_a = ea_out / ea_in
    ratio_b = eb_out / eb_in
    divergence = float(np.clip(math.log(max(ratio_b, _EPS) / max(ratio_a, _EPS)), -1.0, 1.0))

    return {
        "dx": dx if math.isfinite(dx) else 0.0,
        "dy": dy if math.isfinite(dy) else 0.0,
        "speed": speed if math.isfinite(speed) else 0.0,
        "confidence": conf if math.isfinite(conf) else 0.0,
        "divergence": divergence if math.isfinite(divergence) else 0.0,
    }


def compute_fx_birth_bounds(
    pos_x: float,
    pos_y: float,
    half_w: float,
    half_h: float,
    rot_deg: float = 0.0,
    canvas_half_w: float = 1142.857,
    canvas_half_h: float = 500.0,
) -> Dict[str, Any]:
    """Exact oriented bounding box intersection test for an FX/wipe on birth frame.

    Uses KINE ANC-1000 world coordinates (`(0,0)` center, `+Y` up).
    Returns intersection status, signed edges, coverage percentage, and exact
    minimum `pos.x` shift required to place the FX cleanly off-screen.
    """
    px = _sanitize_float(pos_x, 0.0)
    py = _sanitize_float(pos_y, 0.0)
    hw = max(0.0, _sanitize_float(half_w, 0.0))
    hh = max(0.0, _sanitize_float(half_h, 0.0))
    ang = math.radians(_sanitize_float(rot_deg, 0.0))
    ca = abs(math.cos(ang))
    sa = abs(math.sin(ang))
    chw = max(_EPS, _sanitize_float(canvas_half_w, 1000.0))
    chh = max(_EPS, _sanitize_float(canvas_half_h, 500.0))

    aabb_hw = hw * ca + hh * sa
    aabb_hh = hw * sa + hh * ca

    left_edge = px - aabb_hw
    right_edge = px + aabb_hw
    bottom_edge = py - aabb_hh
    top_edge = py + aabb_hh

    ix0 = max(-chw, left_edge)
    ix1 = min(chw, right_edge)
    iy0 = max(-chh, bottom_edge)
    iy1 = min(chh, top_edge)
    iw = max(0.0, ix1 - ix0)
    ih = max(0.0, iy1 - iy0)
    canvas_area = max(_EPS, 4.0 * chw * chh)
    coverage_pct = 100.0 * (iw * ih) / canvas_area
    inside = (iw > 1.0) and (ih > 1.0)

    # Compute nearest clean off-screen spawn position along X axis
    if px >= 0.0:
        rec_x = chw + aabb_hw + 20.0
    else:
        rec_x = -(chw + aabb_hw + 20.0)

    return {
        "inside_canvas": bool(inside),
        "left_edge": round(left_edge, 2),
        "right_edge": round(right_edge, 2),
        "bottom_edge": round(bottom_edge, 2),
        "top_edge": round(top_edge, 2),
        "aabb_hw": round(aabb_hw, 2),
        "aabb_hh": round(aabb_hh, 2),
        "coverage_pct": round(coverage_pct, 2),
        "recommended_pos_x": round(rec_x, 1),
    }


def compute_entry_momentum_ratio(v_init: float, v_peak: float, eps: float = _EPS) -> float:
    """Return `|v_init| / max(|v_peak|, eps)` clamped to `[0, 1]`."""
    vi = abs(_sanitize_float(v_init, 0.0))
    vp = abs(_sanitize_float(v_peak, 0.0))
    if vp <= eps:
        return 0.0
    ratio = vi / vp
    return float(max(0.0, min(1.0, ratio))) if math.isfinite(ratio) else 0.0


def compute_suspicion_score(
    severity: float,
    genre_weight: float = 1.0,
    symptom_count: int = 1,
    alpha: float = 0.35,
) -> float:
    """Compute bounded suspicion score:
    `S = clip(severity * w_genre * (1 + alpha * ln(1 + n_symptoms)), 0, 2.0)`.
    """
    sev = max(0.0, _sanitize_float(severity, 0.0))
    wg = max(0.0, _sanitize_float(genre_weight, 1.0))
    n = max(1, int(symptom_count))
    a = max(0.0, _sanitize_float(alpha, 0.35))
    raw = sev * wg * (1.0 + a * math.log1p(float(n)))
    return float(max(0.0, min(2.0, raw))) if math.isfinite(raw) else 0.0


def get_issue_tier(code: str) -> int:
    c = str(code).upper()
    if c in TIER_0_INVARIANTS:
        return 0
    if c in TIER_1_SUSPECTS:
        return 1
    return 2


def get_genre_weight(code: str, categories: Sequence[str]) -> float:
    if not categories:
        return 1.0
    c = str(code).upper()
    weights = []
    for cat in categories:
        tbl = GENRE_WEIGHTS.get(cat)
        if tbl:
            weights.append(float(tbl.get(c, tbl.get("default", 1.0))))
    return max(weights) if weights else 1.0


# ---------------------------------------------------------------------------
# Content-Hash `!ack` Triage System
# ---------------------------------------------------------------------------


_ACK_RE = re.compile(
    r"^\s*!ack\s+(\S+)\s+(\S+)(.*)$",
    re.IGNORECASE,
)


def parse_ack_directives(script_text: str) -> List[Dict[str, Any]]:
    """Parse `!ack <t_or_range> <CODE[:#id]> sig=<hex> reason=\"...\"` lines."""
    acks: List[Dict[str, Any]] = []
    for idx, line in enumerate(script_text.splitlines(), start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("//"):
            continue
        m = _ACK_RE.match(stripped)
        if not m:
            continue
        tr_tok, code_tok, rest = m.group(1), m.group(2), m.group(3)
        try:
            if ".." in tr_tok:
                s0, s1 = tr_tok.split("..", 1)
                t0 = float(s0.rstrip("s"))
                t1 = float(s1.rstrip("s"))
            else:
                t0 = t1 = float(tr_tok.rstrip("s"))
        except ValueError:
            continue
        targets: List[str] = []
        if ":" in code_tok:
            ch, ct = code_tok.split(":", 1)
            code = ch.strip().upper()
            targets = [t.strip().lstrip("#") for t in ct.split(",") if t.strip()]
        else:
            code = code_tok.strip().upper()

        sig_m = re.search(r'\bsig=([0-9a-fA-F]{4,64})', rest)
        sig = sig_m.group(1).lower() if sig_m else ""
        reason_m = re.search(r'reason="([^"]*)"', rest)
        if not reason_m:
            reason_m = re.search(r"reason='([^']*)'", rest)
        reason = reason_m.group(1).strip() if reason_m else ""
        acks.append(
            {
                "t0": min(t0, t1),
                "t1": max(t0, t1),
                "code": code,
                "targets": targets,
                "sig": sig,
                "reason": reason,
                "line_no": idx,
            }
        )
    return acks


def _extract_entity_source_lines(
    script_text: str,
    entity_ids: Sequence[str],
    scene_id: str = "",
) -> Tuple[List[int], str]:
    """Return 1-indexed `.kine` lines referencing `entity_ids` (or `scene_id`)."""
    lines = script_text.splitlines()
    hits: List[int] = []
    snippets: List[str] = []
    needles = [f"#{eid}" for eid in entity_ids if eid and eid != "scene"]
    for i, ln in enumerate(lines, start=1):
        s = ln.strip()
        if not s or s.startswith("//") or s.startswith("!ack"):
            continue
        matched = False
        if needles:
            for nd in needles:
                if re.search(rf"{re.escape(nd)}(?:\b|\.)", s):
                    matched = True
                    break
        elif scene_id and re.match(rf"^!scene\s+{re.escape(scene_id)}\b", s):
            matched = True
        if matched:
            hits.append(i)
            snippets.append(f"{i}:{s}")
    if not snippets and scene_id:
        for i, ln in enumerate(lines, start=1):
            s = ln.strip()
            if s.startswith("!scene") and scene_id in s:
                hits.append(i)
                snippets.append(f"{i}:{s}")
                break
    return hits[:12], "\n".join(snippets[:12])


def compute_ticket_signature(
    code: str,
    t_center_s: float,
    entity_ids: Sequence[str],
    scene_id: str,
    script_snippet: str,
) -> str:
    """Deterministic 8-hex SHA-256 signature bound to code, time bucket, and source."""
    payload = "|".join(
        [
            str(code).upper(),
            f"{round(float(t_center_s) * 20.0) / 20.0:.2f}",
            ",".join(sorted(str(e) for e in entity_ids if e)),
            str(scene_id or ""),
            script_snippet.strip(),
        ]
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:8]


# ---------------------------------------------------------------------------
# Ticket Data Structure & Causal Clustering
# ---------------------------------------------------------------------------


@dataclass
class RawSignal:
    code: str
    t_s: float
    entity_id: str
    scene_id: str
    severity: float
    evidence: str
    question: str
    frame_idx: Optional[int] = None
    hotspot_box_norm: Tuple[float, float, float, float] = (0.0, 0.0, 1.0, 1.0)


@dataclass
class HuntTicket:
    ticket_id: str
    tier: int
    primary_code: str
    symptom_codes: List[str]
    t_center_s: float
    t_window: Tuple[float, float]
    frame_idx: int
    entity_ids: List[str]
    scene_id: str
    source_lines: List[int]
    suspicion_score: float
    math_evidence: str
    question: str
    anti_shortcut_guardrail: str
    status: str  # OPEN | ACKED | ACK_EXPIRED | BLOCKED_TIER0
    sig: str
    hotspot_box_norm: Tuple[float, float, float, float] = (0.0, 0.0, 1.0, 1.0)
    strip_path: Optional[str] = None
    ack_reason: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "ticket_id": self.ticket_id,
            "tier": self.tier,
            "primary_code": self.primary_code,
            "symptom_codes": self.symptom_codes,
            "t_center_s": round(self.t_center_s, 3),
            "t_window": [round(self.t_window[0], 3), round(self.t_window[1], 3)],
            "frame_idx": self.frame_idx,
            "entity_ids": self.entity_ids,
            "scene_id": self.scene_id,
            "source_lines": self.source_lines,
            "suspicion_score": round(self.suspicion_score, 4),
            "math_evidence": self.math_evidence,
            "question": self.question,
            "anti_shortcut_guardrail": self.anti_shortcut_guardrail,
            "status": self.status,
            "sig": self.sig,
            "hotspot_box_norm": [round(x, 4) for x in self.hotspot_box_norm],
            "strip_path": self.strip_path,
            "ack_reason": self.ack_reason,
        }


def cluster_and_rank_tickets(
    signals: Sequence[RawSignal],
    script_text: str,
    categories: Sequence[str],
    fps: float = 30.0,
    top_k: int = 7,
    time_radius_s: float = 0.25,
) -> Tuple[List[HuntTicket], List[HuntTicket], List[HuntTicket]]:
    """Cluster co-occurring signals within `±time_radius_s` into Root-Cause Tickets.

    Returns `(tier0_tickets, tier1_top_tickets, tier2_hints)` sorted by descending
    suspicion score with content-hash `!ack` triage applied.
    """
    if not signals:
        return [], [], []

    acks = parse_ack_directives(script_text)
    sorted_sigs = sorted(signals, key=lambda s: (get_issue_tier(s.code), s.t_s, -s.severity))

    clusters: List[List[RawSignal]] = []
    for sig in sorted_sigs:
        tier = get_issue_tier(sig.code)
        placed = False
        for cl in clusters:
            c0 = cl[0]
            if get_issue_tier(c0.code) != tier:
                continue
            same_time = abs(sig.t_s - c0.t_s) <= time_radius_s
            same_ent = bool(sig.entity_id and c0.entity_id and sig.entity_id == c0.entity_id)
            if same_time and (same_ent or sig.scene_id == c0.scene_id or tier == 1):
                cl.append(sig)
                placed = True
                break
        if not placed:
            clusters.append([sig])

    t0_list: List[HuntTicket] = []
    t1_list: List[HuntTicket] = []
    t2_list: List[HuntTicket] = []

    for cl in clusters:
        cl_sorted = sorted(cl, key=lambda x: (-x.severity, x.t_s))
        primary = cl_sorted[0]
        tier = get_issue_tier(primary.code)
        symptom_codes = sorted({x.code for x in cl_sorted})
        ent_ids = sorted({x.entity_id for x in cl_sorted if x.entity_id})
        t_min = min(x.t_s for x in cl_sorted)
        t_max = max(x.t_s for x in cl_sorted)
        t_center = primary.t_s
        f_idx = primary.frame_idx if primary.frame_idx is not None else int(round(t_center * max(1.0, fps)))

        src_lines, snippet = _extract_entity_source_lines(script_text, ent_ids, primary.scene_id)
        sig_hash = compute_ticket_signature(primary.code, t_center, ent_ids, primary.scene_id, snippet)
        wg = get_genre_weight(primary.code, categories)
        score = compute_suspicion_score(primary.severity, wg, len(cl_sorted))

        # Apply content-hash `!ack` triage
        status = "BLOCKED_TIER0" if tier == 0 else "OPEN"
        ack_reason = ""
        if tier >= 1 and acks:
            for ak in acks:
                time_ok = (ak["t0"] - 0.15) <= t_center <= (ak["t1"] + 0.15)
                code_ok = ak["code"] in ("ALL", primary.code) or (ak["code"] in symptom_codes)
                targ_ok = (not ak["targets"]) or any(t in ent_ids for t in ak["targets"])
                if time_ok and code_ok and targ_ok:
                    if ak["sig"] and ak["sig"] == sig_hash:
                        status = "ACKED"
                        ack_reason = ak["reason"]
                    else:
                        status = "ACK_EXPIRED"
                        ack_reason = f"sig mismatch (got {ak['sig'] or 'missing'}, expected {sig_hash})"
                    break

        guardrail = _ANTI_SHORTCUT_RULES.get(
            primary.code,
            "Inspect the MVR strip before patching; avoid hiding defects behind broad waivers.",
        )
        tkt = HuntTicket(
            ticket_id="PENDING",
            tier=tier,
            primary_code=primary.code,
            symptom_codes=symptom_codes,
            t_center_s=t_center,
            t_window=(t_min, t_max),
            frame_idx=f_idx,
            entity_ids=ent_ids,
            scene_id=primary.scene_id,
            source_lines=src_lines,
            suspicion_score=score,
            math_evidence=primary.evidence,
            question=primary.question,
            anti_shortcut_guardrail=guardrail,
            status=status,
            sig=sig_hash,
            hotspot_box_norm=primary.hotspot_box_norm,
            ack_reason=ack_reason,
        )
        if tier == 0:
            t0_list.append(tkt)
        elif tier == 1:
            t1_list.append(tkt)
        else:
            t2_list.append(tkt)

    t0_list.sort(key=lambda t: (-t.suspicion_score, t.t_center_s))
    t1_list.sort(key=lambda t: (0 if t.status in ("OPEN", "ACK_EXPIRED") else 1, -t.suspicion_score, t.t_center_s))
    t2_list.sort(key=lambda t: (-t.suspicion_score, t.t_center_s))

    # Assign stable sequential ticket IDs
    for idx, tkt in enumerate(t0_list, start=1):
        tkt.ticket_id = f"T0-{idx:02d}"
    for idx, tkt in enumerate(t1_list, start=1):
        tkt.ticket_id = f"T1-{idx:02d}"
    for idx, tkt in enumerate(t2_list, start=1):
        tkt.ticket_id = f"T2-{idx:02d}"

    return t0_list, t1_list[: max(1, int(top_k))], t2_list


# ---------------------------------------------------------------------------
# Lens A — Analytic Script Hunters (Zero-Shot, Zero Rendering Needed)
# ---------------------------------------------------------------------------


def _eval_frame_map(graph: CompiledGraph, sid: str, t: float) -> Dict[str, Any]:
    _rsid, evals = evaluate_scene_frame(graph, float(t), scene_id=sid, include_global=True)
    return {ev.id: ev for ev in evals}


def hunt_script_analytics(
    graph: CompiledGraph,
    categories: Sequence[str],
    fps: float = 30.0,
) -> List[RawSignal]:
    """Scan a compiled `CompiledGraph` for objective & high-confidence analytic bugs."""
    signals: List[RawSignal] = []
    prog = graph.program
    canvas_w = float(max(1, prog.width))
    canvas_h = float(max(1, prog.height))
    canvas_half_w = 1000.0 * (canvas_w / max(canvas_h, _EPS)) / 2.0
    canvas_half_h = 500.0
    dt = 1.0 / max(1.0, float(fps))

    for sid, sc_start, sc_end in graph.schedule:
        chunk = graph.chunks.get(sid)
        if chunk is None:
            continue
        ent_ids = list(chunk.entity_ids)

        for eid in ent_ids:
            ent = prog.entities.get(eid)
            if ent is None:
                continue
            kind = str(ent.kind)
            role = str(ent.props.get("role", "content")).lower()
            if kind in ("null", "cam2d", "cam3d", "audio.src", "audio.bus", "data") or role == "anchor":
                continue

            span = graph.resolved_lifespans.get(eid, (sc_start, sc_end))
            t_in = float(max(sc_start, span[0]))
            t_out = float(min(sc_end, span[1]))
            if t_out <= t_in + _EPS:
                continue

            frame0 = _eval_frame_map(graph, sid, t_in)
            ev0 = frame0.get(eid)
            if ev0 is None:
                continue

            # 1) FX / Wipe on-screen birth check (Tier 0 invariant)
            if role == "fx" and kind in ("ellipse", "circle", "rect", "capsule", "polygon"):
                op0 = _sanitize_float(ev0.opacity, 1.0)
                if op0 >= 0.50:
                    hw, hh = _entity_half_extents_anc(ev0, graph.canvas)
                    bounds = compute_fx_birth_bounds(
                        ev0.pos_x, ev0.pos_y, hw, hh, ev0.rot_deg, canvas_half_w, canvas_half_h
                    )
                    frame1 = _eval_frame_map(graph, sid, min(t_out, t_in + 0.12))
                    ev1 = frame1.get(eid)
                    has_ramp = (op0 <= 0.15) or (max(abs(ev0.scale_x), abs(ev0.scale_y)) <= 0.15)
                    is_moving = ev1 is not None and (
                        math.hypot(ev1.pos_x - ev0.pos_x, ev1.pos_y - ev0.pos_y) > 25.0
                    )
                    if bounds["inside_canvas"] and bounds["coverage_pct"] >= 12.0 and not has_ramp and (t_in > sc_start + dt or is_moving):
                        signals.append(
                            RawSignal(
                                code="ERR_FX_ONSCREEN_SPAWN",
                                t_s=t_in,
                                entity_id=eid,
                                scene_id=sid,
                                severity=0.95,
                                evidence=(
                                    f"FX #{eid} born inside canvas at t={t_in:.2f}s: "
                                    f"pos.x={ev0.pos_x:.1f}, left={bounds['left_edge']:.1f}, "
                                    f"coverage={bounds['coverage_pct']:.1f}% (canvas ±{canvas_half_w:.0f} ANC), "
                                    f"opacity={op0:.2f}. Start outside at pos.x={bounds['recommended_pos_x']:.0f}."
                                ),
                                question=(
                                    f"f={int(round(t_in * fps))}: #{eid} spawns already covering "
                                    f"{bounds['coverage_pct']:.1f}% of the canvas. Should it enter from off-screen "
                                    f"(pos.x={bounds['recommended_pos_x']:.0f})?"
                                ),
                            )
                        )

            # 2) Cold Entry Momentum check (Tier 1 suspect)
            if role not in _NON_VISUAL_ROLES and role != "fx":
                op0 = _sanitize_float(ev0.opacity, 1.0)
                sc0 = max(abs(ev0.scale_x), abs(ev0.scale_y))
                if op0 >= 0.50 and sc0 >= 0.35:
                    t_end_probe = min(t_out, t_in + 0.65)
                    if t_end_probe > t_in + 2.0 * dt:
                        ts = np.linspace(t_in, t_end_probe, 10)
                        speeds: List[float] = []
                        scales: List[float] = []
                        opacities: List[float] = []
                        for ts_i in ts:
                            fm = _eval_frame_map(graph, sid, float(ts_i))
                            evi = fm.get(eid)
                            if evi is None:
                                continue
                            speeds.append(math.hypot(evi.vel_x, evi.vel_y))
                            scales.append(max(abs(evi.scale_x), abs(evi.scale_y)))
                            opacities.append(_sanitize_float(evi.opacity, 1.0))
                        if len(speeds) >= 3:
                            v_scale_peak = max(
                                abs(scales[i + 1] - scales[i]) / max(float(ts[i + 1] - ts[i]), _EPS)
                                for i in range(len(scales) - 1)
                            )
                            v_scale_init = abs(scales[1] - scales[0]) / max(float(ts[1] - ts[0]), _EPS)
                            v_pos_peak = max(speeds)
                            v_pos_init = speeds[0]
                            has_anim = (v_pos_peak > 45.0) or (v_scale_peak > 0.25)
                            has_op_ramp = opacities[0] <= 0.20
                            if has_anim and not has_op_ramp:
                                if v_scale_peak > 0.25:
                                    ratio = compute_entry_momentum_ratio(v_scale_init, v_scale_peak)
                                    metric_name = "scale_v"
                                    vi_val, vp_val = v_scale_init, v_scale_peak
                                else:
                                    ratio = compute_entry_momentum_ratio(v_pos_init, v_pos_peak)
                                    metric_name = "pos_v"
                                    vi_val, vp_val = v_pos_init, v_pos_peak
                                if ratio < 0.15:
                                    signals.append(
                                        RawSignal(
                                            code="COLD_ENTRY_MOMENTUM",
                                            t_s=t_in,
                                            entity_id=eid,
                                            scene_id=sid,
                                            severity=0.72,
                                            evidence=(
                                                f"#{eid} enters visible (op={op0:.2f}, scale={sc0:.2f}) at t={t_in:.2f}s "
                                                f"with cold start {metric_name}_init={vi_val:.2f} vs peak={vp_val:.2f} "
                                                f"(ratio={ratio:.2f} < 0.15)."
                                            ),
                                            question=(
                                                f"f={int(round(t_in * fps))}: #{eid} appears already on screen and then starts moving from rest. "
                                                f"Should it enter mid-curve / onset=snap, or animate in from scale=0?"
                                            ),
                                        )
                                    )

            # 3) Rig Axis Conflict (3D flip vs drastic parent 2D drop/rotate)
            parent_id = str(ent.props.get("parent", "") or "").lstrip("#") or None
            if parent_id and parent_id in prog.entities:
                ts_r = np.linspace(t_in, t_out, 12)
                child_rx: List[float] = []
                child_ry: List[float] = []
                par_y: List[float] = []
                par_rot: List[float] = []
                for tr_i in ts_r:
                    fm = _eval_frame_map(graph, sid, float(tr_i))
                    ce = fm.get(eid)
                    if ce is None:
                        continue
                    par_ent = prog.entities.get(parent_id)
                    pe = fm.get(parent_id)
                    if pe is None and par_ent is not None:
                        try:
                            pe = evaluate_entity_at(graph, par_ent, float(tr_i))
                        except Exception:
                            pe = None
                    child_rx.append(_sanitize_float(getattr(ce, "rot_x", ce.props.get("rot.x", 0.0)), 0.0))
                    child_ry.append(_sanitize_float(getattr(ce, "rot_y", ce.props.get("rot.y", 0.0)), 0.0))
                    par_y.append(_sanitize_float(pe.pos_y if pe is not None else ce.pos_y, 0.0))
                    par_rot.append(_sanitize_float(pe.rot_deg if pe is not None else ce.rot_deg, 0.0))
                if len(child_ry) >= 2:
                    d_rx = max(child_rx) - min(child_rx)
                    d_ry = max(child_ry) - min(child_ry)
                    d_py = max(par_y) - min(par_y)
                    d_prot = max(par_rot) - min(par_rot)
                    if max(d_rx, d_ry) >= 25.0 and (d_py >= 350.0 or d_prot >= 15.0):
                        signals.append(
                            RawSignal(
                                code="RIG_AXIS_CONFLICT",
                                t_s=t_in + 0.5 * (t_out - t_in),
                                entity_id=eid,
                                scene_id=sid,
                                severity=0.76,
                                evidence=(
                                    f"#{eid} performs 3D flip (Δrot.x={d_rx:.1f}°, Δrot.y={d_ry:.1f}°) while "
                                    f"parent #{parent_id} drops/rotates (Δpos.y={d_py:.0f} ANC, Δrot={d_prot:.1f}°)."
                                ),
                                question=(
                                    f"Does parent #{parent_id}'s drop/rotation break the 3D flip illusion of #{eid}? "
                                    f"Should the flip happen in place before exiting?"
                                ),
                            )
                        )

    signals.extend(hunt_mograph_v8_script_blindspots(prog, graph, fps=fps))
    return signals


def detect_camera_frustum_void_leaks(
    cam_samples: Sequence[Tuple[float, float, float, float, float]],
    world_w: float,
    world_h: float,
    view_w: float = 1920.0,
    view_h: float = 1080.0,
    tol_px: float = 2.0,
) -> List[Dict[str, Any]]:
    """Exact 2D OBB camera frustum coverage audit against world bounds.

    Each sample in `cam_samples` is `(t_s, cam_x, cam_y, cam_scale, cam_rot_deg)`.
    World bounds are centered at `(0, 0)` spanning `[-world_w/2 .. +world_w/2]` and
    `[-world_h/2 .. +world_h/2]`. At zoom `s`, the visible viewport spans
    `hw = view_w / (2*s)` and `hh = view_h / (2*s)` rotated by `cam_rot_deg`.
    Returns leak records for every timestamp where any frustum corner escapes world bounds.
    """
    half_ww = max(1.0, float(world_w) * 0.5)
    half_wh = max(1.0, float(world_h) * 0.5)
    vw = max(1.0, float(view_w))
    vh = max(1.0, float(view_h))
    leaks: List[Dict[str, Any]] = []
    for sample in cam_samples:
        t_s, cx, cy, sc, rot_d = sample
        s = max(1e-4, float(sc))
        hw = (vw * 0.5) / s
        hh = (vh * 0.5) / s
        rad = math.radians(float(rot_d))
        cr, sr = math.cos(rad), math.sin(rad)
        max_ov_x = 0.0
        max_ov_y = 0.0
        for sx in (-hw, hw):
            for sy in (-hh, hh):
                wx = float(cx) + sx * cr - sy * sr
                wy = float(cy) + sx * sr + sy * cr
                ov_x = max(0.0, abs(wx) - half_ww)
                ov_y = max(0.0, abs(wy) - half_wh)
                if ov_x > max_ov_x:
                    max_ov_x = ov_x
                if ov_y > max_ov_y:
                    max_ov_y = ov_y
        max_ov = max(max_ov_x, max_ov_y)
        if max_ov > float(tol_px):
            leaks.append(
                {
                    "t_s": round(float(t_s), 4),
                    "overflow_px": round(max_ov, 2),
                    "overflow_x": round(max_ov_x, 2),
                    "overflow_y": round(max_ov_y, 2),
                    "cam_scale": round(s, 4),
                    "cam_rot_deg": round(float(rot_d), 2),
                    "code": "WARN_CAM_FRUSTUM_VOID",
                }
            )
    return leaks


def hunt_mograph_v8_script_blindspots(
    prog: KineProgram,
    graph: Any,
    fps: float = 30.0,
) -> List[RawSignal]:
    """KINE v8.0 Script-Level Blindspot Hunter closing all 5 v1-v4 production failures:
      1. `ERR_GLIDE_BRICKWALL_STOP`: glide/longtail track ending into a dead velocity gap
      2. `WARN_CAM_DEAD_CHANNEL`: camera rotation frozen at 0 deg for >= 5s during active motion
      3. `ERR_MIRROR_EDGE_ARTIFACT`: `edge=mirror` used on UI/text worlds
      4. `WARN_STATIC_BAKED_WORLD`: active camera touring a large static `img` plate with 0 live UI
      5. `ERR_ELASTIC_ON_CAMERA`, `WARN_HARSH_FRAME1_ONSET`, `WARN_SHORT_SEQ_CHOP`, `WARN_ASCII_ICON_HACK`
    """
    from .curves import CURVE_PRESETS, detect_glide_brickwall_stops, lint_curve_for_role
    from .typography import detect_ascii_icon_hacks

    signals: List[RawSignal] = []
    has_text_or_ui = any(
        getattr(e, "kind", "") in ("text", "badge", "card", "button", "rect", "rrect")
        for e in prog.entities.values()
    )

    # Check 3: edge=mirror crutch on UI/text worlds
    prog_edge = str(getattr(prog, "edge_mode", "none") or "none").strip().lower()
    cam_entities = [e for e in prog.entities.values() if getattr(e, "kind", "") in ("cam2d", "camera")]
    cam_mirror = any(str(e.props.get("edge", "")).strip().lower() == "mirror" for e in cam_entities)
    if (prog_edge == "mirror" or cam_mirror) and has_text_or_ui:
        signals.append(
            RawSignal(
                code="ERR_MIRROR_EDGE_ARTIFACT",
                t_s=0.0,
                entity_id="camera",
                scene_id="",
                severity=0.92,
                evidence=(
                    "edge=mirror is enabled on a scene containing text/UI entities; camera tilt or zoom-out "
                    "will produce inverted/mirrored UI text along viewport borders."
                ),
                question="Remove edge=mirror and expand the world background (e.g. full-bleed bg + fx.dots/fx.grid) or use an OS transition?",
            )
        )

    # Check 5a: ASCII icon hacks in text entities
    for eid, ent in prog.entities.items():
        if getattr(ent, "kind", "") == "text":
            txt = str(ent.props.get("text", ent.props.get("content", "")) or "")
            hacks = detect_ascii_icon_hacks(txt)
            if hacks:
                first = hacks[0]
                signals.append(
                    RawSignal(
                        code="WARN_ASCII_ICON_HACK",
                        t_s=float(getattr(ent, "t_in", 0.0) or 0.0),
                        entity_id=eid,
                        scene_id=str(getattr(ent, "scene_id", "") or ""),
                        severity=0.68,
                        evidence=(
                            f"Text entity #{eid} contains ASCII icon hack '{first['match']}' "
                            f"(for {first['suggested_icon']}). {first['suggestion']}"
                        ),
                        question=f"Replace ASCII hack '{first['match']}' in #{eid} with a crisp vector icon or UTF-8 glyph?",
                    )
                )

    # Group tracks by (entity_id, prop)
    cam_ids = {e.id for e in cam_entities}
    tracks_by_key: Dict[Tuple[str, str], List[Any]] = {}
    for tr in getattr(prog, "tracks", []):
        key = (str(getattr(tr, "target_id", getattr(tr, "entity_id", ""))), str(getattr(tr, "prop", "")))
        tracks_by_key.setdefault(key, []).append(tr)

    # Check 1 & 5b: Brick-wall stops, Elastic-on-camera, Harsh Frame-1 onset, Short sequential chops
    cam_pos_dur_total = 0.0
    cam_rot_moved = False
    for (eid, prop), trs in tracks_by_key.items():
        is_cam = eid in cam_ids or eid in ("cam", "cam2d", "camera")
        eval_tuples = []
        short_seq_streak = 0
        prev_t1 = -1e9
        for tr in sorted(trs, key=lambda x: float(getattr(x, "t0", 0.0))):
            t0 = float(getattr(tr, "t0", 0.0))
            t1 = float(getattr(tr, "t1", t0))
            dur = max(0.0, t1 - t0)
            v0 = float(getattr(tr, "v_from", 0.0) or 0.0) if isinstance(getattr(tr, "v_from", 0.0), (int, float)) else 0.0
            v1 = float(getattr(tr, "v_to", 0.0) or 0.0) if isinstance(getattr(tr, "v_to", 0.0), (int, float)) else 0.0
            cname = str(getattr(tr, "curve_name", "am_main") or "am_main")
            spec = prog.curves.get(cname, CURVE_PRESETS.get(cname, CURVE_PRESETS["am_main"]))
            op = str(getattr(tr, "op", "") or "")
            lmode = str(getattr(tr, "loop_mode", "") or "")
            eval_tuples.append((t0, t1, v0, v1, spec, op, lmode))

            if is_cam:
                if prop in ("pos.x", "pos.y", "x", "y", "scale", "zoom"):
                    cam_pos_dur_total += dur
                if prop in ("rot", "rot.z", "rotation") and abs(v1 - v0) > 0.25:
                    cam_rot_moved = True
                # Lint curve for camera role
                for wmsg in lint_curve_for_role(spec, "camera"):
                    code = "ERR_ELASTIC_ON_CAMERA" if "ERR_ELASTIC_ON_CAMERA" in wmsg else "WARN_HARSH_FRAME1_ONSET"
                    signals.append(
                        RawSignal(
                            code=code,
                            t_s=t0,
                            entity_id=eid,
                            scene_id="",
                            severity=0.88 if code.startswith("ERR_") else 0.72,
                            evidence=f"#{eid}.{prop} [{t0:.2f}s..{t1:.2f}s]: {wmsg}",
                            question=f"Switch #{eid}.{prop} curve '{cname}' to ~am_main (or ~am_entry if directly post-cut)?",
                        )
                    )
                # Short sequential non-overlapping chops (< 0.60s)
                if dur > 0.0 and dur < 0.60 and t0 >= prev_t1 - 0.02:
                    short_seq_streak += 1
                else:
                    short_seq_streak = 0
                prev_t1 = max(prev_t1, t1)
                if short_seq_streak == 5:
                    signals.append(
                        RawSignal(
                            code="WARN_SHORT_SEQ_CHOP",
                            t_s=t0,
                            entity_id=eid,
                            scene_id="",
                            severity=0.70,
                            evidence=(
                                f"#{eid}.{prop} has >=5 consecutive short non-overlapping camera chops (<0.60s) around t={t0:.2f}s. "
                                f"Pro AM camera rigs average 1.2s-1.7s with 35%-90% overlap."
                            ),
                            question=f"Lengthen #{eid}.{prop} tracks to ~1.0s-1.6s and overlap consecutive moves with [overlap=50%]?",
                        )
                    )

        # Brick-wall stop check on this channel
        bw_hits = detect_glide_brickwall_stops(eval_tuples, fps=fps)
        for hit in bw_hits:
            signals.append(
                RawSignal(
                    code="ERR_GLIDE_BRICKWALL_STOP",
                    t_s=float(hit["t_stop_s"]),
                    entity_id=eid,
                    scene_id="",
                    severity=0.86,
                    evidence=(
                        f"#{eid}.{prop} ends with velocity {hit['v_before']:.2f} at t={hit['t_stop_s']:.2f}s "
                        f"using '{hit['curve_name']}' and drops by {hit['drop_fraction']*100:.0f}% to {hit['v_after']:.2f} "
                        f"on the next frame (brick-wall stop)."
                    ),
                    question=f"Overlap the next track on #{eid}.{prop} before t={hit['t_stop_s']:.2f}s or switch to ~am_main?",
                )
            )

    # Check 2: Dead camera rotation channel over long mograph timelines
    if cam_pos_dur_total >= 5.0 and not cam_rot_moved and cam_entities:
        signals.append(
            RawSignal(
                code="WARN_CAM_DEAD_CHANNEL",
                t_s=2.5,
                entity_id=cam_entities[0].id,
                scene_id="",
                severity=0.62,
                evidence=(
                    f"Camera position/zoom moves across {cam_pos_dur_total:.1f}s while cam.rot stays completely frozen at 0 deg."
                ),
                question="Add subtle overlapping micro-tilt (±2 deg to ±6 deg with ~am_main) so camera arcs feel organic?",
            )
        )

    # Check 4: Static Baked World ("Tour of Dead Screenshots")
    static_img_plates = [
        e for e in prog.entities.values()
        if getattr(e, "kind", "") in ("img", "image")
        and str(e.props.get("role", "")).lower() != "bg"
        and (float(e.props.get("w", 0.0) or 0.0) >= 800.0 or float(e.props.get("h", 0.0) or 0.0) >= 600.0)
    ]
    if static_img_plates and cam_pos_dur_total >= 1.5:
        live_fg_ids = {
            eid for (eid, _prop) in tracks_by_key.keys()
            if eid not in cam_ids and eid not in ("cam", "cam2d", "camera")
            and eid in prog.entities
            and getattr(prog.entities[eid], "kind", "") not in ("img", "image", "cam2d", "camera")
        }
        if len(live_fg_ids) == 0:
            signals.append(
                RawSignal(
                    code="WARN_STATIC_BAKED_WORLD",
                    t_s=1.0,
                    entity_id=static_img_plates[0].id,
                    scene_id="",
                    severity=0.84,
                    evidence=(
                        f"Camera tours {len(static_img_plates)} large static image plate(s) for {cam_pos_dur_total:.1f}s "
                        f"with 0 animated native foreground UI elements (Tour of Dead Screenshots)."
                    ),
                    question="Keep static chrome on plates, and animate focal UI elements natively (textprogress, arc, trim, cursor, toggles)?",
                )
            )

    return signals


# ---------------------------------------------------------------------------
# Lens A — Reference-Free Pixel Hunter (8×4 Patch-MAD + Accidental Blank Flash)
# ---------------------------------------------------------------------------


def hunt_video_self_deltas(
    frames: Sequence[np.ndarray],
    fps: float = 30.0,
    scene_cuts_s: Sequence[float] = (),
    patch_mad_thresh: float = 0.28,
    blank_std_thresh: float = 0.012,
    active_std_thresh: float = 0.035,
) -> List[RawSignal]:
    """Reference-free pixel anomaly detector over decoded frames `OUT`."""
    n = len(frames)
    if n < 2:
        return []

    signals: List[RawSignal] = []
    luma_stds = [compute_frame_luminance_std(f) for f in frames]

    # 1) Sudden Patch-MAD spikes (pop-in or unmasked hard cut)
    for i in range(1, n):
        t_cur = float(i) / max(1.0, fps)
        pm, _pmap, pbox = compute_patch_mad_map(frames[i - 1], frames[i], grid_x=8, grid_y=4)
        near_seam = any(abs(t_cur - sc_t) <= (2.5 / max(1.0, fps)) for sc_t in scene_cuts_s)
        if pm >= patch_mad_thresh:
            code = "HARD_CUT_SHOCK" if near_seam else "LOCAL_POP_IMPULSE"
            sev = min(1.0, 0.55 + pm)
            signals.append(
                RawSignal(
                    code=code,
                    t_s=t_cur,
                    entity_id="scene" if near_seam else "",
                    scene_id="",
                    severity=sev,
                    evidence=f"Self-delta 8x4 Patch-MAD={pm:.3f} (thresh={patch_mad_thresh:.2f}) at f={i-1}->{i} ({t_cur:.2f}s).",
                    question=(
                        f"f={i-1}->{i} ({t_cur:.2f}s): sharp visual jump (Patch-MAD={pm:.2f}) in the red box. "
                        f"Is this cut/pop-in intentional?"
                    ),
                    frame_idx=i,
                    hotspot_box_norm=pbox,
                )
            )

    # 2) Accidental blank flash (1..5 near-flat frames between active frames)
    i = 1
    while i < n - 1:
        if luma_stds[i] < blank_std_thresh and luma_stds[i - 1] >= active_std_thresh:
            j = i
            while j < n and luma_stds[j] < blank_std_thresh:
                j += 1
            run_len = j - i
            if 1 <= run_len <= 5 and j < n and luma_stds[j] >= active_std_thresh:
                t_cur = float(i) / max(1.0, fps)
                signals.append(
                    RawSignal(
                        code="BLANK_FLASH",
                        t_s=t_cur,
                        entity_id="scene",
                        scene_id="",
                        severity=0.88,
                        evidence=(
                            f"Accidental blank flash for {run_len} frame(s) at f={i}..{j-1} "
                            f"(std={min(luma_stds[i:j]):.4f} between active {luma_stds[i-1]:.3f} -> {luma_stds[j]:.3f})."
                        ),
                        question=f"f={i}..{j-1}: blank gap appears between two active shots. Should the outgoing tail extend?",
                        frame_idx=i,
                    )
                )
            i = j
        else:
            i += 1

    return signals


# ---------------------------------------------------------------------------
# Lens B — Reference Pre-Coding Radar (`kine hunt-ref`)
# ---------------------------------------------------------------------------


def hunt_reference_video_frames(
    ref_frames: Sequence[np.ndarray],
    fps: float = 30.0,
    top_k: int = 12,
) -> List[Dict[str, Any]]:
    """Analyze a reference video frame sequence to identify transition hotspots."""
    n = len(ref_frames)
    if n < 2:
        return []

    events: List[Dict[str, Any]] = []
    for i in range(1, n):
        t_cur = float(i) / max(1.0, fps)
        pm, _pmap, pbox = compute_patch_mad_map(ref_frames[i - 1], ref_frames[i], grid_x=8, grid_y=4)
        global_mad = float(np.mean(np.abs(_as_float_rgb(ref_frames[i - 1]) - _as_float_rgb(ref_frames[i]))))
        flow = compute_dense_flow_centroid(ref_frames[i - 1], ref_frames[i])

        score = max(pm, min(1.0, flow["speed"] / 80.0), abs(flow["divergence"]) * 1.4)
        if score < 0.20:
            continue

        if global_mad >= 0.28 and flow["confidence"] < 0.25:
            kind = "TRUE_HARD_CUT"
            guidance = "Hard cut detected; a separate `!scene` block is allowed here."
        elif abs(flow["divergence"]) >= 0.16:
            kind = "ZOOM_OR_3D_WARP"
            guidance = "Zoom/perspective warp detected; keep in ONE continuous `!scene` and inspect flip/zoom axis."
        elif flow["speed"] >= 12.0 and flow["confidence"] >= 0.22:
            kind = "CONTINUOUS_PAN_OR_WHIP"
            guidance = "Continuous camera motion detected; DO NOT split into separate `!scene` blocks."
        else:
            kind = "LOCAL_ACTION_OR_WIPE"
            guidance = "Localized wipe or pop event detected; inspect exact entry edge & direction on the strip."

        events.append(
            {
                "frame_idx": i,
                "t_s": round(t_cur, 3),
                "kind": kind,
                "score": round(score, 4),
                "patch_mad": round(pm, 4),
                "global_mad": round(global_mad, 4),
                "flow_dx": round(flow["dx"], 2),
                "flow_dy": round(flow["dy"], 2),
                "flow_speed": round(flow["speed"], 2),
                "flow_conf": round(flow["confidence"], 3),
                "divergence": round(flow["divergence"], 3),
                "peak_box_norm": [round(x, 4) for x in pbox],
                "guidance": guidance,
            }
        )

    # Deduplicate events within ±0.25s keeping highest score
    events.sort(key=lambda e: -e["score"])
    kept: List[Dict[str, Any]] = []
    for ev in events:
        if all(abs(ev["t_s"] - k["t_s"]) > 0.25 for k in kept):
            kept.append(ev)
        if len(kept) >= max(1, int(top_k)):
            break
    kept.sort(key=lambda e: e["t_s"])
    return kept


def hunt_differential_frames(
    ref_frames: Sequence[np.ndarray],
    out_frames: Sequence[np.ndarray],
    fps: float = 30.0,
    scene_cuts_s: Sequence[float] = (),
) -> List[RawSignal]:
    """Compare `REF` vs `OUT` for unmotivated scene splits and inverted motion."""
    n = min(len(ref_frames), len(out_frames))
    if n < 2:
        return []

    signals: List[RawSignal] = []

    # 1) Unmotivated scene splits (`.kine` splits where REF flows continuously)
    for sc_t in scene_cuts_s:
        fi = int(round(sc_t * max(1.0, fps)))
        if 1 <= fi < n:
            rf = compute_dense_flow_centroid(ref_frames[fi - 1], ref_frames[fi])
            rg_mad = float(np.mean(np.abs(_as_float_rgb(ref_frames[fi - 1]) - _as_float_rgb(ref_frames[fi]))))
            ref_is_hard_cut = rg_mad >= 0.28 and rf["confidence"] < 0.25
            if not ref_is_hard_cut:
                pm_out, _pm, pbox = compute_patch_mad_map(out_frames[fi - 1], out_frames[fi], 8, 4)
                if pm_out >= 0.16:
                    signals.append(
                        RawSignal(
                            code="ERR_UNMOTIVATED_SCENE_SPLIT",
                            t_s=sc_t,
                            entity_id="scene",
                            scene_id="",
                            severity=0.90,
                            evidence=(
                                f"!scene seam at t={sc_t:.2f}s (f={fi}) creates jump (out Patch-MAD={pm_out:.3f}) "
                                f"while REF is continuous (global_MAD={rg_mad:.3f}, flow_speed={rf['speed']:.1f} px/f)."
                            ),
                            question=f"f={fi}: REF transitions continuously here, not as a cut. Merge into one continuous cam2d !scene?",
                            frame_idx=fi,
                            hotspot_box_norm=pbox,
                        )
                    )

    # 2) Direction inversion & v7.0 impulse sharpness tracking between REF and OUT
    ref_speeds: List[float] = [0.0]
    out_speeds: List[float] = [0.0]
    for i in range(1, n):
        rf = compute_dense_flow_centroid(ref_frames[i - 1], ref_frames[i])
        of = compute_dense_flow_centroid(out_frames[i - 1], out_frames[i])
        ref_speeds.append(float(rf["speed"]))
        out_speeds.append(float(of["speed"]))
        if rf["speed"] >= 6.0 and of["speed"] >= 6.0 and rf["confidence"] >= 0.25 and of["confidence"] >= 0.25:
            cos_sim = (rf["dx"] * of["dx"] + rf["dy"] * of["dy"]) / max(rf["speed"] * of["speed"], _EPS)
            if cos_sim < -0.35:
                t_cur = float(i) / max(1.0, fps)
                signals.append(
                    RawSignal(
                        code="DIRECTION_INVERTED",
                        t_s=t_cur,
                        entity_id="camera",
                        scene_id="",
                        severity=0.92,
                        evidence=(
                            f"Inverted flow at f={i} ({t_cur:.2f}s): cos={cos_sim:.2f} "
                            f"(REF dx={rf['dx']:.1f},dy={rf['dy']:.1f} vs OUT dx={of['dx']:.1f},dy={of['dy']:.1f})."
                        ),
                        question=f"f={i}: motion direction opposes REF strip (cos={cos_sim:.2f}). Flip cam2d/object delta sign?",
                        frame_idx=i,
                    )
                )

    # v7.0: Tier-1 Impulse Sharpness Audit (detects over-smoothed / floaty motion vs snappy REF)
    if n >= 7:
        from .temporal.kinematics_tracker import compare_impulse_sharpness

        times_s = [float(i) / max(1.0, float(fps)) for i in range(n)]
        ref_cum = np.cumsum(np.array(ref_speeds, dtype=np.float64))
        out_cum = np.cumsum(np.array(out_speeds, dtype=np.float64))
        if float(ref_cum[-1]) >= 8.0 and float(out_cum[-1]) >= 4.0:
            imp = compare_impulse_sharpness(ref_cum, out_cum, times_s)
            if imp.get("over_smoothed", False):
                peak_i = int(min(max(1, round(float(imp.get("ref_peak_at", 0.5)) * (n - 1))), n - 1))
                t_peak = peak_i / max(1.0, float(fps))
                signals.append(
                    RawSignal(
                        code="SUSPECT_OVER_SMOOTHED_IMPULSE",
                        t_s=t_peak,
                        entity_id="camera",
                        scene_id="",
                        severity=0.80,
                        evidence=(
                            f"Over-smoothed impulse near f={peak_i} ({t_peak:.2f}s): "
                            f"REF gamma={imp['ref_gamma']:.2f} vs OUT gamma={imp['cand_gamma']:.2f} "
                            f"(ratio={imp['gamma_ratio']:.2f}, peak_vel_ratio={imp['peak_ratio']:.2f})."
                        ),
                        question=(
                            f"f={peak_i}: OUT impulse is flatter than REF (gamma {imp['cand_gamma']:.2f} vs {imp['ref_gamma']:.2f}). "
                            f"Sharpen curve (e.g. ease:snap/expo) or !ack if intentional?"
                        ),
                        frame_idx=peak_i,
                    )
                )

        # v8.0: Sliding-Window Impulse & Floaty-Drift Audit (immune to sparse whip-pan masking)
        from .temporal.kinematics_tracker import compare_windowed_impulse_sharpness

        w_imp = compare_windowed_impulse_sharpness(ref_speeds, out_speeds, fps=float(fps), window_s=3.0, step_s=1.0)
        if w_imp.get("over_smoothed", False) and w_imp.get("worst_window"):
            ww = w_imp["worst_window"]
            w_fi = int(min(max(1, ww["frame_mid"]), n - 1))
            w_t = w_fi / max(1.0, float(fps))
            signals.append(
                RawSignal(
                    code="SUSPECT_OVER_SMOOTHED_WINDOW",
                    t_s=w_t,
                    entity_id="camera",
                    scene_id="",
                    severity=0.84,
                    evidence=(
                        f"Windowed floaty-drift detected in {w_imp['flagged_windows']}/{w_imp['active_windows']} active windows "
                        f"(worst [{ww['t_start_s']:.2f}s..{ww['t_end_s']:.2f}s]: gamma_ratio={ww['gamma_ratio']:.2f}, "
                        f"mean_accel_ratio={ww['mean_accel_ratio']:.2f}, p95_accel_ratio={ww['p95_accel_ratio']:.2f}, "
                        f"mid_mush OUT={ww['cand_mid_mush']:.2f} vs REF={ww['ref_mid_mush']:.2f})."
                    ),
                    question=(
                        f"Window [{ww['t_start_s']:.2f}s..{ww['t_end_s']:.2f}s] is over-smoothed/floaty even if whip-pans exist elsewhere. "
                        f"Replace ~drift with overlapping ~am_main (0.42,0,0,1) moves?"
                    ),
                    frame_idx=w_fi,
                )
            )

    return signals


# ---------------------------------------------------------------------------
# Minimal Visual Repro (MVR) Strip Renderer
# ---------------------------------------------------------------------------


def _make_heatmap_rgb(frame_prev: np.ndarray, frame_cur: np.ndarray) -> np.ndarray:
    a = _as_float_rgb(frame_prev)
    b = _as_float_rgb(frame_cur)
    diff = np.mean(np.abs(a - b), axis=2)
    diff_n = np.clip(diff * 2.5, 0.0, 1.0)
    # High-contrast magma-like RGB ramp (pure NumPy)
    r = np.clip(diff_n * 2.2, 0.0, 1.0)
    g = np.clip(diff_n * 1.4 - 0.3, 0.0, 1.0)
    bl = np.clip(0.25 * (1.0 - diff_n) + np.maximum(0.0, diff_n - 0.7) * 1.5, 0.0, 1.0)
    return (np.stack([r, g, bl], axis=-1) * 255.0).astype(np.uint8)


def render_mvr_strip(
    top_frames: Sequence[np.ndarray],
    bottom_frames: Sequence[np.ndarray],
    frame_indices: Sequence[int],
    fps: float,
    hotspot_box_norm: Tuple[float, float, float, float],
    title: str,
    subtitle: str,
    top_label: str,
    bottom_label: str,
    out_path: Path,
    tile_w: int = 240,
) -> str:
    """Render a compact 2-row MVR PNG strip (`REF|OUT` or `OUT|Δ-Heatmap`)."""
    n = max(1, min(len(top_frames), len(bottom_frames)))
    sample0 = _as_float_rgb(top_frames[0])
    h0, w0, _ = sample0.shape
    tile_h = max(60, int(round(tile_w * (float(h0) / float(max(1, w0))))))
    pad = 8
    header_h = 54
    label_w = 56
    canvas_w = label_w + n * tile_w + (n + 1) * pad
    canvas_h = header_h + 2 * tile_h + 3 * pad + 18

    canvas = Image.new("RGB", (canvas_w, canvas_h), (15, 20, 28))
    draw = ImageDraw.Draw(canvas)
    draw.text((12, 10), title[:110], fill=(241, 245, 249))
    draw.text((12, 30), subtitle[:135], fill=(148, 163, 184))

    y_top = header_h + pad
    y_bot = y_top + tile_h + pad
    draw.text((8, y_top + tile_h // 2 - 6), top_label, fill=(96, 165, 250))
    draw.text((8, y_bot + tile_h // 2 - 6), bottom_label, fill=(248, 113, 113))

    bx0, by0, bx1, by1 = hotspot_box_norm
    draw_box = (bx1 - bx0) < 0.99 or (by1 - by0) < 0.99

    for idx in range(n):
        x0 = label_w + pad + idx * (tile_w + pad)
        t_img = Image.fromarray((_as_float_rgb(top_frames[idx]) * 255).astype(np.uint8)).resize((tile_w, tile_h), Image.BILINEAR)
        b_img = Image.fromarray((_as_float_rgb(bottom_frames[idx]) * 255).astype(np.uint8)).resize((tile_w, tile_h), Image.BILINEAR)
        canvas.paste(t_img, (x0, y_top))
        canvas.paste(b_img, (x0, y_bot))

        if draw_box:
            rx0 = x0 + int(bx0 * tile_w)
            ry0 = y_bot + int(by0 * tile_h)
            rx1 = x0 + int(bx1 * tile_w)
            ry1 = y_bot + int(by1 * tile_h)
            draw.rectangle([rx0, ry0, rx1, ry1], outline=(239, 68, 68), width=2)

        fi = frame_indices[idx] if idx < len(frame_indices) else idx
        ts = float(fi) / max(1.0, fps)
        draw.text((x0 + 4, y_bot + tile_h + 2), f"f={fi} ({ts:.2f}s)", fill=(203, 213, 225))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, format="PNG")
    return str(out_path)


# ---------------------------------------------------------------------------
# Video Frame Decoder (FFmpeg Streaming, Full Duration or Cap)
# ---------------------------------------------------------------------------


def decode_video_frames(
    video_path: str,
    max_width: int = 320,
    max_frames: int = 0,
) -> Tuple[List[np.ndarray], float]:
    """Decode video frames via FFmpeg into RGB uint8 arrays at compact resolution."""
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        raise RuntimeError("ffmpeg/ffprobe required for decoding video files.")
    probe = subprocess.run(
        [
            "ffprobe", "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=width,height,r_frame_rate",
            "-of", "json", video_path,
        ],
        capture_output=True, text=True, check=True,
    )
    info = json.loads(probe.stdout)["streams"][0]
    src_w, src_h = int(info["width"]), int(info["height"])
    num, den = info["r_frame_rate"].split("/")
    fps = float(num) / max(float(den), _EPS)

    scale = min(1.0, float(max_width) / float(max(src_w, 1)))
    tw = max(16, (int(round(src_w * scale)) // 2) * 2)
    th = max(16, (int(round(src_h * scale)) // 2) * 2)

    cmd = [
        "ffmpeg", "-v", "error", "-i", video_path,
        "-vf", f"scale={tw}:{th}",
        "-f", "rawvideo", "-pix_fmt", "rgb24",
    ]
    if max_frames > 0:
        cmd.extend(["-frames:v", str(int(max_frames))])
    cmd.append("-")

    proc = subprocess.run(cmd, capture_output=True, check=True)
    frame_bytes = tw * th * 3
    total = len(proc.stdout) // frame_bytes
    if total == 0:
        return [], fps
    arr = np.frombuffer(proc.stdout[: total * frame_bytes], dtype=np.uint8).reshape((total, th, tw, 3))
    return [arr[i] for i in range(total)], fps


# ---------------------------------------------------------------------------
# High-Level Orchestrators: `run_visual_hunt` & `run_ref_radar`
# ---------------------------------------------------------------------------


def run_visual_hunt(
    script_path: Optional[str] = None,
    video_path: Optional[str] = None,
    ref_path: Optional[str] = None,
    categories: Optional[Sequence[str]] = None,
    top_k: int = 7,
    out_dir: str = "hunt_report",
    micro_render: bool = False,
    script_text: Optional[str] = None,
    out_frames_override: Optional[Sequence[np.ndarray]] = None,
    ref_frames_override: Optional[Sequence[np.ndarray]] = None,
    fps_override: Optional[float] = None,
    deactive: Optional[Any] = None,
) -> Dict[str, Any]:
    """Run the full Dual-Lens KINE v6.0 Visual Bug Hunter pipeline."""
    from .deactive import is_module_deactivated
    deact = is_module_deactivated(
        "hunter",
        script_text=script_text,
        script_path=script_path,
        cli_deactive=deactive,
    )
    if deact is not None:
        return {
            "kine_version": "8.0.0",
            "mode": "deactivated",
            "categories": [],
            "status": "DEACTIVATED",
            "deactivated": True,
            "active_deactivations": deact,
            "raw_signal_count": 0,
            "tier0_count": 0,
            "tier1_open_count": 0,
            "tier1_acked_count": 0,
            "tier2_count": 0,
            "tier0_blockers": [],
            "tier1_tickets": [],
            "tier2_hints": [],
        }
    out_p = Path(out_dir)
    out_p.mkdir(parents=True, exist_ok=True)
    tickets_dir = out_p / "tickets"
    tickets_dir.mkdir(parents=True, exist_ok=True)

    raw_signals: List[RawSignal] = []
    scene_cuts_s: List[float] = []
    fps = float(fps_override or 30.0)
    src_text = script_text or ""
    cats: List[str] = list(categories) if categories else []

    graph: Optional[CompiledGraph] = None
    if script_path or script_text is not None:
        if script_path and script_text is None:
            src_text = Path(script_path).read_text(encoding="utf-8")
        prog = parse_kine(src_text)
        fps = float(fps_override or prog.fps or 30.0)
        graph = compile_graph(prog, base_dir=Path(script_path).parent if script_path else None)
        if not cats:
            cats, _is_exp_cats = resolve_verify_categories(graph, None)

        # Scene seam timestamps (excluding first scene start)
        scene_cuts_s = [float(s0) for _sid, s0, _s1 in graph.schedule[1:]]

        # 1) Analytic hunters (FX spawn, cold entry momentum, 3D/2D rig conflict)
        raw_signals.extend(hunt_script_analytics(graph, cats, fps=fps))

        # 2) Reuse full KINE v5.9+ scene inspector (with cam2 -> _c2 fix!)
        insp = inspect_time_range(
            graph,
            t_start=0.0,
            t_end=float(max(0.1, prog.duration)),
            step_sec=0.25,
            categories=cats,
        )
        for iss in insp.get("issues", []):
            raw_signals.append(
                RawSignal(
                    code=str(iss.get("code", "WARN_UNKNOWN")),
                    t_s=float(iss.get("t_s", 0.0)),
                    entity_id=str(iss.get("entity", "")),
                    scene_id="",
                    severity=0.92 if iss.get("severity") == "ERROR" else 0.68,
                    evidence=str(iss.get("message", "")),
                    question=f"{iss.get('fix_hint', 'Inspect the MVR strip and apply a surgical !patch.')}",
                )
            )

    # Load video frames if provided
    out_frames: List[np.ndarray] = list(out_frames_override) if out_frames_override is not None else []
    ref_frames: List[np.ndarray] = list(ref_frames_override) if ref_frames_override is not None else []

    if not out_frames and video_path and os.path.exists(video_path):
        out_frames, fps_v = decode_video_frames(video_path, max_width=320, max_frames=0)
        fps = fps_v
    if not ref_frames and ref_path and os.path.exists(ref_path):
        ref_frames, _ = decode_video_frames(ref_path, max_width=320, max_frames=0)

    mode = "differential" if ref_frames else "zero_shot"

    # Lens A pixel self-deltas
    if out_frames:
        raw_signals.extend(hunt_video_self_deltas(out_frames, fps=fps, scene_cuts_s=scene_cuts_s))

    # Lens B differential checks
    if ref_frames and out_frames:
        raw_signals.extend(hunt_differential_frames(ref_frames, out_frames, fps=fps, scene_cuts_s=scene_cuts_s))

    t0_list, t1_top, t2_hints = cluster_and_rank_tickets(
        raw_signals, src_text, cats, fps=fps, top_k=top_k
    )

    # Optional pre-render micro-hunt: render 5 frames around top tickets when no video is given
    raster_fn: Optional[Callable[[float], np.ndarray]] = None
    if micro_render and not out_frames and graph is not None:
        try:
            from .rasterizer import render_frame_rgb8
            _sc = min(1.0, 320.0 / float(max(1, graph.program.width)))

            def _micro_frame(t_sec: float) -> np.ndarray:
                return render_frame_rgb8(graph, t_sec, scale=_sc)

            raster_fn = _micro_frame
        except Exception:
            raster_fn = None

    # Generate MVR PNG strips for Tier 0 + Tier 1 tickets
    for tkt in (t0_list + t1_top):
        fi = tkt.frame_idx
        f_indices = [max(0, fi + d) for d in (-2, -1, 0, 1, 2)]
        top_seq: List[np.ndarray] = []
        bot_seq: List[np.ndarray] = []

        if ref_frames and out_frames:
            max_i = min(len(ref_frames), len(out_frames)) - 1
            f_indices = [min(max_i, max(0, idx)) for idx in f_indices]
            top_seq = [ref_frames[idx] for idx in f_indices]
            bot_seq = [out_frames[idx] for idx in f_indices]
            t_lbl, b_lbl = "REF", "OUT"
        elif out_frames:
            max_i = len(out_frames) - 1
            f_indices = [min(max_i, max(0, idx)) for idx in f_indices]
            top_seq = [out_frames[idx] for idx in f_indices]
            bot_seq = [_make_heatmap_rgb(out_frames[max(0, idx - 1)], out_frames[idx]) for idx in f_indices]
            t_lbl, b_lbl = "OUT", "DELTA"
        elif raster_fn is not None:
            seq = [raster_fn(float(idx) / max(1.0, fps)) for idx in f_indices]
            top_seq = seq
            bot_seq = [_make_heatmap_rgb(seq[max(0, k - 1)], seq[k]) for k in range(len(seq))]
            t_lbl, b_lbl = "MICRO", "DELTA"

        if top_seq and bot_seq:
            strip_file = tickets_dir / f"{tkt.ticket_id}_{tkt.primary_code}_{tkt.t_center_s:.2f}s.png"
            tkt.strip_path = render_mvr_strip(
                top_seq,
                bot_seq,
                f_indices,
                fps,
                tkt.hotspot_box_norm,
                f"[{tkt.ticket_id} | T{tkt.tier}] {tkt.primary_code} @ {tkt.t_center_s:.2f}s (S={tkt.suspicion_score:.2f})",
                tkt.math_evidence,
                t_lbl,
                b_lbl,
                strip_file,
            )

    open_t1 = [t for t in t1_top if t.status in ("OPEN", "ACK_EXPIRED")]
    status = "BLOCKED_TIER0" if t0_list else ("NEEDS_TRIAGE" if open_t1 else "PASS")

    report = {
        "kine_version": "8.0.0",
        "mode": mode,
        "categories": cats,
        "status": status,
        "raw_signal_count": len(raw_signals),
        "tier0_count": len(t0_list),
        "tier1_open_count": len(open_t1),
        "tier1_acked_count": len([t for t in t1_top if t.status == "ACKED"]),
        "tier2_count": len(t2_hints),
        "tier0_blockers": [t.to_dict() for t in t0_list],
        "tier1_tickets": [t.to_dict() for t in t1_top],
        "tier2_hints": [t.to_dict() for t in t2_hints],
    }

    (out_p / "triage_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    (out_p / "triage_report.md").write_text(_format_triage_markdown(report), encoding="utf-8")
    return report


def run_ref_radar(
    ref_path: str,
    out_dir: str = "ref_radar",
    top_k: int = 12,
    max_frames: int = 0,
    ref_frames_override: Optional[Sequence[np.ndarray]] = None,
    fps_override: Optional[float] = None,
    script_path: Optional[str] = None,
    script_text: Optional[str] = None,
    deactive: Optional[Any] = None,
) -> Dict[str, Any]:
    """Generate pre-coding transition strips & falsification prompts for a reference video."""
    from .deactive import is_module_deactivated
    deact = is_module_deactivated(
        "hunter",
        script_text=script_text,
        script_path=script_path,
        cli_deactive=deactive,
    )
    if deact is not None:
        return {
            "kine_version": "8.0.0",
            "status": "DEACTIVATED",
            "deactivated": True,
            "active_deactivations": deact,
            "fps": 0.0,
            "frames_scanned": 0,
            "events_count": 0,
            "events": [],
        }
    out_p = Path(out_dir)
    out_p.mkdir(parents=True, exist_ok=True)

    if ref_frames_override is not None:
        frames = list(ref_frames_override)
        fps = float(fps_override or 30.0)
    else:
        frames, fps = decode_video_frames(ref_path, max_width=320, max_frames=max_frames)

    events = hunt_reference_video_frames(frames, fps=fps, top_k=top_k)
    for idx, ev in enumerate(events, start=1):
        fi = int(ev["frame_idx"])
        f_indices = [min(len(frames) - 1, max(0, fi + d)) for d in (-2, -1, 0, 1, 2, 3)]
        top_seq = [frames[k] for k in f_indices]
        bot_seq = [_make_heatmap_rgb(frames[max(0, k - 1)], frames[k]) for k in f_indices]
        strip_file = out_p / f"radar_{idx:02d}_{ev['t_s']:.2f}s_{ev['kind']}.png"
        ev["strip_path"] = render_mvr_strip(
            top_seq,
            bot_seq,
            f_indices,
            fps,
            tuple(ev["peak_box_norm"]),
            f"[RADAR #{idx:02d}] {ev['kind']} @ {ev['t_s']:.2f}s (f={fi})",
            ev["guidance"],
            "REF",
            "DELTA",
            strip_file,
        )

    summary = {
        "kine_version": "8.0.0",
        "fps": round(fps, 3),
        "frames_scanned": len(frames),
        "events_count": len(events),
        "events": events,
    }
    (out_p / "ref_radar.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    md_lines = [
        "# KINE v6.0 Pre-Coding Reference Radar",
        f"- Scanned: `{len(frames)}` frames @ `{fps:.2f} fps`",
        f"- Transitions / hotspots flagged: `{len(events)}`",
        "",
    ]
    for idx, ev in enumerate(events, start=1):
        md_lines.append(f"## Radar #{idx:02d} — `{ev['kind']}` @ `{ev['t_s']:.2f}s` (f={ev['frame_idx']})")
        md_lines.append(f"- Flow: `dx={ev['flow_dx']}, dy={ev['flow_dy']}, speed={ev['flow_speed']} px/f, div={ev['divergence']}`")
        md_lines.append(f"- Strip: `{ev.get('strip_path', '')}`")
        md_lines.append(f"- Rule: {ev['guidance']}")
        md_lines.append("")
    (out_p / "ref_radar.md").write_text("\n".join(md_lines), encoding="utf-8")
    return summary


def _format_triage_markdown(report: Dict[str, Any]) -> str:
    lines = [
        f"# KINE v6.0 Visual Hunter Triage Card — `{report['status']}`",
        f"- Mode: `{report['mode']}` | Categories: `{', '.join(report['categories']) or 'auto'}`",
        f"- Signals: `{report['raw_signal_count']}` raw → `{report['tier0_count']}` Tier-0 blockers, "
        f"`{report['tier1_open_count']}` Tier-1 open, `{report['tier1_acked_count']}` ACKed, "
        f"`{report['tier2_count']}` Tier-2 hints",
        "",
    ]
    for grp_name, key in (("Tier 0 — Physics Invariants (Hard Block)", "tier0_blockers"), ("Tier 1 — Visual Suspects (Top-K Triage)", "tier1_tickets")):
        items = report.get(key, [])
        if not items:
            continue
        lines.append(f"## {grp_name}")
        for t in items:
            lines.append(f"### `{t['ticket_id']}` [{t['status']}] `{t['primary_code']}` @ `{t['t_center_s']:.2f}s` (S={t['suspicion_score']:.2f}, sig=`{t['sig']}`)")
            lines.append(f"- Entities: `{', '.join(t['entity_ids']) or 'scene'}` | Lines: `{t['source_lines']}`")
            lines.append(f"- Evidence: {t['math_evidence']}")
            lines.append(f"- Question: {t['question']}")
            lines.append(f"- Guardrail: {t['anti_shortcut_guardrail']}")
            if t.get("strip_path"):
                lines.append(f"- Strip: `{t['strip_path']}`")
            if t.get("ack_reason"):
                lines.append(f"- Ack note: {t['ack_reason']}")
            lines.append("")
    return "\n".join(lines)
