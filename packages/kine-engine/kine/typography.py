"""Deterministic CPU Typography, Layout Oracle, tnum Fallback, Knuth-Plass Wrapping,
Analytical Vector Outlines, Mechanical Odometer Drum & Per-Unit Layout Boxes.

Implements KINE-SSA v4.0 typography invariants (Agent 5 ratified):
- Exact ink_box vs typo_box measurement in ANC-1000 rational space.
- Single terminal 26.6 subpixel snap + Tier-2 integer baseline snap for static text < 48px.
- Automatic OpenType `tnum` check via fontTools/advance metrics + Synthetic Tabular Cell fallback.
- 5-Slot Decimal-Point Anchoring: [prefix][int ->][.][<- frac][suffix] (zero horizontal jitter).
- Knuth-Plass balanced dynamic programming line wrapping (`wrap_text_knuth_plass`).
- Analytical vector glyph outline extraction via `fontTools` + `RecordingPen` (`extract_glyph_outlines`).
- True vertical scrolling mechanical odometer drum (`render_odometer_drum`) with cached `0..9` strip
  and carry-over roll when lower digits wrap `9 -> 0`.
- Per-glyph and per-word layout boxes (`layout_text_units`) for stagger / cascade animations.
"""

from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, List, NamedTuple, Optional, Sequence, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFont, features as pil_features

from .coords import CanvasSpec

_FONT_SEARCH_DIRS = [
    Path("/usr/share/fonts/truetype/liberation2"),
    Path("/usr/share/fonts/truetype/liberation"),
    Path("/usr/share/fonts/truetype/dejavu"),
    Path("/usr/share/fonts/truetype/noto"),
    Path("/usr/share/fonts"),
    Path("C:/Windows/Fonts"),
    Path("/System/Library/Fonts"),
    Path("/Library/Fonts"),
]

_FONT_ALIASES: Dict[str, List[str]] = {
    "inter-black": ["LiberationSans-Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"],
    "inter-bold": ["LiberationSans-Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"],
    "inter-regular": ["LiberationSans-Regular.ttf", "DejaVuSans.ttf", "arial.ttf"],
    "sans-bold": ["LiberationSans-Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"],
    "sans": ["LiberationSans-Regular.ttf", "DejaVuSans.ttf", "arial.ttf"],
    "serif-bold": ["LiberationSerif-Bold.ttf", "DejaVuSerif-Bold.ttf", "timesbd.ttf"],
    "serif": ["LiberationSerif-Regular.ttf", "DejaVuSerif.ttf", "times.ttf"],
    "mono-bold": ["LiberationMono-Bold.ttf", "DejaVuSansMono-Bold.ttf", "courbd.ttf"],
    "mono": ["LiberationMono-Regular.ttf", "DejaVuSansMono.ttf", "cour.ttf"],
}

_RESOLVED_CACHE: Dict[str, str] = {}


def resolve_font_path(font_name: str = "sans-bold") -> Optional[str]:
    """Deterministically resolve a font name or path to an existing .ttf/.otf file."""
    key = font_name.strip().lower()
    if key in _RESOLVED_CACHE:
        return _RESOLVED_CACHE[key]

    p = Path(font_name)
    if p.exists() and p.is_file():
        _RESOLVED_CACHE[key] = str(p)
        return str(p)

    candidates = _FONT_ALIASES.get(key, [font_name, f"{font_name}.ttf", "LiberationSans-Bold.ttf", "DejaVuSans-Bold.ttf"])
    for cand in candidates:
        for d in _FONT_SEARCH_DIRS:
            if not d.exists():
                continue
            direct = d / cand
            if direct.exists():
                _RESOLVED_CACHE[key] = str(direct)
                return str(direct)
    # Fallback: first truetype font found in system font dirs
    for d in _FONT_SEARCH_DIRS:
        if d.exists():
            for f in sorted(d.rglob("*.ttf")):
                _RESOLVED_CACHE[key] = str(f)
                return str(f)
    return None


def load_font(font_name: str, px_size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    px = max(6, int(round(px_size)))
    fp = resolve_font_path(font_name)
    if fp:
        return ImageFont.truetype(fp, size=px)
    return ImageFont.load_default()


@dataclass(frozen=True)
class TextMetrics:
    """Exact ink_box and typo_box in ANC-1000 units."""

    ink_w_anc: float
    ink_h_anc: float
    typo_w_anc: float
    typo_h_anc: float
    px_size: int
    has_native_tnum: bool
    digit_cell_w_anc: float


_DUMMY_DRAW = ImageDraw.Draw(Image.new("L", (1, 1)))


def _safe_text_bbox(font: ImageFont.FreeTypeFont | ImageFont.ImageFont, text: str) -> Tuple[int, int, int, int]:
    """Return text bounding box safely for single-line and multiline text under Pillow 13 + libraqm."""
    s = text if text else " "
    if "\n" in s:
        bb = _DUMMY_DRAW.multiline_textbbox((0, 0), s, font=font)
        return (int(math.floor(bb[0])), int(math.floor(bb[1])), int(math.ceil(bb[2])), int(math.ceil(bb[3])))
    try:
        bb = font.getbbox(s)
        return (int(bb[0]), int(bb[1]), int(bb[2]), int(bb[3]))
    except RuntimeError:
        bb = _DUMMY_DRAW.multiline_textbbox((0, 0), s, font=font)
        return (int(math.floor(bb[0])), int(math.floor(bb[1])), int(math.ceil(bb[2])), int(math.ceil(bb[3])))


def _safe_text_length(font: ImageFont.FreeTypeFont | ImageFont.ImageFont, text: str) -> float:
    """Return max line advance width safely for single-line and multiline text under Pillow 13 + libraqm."""
    s = text if text else " "
    if "\n" in s:
        return max((float(font.getlength(line or " ")) for line in s.splitlines()), default=1.0)
    try:
        return float(font.getlength(s))
    except RuntimeError:
        bb = _safe_text_bbox(font, s)
        return float(max(1, bb[2] - bb[0]))


def measure_text(
    text: str,
    font_name: str,
    size_anc: float,
    canvas: CanvasSpec,
    box_anc: Optional[Tuple[float, float]] = None,
    fit: str = "none",
) -> TextMetrics:
    """Deterministic text layout oracle returning exact ANC-1000 ink_box & typo_box."""
    shaped_text = shape_text_bidi(text, allow_raqm_passthrough=True) if text else text
    px_size = max(8, int(round(canvas.anc_len_to_px(size_anc))))

    if fit == "fill" and box_anc is not None and shaped_text.strip():
        target_w_px = canvas.anc_len_to_px(box_anc[0]) * 0.94
        target_h_px = canvas.anc_len_to_px(box_anc[1]) * 0.88
        lo, hi = 8, max(16, int(target_h_px * 1.4))
        best = lo
        while lo <= hi:
            mid = (lo + hi) // 2
            fnt = load_font(font_name, mid)
            bb = _safe_text_bbox(fnt, shaped_text)
            bw = max(1, bb[2] - bb[0])
            bh = max(1, bb[3] - bb[1])
            if bw <= target_w_px and bh <= target_h_px:
                best = mid
                lo = mid + 1
            else:
                hi = mid - 1
        px_size = best

    font = load_font(font_name, px_size)
    bb = _safe_text_bbox(font, shaped_text if shaped_text else " ")
    ink_w_px = max(1.0, float(bb[2] - bb[0]))
    ink_h_px = max(1.0, float(bb[3] - bb[1]))
    typo_w_px = max(ink_w_px, _safe_text_length(font, shaped_text if shaped_text else " "))
    typo_h_px = max(ink_h_px, float(px_size) * 1.15)

    # Check native tabular numerals ('0'..'9')
    advs = [float(font.getlength(str(d))) for d in range(10)]
    has_tnum = (max(advs) - min(advs)) < 0.25
    digit_cell_w_anc = canvas.px_len_to_anc(max(advs))

    return TextMetrics(
        ink_w_anc=canvas.px_len_to_anc(ink_w_px),
        ink_h_anc=canvas.px_len_to_anc(ink_h_px),
        typo_w_anc=canvas.px_len_to_anc(typo_w_px),
        typo_h_anc=canvas.px_len_to_anc(typo_h_px),
        px_size=px_size,
        has_native_tnum=has_tnum,
        digit_cell_w_anc=digit_cell_w_anc,
    )


def snap_baseline_px(y_px: float, px_size: int, is_static: bool = True) -> float:
    """Tier-2 integer baseline quantization for static small text (< 48px)."""
    if is_static and px_size < 48:
        return float(round(y_px))
    return y_px


@dataclass(frozen=True)
class AnchoredCounterSlots:
    """5-Slot Decimal-Point Anchoring layout so animated counters never jitter horizontally."""

    prefix: str
    integer_part: str
    decimal_dot: str
    fraction_part: str
    suffix: str
    digit_cell_w_anc: float
    decimal_anchor_x_anc: float


def format_anchored_counter(
    value: float,
    fmt: str = "$0.0M",
    anchor_x_anc: float = 0.0,
    digit_cell_w_anc: float = 28.0,
) -> AnchoredCounterSlots:
    """Decompose an animated numeric counter into 5 deterministic decimal-anchored slots."""
    prefix = ""
    suffix = ""
    decimals = 0
    s = fmt.strip()
    i = 0
    while i < len(s) and s[i] not in "0#,.-":
        prefix += s[i]
        i += 1
    j = len(s) - 1
    while j >= i and s[j] not in "0#,.":
        suffix = s[j] + suffix
        j -= 1
    core = s[i : j + 1]
    use_commas = "," in core
    if "." in core:
        decimals = len(core.split(".", 1)[1])

    sign = "-" if value < 0 else ""
    abs_v = abs(float(value))
    if decimals > 0:
        num_str = f"{abs_v:,.{decimals}f}" if use_commas else f"{abs_v:.{decimals}f}"
        int_part, frac_part = num_str.split(".", 1)
        dot = "."
    else:
        int_part = f"{int(round(abs_v)):,}" if use_commas else f"{int(round(abs_v))}"
        frac_part = ""
        dot = ""

    return AnchoredCounterSlots(
        prefix=sign + prefix,
        integer_part=int_part,
        decimal_dot=dot,
        fraction_part=frac_part,
        suffix=suffix,
        digit_cell_w_anc=digit_cell_w_anc,
        decimal_anchor_x_anc=anchor_x_anc,
    )


def render_text_mask(
    text: str,
    font_name: str,
    px_size: int,
    tabular_digits: bool = False,
) -> Tuple[Image.Image, Tuple[int, int]]:
    """Render crisp antialiased alpha mask for a text string using Pillow FreeType.

    If `tabular_digits=True`, enforces synthetic fixed-width digit cells so counters never jitter.
    """
    font = load_font(font_name, px_size)
    if not text:
        img = Image.new("L", (1, 1), 0)
        return img, (0, 0)

    shaped_text = shape_text_bidi(text, allow_raqm_passthrough=True)

    if not tabular_digits:
        bb = _safe_text_bbox(font, shaped_text)
        w = max(1, bb[2] - bb[0] + 4)
        h = max(1, bb[3] - bb[1] + 4)
        img = Image.new("L", (w, h), 0)
        draw = ImageDraw.Draw(img)
        if "\n" in shaped_text:
            draw.multiline_text((2 - bb[0], 2 - bb[1]), shaped_text, fill=255, font=font)
        else:
            draw.text((2 - bb[0], 2 - bb[1]), shaped_text, fill=255, font=font)
        return img, (w, h)

    # Synthetic tabular cell rendering for guaranteed zero horizontal jitter
    digit_w = max(1, int(math.ceil(max(font.getlength(str(d)) for d in range(10)))))
    char_widths = [digit_w if ch.isdigit() else max(1, int(math.ceil(font.getlength(ch)))) for ch in shaped_text]
    total_w = sum(char_widths) + 6
    bb = font.getbbox("0123456789.,$%+-MKB")
    h = max(1, bb[3] - bb[1] + 6)
    img = Image.new("L", (total_w, h), 0)
    draw = ImageDraw.Draw(img)
    cursor_x = 3
    for ch, cw in zip(shaped_text, char_widths):
        cbb = font.getbbox(ch)
        gw = cbb[2] - cbb[0]
        ox = cursor_x + (cw - gw) // 2 - cbb[0]
        oy = 3 - bb[1]
        draw.text((ox, oy), ch, fill=255, font=font)
        cursor_x += cw
    return img, (total_w, h)


# ---------------------------------------------------------------------------
# 1. Knuth-Plass Balanced Line Wrapping (KINE-SSA v4.0)
# ---------------------------------------------------------------------------


def wrap_text_knuth_plass(
    text: str,
    max_width: float,
    font_name: str = "sans-bold",
    px_size: int = 48,
    ragged_last_line: bool = True,
    last_line_weight: float = 0.05,
    measure_fn: Optional[Callable[[str], float]] = None,
) -> List[str]:
    """Dynamic-programming Knuth-Plass balanced line wrapper minimizing sum(slack^3).

    Eliminates greedy orphan words on multiline headings and captions. When `ragged_last_line=True`,
    the final line's cubic slack penalty is scaled by `last_line_weight` (default 0.05) so ragged-right
    paragraphs stay natural while still avoiding unnecessary single-word orphans.
    """
    if not text:
        return []
    if max_width <= 0.0:
        return [line.strip() for line in text.splitlines() if line.strip()]

    if measure_fn is None:
        font = load_font(font_name, px_size)

        def _measure(s: str) -> float:
            return float(font.getlength(s))

        meas = _measure
    else:
        meas = measure_fn

    space_w = max(0.0, float(meas(" ")))
    result_lines: List[str] = []

    for para in text.split("\n"):
        words = para.split()
        if not words:
            result_lines.append("")
            continue
        n = len(words)
        if n == 1:
            result_lines.append(words[0])
            continue

        word_w = [max(0.0, float(meas(w))) for w in words]
        prefix_w = [0.0] * (n + 1)
        for i in range(n):
            prefix_w[i + 1] = prefix_w[i] + word_w[i]

        dp = [math.inf] * (n + 1)
        next_break = [n] * n
        dp[n] = 0.0

        last_w = max(0.0, float(last_line_weight)) if ragged_last_line else 1.0

        for i in range(n - 1, -1, -1):
            for j in range(i + 1, n + 1):
                lw = (prefix_w[j] - prefix_w[i]) + (j - i - 1) * space_w
                if lw > max_width:
                    if j == i + 1:
                        # Single word wider than max_width: forced break
                        overflow = lw - max_width
                        cost = (overflow ** 3) + 1e12 + dp[j]
                        if cost < dp[i]:
                            dp[i] = cost
                            next_break[i] = j
                    break
                slack = max(0.0, max_width - lw)
                weight = last_w if j == n else 1.0
                line_cost = weight * (slack ** 3)
                total = line_cost + dp[j]
                if total < dp[i]:
                    dp[i] = total
                    next_break[i] = j

        idx = 0
        while idx < n:
            nxt = next_break[idx]
            if nxt <= idx:
                nxt = idx + 1
            result_lines.append(" ".join(words[idx:nxt]))
            idx = nxt

    return result_lines


# ---------------------------------------------------------------------------
# 2. Analytical Vector Outline Extraction via fontTools + RecordingPen (KINE-SSA v4.0)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PathCommand:
    op: str  # "moveTo", "lineTo", "qCurveTo", "curveTo", "closePath"
    points: Tuple[Tuple[float, float], ...]


@dataclass(frozen=True)
class GlyphOutline:
    char: str
    glyph_name: str
    advance_em: float
    x_offset_em: float
    commands: Tuple[PathCommand, ...]
    contours_polylines: Tuple[Tuple[Tuple[float, float], ...], ...]
    fallback_used: bool = False


def _eval_quad_bezier(
    p0: Tuple[float, float],
    p1: Tuple[float, float],
    p2: Tuple[float, float],
    steps: int,
) -> List[Tuple[float, float]]:
    pts: List[Tuple[float, float]] = []
    n = max(2, int(steps))
    for k in range(1, n + 1):
        t = k / float(n)
        mt = 1.0 - t
        x = mt * mt * p0[0] + 2.0 * mt * t * p1[0] + t * t * p2[0]
        y = mt * mt * p0[1] + 2.0 * mt * t * p1[1] + t * t * p2[1]
        pts.append((x, y))
    return pts


def _eval_cubic_bezier(
    p0: Tuple[float, float],
    p1: Tuple[float, float],
    p2: Tuple[float, float],
    p3: Tuple[float, float],
    steps: int,
) -> List[Tuple[float, float]]:
    pts: List[Tuple[float, float]] = []
    n = max(2, int(steps))
    for k in range(1, n + 1):
        t = k / float(n)
        mt = 1.0 - t
        x = (
            (mt ** 3) * p0[0]
            + 3.0 * (mt ** 2) * t * p1[0]
            + 3.0 * mt * (t ** 2) * p2[0]
            + (t ** 3) * p3[0]
        )
        y = (
            (mt ** 3) * p0[1]
            + 3.0 * (mt ** 2) * t * p1[1]
            + 3.0 * mt * (t ** 2) * p2[1]
            + (t ** 3) * p3[1]
        )
        pts.append((x, y))
    return pts


def flatten_outline_commands(
    commands: Sequence[PathCommand],
    scale: float = 1.0,
    offset: Tuple[float, float] = (0.0, 0.0),
    samples_per_curve: int = 12,
) -> Tuple[Tuple[Tuple[float, float], ...], ...]:
    """Flatten analytical PathCommands (line/quadratic/cubic Bézier) into scaled polylines."""
    ox, oy = float(offset[0]), float(offset[1])
    s = float(scale)

    def _xf(pt: Tuple[float, float]) -> Tuple[float, float]:
        return (pt[0] * s + ox, pt[1] * s + oy)

    contours: List[Tuple[Tuple[float, float], ...]] = []
    cur: List[Tuple[float, float]] = []

    for cmd in commands:
        op = cmd.op
        pts = cmd.points
        if op == "moveTo" and pts:
            if cur:
                contours.append(tuple(cur))
            cur = [_xf(pts[0])]
        elif op == "lineTo" and pts:
            if not cur:
                cur = [_xf(pts[0])]
            else:
                cur.append(_xf(pts[0]))
        elif op == "qCurveTo" and pts:
            # Standard TrueType quadratic spline decomposition (supports implied on-curve midpoints)
            scaled_pts = [_xf(p) for p in pts]
            if not cur:
                # All-off-curve closed contour: start at midpoint of last and first
                start_pt = (
                    0.5 * (scaled_pts[-1][0] + scaled_pts[0][0]),
                    0.5 * (scaled_pts[-1][1] + scaled_pts[0][1]),
                )
                cur = [start_pt]
                n_off = len(scaled_pts)
                for idx in range(n_off):
                    ctrl = scaled_pts[idx]
                    nxt = scaled_pts[(idx + 1) % n_off]
                    end_pt = (0.5 * (ctrl[0] + nxt[0]), 0.5 * (ctrl[1] + nxt[1]))
                    cur.extend(_eval_quad_bezier(cur[-1], ctrl, end_pt, samples_per_curve))
            elif len(scaled_pts) == 1:
                cur.append(scaled_pts[0])
            else:
                for idx in range(len(scaled_pts) - 2):
                    ctrl = scaled_pts[idx]
                    nxt = scaled_pts[idx + 1]
                    mid = (0.5 * (ctrl[0] + nxt[0]), 0.5 * (ctrl[1] + nxt[1]))
                    cur.extend(_eval_quad_bezier(cur[-1], ctrl, mid, samples_per_curve))
                cur.extend(_eval_quad_bezier(cur[-1], scaled_pts[-2], scaled_pts[-1], samples_per_curve))
        elif op == "curveTo" and len(pts) >= 3:
            scaled_pts = [_xf(p) for p in pts]
            if not cur:
                cur = [scaled_pts[0]]
            # Support multi-segment cubic chains (chunks of 3)
            for idx in range(0, len(scaled_pts) - 2, 3):
                p1, p2, p3 = scaled_pts[idx], scaled_pts[idx + 1], scaled_pts[idx + 2]
                cur.extend(_eval_cubic_bezier(cur[-1], p1, p2, p3, samples_per_curve))
        elif op in ("closePath", "endPath"):
            if cur:
                if len(cur) > 1 and math.hypot(cur[0][0] - cur[-1][0], cur[0][1] - cur[-1][1]) > 1e-9:
                    cur.append(cur[0])
                contours.append(tuple(cur))
                cur = []

    if cur:
        contours.append(tuple(cur))
    return tuple(contours)


def extract_glyph_outlines(
    text: str,
    font_name: str = "sans-bold",
    scale: float = 1.0,
    samples_per_curve: int = 12,
) -> List[GlyphOutline]:
    """Extract exact analytical vector glyph outlines in normalized em units via fontTools + RecordingPen.

    Returns scalable `PathCommand` segments (lineTo/qCurveTo/curveTo) and flattened polyline contours
    at the requested `scale`. Falls back gracefully without raising if the font cannot be parsed.
    """
    if not text:
        return []

    def _fallback_outlines() -> List[GlyphOutline]:
        out: List[GlyphOutline] = []
        cursor = 0.0
        for ch in text:
            adv = 0.30 if ch.isspace() else 0.58
            out.append(
                GlyphOutline(
                    char=ch,
                    glyph_name=".fallback",
                    advance_em=adv * scale,
                    x_offset_em=cursor * scale,
                    commands=(),
                    contours_polylines=(),
                    fallback_used=True,
                )
            )
            cursor += adv
        return out

    # If caller passed an explicit path that does not exist or is unreadable, honor fallback directly
    p_cand = Path(font_name)
    if (p_cand.suffix.lower() in (".ttf", ".otf", ".ttc", ".woff", ".woff2") or "/" in font_name or "\\" in font_name) and not p_cand.exists():
        return _fallback_outlines()

    font_path = str(p_cand) if p_cand.exists() and p_cand.is_file() else resolve_font_path(font_name)
    if not font_path:
        return _fallback_outlines()

    try:
        from fontTools.pens.recordingPen import RecordingPen
        from fontTools.ttLib import TTFont
    except Exception:
        return _fallback_outlines()

    try:
        with open(font_path, "rb") as font_fh, TTFont(font_fh, lazy=True) as tt:
            upem = float(tt["head"].unitsPerEm)
            if upem <= 0.0:
                return _fallback_outlines()
            cmap = tt.getBestCmap() or {}
            glyph_set = tt.getGlyphSet()
            hmtx = tt["hmtx"].metrics if "hmtx" in tt else {}

            outlines: List[GlyphOutline] = []
            cursor_em = 0.0

            for ch in text:
                gname = cmap.get(ord(ch), ".notdef")
                if gname not in glyph_set:
                    gname = ".notdef" if ".notdef" in glyph_set else ""

                adv_units = float(hmtx[gname][0]) if gname in hmtx else (0.3 * upem if ch.isspace() else 0.55 * upem)
                adv_em = adv_units / upem

                cmds: List[PathCommand] = []
                if gname and gname in glyph_set:
                    pen = RecordingPen()
                    glyph_set[gname].draw(pen)
                    for op, args in pen.value:
                        if op == "qCurveTo":
                            # Filter trailing None for closed all-off-curve TrueType contours
                            clean_pts = tuple((float(pt[0]) / upem, float(pt[1]) / upem) for pt in args if pt is not None)
                            cmds.append(PathCommand(op=op, points=clean_pts))
                        elif op in ("moveTo", "lineTo", "curveTo"):
                            clean_pts = tuple((float(pt[0]) / upem, float(pt[1]) / upem) for pt in args if pt is not None)
                            cmds.append(PathCommand(op=op, points=clean_pts))
                        elif op in ("closePath", "endPath"):
                            cmds.append(PathCommand(op=op, points=()))

                cmd_tuple = tuple(cmds)
                polys = flatten_outline_commands(
                    cmd_tuple,
                    scale=scale,
                    offset=(cursor_em * scale, 0.0),
                    samples_per_curve=samples_per_curve,
                )
                outlines.append(
                    GlyphOutline(
                        char=ch,
                        glyph_name=gname or ".missing",
                        advance_em=adv_em * scale,
                        x_offset_em=cursor_em * scale,
                        commands=cmd_tuple,
                        contours_polylines=polys,
                        fallback_used=False,
                    )
                )
                cursor_em += adv_em

            return outlines
    except Exception:
        return _fallback_outlines()


# ---------------------------------------------------------------------------
# 3. True Vertical Scrolling Odometer Drum (KINE-SSA v4.0)
# ---------------------------------------------------------------------------

# Cache: (resolved_font_key, px_size) -> (strip_array_uint8, cell_w, cell_h, baseline_y_offset)
_ODOMETER_STRIP_CACHE: Dict[Tuple[str, int], Tuple[np.ndarray, int, int, int]] = {}
_ODOMETER_STATIC_GLYPH_CACHE: Dict[Tuple[str, int, str], np.ndarray] = {}


def get_odometer_digit_strip(font_name: str, px_size: int) -> Tuple[np.ndarray, int, int]:
    """Pre-render and cache a vertical 0..9..0 digit strip (11 slots) once per (font_name, px_size)."""
    px = max(8, int(round(px_size)))
    fp = resolve_font_path(font_name) or font_name
    key = (fp, px)
    if key in _ODOMETER_STRIP_CACHE:
        arr, cw, ch, _ = _ODOMETER_STRIP_CACHE[key]
        return arr, cw, ch

    font = load_font(font_name, px)
    digit_w = max(1, int(math.ceil(max(font.getlength(str(d)) for d in range(10)))))
    cell_w = digit_w + 4
    ref_bb = font.getbbox("0123456789.,$%+-MKB")
    ref_h = max(1, ref_bb[3] - ref_bb[1])
    pad_y = max(4, int(round(px * 0.14)))
    cell_h = ref_h + 2 * pad_y
    baseline_oy = pad_y - ref_bb[1]

    # 11 slots: 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 0 so 9 -> 0 wrap is a seamless contiguous slice
    strip_img = Image.new("L", (cell_w, cell_h * 11), 0)
    draw = ImageDraw.Draw(strip_img)
    for slot in range(11):
        d_str = str(slot % 10)
        dbb = font.getbbox(d_str)
        gw = dbb[2] - dbb[0]
        ox = (cell_w - gw) // 2 - dbb[0]
        oy = slot * cell_h + baseline_oy
        draw.text((ox, oy), d_str, fill=255, font=font)

    arr = np.asarray(strip_img, dtype=np.uint8)
    _ODOMETER_STRIP_CACHE[key] = (arr, cell_w, cell_h, baseline_oy)
    return arr, cell_w, cell_h


def _get_odometer_static_glyph(font_name: str, px_size: int, ch: str) -> np.ndarray:
    px = max(8, int(round(px_size)))
    fp = resolve_font_path(font_name) or font_name
    # Ensure strip metrics exist for consistent cell_h and baseline alignment
    get_odometer_digit_strip(font_name, px)
    _, _, cell_h, baseline_oy = _ODOMETER_STRIP_CACHE[(fp, px)]

    gkey = (fp, px, ch)
    if gkey in _ODOMETER_STATIC_GLYPH_CACHE:
        return _ODOMETER_STATIC_GLYPH_CACHE[gkey]

    font = load_font(font_name, px)
    cw = max(2, int(math.ceil(font.getlength(ch))) + 2)
    img = Image.new("L", (cw, cell_h), 0)
    draw = ImageDraw.Draw(img)
    cbb = font.getbbox(ch)
    gw = cbb[2] - cbb[0]
    ox = (cw - gw) // 2 - cbb[0]
    draw.text((ox, baseline_oy), ch, fill=255, font=font)
    arr = np.asarray(img, dtype=np.uint8)
    _ODOMETER_STATIC_GLYPH_CACHE[gkey] = arr
    return arr


def compute_odometer_drum_positions(
    value: float,
    num_int_digits: int,
    decimals: int = 0,
) -> List[float]:
    """Compute exact continuous drum positions in [0.0, 10.0) for each digit column (MSB -> LSB).

    Implements true mechanical carry-over roll: a higher-order digit stays locked on its integer
    value until all lower-order digits enter the `9 -> 0` wrap window, at which point it rolls
    smoothly in lockstep with the least-significant digit's fractional carry.
    """
    dec = max(0, int(decimals))
    total_digits = max(1, int(num_int_digits)) + dec
    scale = 10.0 ** dec
    scaled = abs(float(value)) * scale

    positions: List[float] = [0.0] * total_digits
    for col_idx in range(total_digits):
        # place p=0 is the least-significant digit; p=total_digits-1 is MSB
        p = total_digits - 1 - col_idx
        if p == 0:
            positions[col_idx] = scaled % 10.0
        else:
            unit = 10.0 ** p
            lower_mod = scaled % unit
            base_digit = int(math.floor(scaled / unit)) % 10
            threshold = unit - 1.0
            if lower_mod > threshold:
                carry_frac = lower_mod - threshold
                positions[col_idx] = (float(base_digit) + carry_frac) % 10.0
            else:
                positions[col_idx] = float(base_digit)
    return positions


def _parse_odometer_format(fmt: str) -> Tuple[str, str, int, int, bool]:
    s = fmt.strip()
    prefix = ""
    suffix = ""
    i = 0
    while i < len(s) and s[i] not in "0#,.-":
        prefix += s[i]
        i += 1
    j = len(s) - 1
    while j >= i and s[j] not in "0#,.":
        suffix = s[j] + suffix
        j -= 1
    core = s[i : j + 1]
    use_commas = "," in core
    if "." in core:
        int_fmt, frac_fmt = core.split(".", 1)
        decimals = len(frac_fmt)
    else:
        int_fmt = core
        decimals = 0
    min_int_digits = max(1, sum(1 for ch in int_fmt if ch in "0#"))
    return prefix, suffix, min_int_digits, decimals, use_commas


def render_odometer_drum(
    value: float,
    font_name: str = "sans-bold",
    px_size: int = 64,
    fmt: str = "000",
    min_int_digits: Optional[int] = None,
) -> Tuple[Image.Image, Tuple[int, int]]:
    """Render a true vertical-scrolling mechanical odometer counter mask using cached digit strips.

    Pre-renders the vertical `0..9` strip once per `(font_name, px_size)` and slices each digit
    column with subpixel bilinear vertical interpolation (including carry-over roll on `9 -> 0`).
    """
    prefix, suffix, fmt_min_int, decimals, use_commas = _parse_odometer_format(fmt)
    abs_v = abs(float(value))
    int_floor = int(math.floor(abs_v + 1e-12))
    natural_digits = 1 if int_floor <= 0 else int(math.floor(math.log10(int_floor))) + 1
    req_int_digits = max(
        natural_digits,
        int(min_int_digits) if min_int_digits is not None else fmt_min_int,
    )

    strip_arr, cell_w, cell_h = get_odometer_digit_strip(font_name, px_size)
    drum_positions = compute_odometer_drum_positions(abs_v, num_int_digits=req_int_digits, decimals=decimals)

    sign_str = "-" if value < 0 else ""
    full_prefix = sign_str + prefix

    columns: List[np.ndarray] = []
    for ch in full_prefix:
        columns.append(_get_odometer_static_glyph(font_name, px_size, ch))

    max_y = strip_arr.shape[0] - cell_h - 1
    for idx, pos in enumerate(drum_positions):
        # Insert thousands separator before integer groups of 3
        if use_commas and idx > 0 and idx < req_int_digits and (req_int_digits - idx) % 3 == 0:
            columns.append(_get_odometer_static_glyph(font_name, px_size, ","))
        if decimals > 0 and idx == req_int_digits:
            columns.append(_get_odometer_static_glyph(font_name, px_size, "."))

        y_f = max(0.0, min(float(max_y), pos * float(cell_h)))
        y0 = int(math.floor(y_f))
        y1 = min(max_y + 1, y0 + 1)
        frac = y_f - y0
        slice0 = strip_arr[y0 : y0 + cell_h, :]
        if frac <= 1e-6 or y1 == y0:
            col_arr = slice0
        else:
            slice1 = strip_arr[y1 : y1 + cell_h, :]
            blended = (1.0 - frac) * slice0.astype(np.float32) + frac * slice1.astype(np.float32)
            col_arr = np.clip(np.rint(blended), 0, 255).astype(np.uint8)
        columns.append(col_arr)

    for ch in suffix:
        columns.append(_get_odometer_static_glyph(font_name, px_size, ch))

    if not columns:
        img = Image.new("L", (1, 1), 0)
        return img, (0, 0)

    canvas_arr = np.concatenate(columns, axis=1)
    h, w = canvas_arr.shape
    return Image.fromarray(canvas_arr, mode="L"), (int(w), int(h))


# ---------------------------------------------------------------------------
# 4. Per-Glyph and Per-Word Layout Boxes for Stagger / Cascade (KINE-SSA v4.0)
# ---------------------------------------------------------------------------


class TextUnitBox(NamedTuple):
    """Exact layout box for a single glyph or word: (char_or_word, x_offset, y_offset, width, height, index)."""

    text: str
    x_offset: float
    y_offset: float
    width: float
    height: float
    index: int


def layout_text_units(
    text: str,
    font_name: str = "sans-bold",
    size_anc: float = 48.0,
    canvas: Optional[CanvasSpec] = None,
    mode: str = "glyph",
    max_width_anc: Optional[float] = None,
    line_height_mult: float = 1.25,
    align: str = "left",
    include_spaces: bool = False,
) -> List[TextUnitBox]:
    """Compute exact per-glyph or per-word layout boxes in ANC-1000 for stagger/cascade animations.

    Returns a list of `TextUnitBox(text, x_offset, y_offset, width, height, index)` where offsets
    are kerning-aware in ANC-1000 units (+Y up, so subsequent lines step downward by `-line_step`).
    """
    if not text:
        return []

    spec = canvas or CanvasSpec()
    px_size = max(8, int(round(spec.anc_len_to_px(size_anc))))
    font = load_font(font_name, px_size)

    if max_width_anc is not None and max_width_anc > 0.0:
        max_w_px = spec.anc_len_to_px(max_width_anc)
        lines = wrap_text_knuth_plass(text, max_width=max_w_px, font_name=font_name, px_size=px_size)
    else:
        lines = text.split("\n")

    bb_ref = font.getbbox("Hg0123456789")
    line_h_px = max(float(bb_ref[3] - bb_ref[1]), float(px_size) * 1.15)
    line_h_anc = spec.px_len_to_anc(line_h_px)
    line_step_anc = line_h_anc * max(0.8, float(line_height_mult))

    norm_mode = mode.strip().lower()
    if norm_mode not in ("glyph", "char", "word"):
        raise ValueError(f"Unsupported layout_text_units mode: {mode!r} (expected 'glyph', 'char', or 'word')")

    units: List[TextUnitBox] = []
    unit_idx = 0

    for line_i, line in enumerate(lines):
        if not line:
            continue
        line = shape_text_bidi(line)
        line_w_px = float(font.getlength(line))
        line_w_anc = spec.px_len_to_anc(line_w_px)

        if align == "center":
            x_origin_anc = -0.5 * line_w_anc
        elif align == "right":
            x_origin_anc = -line_w_anc
        else:
            x_origin_anc = 0.0

        y_off_anc = -float(line_i) * line_step_anc

        if norm_mode in ("glyph", "char"):
            prev_px = 0.0
            for ch_i, ch in enumerate(line):
                cur_px = float(font.getlength(line[: ch_i + 1]))
                adv_px = max(0.0, cur_px - prev_px)
                if ch.isspace() and not include_spaces:
                    prev_px = cur_px
                    continue
                units.append(
                    TextUnitBox(
                        text=ch,
                        x_offset=x_origin_anc + spec.px_len_to_anc(prev_px),
                        y_offset=y_off_anc,
                        width=spec.px_len_to_anc(adv_px),
                        height=line_h_anc,
                        index=unit_idx,
                    )
                )
                unit_idx += 1
                prev_px = cur_px
        else:
            for match in re.finditer(r"\S+", line):
                s_idx, e_idx = match.start(), match.end()
                x_px = float(font.getlength(line[:s_idx]))
                end_px = float(font.getlength(line[:e_idx]))
                w_px = max(0.0, end_px - x_px)
                units.append(
                    TextUnitBox(
                        text=match.group(0),
                        x_offset=x_origin_anc + spec.px_len_to_anc(x_px),
                        y_offset=y_off_anc,
                        width=spec.px_len_to_anc(w_px),
                        height=line_h_anc,
                        index=unit_idx,
                    )
                )
                unit_idx += 1

    return units


# ---------------------------------------------------------------------------
# 5. BiDi / RTL & Complex Script Shaping (UAX #9 + Arabic Contextual Joining)
# ---------------------------------------------------------------------------

# Standard Arabic contextual forms: char -> (isolated, final, initial, medial)
# None indicates the character does not join on that side.
_ARABIC_FORMS: Dict[str, Tuple[str, Optional[str], Optional[str], Optional[str]]] = {
    "ء": ("ﺀ", None, None, None),          # HAMZA
    "آ": ("ﺁ", "ﺂ", None, None),      # ALEF WITH MADDA ABOVE
    "أ": ("ﺃ", "ﺄ", None, None),      # ALEF WITH HAMZA ABOVE
    "ؤ": ("ﺅ", "ﺆ", None, None),      # WAW WITH HAMZA ABOVE
    "إ": ("ﺇ", "ﺈ", None, None),      # ALEF WITH HAMZA BELOW
    "ئ": ("ﺉ", "ﺊ", "ﺋ", "ﺌ"),  # YEH WITH HAMZA ABOVE
    "ا": ("ﺍ", "ﺎ", None, None),      # ALEF
    "ب": ("ﺏ", "ﺐ", "ﺑ", "ﺒ"),  # BEH
    "ة": ("ﺓ", "ﺔ", None, None),      # TEH MARBUTA
    "ت": ("ﺕ", "ﺖ", "ﺗ", "ﺘ"),  # TEH
    "ث": ("ﺙ", "ﺚ", "ﺛ", "ﺜ"),  # THEH
    "ج": ("ﺝ", "ﺞ", "ﺟ", "ﺠ"),  # JEEM
    "ح": ("ﺡ", "ﺢ", "ﺣ", "ﺤ"),  # HAH
    "خ": ("ﺥ", "ﺦ", "ﺧ", "ﺨ"),  # KHAH
    "د": ("ﺩ", "ﺪ", None, None),      # DAL
    "ذ": ("ﺫ", "ﺬ", None, None),      # THAL
    "ر": ("ﺭ", "ﺮ", None, None),      # REH
    "ز": ("ﺯ", "ﺰ", None, None),      # ZAIN
    "س": ("ﺱ", "ﺲ", "ﺳ", "ﺴ"),  # SEEN
    "ش": ("ﺵ", "ﺶ", "ﺷ", "ﺸ"),  # SHEEN
    "ص": ("ﺹ", "ﺺ", "ﺻ", "ﺼ"),  # SAD
    "ض": ("ﺽ", "ﺾ", "ﺿ", "ﻀ"),  # DAD
    "ط": ("ﻁ", "ﻂ", "ﻃ", "ﻄ"),  # TAH
    "ظ": ("ﻅ", "ﻆ", "ﻇ", "ﻈ"),  # ZAH
    "ع": ("ﻉ", "ﻊ", "ﻋ", "ﻌ"),  # AIN
    "غ": ("ﻍ", "ﻎ", "ﻏ", "ﻐ"),  # GHAIN
    "ـ": ("ـ", "ـ", "ـ", "ـ"),  # TATWEEL (Kashida)
    "ف": ("ﻑ", "ﻒ", "ﻓ", "ﻔ"),  # FEH
    "ق": ("ﻕ", "ﻖ", "ﻗ", "ﻘ"),  # QAF
    "ك": ("ﻙ", "ﻚ", "ﻛ", "ﻜ"),  # KAF
    "ل": ("ﻝ", "ﻞ", "ﻟ", "ﻠ"),  # LAM
    "م": ("ﻡ", "ﻢ", "ﻣ", "ﻤ"),  # MEEM
    "ن": ("ﻥ", "ﻦ", "ﻧ", "ﻨ"),  # NOON
    "ه": ("ﻩ", "ﻪ", "ﻫ", "ﻬ"),  # HEH
    "و": ("ﻭ", "ﻮ", None, None),      # WAW
    "ى": ("ﻯ", "ﻰ", None, None),      # ALEF MAKSURA
    "ي": ("ﻱ", "ﻲ", "ﻳ", "ﻴ"),  # YEH
    # Common Persian / Urdu extensions
    "پ": ("ﭖ", "ﭗ", "ﭘ", "ﭙ"),  # PEH
    "چ": ("ﭺ", "ﭻ", "ﭼ", "ﭽ"),  # TCHEH
    "ژ": ("ﮊ", "ﮋ", None, None),          # JEH
    "ک": ("ﮎ", "ﮏ", "ﮐ", "ﮑ"),  # KEHEH
    "گ": ("ﮒ", "ﮓ", "ﮔ", "ﮕ"),  # GAF
    "ی": ("ﯼ", "ﯽ", "ﯾ", "ﯿ"),  # FARSI YEH
}

# Mandatory Lam-Alef ligatures: alef_char -> (isolated, final)
_LAM_ALEF_LIGATURES: Dict[str, Tuple[str, str]] = {
    "آ": ("ﻵ", "ﻶ"),  # LAM + ALEF WITH MADDA ABOVE
    "أ": ("ﻷ", "ﻸ"),  # LAM + ALEF WITH HAMZA ABOVE
    "إ": ("ﻹ", "ﻺ"),  # LAM + ALEF WITH HAMZA BELOW
    "ا": ("ﻻ", "ﻼ"),  # LAM + ALEF
}

_BIDI_MIRROR_PAIRS: Dict[str, str] = {
    "(": ")",
    ")": "(",
    "[": "]",
    "]": "[",
    "{": "}",
    "}": "{",
    "<": ">",
    ">": "<",
    "«": "»",
    "»": "«",
}

_RTL_BIDI_CLASSES = frozenset(("R", "AL", "AN", "RLE", "RLO", "RLI"))


def _is_rtl_char(ch: str) -> bool:
    code = ord(ch)
    if (
        0x0590 <= code <= 0x05FF
        or 0x0600 <= code <= 0x06FF
        or 0x0750 <= code <= 0x077F
        or 0x08A0 <= code <= 0x08FF
        or 0xFB1D <= code <= 0xFDFF
        or 0xFE70 <= code <= 0xFEFF
    ):
        return True
    return unicodedata.bidirectional(ch) in _RTL_BIDI_CLASSES


def _has_rtl_script(text: str) -> bool:
    if not text or text.isascii():
        return False
    return any(_is_rtl_char(ch) for ch in text)


def _is_transparent_mark(ch: str) -> bool:
    return unicodedata.category(ch) == "Mn" or ch == "‍"


def _arabic_joins_left(ch: str) -> bool:
    if ch == "‍":  # ZWJ
        return True
    forms = _ARABIC_FORMS.get(ch)
    return forms is not None and forms[2] is not None


def _arabic_joins_right(ch: str) -> bool:
    if ch == "‍":  # ZWJ
        return True
    forms = _ARABIC_FORMS.get(ch)
    return forms is not None and forms[1] is not None


def _shape_arabic_contextual(text: str) -> str:
    """Pure-Python Arabic contextual letter joining (isolated/initial/medial/final + Lam-Alef)."""
    chars = list(text)
    n = len(chars)
    out: List[str] = []

    # Track whether the immediately preceding base character joins to its left
    prev_joins_left = False
    i = 0
    while i < n:
        ch = chars[i]
        if unicodedata.category(ch) == "Mn":
            out.append(ch)
            i += 1
            continue

        if ch == "ل":  # LAM: check for Lam-Alef ligature (skipping transparent Mn marks)
            j = i + 1
            marks: List[str] = []
            while j < n and unicodedata.category(chars[j]) == "Mn":
                marks.append(chars[j])
                j += 1
            if j < n and chars[j] in _LAM_ALEF_LIGATURES:
                iso_lig, fin_lig = _LAM_ALEF_LIGATURES[chars[j]]
                out.append(fin_lig if prev_joins_left else iso_lig)
                out.extend(marks)
                prev_joins_left = False  # Lam-Alef is right-joining only
                i = j + 1
                continue

        forms = _ARABIC_FORMS.get(ch)
        if forms is None:
            out.append(ch)
            prev_joins_left = ch == "‍"
            i += 1
            continue

        # Look ahead past transparent combining marks for the next base character
        k = i + 1
        while k < n and unicodedata.category(chars[k]) == "Mn":
            k += 1
        next_joins_right = k < n and _arabic_joins_right(chars[k])

        iso_f, fin_f, ini_f, med_f = forms
        connect_prev = prev_joins_left and (fin_f is not None)
        connect_next = next_joins_right and (ini_f is not None)

        if connect_prev and connect_next and med_f is not None:
            out.append(med_f)
        elif connect_prev and fin_f is not None:
            out.append(fin_f)
        elif connect_next and ini_f is not None:
            out.append(ini_f)
        else:
            out.append(iso_f)

        prev_joins_left = ini_f is not None
        i += 1

    return "".join(out)


def _reorder_bidi_line(line: str) -> str:
    """UAX #9 level-based visual run reordering for a single line."""
    if not line or line.isascii() or not _has_rtl_script(line):
        return line

    n = len(line)
    orig_types = [unicodedata.bidirectional(ch) for ch in line]

    # P2 / P3: Determine paragraph base embedding level from first strong character
    base_level = 0
    for t in orig_types:
        if t in ("R", "AL"):
            base_level = 1
            break
        if t == "L":
            base_level = 0
            break
    base_dir = "R" if base_level == 1 else "L"

    types = list(orig_types)

    # W1: Examine each nonspacing mark (NSM) and change its type to previous type
    for i in range(n):
        if types[i] == "NSM":
            types[i] = types[i - 1] if i > 0 else base_dir

    # W2: Search backward from each EN to first strong type; if AL, change EN -> AN
    last_strong = base_dir
    for i in range(n):
        if types[i] in ("L", "R", "AL"):
            last_strong = types[i]
        elif types[i] == "EN" and last_strong == "AL":
            types[i] = "AN"

    # W3: Change all ALs to R
    for i in range(n):
        if types[i] == "AL":
            types[i] = "R"

    # W4: Single ES between two EN -> EN; single CS between two EN/AN -> EN/AN
    for i in range(1, n - 1):
        if types[i] == "ES" and types[i - 1] == "EN" and types[i + 1] == "EN":
            types[i] = "EN"
        elif types[i] == "CS":
            if types[i - 1] == "EN" and types[i + 1] == "EN":
                types[i] = "EN"
            elif types[i - 1] == "AN" and types[i + 1] == "AN":
                types[i] = "AN"

    # W5: Sequence of ETs adjacent to EN changes to all EN
    i = 0
    while i < n:
        if types[i] == "ET":
            j = i
            while j < n and types[j] == "ET":
                j += 1
            adj_en = (i > 0 and types[i - 1] == "EN") or (j < n and types[j] == "EN")
            if adj_en:
                for k in range(i, j):
                    types[k] = "EN"
            i = j
        else:
            i += 1

    # W6: Remaining separators and terminators become ON
    for i in range(n):
        if types[i] in ("ES", "ET", "CS"):
            types[i] = "ON"

    # W7: Search backward from each EN to first strong type; if L, change EN -> L
    last_strong = base_dir
    for i in range(n):
        if types[i] in ("L", "R"):
            last_strong = types[i]
        elif types[i] == "EN" and last_strong == "L":
            types[i] = "L"

    # N1 / N2: Resolve neutral types (WS, ON, S, B, BN)
    _NEUTRALS = ("WS", "ON", "S", "B", "BN")
    i = 0
    while i < n:
        if types[i] in _NEUTRALS:
            j = i
            while j < n and types[j] in _NEUTRALS:
                j += 1
            prev_t = types[i - 1] if i > 0 else base_dir
            next_t = types[j] if j < n else base_dir
            prev_strong = "R" if prev_t in ("R", "EN", "AN") else "L"
            next_strong = "R" if next_t in ("R", "EN", "AN") else "L"
            resolved = prev_strong if prev_strong == next_strong else base_dir
            for k in range(i, j):
                types[k] = resolved
            i = j
        else:
            i += 1

    # I1 / I2: Resolve implicit embedding levels
    levels = [base_level] * n
    if base_level == 0:
        for i, t in enumerate(types):
            if t == "R":
                levels[i] = 1
            elif t in ("EN", "AN"):
                levels[i] = 2
            else:
                levels[i] = 0
    else:
        for i, t in enumerate(types):
            if t in ("L", "EN", "AN"):
                levels[i] = 2
            else:
                levels[i] = 1

    # L1: Reset trailing whitespace to paragraph base level
    k = n - 1
    while k >= 0 and orig_types[k] in ("WS", "S", "B"):
        levels[k] = base_level
        k -= 1

    # L4: Mirror paired brackets at odd embedding levels
    chars = list(line)
    for i in range(n):
        if levels[i] % 2 == 1 and chars[i] in _BIDI_MIRROR_PAIRS:
            chars[i] = _BIDI_MIRROR_PAIRS[chars[i]]

    # L2: Reverse contiguous sequences at each level from max_level down to 1
    max_level = max(levels)
    for lvl in range(max_level, 0, -1):
        idx = 0
        while idx < n:
            if levels[idx] >= lvl:
                end = idx + 1
                while end < n and levels[end] >= lvl:
                    end += 1
                chars[idx:end] = reversed(chars[idx:end])
                levels[idx:end] = reversed(levels[idx:end])
                idx = end
            else:
                idx += 1

    return "".join(chars)


def shape_text_bidi(text: str, *, allow_raqm_passthrough: bool = False) -> str:
    """Shape Arabic contextual forms and apply UAX #9 level-based visual BiDi reordering.

    - Pure ASCII and LTR-only strings return immediately with zero overhead.
    - When `allow_raqm_passthrough=True` (used internally before Pillow FreeType rendering)
      and `PIL.features.check('raqm')` is True, passes text cleanly to Raqm/HarfBuzz so
      shaping is never double-applied.
    - Otherwise performs pure-Python Arabic contextual joining (isolated/initial/medial/final
      + Lam-Alef ligatures) and UAX #9 level-based visual run reordering per line.
    """
    if not text or text.isascii():
        return text
    if not _has_rtl_script(text):
        return text
    if allow_raqm_passthrough and pil_features.check("raqm"):
        return text

    lines = text.split("\n")
    shaped_lines: List[str] = []
    for ln in lines:
        if not ln or ln.isascii() or not _has_rtl_script(ln):
            shaped_lines.append(ln)
            continue
        joined = _shape_arabic_contextual(ln)
        shaped_lines.append(_reorder_bidi_line(joined))
    return "\n".join(shaped_lines)


# ---------------------------------------------------------------------------
# 6. True Analytical MSDF (Multi-Channel Signed Distance Field) Generator & Renderer
# ---------------------------------------------------------------------------

_MSDF_COLOR_CYAN = 0b011     # G + B
_MSDF_COLOR_MAGENTA = 0b101  # R + B
_MSDF_COLOR_YELLOW = 0b110   # R + G
_MSDF_COLOR_WHITE = 0b111    # R + G + B
_MSDF_CYCLE_COLORS = (_MSDF_COLOR_YELLOW, _MSDF_COLOR_MAGENTA, _MSDF_COLOR_CYAN)


@dataclass(frozen=True)
class MSDFGlyph:
    """Multi-Channel Signed Distance Field glyph data (Chlumský MSDF)."""

    char: str
    msdf: np.ndarray  # shape (H, W, 3), dtype float32, values in [0.0, 1.0]
    px_range: float
    advance_em: float


def _clean_closed_contour(
    pts: Sequence[Tuple[float, float]],
    eps: float = 1e-7,
) -> List[Tuple[float, float]]:
    """Remove duplicate/zero-length consecutive vertices from a closed contour."""
    cleaned: List[Tuple[float, float]] = []
    for p in pts:
        if not cleaned or math.hypot(p[0] - cleaned[-1][0], p[1] - cleaned[-1][1]) > eps:
            cleaned.append((float(p[0]), float(p[1])))
    while len(cleaned) > 1 and math.hypot(cleaned[0][0] - cleaned[-1][0], cleaned[0][1] - cleaned[-1][1]) <= eps:
        cleaned.pop()
    return cleaned


def _contour_signed_area(verts: Sequence[Tuple[float, float]]) -> float:
    m = len(verts)
    if m < 3:
        return 0.0
    area2 = 0.0
    for i in range(m):
        x0, y0 = verts[i]
        x1, y1 = verts[(i + 1) % m]
        area2 += x0 * y1 - x1 * y0
    return 0.5 * area2


def _color_contour_edges_chlumsky(
    verts: Sequence[Tuple[float, float]],
    angle_threshold_deg: float = 3.0,
) -> List[Tuple[Tuple[float, float], Tuple[float, float], int]]:
    """Apply Chlumský edge coloring to a closed contour's segments.

    Cycles through cyan (0b011), magenta (0b101), and yellow (0b110) at sharp corners
    where the turning angle exceeds `angle_threshold_deg` (dot < cos(threshold)),
    guaranteeing adjacent edges at every sharp corner differ and intersect in 2 channels.
    Single-segment loops or contours with no sharp corners receive white (0b111).
    """
    m = len(verts)
    if m < 2:
        return []
    if m == 2:
        return [(verts[0], verts[1], _MSDF_COLOR_WHITE), (verts[1], verts[0], _MSDF_COLOR_WHITE)]

    # Compute unit direction vectors for each directed segment e_k = verts[k] -> verts[(k+1)%m]
    dirs: List[Tuple[float, float]] = []
    for k in range(m):
        a = verts[k]
        b = verts[(k + 1) % m]
        dx = b[0] - a[0]
        dy = b[1] - a[1]
        length = math.hypot(dx, dy)
        if length > 1e-12:
            dirs.append((dx / length, dy / length))
        else:
            dirs.append((1.0, 0.0))

    cos_thresh = math.cos(math.radians(angle_threshold_deg))
    corners: List[int] = []
    for k in range(m):
        d_in = dirs[(k - 1) % m]
        d_out = dirs[k]
        dot_val = d_in[0] * d_out[0] + d_in[1] * d_out[1]
        if dot_val < cos_thresh:
            corners.append(k)

    seg_colors = [_MSDF_COLOR_WHITE] * m
    num_corners = len(corners)

    if num_corners == 0:
        # Smooth / single-segment loop -> white 0b111
        pass
    elif num_corners == 1:
        # Teardrop contour: split into 3 colored arcs if enough segments exist
        if m >= 3:
            c0 = corners[0]
            for offset in range(m):
                seg_idx = (c0 + offset) % m
                bucket = min(2, (offset * 3) // m)
                seg_colors[seg_idx] = _MSDF_CYCLE_COLORS[bucket]
    else:
        # Partition segments into K logical edges starting at each sharp corner
        edge_colors: List[int] = [0] * num_corners
        edge_colors[0] = _MSDF_CYCLE_COLORS[0]
        for ci in range(1, num_corners - 1):
            prev_c = edge_colors[ci - 1]
            # Cycle to next color different from previous
            for cand in _MSDF_CYCLE_COLORS:
                if cand != prev_c:
                    edge_colors[ci] = cand
                    break
            # Deterministic rotation across the 3 colors
            idx_prev = _MSDF_CYCLE_COLORS.index(prev_c)
            edge_colors[ci] = _MSDF_CYCLE_COLORS[(idx_prev + 1) % 3]

        # Last logical edge must differ from both edge[num_corners - 2] and edge[0]
        forbidden = {edge_colors[num_corners - 2], edge_colors[0]}
        for cand in _MSDF_CYCLE_COLORS:
            if cand not in forbidden:
                edge_colors[num_corners - 1] = cand
                break

        for ci in range(num_corners):
            start_v = corners[ci]
            end_v = corners[(ci + 1) % num_corners]
            col = edge_colors[ci]
            cur = start_v
            while True:
                seg_colors[cur] = col
                cur = (cur + 1) % m
                if cur == end_v:
                    break

    return [
        (verts[k], verts[(k + 1) % m], seg_colors[k])
        for k in range(m)
    ]


def generate_glyph_msdf(
    char: str,
    font_name: str = "sans-bold",
    grid_size: int = 32,
    px_range: float = 4.0,
) -> MSDFGlyph:
    """Generate a true analytical Multi-Channel Signed Distance Field (MSDF) for a glyph.

    Extracts vector contours via `extract_glyph_outlines`, applies Chlumský edge coloring
    (0b011 cyan, 0b101 magenta, 0b110 yellow cycling at sharp corners > 3 deg; 0b111 white
    for smooth/single loops), computes exact analytical signed distances per RGB channel
    with exact point-in-polygon winding sign, and encodes `0.5 + sd / px_range` in `[0, 1]`.
    """
    ch = char[0] if char else " "
    gs = max(4, int(grid_size))
    pr = max(1e-3, float(px_range))

    outlines = extract_glyph_outlines(ch, font_name=font_name, scale=1.0, samples_per_curve=8)
    adv_em = float(outlines[0].advance_em) if outlines else 0.5

    if not outlines or not outlines[0].contours_polylines:
        return MSDFGlyph(
            char=ch,
            msdf=np.zeros((gs, gs, 3), dtype=np.float32),
            px_range=pr,
            advance_em=adv_em,
        )

    raw_contours = [
        _clean_closed_contour(poly)
        for poly in outlines[0].contours_polylines
    ]
    raw_contours = [c for c in raw_contours if len(c) >= 2]
    if not raw_contours:
        return MSDFGlyph(
            char=ch,
            msdf=np.zeros((gs, gs, 3), dtype=np.float32),
            px_range=pr,
            advance_em=adv_em,
        )

    # Bounding box in em space
    all_xs = [pt[0] for c in raw_contours for pt in c]
    all_ys = [pt[1] for c in raw_contours for pt in c]
    min_x, max_x = min(all_xs), max(all_xs)
    min_y, max_y = min(all_ys), max(all_ys)
    span = max(max_x - min_x, max_y - min_y, 1e-6)
    cx_em = 0.5 * (min_x + max_x)
    cy_em = 0.5 * (min_y + max_y)

    # Leave margin so exterior distance field falls off cleanly inside the grid
    pad = min(0.25 * gs, max(2.0, pr * 0.65))
    usable = max(1.0, float(gs) - 2.0 * pad)
    scale_px = usable / span
    half_gs = 0.5 * float(gs)

    # Transform contours into image pixel space (X right, Y down)
    px_contours: List[List[Tuple[float, float]]] = []
    for c in raw_contours:
        px_c = [
            ((pt[0] - cx_em) * scale_px + half_gs, (cy_em - pt[1]) * scale_px + half_gs)
            for pt in c
        ]
        px_contours.append(px_c)

    # Determine font-wide winding polarity from the largest-area outer contour
    areas = [_contour_signed_area(c) for c in px_contours]
    max_area_idx = max(range(len(areas)), key=lambda idx: abs(areas[idx]))
    # In Y-down pixel coords, CW contour has area > 0 and cross(u, p - a) > 0 on interior
    font_pol = 1.0 if areas[max_area_idx] >= 0.0 else -1.0

    # Apply Chlumský edge coloring across all contour segments
    colored_segments: List[Tuple[Tuple[float, float], Tuple[float, float], int]] = []
    for c in px_contours:
        colored_segments.extend(_color_contour_edges_chlumsky(c, angle_threshold_deg=3.0))

    if not colored_segments:
        return MSDFGlyph(
            char=ch,
            msdf=np.zeros((gs, gs, 3), dtype=np.float32),
            px_range=pr,
            advance_em=adv_em,
        )

    # Build vectorized segment arrays: shape (S,)
    ax = np.array([s[0][0] for s in colored_segments], dtype=np.float64)
    ay = np.array([s[0][1] for s in colored_segments], dtype=np.float64)
    bx = np.array([s[1][0] for s in colored_segments], dtype=np.float64)
    by = np.array([s[1][1] for s in colored_segments], dtype=np.float64)
    masks = np.array([s[2] for s in colored_segments], dtype=np.int32)

    tx = bx - ax
    ty = by - ay
    seg_len2 = tx * tx + ty * ty
    seg_len = np.sqrt(np.maximum(seg_len2, 1e-24))
    ux = tx / seg_len
    uy = ty / seg_len

    # Pixel center coordinates: shape (N,) where N = gs * gs
    coords = np.arange(gs, dtype=np.float64) + 0.5
    gx, gy = np.meshgrid(coords, coords)
    px = gx.ravel()  # (N,)
    py = gy.ravel()  # (N,)

    # Vectorized exact point-in-polygon winding number (nonzero winding rule)
    # Broadcast: (N, 1) vs (1, S)
    px_col = px[:, None]
    py_col = py[:, None]
    ax_row = ax[None, :]
    ay_row = ay[None, :]
    bx_row = bx[None, :]
    by_row = by[None, :]

    is_left = (bx_row - ax_row) * (py_col - ay_row) - (px_col - ax_row) * (by_row - ay_row)
    upward = (ay_row <= py_col) & (by_row > py_col) & (is_left > 0.0)
    downward = (ay_row > py_col) & (by_row <= py_col) & (is_left < 0.0)
    winding = upward.sum(axis=1) - downward.sum(axis=1)
    inside = winding != 0
    global_sign = np.where(inside, 1.0, -1.0)  # (N,)

    # Analytical distance from every pixel to every segment: shape (N, S)
    vx_a = px_col - ax_row
    vy_a = py_col - ay_row
    t_param = np.clip((vx_a * tx[None, :] + vy_a * ty[None, :]) / np.maximum(seg_len2[None, :], 1e-24), 0.0, 1.0)
    qx = ax_row + t_param * tx[None, :]
    qy = ay_row + t_param * ty[None, :]
    dx = px_col - qx
    dy = py_col - qy
    dist_euclid = np.sqrt(dx * dx + dy * dy)

    # Orthogonality tie-breaker |cross(u, (p - q) / d)|
    cross_uq = ux[None, :] * dy - uy[None, :] * dx
    ortho = np.abs(cross_uq) / np.maximum(dist_euclid, 1e-12)

    # Analytical signed perpendicular pseudo-distance to each segment's line
    # Positive on glyph interior side, negative on exterior side
    perp_sd = font_pol * (ux[None, :] * vy_a - uy[None, :] * vx_a)

    # Per-channel signed distance selection (R=bit2 0b100, G=bit1 0b010, B=bit0 0b001)
    ch_bits = (0b100, 0b010, 0b001)
    sd_channels = np.empty((px.shape[0], 3), dtype=np.float64)
    euclid_channels = np.empty((px.shape[0], 3), dtype=np.float64)

    for c_idx, bit in enumerate(ch_bits):
        in_ch = (masks & bit) != 0
        if not np.any(in_ch):
            # Defensive fallback if a channel somehow received no segments
            in_ch = np.ones_like(masks, dtype=bool)
        ch_dist = dist_euclid[:, in_ch]
        ch_ortho = ortho[:, in_ch]
        ch_perp = perp_sd[:, in_ch]

        # Primary key: minimum Euclidean distance; tie-breaker: maximum orthogonality
        # Add tiny tie-break offset (-1e-7 * ortho) when distances are effectively tied
        score = ch_dist - 1e-7 * ch_ortho
        best_j = np.argmin(score, axis=1)
        row_idx = np.arange(px.shape[0])
        best_euclid = ch_dist[row_idx, best_j]
        best_perp = ch_perp[row_idx, best_j]

        # Use pseudo-distance sign/value where consistent with edge orientation;
        # clamp magnitude to at most Euclidean distance so distant extensions never overpower
        sd_val = np.where(
            np.abs(best_perp) <= best_euclid + 1e-9,
            best_perp,
            np.copysign(best_euclid, best_perp),
        )
        sd_channels[:, c_idx] = sd_val
        euclid_channels[:, c_idx] = best_euclid

    # Guarantee exact interior/exterior sign consistency with point-in-polygon winding:
    # Wherever median(R, G, B) disagrees with exact winding sign (e.g. deep interior/exterior
    # far from a corner where an unrelated distant edge had opposite half-plane sign),
    # snap to exact signed Euclidean distance.
    r_sd, g_sd, b_sd = sd_channels[:, 0], sd_channels[:, 1], sd_channels[:, 2]
    med_sd = np.maximum(np.minimum(r_sd, g_sd), np.minimum(np.maximum(r_sd, g_sd), b_sd))
    sign_mismatch = (med_sd * global_sign) < 0.0
    if np.any(sign_mismatch):
        sd_channels[sign_mismatch] = global_sign[sign_mismatch, None] * euclid_channels[sign_mismatch]

    # Map signed distance to [0, 1]: 0.5 + sd / px_range
    msdf_flat = np.clip(0.5 + sd_channels / pr, 0.0, 1.0).astype(np.float32)
    msdf_img = msdf_flat.reshape((gs, gs, 3))

    return MSDFGlyph(
        char=ch,
        msdf=msdf_img,
        px_range=pr,
        advance_em=adv_em,
    )


def render_msdf_alpha(
    msdf_glyph: MSDFGlyph,
    out_h: int,
    out_w: int,
) -> np.ndarray:
    """Render a razor-sharp uint8 alpha mask `(out_h, out_w)` from an `MSDFGlyph`.

    Bilinearly samples `(out_h, out_w, 3)` from `msdf_glyph.msdf`, evaluates
    `sd = median(r, g, b) - 0.5`, and applies screen-pixel-range smoothstep AA.
    """
    oh = max(1, int(out_h))
    ow = max(1, int(out_w))
    msdf = np.asarray(msdf_glyph.msdf, dtype=np.float32)
    if msdf.ndim != 3 or msdf.shape[2] != 3 or msdf.shape[0] == 0 or msdf.shape[1] == 0:
        return np.zeros((oh, ow), dtype=np.uint8)

    in_h, in_w, _ = msdf.shape

    # Exact pixel-center bilinear sampling
    y_coords = np.clip(
        (np.arange(oh, dtype=np.float32) + 0.5) * (float(in_h) / float(oh)) - 0.5,
        0.0,
        float(in_h - 1),
    )
    x_coords = np.clip(
        (np.arange(ow, dtype=np.float32) + 0.5) * (float(in_w) / float(ow)) - 0.5,
        0.0,
        float(in_w - 1),
    )

    y0 = np.floor(y_coords).astype(np.int32)
    x0 = np.floor(x_coords).astype(np.int32)
    y1 = np.minimum(y0 + 1, in_h - 1)
    x1 = np.minimum(x0 + 1, in_w - 1)
    fy = (y_coords - y0)[:, None, None]
    fx = (x_coords - x0)[None, :, None]

    c00 = msdf[y0[:, None], x0[None, :]]
    c01 = msdf[y0[:, None], x1[None, :]]
    c10 = msdf[y1[:, None], x0[None, :]]
    c11 = msdf[y1[:, None], x1[None, :]]

    sampled = (
        (1.0 - fy) * ((1.0 - fx) * c00 + fx * c01)
        + fy * ((1.0 - fx) * c10 + fx * c11)
    )

    r = sampled[..., 0]
    g = sampled[..., 1]
    b = sampled[..., 2]
    med = np.maximum(np.minimum(r, g), np.minimum(np.maximum(r, g), b))
    sd = med - 0.5

    # Screen-pixel-range smoothstep anti-aliasing (~1 screen px edge transition at any scale)
    scale_factor = 0.5 * (float(ow) / float(in_w) + float(oh) / float(in_h))
    screen_px_range = max(1.0, float(msdf_glyph.px_range) * scale_factor)
    screen_px_dist = sd * screen_px_range

    t = np.clip(screen_px_dist + 0.5, 0.0, 1.0)
    alpha = t * t * (3.0 - 2.0 * t)
    return np.clip(np.rint(alpha * 255.0), 0.0, 255.0).astype(np.uint8)


# ---------------------------------------------------------------------------
# 7. AE / Alight Motion Text Animation Primitives (KINE-SSA v5.0)
# ---------------------------------------------------------------------------

_VALID_RANGE_FALLOFFS = frozenset(("smooth", "ramp_up", "ramp_down", "triangle", "step"))
_VALID_RANGE_ORDERS = frozenset(("forward", "reverse", "center_out", "random"))


def _clamp01(x: float) -> float:
    return 0.0 if x <= 0.0 else (1.0 if x >= 1.0 else float(x))


def _is_regional_indicator(ch: str) -> bool:
    cp = ord(ch)
    return 0x1F1E6 <= cp <= 0x1F1FF


def _is_grapheme_extend(ch: str) -> bool:
    """Return True if `ch` extends the preceding grapheme cluster (combining marks, VS, skin tones)."""
    cat = unicodedata.category(ch)
    if cat in ("Mn", "Mc", "Me"):
        return True
    cp = ord(ch)
    if 0xFE00 <= cp <= 0xFE0F or 0xE0100 <= cp <= 0xE01EF:
        return True
    if 0x1F3FB <= cp <= 0x1F3FF:
        return True
    return False


def _split_grapheme_clusters(text: str) -> List[str]:
    """Split `text` into Unicode grapheme clusters using pure-Python `unicodedata`.

    Keeps combining marks (`Mn`/`Mc`/`Me`), variation selectors, emoji skin-tone modifiers,
    ZWJ sequences (`\\u200D`), CRLF pairs (`\\r\\n`), and regional-indicator flag pairs
    attached to their base character so typewriter and glyph slicing never break characters.
    """
    if not text:
        return []

    clusters: List[str] = []
    join_next = False
    ri_pending = False

    for ch in text:
        if not clusters:
            clusters.append(ch)
            join_next = ch == "\u200D"
            ri_pending = _is_regional_indicator(ch)
            continue

        if join_next:
            clusters[-1] += ch
            join_next = ch == "\u200D"
            ri_pending = False
            continue

        if ch == "\n" and clusters[-1] == "\r":
            clusters[-1] += ch
            ri_pending = False
            continue

        if ch == "\u200D":
            clusters[-1] += ch
            join_next = True
            ri_pending = False
            continue

        if _is_grapheme_extend(ch):
            clusters[-1] += ch
            continue

        if _is_regional_indicator(ch) and ri_pending:
            clusters[-1] += ch
            ri_pending = False
            continue

        clusters.append(ch)
        ri_pending = _is_regional_indicator(ch)

    return clusters


def slice_graphemes_typewriter(
    text: str,
    reveal: float,
    cursor: str = "",
    cursor_blink_hz: float = 0.0,
    t: float = 0.0,
) -> str:
    """Grapheme-safe typewriter reveal with optional deterministic blinking cursor.

    - Splits `text` into Unicode grapheme clusters (combining marks and ZWJ sequences stay intact).
    - Reveals `n = int(round(clamp01(reveal) * len(clusters)))` clusters (`0 -> ""`, `1 -> text`).
    - Appends `cursor` when non-empty and (`cursor_blink_hz <= 0` or
      `int(math.floor(t * cursor_blink_hz * 2.0)) % 2 == 0`).
    """
    clusters = _split_grapheme_clusters(text)
    r = _clamp01(reveal)
    n = int(round(r * len(clusters)))
    out = "".join(clusters[:n])

    if cursor:
        hz = float(cursor_blink_hz)
        if hz <= 0.0 or (int(math.floor(float(t) * hz * 2.0)) % 2 == 0):
            out += cursor
    return out


def _deterministic_hash_u64(index: int, seed: int) -> int:
    """Pure-Python SplitMix64 hash for deterministic permutations with zero global RNG usage."""
    x = (
        ((int(seed) & 0xFFFFFFFFFFFFFFFF) * 0x9E3779B97F4A7C15)
        + ((int(index) + 1) * 0xBF58476D1CE4E5B9)
    ) & 0xFFFFFFFFFFFFFFFF
    x = ((x ^ (x >> 30)) * 0xBF58476D1CE4E5B9) & 0xFFFFFFFFFFFFFFFF
    x = ((x ^ (x >> 27)) * 0x94D049BB133111EB) & 0xFFFFFFFFFFFFFFFF
    return (x ^ (x >> 31)) & 0xFFFFFFFFFFFFFFFF


def _compute_order_ranks_and_positions(
    count: int,
    order: str = "forward",
    seed: int = 0,
) -> Tuple[List[int], List[float]]:
    """Compute per-unit stagger rank and normalized range position `u in (0, 1)`."""
    if count <= 0:
        return [], []

    norm_order = order.strip().lower()
    if norm_order not in _VALID_RANGE_ORDERS:
        raise ValueError(
            f"Unsupported range order: {order!r} (expected one of {sorted(_VALID_RANGE_ORDERS)})"
        )

    if norm_order == "forward":
        ranks = list(range(count))
        positions = [(i + 0.5) / float(count) for i in range(count)]
        return ranks, positions

    if norm_order == "reverse":
        ranks = [count - 1 - i for i in range(count)]
        positions = [(r + 0.5) / float(count) for r in ranks]
        return ranks, positions

    if norm_order == "center_out":
        mid = 0.5 * float(count - 1)
        num_shells = (count + 1) // 2
        offset = 0.5 if (count % 2 == 0) else 0.0
        ranks = [int(round(abs(float(i) - mid) - offset)) for i in range(count)]
        positions = [(r + 0.5) / float(num_shells) for r in ranks]
        return ranks, positions

    # "random": deterministic hash permutation using `seed` (zero global RNG)
    perm = sorted(range(count), key=lambda idx: (_deterministic_hash_u64(idx, seed), idx))
    ranks = [0] * count
    for rank_pos, unit_idx in enumerate(perm):
        ranks[unit_idx] = rank_pos
    positions = [(ranks[i] + 0.5) / float(count) for i in range(count)]
    return ranks, positions


@dataclass(frozen=True)
class TextRangeSelector:
    """After Effects / Alight Motion style text range selector specification."""

    range_start: float = 0.0
    range_end: float = 1.0
    range_offset: float = 0.0
    falloff: str = "smooth"
    order: str = "forward"
    seed: int = 0


def eval_range_weights(
    count: int,
    range_start: float = 0.0,
    range_end: float = 1.0,
    range_offset: float = 0.0,
    falloff: str = "smooth",
    order: str = "forward",
    seed: int = 0,
) -> List[float]:
    """Evaluate per-unit range selector weights in `[0.0, 1.0]` for `count` text units.

    Supports:
    - `falloff`: `"smooth"`, `"ramp_up"`, `"ramp_down"`, `"triangle"`, `"step"`.
    - `order`: `"forward"`, `"reverse"`, `"center_out"`, `"random"` (deterministic hash, zero global RNG).
    """
    if count <= 0:
        return []

    norm_falloff = falloff.strip().lower()
    if norm_falloff not in _VALID_RANGE_FALLOFFS:
        raise ValueError(
            f"Unsupported range falloff: {falloff!r} (expected one of {sorted(_VALID_RANGE_FALLOFFS)})"
        )

    _, positions = _compute_order_ranks_and_positions(count, order=order, seed=seed)

    lo = float(range_start) + float(range_offset)
    hi = float(range_end) + float(range_offset)
    if hi < lo:
        lo, hi = hi, lo
    span = hi - lo
    if span <= 1e-12:
        return [0.0] * count

    weights: List[float] = []
    for pos in positions:
        if pos < lo or pos > hi:
            weights.append(0.0)
            continue
        local = _clamp01((pos - lo) / span)
        if norm_falloff == "step":
            w = 1.0
        elif norm_falloff == "ramp_up":
            w = local
        elif norm_falloff == "ramp_down":
            w = 1.0 - local
        elif norm_falloff == "triangle":
            w = 1.0 - abs(2.0 * local - 1.0)
        else:  # "smooth": raised-cosine C1 bell
            w = 0.5 * (1.0 - math.cos(2.0 * math.pi * local))
        weights.append(_clamp01(w))

    return weights


@dataclass(frozen=True)
class AnimatedGlyphUnit:
    """Evaluated per-unit text animator state ready for rendering."""

    text: str
    x_anc: float
    y_anc: float
    scale: float
    rot_deg: float
    opacity: float
    blur_px: float
    fill_lin: Tuple[float, ...]
    width_anc: float = 0.0
    height_anc: float = 0.0
    index: int = 0
    progress: float = 1.0
    range_weight: float = 1.0


def compute_text_animator_units(
    text: str,
    font_name: str = "sans-bold",
    size_anc: float = 48.0,
    canvas: Optional[CanvasSpec] = None,
    unit_mode: str = "glyph",
    max_width_anc: Optional[float] = None,
    align: str = "left",
    tracking_anc: float = 0.0,
    line_height_mult: float = 1.25,
    dx: float = 0.0,
    dy: float = 0.0,
    scale: float = 1.0,
    rot_deg: float = 0.0,
    opacity: float = 1.0,
    blur: float = 0.0,
    fill_lin: Tuple[float, ...] = (1.0, 1.0, 1.0),
    base_fill_lin: Optional[Tuple[float, ...]] = None,
    t: float = 0.0,
    t0: float = 0.0,
    t1: float = 1.0,
    stag_s: float = 0.0,
    curve_eval_fn: Optional[Callable[[float], float]] = None,
    range_selector: Optional[TextRangeSelector] = None,
    include_spaces: bool = False,
) -> List[AnimatedGlyphUnit]:
    """Compute exact per-unit animated text properties (`glyph`, `word`, or `line` mode).

    Combines kerning-aware layout (with `tracking_anc` and `line_height_mult`), per-unit stagger
    timing (`t`, `t0`, `t1`, `stag_s`, `curve_eval_fn`), and optional `TextRangeSelector` weights
    to produce `AnimatedGlyphUnit` instances ready for rendering.
    """
    if not text:
        return []

    norm_mode = unit_mode.strip().lower()
    if norm_mode not in ("glyph", "char", "word", "line"):
        raise ValueError(
            f"Unsupported unit_mode: {unit_mode!r} (expected 'glyph', 'char', 'word', or 'line')"
        )

    spec = canvas or CanvasSpec()
    px_size = max(8, int(round(spec.anc_len_to_px(size_anc))))
    font = load_font(font_name, px_size)

    if max_width_anc is not None and max_width_anc > 0.0:
        max_w_px = spec.anc_len_to_px(max_width_anc)
        lines = wrap_text_knuth_plass(text, max_width=max_w_px, font_name=font_name, px_size=px_size)
    else:
        lines = text.split("\n")

    bb_ref = font.getbbox("Hg0123456789")
    line_h_px = max(float(bb_ref[3] - bb_ref[1]), float(px_size) * 1.15)
    line_h_anc = spec.px_len_to_anc(line_h_px)
    line_step_anc = line_h_anc * max(0.8, float(line_height_mult))
    track = float(tracking_anc)

    # First pass: collect base unit geometry (text, x_base, y_base, width_anc, height_anc)
    raw_units: List[Tuple[str, float, float, float, float]] = []

    for line_i, line in enumerate(lines):
        if not line:
            continue
        shaped = shape_text_bidi(line)
        clusters = _split_grapheme_clusters(shaped)
        n_cl = len(clusters)
        base_line_w_px = float(font.getlength(shaped))
        total_line_w_anc = spec.px_len_to_anc(base_line_w_px) + max(0, n_cl - 1) * track

        if align == "center":
            x_origin_anc = -0.5 * total_line_w_anc
        elif align == "right":
            x_origin_anc = -total_line_w_anc
        else:
            x_origin_anc = 0.0

        y_off_anc = -float(line_i) * line_step_anc

        if norm_mode == "line":
            raw_units.append((shaped, x_origin_anc, y_off_anc, total_line_w_anc, line_h_anc))
        elif norm_mode in ("glyph", "char"):
            prefix = ""
            prev_px = 0.0
            for cl_i, cl in enumerate(clusters):
                prefix += cl
                cur_px = float(font.getlength(prefix))
                adv_px = max(0.0, cur_px - prev_px)
                if cl.isspace() and not include_spaces:
                    prev_px = cur_px
                    continue
                x_anc = x_origin_anc + spec.px_len_to_anc(prev_px) + float(cl_i) * track
                w_anc = spec.px_len_to_anc(adv_px)
                raw_units.append((cl, x_anc, y_off_anc, w_anc, line_h_anc))
                prev_px = cur_px
        else:  # "word"
            # Group contiguous non-space grapheme clusters into words while honoring tracking
            cl_prefix = ""
            cl_starts_px: List[float] = []
            cl_ends_px: List[float] = []
            prev_px = 0.0
            for cl in clusters:
                cl_starts_px.append(prev_px)
                cl_prefix += cl
                cur_px = float(font.getlength(cl_prefix))
                cl_ends_px.append(cur_px)
                prev_px = cur_px

            idx = 0
            while idx < n_cl:
                if clusters[idx].isspace():
                    idx += 1
                    continue
                end_i = idx + 1
                while end_i < n_cl and not clusters[end_i].isspace():
                    end_i += 1
                word_txt = "".join(clusters[idx:end_i])
                x_anc = x_origin_anc + spec.px_len_to_anc(cl_starts_px[idx]) + float(idx) * track
                w_px = max(0.0, cl_ends_px[end_i - 1] - cl_starts_px[idx])
                w_anc = spec.px_len_to_anc(w_px) + max(0, (end_i - idx) - 1) * track
                raw_units.append((word_txt, x_anc, y_off_anc, w_anc, line_h_anc))
                idx = end_i

    count = len(raw_units)
    if count == 0:
        return []

    if range_selector is not None:
        ranks, _ = _compute_order_ranks_and_positions(
            count, order=range_selector.order, seed=range_selector.seed
        )
        range_weights = eval_range_weights(
            count,
            range_start=range_selector.range_start,
            range_end=range_selector.range_end,
            range_offset=range_selector.range_offset,
            falloff=range_selector.falloff,
            order=range_selector.order,
            seed=range_selector.seed,
        )
    else:
        ranks = list(range(count))
        range_weights = [1.0] * count

    target_fill = tuple(float(c) for c in fill_lin)
    start_fill = tuple(float(c) for c in base_fill_lin) if base_fill_lin is not None else target_fill
    if len(start_fill) != len(target_fill):
        start_fill = target_fill

    t_f = float(t)
    t0_f = float(t0)
    t1_f = float(t1)
    stag_f = float(stag_s)
    dur = t1_f - t0_f

    animated: List[AnimatedGlyphUnit] = []
    for i, (u_text, x_base, y_base, w_anc, h_anc) in enumerate(raw_units):
        u_t0 = t0_f + float(ranks[i]) * stag_f
        if dur <= 1e-12:
            u_raw = 1.0 if t_f >= u_t0 else 0.0
        else:
            u_raw = _clamp01((t_f - u_t0) / dur)

        eased = float(curve_eval_fn(u_raw)) if curve_eval_fn is not None else u_raw
        rw = float(range_weights[i])
        influence = eased * rw

        x_out = x_base + float(dx) * influence
        y_out = y_base + float(dy) * influence
        scale_out = 1.0 + (float(scale) - 1.0) * influence
        rot_out = float(rot_deg) * influence
        opacity_out = _clamp01(1.0 + (float(opacity) - 1.0) * influence)
        blur_out = max(0.0, float(blur) * influence)
        fill_out = tuple(
            (1.0 - influence) * start_fill[c] + influence * target_fill[c]
            for c in range(len(target_fill))
        )

        animated.append(
            AnimatedGlyphUnit(
                text=u_text,
                x_anc=x_out,
                y_anc=y_out,
                scale=scale_out,
                rot_deg=rot_out,
                opacity=opacity_out,
                blur_px=blur_out,
                fill_lin=fill_out,
                width_anc=w_anc,
                height_anc=h_anc,
                index=i,
                progress=u_raw,
                range_weight=rw,
            )
        )

    return animated


def layout_text_on_path(
    text: str,
    path_pts: np.ndarray,
    font_size_px: float,
    path_offset: float = 0.0,
    tracking_px: float = 0.0,
    align: str = "tangent",
    font_name: str = "sans",
) -> List[Tuple[str, float, float, float]]:
    """Place glyphs along an arbitrary 2D polyline `(N, 2)` parameterized by exact arc length.

    Each grapheme cluster is positioned at `s = path_offset * total_len + cumulative_advance`
    (stepping by `glyph_advance + tracking_px`), linearly interpolated along the polyline, with
    tangent angle `math.degrees(math.atan2(dy, dx))` (or `0.0` when `align == "upright"`).
    Returns `List[Tuple[glyph, x, y, angle_deg]]`.
    """
    if not text:
        return []

    norm_align = align.strip().lower()
    if norm_align not in ("tangent", "upright"):
        raise ValueError(f"Unsupported align mode: {align!r} (expected 'tangent' or 'upright')")

    pts = np.asarray(path_pts, dtype=np.float64)
    if pts.ndim != 2 or pts.shape[0] < 2 or pts.shape[1] != 2:
        return []

    diffs = pts[1:] - pts[:-1]
    seg_lens = np.hypot(diffs[:, 0], diffs[:, 1])
    cum_s = np.empty(pts.shape[0], dtype=np.float64)
    cum_s[0] = 0.0
    np.cumsum(seg_lens, out=cum_s[1:])
    total_len = float(cum_s[-1])
    if total_len <= 1e-12:
        return []

    num_segs = int(seg_lens.shape[0])
    nonzero_indices = np.flatnonzero(seg_lens > 1e-12)
    if nonzero_indices.size == 0:
        return []

    font = load_font(font_name, max(6, int(round(float(font_size_px)))))
    clusters = _split_grapheme_clusters(text)
    track = float(tracking_px)
    s_origin = float(path_offset) * total_len

    results: List[Tuple[str, float, float, float]] = []
    cum_adv = 0.0

    for cl in clusters:
        s = s_origin + cum_adv
        s_clamped = 0.0 if s <= 0.0 else (total_len if s >= total_len else s)

        seg_idx = int(np.searchsorted(cum_s, s_clamped, side="right")) - 1
        if seg_idx < 0:
            seg_idx = 0
        elif seg_idx >= num_segs:
            seg_idx = num_segs - 1

        if seg_lens[seg_idx] <= 1e-12:
            # Snap to nearest non-zero-length segment for a well-defined tangent
            pos_in_nz = int(np.searchsorted(nonzero_indices, seg_idx))
            if pos_in_nz >= nonzero_indices.size:
                seg_idx = int(nonzero_indices[-1])
            else:
                seg_idx = int(nonzero_indices[pos_in_nz])

        seg_len = float(seg_lens[seg_idx])
        local_t = _clamp01((s_clamped - float(cum_s[seg_idx])) / seg_len)
        dx_s = float(diffs[seg_idx, 0])
        dy_s = float(diffs[seg_idx, 1])
        x = float(pts[seg_idx, 0]) + local_t * dx_s
        y = float(pts[seg_idx, 1]) + local_t * dy_s
        angle_deg = 0.0 if norm_align == "upright" else math.degrees(math.atan2(dy_s, dx_s))

        results.append((cl, x, y, angle_deg))
        adv = max(0.0, float(font.getlength(cl)))
        cum_adv += adv + track

    return results


# =========================================================================
# KINE v8.0: Text Scramble (`textrand`), Blink (`blink2`), ASCII-Hack Linter
#            & Built-In Vector UI Icon Registry
# =========================================================================

_SCRAMBLE_DEFAULT_CHARSET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789#$%&*+/<>="

_ASCII_ICON_HACK_PATTERNS: List[Tuple[str, str, str]] = [
    (r"\[\s*[vVxX]\s*\]", "checkmark/cross", "Use built-in vector icon `checkmark`/`cross` or Unicode U+2713/U+2715."),
    (r"\(\s*[vVxX]\s*\)", "checkmark/cross", "Use built-in vector icon `checkmark`/`cross` instead of ASCII `(x)`/`(v)`."),
    (r"<3", "heart", "Use built-in vector icon `heart` instead of ASCII `<3`."),
    (r">>|<<|->|<-", "arrow", "Use built-in vector icon `arrow_right`/`arrow_left` instead of ASCII arrows."),
]


def _deterministic_char_hash(idx: int, step: int, seed: int) -> int:
    x = ((idx * 2654435761) ^ (step * 2246822519) ^ (seed * 3266489917)) & 0xFFFFFFFF
    x = ((x ^ (x >> 16)) * 0x45D9F3B) & 0xFFFFFFFF
    return (x ^ (x >> 16)) & 0xFFFFFFFF


def eval_text_scramble(
    text: str,
    progress: float,
    t: float = 0.0,
    rate_hz: float = 18.0,
    seed: int = 0,
    charset: str = _SCRAMBLE_DEFAULT_CHARSET,
    preserve_whitespace: bool = True,
) -> str:
    """Deterministic `textrand` glitch-scramble reveal.

    As `progress` advances from `0.0` to `1.0`, graphemes lock cleanly left-to-right
    while unresolved trailing graphemes cycle deterministically through `charset` at `rate_hz`.
    """
    if not text:
        return ""
    p = max(0.0, min(1.0, float(progress) if math.isfinite(float(progress)) else 0.0))
    if p >= 1.0:
        return text
    cs = charset if charset else _SCRAMBLE_DEFAULT_CHARSET
    n = len(text)
    locked = int(math.floor(p * n))
    step = int(math.floor(max(0.0, float(t)) * max(1.0, float(rate_hz))))
    out_chars: List[str] = []
    for i, ch in enumerate(text):
        if i < locked:
            out_chars.append(ch)
        elif preserve_whitespace and ch.isspace():
            out_chars.append(ch)
        else:
            h = _deterministic_char_hash(i, step, int(seed))
            out_chars.append(cs[h % len(cs)])
    return "".join(out_chars)


def eval_blink_opacity(
    t: float,
    hz: float = 4.0,
    duty: float = 0.5,
    phase: float = 0.0,
    min_op: float = 0.0,
    max_op: float = 1.0,
) -> float:
    """Deterministic beat-synced `blink2` square-wave opacity modulator."""
    t_f = float(t) if math.isfinite(float(t)) else 0.0
    hz_f = max(0.0, float(hz) if math.isfinite(float(hz)) else 0.0)
    if hz_f <= 1e-9:
        return float(max_op)
    d = max(0.0, min(1.0, float(duty)))
    cyc = (t_f * hz_f + float(phase)) % 1.0
    return float(max_op) if cyc < d else float(min_op)


def detect_ascii_icon_hacks(text: str) -> List[Dict[str, str]]:
    """Detect crude ASCII UI icon hacks (`[v]`, `[x]`, `>>`, `<3`, `->`) in text layers."""
    import re

    if not text:
        return []
    hits: List[Dict[str, str]] = []
    for pat, icon_name, suggestion in _ASCII_ICON_HACK_PATTERNS:
        m = re.search(pat, text)
        if m:
            hits.append(
                {
                    "match": m.group(0),
                    "suggested_icon": icon_name,
                    "suggestion": suggestion,
                }
            )
    return hits


_VECTOR_UI_ICONS: Dict[str, List[List[Tuple[float, float]]]] = {
    # Normalized [-0.5 .. +0.5] polylines/polygons for crisp zoom-invariant UI icons
    "checkmark": [[(-0.36, 0.02), (-0.10, 0.30), (0.38, -0.28)]],
    "cross": [[(-0.32, -0.32), (0.32, 0.32)], [(0.32, -0.32), (-0.32, 0.32)]],
    "arrow_right": [[(-0.36, 0.0), (0.34, 0.0)], [(0.08, -0.26), (0.34, 0.0), (0.08, 0.26)]],
    "arrow_left": [[(0.36, 0.0), (-0.34, 0.0)], [(-0.08, -0.26), (-0.34, 0.0), (-0.08, 0.26)]],
    "play": [[(-0.26, -0.34), (0.36, 0.0), (-0.26, 0.34), (-0.26, -0.34)]],
    "pause": [[(-0.26, -0.32), (-0.26, 0.32)], [(0.26, -0.32), (0.26, 0.32)]],
    "cursor": [[(-0.22, -0.40), (-0.22, 0.28), (-0.04, 0.12), (0.12, 0.40), (0.22, 0.34), (0.06, 0.06), (0.28, 0.06), (-0.22, -0.40)]],
    "search": [
        [(0.18 * math.cos(a), 0.18 * math.sin(a) - 0.08) for a in [i * 2.0 * math.pi / 16.0 for i in range(17)]],
        [(0.12, 0.05), (0.38, 0.34)],
    ],
    "heart": [
        [
            (0.0, 0.36),
            (-0.38, 0.02),
            (-0.40, -0.20),
            (-0.24, -0.36),
            (0.0, -0.18),
            (0.24, -0.36),
            (0.40, -0.20),
            (0.38, 0.02),
            (0.0, 0.36),
        ]
    ],
    "star": [
        [
            (
                (0.42 if i % 2 == 0 else 0.18) * math.cos(math.radians(-90.0 + i * 36.0)),
                (0.42 if i % 2 == 0 else 0.18) * math.sin(math.radians(-90.0 + i * 36.0)),
            )
            for i in range(11)
        ]
    ],
}


def get_vector_icon_paths(icon_name: str, size_px: float = 32.0) -> List[np.ndarray]:
    """Return scaled polyline/polygon arrays for built-in crisp vector UI icons."""
    key = str(icon_name or "").strip().lower()
    raw = _VECTOR_UI_ICONS.get(key)
    if raw is None:
        return []
    s = max(1.0, float(size_px))
    return [np.array([(x * s, y * s) for (x, y) in poly], dtype=np.float64) for poly in raw]


# ═══════════════════════════════════════════════════════════════════════════════
# KINE v10.0 — AbsentMotion Full `Text Transform` & `Timecode` Engine
# ═══════════════════════════════════════════════════════════════════════════════

from dataclasses import dataclass

@dataclass
class AMTextTransformSpec:
    """Complete AbsentMotion `com.alightcreative.effects.texttransform` specification."""
    component: str = "letter"          # "letter" | "word" | "line"
    anchor: str = "letter"             # "letter" | "layer"
    start: float = 0.0                 # [0..1] range start
    end: float = 1.0                   # [0..1] range end
    phase: float = 0.0                 # phase shift [-inf..inf]
    overlap: float = 0.5               # [0..1] per-unit ramp width overlap
    shape: str = "ramp"                # "ramp" | "triangle" | "smooth"
    ease_in: float = 0.0               # [-1..1]
    ease_out: float = 0.0              # [-1..1]
    random_order: bool = False
    seed: int = 1337
    offset_x: float = 0.0              # px
    offset_y: float = 0.0              # px
    angle_deg: float = 0.0             # degrees
    scale: float = 1.0                 # target scale at weight=1
    alpha: float = 1.0                 # target alpha multiplier at weight=1
    fill_rgb: Optional[Tuple[float, float, float]] = None    # target [0..1] RGB at weight=1
    stroke_rgb: Optional[Tuple[float, float, float]] = None  # target [0..1] RGB at weight=1


@dataclass
class AMTextUnitState:
    """Evaluated per-unit (letter/word/line) transform state."""
    index: int
    text: str
    weight: float                      # [0..1] activation weight
    dx: float                          # px offset X
    dy: float                          # px offset Y
    angle_deg: float                   # degrees
    scale: float                       # scale factor
    alpha: float                       # [0..1] alpha multiplier
    anchor_mode: str                   # "letter" | "layer"
    fill_rgb: Optional[Tuple[float, float, float]] = None
    stroke_rgb: Optional[Tuple[float, float, float]] = None


def _am_ease_weight(u: float, ease_in: float, ease_out: float) -> float:
    """AbsentMotion smoothstep/power easing on unit range weight u in [0, 1]."""
    t = max(0.0, min(1.0, float(u)))
    ei = max(-1.0, min(1.0, float(ease_in)))
    eo = max(-1.0, min(1.0, float(ease_out)))
    if abs(ei) < 1e-6 and abs(eo) < 1e-6:
        return t
    # Blend cubic Hermite / power ease-in and ease-out monotonically without NaN
    p_in = 1.0 + ei * 1.5 if ei >= 0.0 else 1.0 / (1.0 - ei * 1.5)
    p_out = 1.0 + eo * 1.5 if eo >= 0.0 else 1.0 / (1.0 - eo * 1.5)
    t_in = t ** max(0.2, p_in)
    t_out = 1.0 - ((1.0 - t) ** max(0.2, p_out))
    # Smooth crossfade across t
    s = t * t * (3.0 - 2.0 * t)
    return max(0.0, min(1.0, t_in * (1.0 - s) + t_out * s))


def _am_split_text_units(text: str, component: str) -> List[str]:
    """Split text into letter, word, or line units preserving order."""
    comp = str(component or "letter").strip().lower()
    if comp == "line":
        units = text.splitlines()
        return units if units else [text]
    if comp == "word":
        units = [w for w in text.split() if w]
        return units if units else [text]
    # Default: letter (preserve non-empty characters; spaces still get indices like AM)
    return list(text)


def eval_am_text_transform(
    text: str,
    spec: AMTextTransformSpec,
    base_fill_rgb: Tuple[float, float, float] = (1.0, 1.0, 1.0),
    base_stroke_rgb: Optional[Tuple[float, float, float]] = None,
) -> List[AMTextUnitState]:
    """Evaluate AbsentMotion `Text Transform` across all letter/word/line units.

    Mathematically reproduces AM's Range Selector (`start`, `end`, `phase`, `overlap`,
    `shape`, `ease_in`, `ease_out`, `random_order`) and per-unit transform interpolation.
    """
    units = _am_split_text_units(text, spec.component)
    n = len(units)
    if n == 0:
        return []

    order = list(range(n))
    if spec.random_order and n > 1:
        rng = np.random.default_rng(int(spec.seed) & 0xFFFFFFFF)
        order = rng.permutation(n).tolist()

    s_val = max(0.0, min(1.0, float(spec.start)))
    e_val = max(0.0, min(1.0, float(spec.end)))
    if e_val < s_val:
        s_val, e_val = e_val, s_val
    span = max(1e-6, e_val - s_val)
    ov = max(0.0, min(1.0, float(spec.overlap)))
    phase = float(spec.phase)
    shape = str(spec.shape or "ramp").strip().lower()
    anchor_mode = "layer" if str(spec.anchor or "letter").strip().lower() == "layer" else "letter"

    # Per-unit normalized position u_i in [0, 1]
    out: List[AMTextUnitState] = []
    for idx, tok in enumerate(units):
        rank = order[idx]
        u_unit = (rank / float(max(1, n - 1))) if n > 1 else 0.0
        # Map through phase and range [s_val, e_val] with overlap width
        u_shifted = u_unit - phase
        width = max(1e-4, span * (0.05 + 0.95 * ov))
        raw = (u_shifted - s_val) / width

        if shape == "triangle":
            # Peaks at center of [s_val, e_val]
            center = 0.5 * (s_val + e_val)
            half_w = max(1e-4, 0.5 * width)
            raw_w = max(0.0, 1.0 - abs(u_shifted - center) / half_w)
        elif shape == "smooth":
            c = max(0.0, min(1.0, raw))
            raw_w = c * c * (3.0 - 2.0 * c)
        else:
            # Standard AM ramp: 1 inside [s_val, e_val] with soft overlap edge
            if u_shifted <= s_val:
                raw_w = 0.0
            elif u_shifted >= e_val:
                raw_w = 1.0
            else:
                raw_w = max(0.0, min(1.0, (u_shifted - s_val) / max(1e-6, width)))

        w = _am_ease_weight(raw_w, spec.ease_in, spec.ease_out)

        dx = float(spec.offset_x) * w
        dy = float(spec.offset_y) * w
        ang = float(spec.angle_deg) * w
        sc = 1.0 + (float(spec.scale) - 1.0) * w
        al = max(0.0, min(1.0, 1.0 + (float(spec.alpha) - 1.0) * w))

        f_rgb = None
        if spec.fill_rgb is not None:
            f_rgb = (
                float(base_fill_rgb[0]) * (1.0 - w) + float(spec.fill_rgb[0]) * w,
                float(base_fill_rgb[1]) * (1.0 - w) + float(spec.fill_rgb[1]) * w,
                float(base_fill_rgb[2]) * (1.0 - w) + float(spec.fill_rgb[2]) * w,
            )
        st_rgb = None
        if spec.stroke_rgb is not None:
            bs = base_stroke_rgb if base_stroke_rgb is not None else base_fill_rgb
            st_rgb = (
                float(bs[0]) * (1.0 - w) + float(spec.stroke_rgb[0]) * w,
                float(bs[1]) * (1.0 - w) + float(spec.stroke_rgb[1]) * w,
                float(bs[2]) * (1.0 - w) + float(spec.stroke_rgb[2]) * w,
            )

        out.append(AMTextUnitState(
            index=idx,
            text=tok,
            weight=w,
            dx=dx,
            dy=dy,
            angle_deg=ang,
            scale=sc,
            alpha=al,
            anchor_mode=anchor_mode,
            fill_rgb=f_rgb,
            stroke_rgb=st_rgb,
        ))
    return out


def format_timecode(
    seconds: float,
    fps: float = 30.0,
    fmt: str = "smpte",
    offset_sec: float = 0.0,
    countdown_from: Optional[float] = None,
) -> str:
    """AbsentMotion `Timecode` / `Clock` text generator (finite-safe, zero NaN).

    Supported `fmt`:
      - `"smpte"`: `HH:MM:SS:FF`
      - `"ms"`: `MM:SS.mmm`
      - `"hms"`: `HH:MM:SS`
      - `"sec"`: `SS.ff`
    """
    t = float(seconds) if math.isfinite(float(seconds)) else 0.0
    off = float(offset_sec) if math.isfinite(float(offset_sec)) else 0.0
    t = t + off
    if countdown_from is not None and math.isfinite(float(countdown_from)):
        t = float(countdown_from) - t
    neg = t < 0.0
    t = abs(t)
    fps_safe = max(1.0, float(fps) if math.isfinite(float(fps)) else 30.0)

    total_sec = int(math.floor(t))
    frac = t - total_sec
    hh = total_sec // 3600
    mm = (total_sec % 3600) // 60
    ss = total_sec % 60
    ff = min(int(round(fps_safe)) - 1, int(math.floor(frac * fps_safe)))
    ms = min(999, int(math.floor(frac * 1000.0)))

    sign = "-" if neg else ""
    mode = str(fmt or "smpte").strip().lower()
    if mode == "ms":
        return f"{sign}{mm + hh * 60:02d}:{ss:02d}.{ms:03d}"
    if mode == "hms":
        return f"{sign}{hh:02d}:{mm:02d}:{ss:02d}"
    if mode == "sec":
        return f"{sign}{t:06.2f}"
    return f"{sign}{hh:02d}:{mm:02d}:{ss:02d}:{ff:02d}"
