"""Data-Driven Charts & Infographics Layout Subsystem (ANC-1000).

Implements KINE-SSA v4.0 chart invariants (Agents 4, 5, 8, 10, 13):
- Columnar DataTableAsset (CSV/JSON) with per-row content hashes & compile-time min/max bounds.
- Temporal-envelope margin locking via Heckbert's "Nice Numbers" (zero margin jitter).
- O(N log N) crossing-free monotonic sweep-line label separation.
- Responsive 16:9 <-> 9:16 reflow: vertical bars (>4 items) automatically pivot to horizontal bars
  while enforcing hard legibility floor min_label_anc = 20.
- Value-to-geometry honesty audit (<= 2% linear scale error).
- `chart.line`: single/multi-series line charts with Heckbert Y-axis, Centripetal Catmull-Rom
  (alpha=0.5) curve interpolation, arc-length animated draw-on (`progress`/`trim_end`),
  area-under-curve polygons, and data-point markers.
- `chart.pie`: pie & donut (`inner_ratio` in [0, 0.85]) charts with animated sweep `progress`,
  analytical wedge angles, percentage labels, and collision-free radial leader positions.
- `chart.race`: time-varying bar chart race with `rank_spring` smooth vertical rank
  interpolation across keyframe snapshots.
"""

from __future__ import annotations

import csv
import hashlib
import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

from .coords import CanvasSpec
from .curves import eval_spring


@dataclass
class DataTableAsset:
    """Immutable columnar data table with per-row content hashes."""

    columns: List[str]
    rows: List[Dict[str, Any]]
    row_hashes: List[str]
    table_hash: str
    numeric_bounds: Dict[str, Tuple[float, float]] = field(default_factory=dict)


def load_data_table(path: Path) -> DataTableAsset:
    """Load CSV or JSON array into a deterministic columnar DataTableAsset."""
    raw = path.read_text(encoding="utf-8")
    rows: List[Dict[str, Any]] = []
    if path.suffix.lower() == ".json":
        parsed = json.loads(raw)
        if not isinstance(parsed, list):
            raise ValueError("JSON data table must be a list of objects")
        rows = [dict(r) for r in parsed]
        cols = list(rows[0].keys()) if rows else []
    else:
        reader = csv.DictReader(raw.splitlines())
        cols = list(reader.fieldnames or [])
        for r in reader:
            parsed_row: Dict[str, Any] = {}
            for k, v in r.items():
                try:
                    parsed_row[k] = float(v)
                except (TypeError, ValueError):
                    parsed_row[k] = v
            rows.append(parsed_row)

    row_hashes = [
        hashlib.blake2b(json.dumps(r, sort_keys=True).encode("utf-8"), digest_size=16).hexdigest()
        for r in rows
    ]
    table_hash = hashlib.blake2b("".join(row_hashes).encode("utf-8"), digest_size=16).hexdigest()

    bounds: Dict[str, Tuple[float, float]] = {}
    for c in cols:
        nums = [float(r[c]) for r in rows if isinstance(r.get(c), (int, float)) and math.isfinite(float(r[c]))]
        if nums:
            bounds[c] = (min(nums), max(nums))

    return DataTableAsset(
        columns=cols,
        rows=rows,
        row_hashes=row_hashes,
        table_hash=table_hash,
        numeric_bounds=bounds,
    )


def heckbert_nice_num(x: float, round_val: bool = False) -> float:
    """Paul Heckbert's 'Nice Numbers' algorithm for deterministic axis ticks."""
    if x <= 0.0:
        return 1.0
    expv = math.floor(math.log10(x))
    f = x / (10.0 ** expv)
    if round_val:
        if f < 1.5:
            nf = 1.0
        elif f < 3.0:
            nf = 2.0
        elif f < 7.0:
            nf = 5.0
        else:
            nf = 10.0
    else:
        if f <= 1.0:
            nf = 1.0
        elif f <= 2.0:
            nf = 2.0
        elif f <= 5.0:
            nf = 5.0
        else:
            nf = 10.0
    return nf * (10.0 ** expv)


def compute_nice_ticks(v_min: float, v_max: float, max_ticks: int = 5) -> Tuple[float, float, List[float]]:
    """Compute locked temporal-envelope nice axis bounds and tick values."""
    if v_max <= v_min:
        v_max = v_min + 1.0
    rng = heckbert_nice_num(v_max - v_min, round_val=False)
    step = heckbert_nice_num(rng / max(1, max_ticks - 1), round_val=True)
    nice_min = math.floor(v_min / step) * step
    nice_max = math.ceil(v_max / step) * step
    ticks: List[float] = []
    cur = nice_min
    while cur <= nice_max + 0.5 * step:
        ticks.append(round(cur, 6))
        cur += step
    return (nice_min, nice_max, ticks)


def sweep_line_separate_labels(
    anchors_y: List[float],
    heights: List[float],
    y_min: float,
    y_max: float,
    gap: float = 8.0,
) -> List[float]:
    """O(N log N) crossing-free monotonic sweep-line separation for right-edge / callout labels."""
    n = len(anchors_y)
    if n == 0:
        return []
    order = sorted(range(n), key=lambda i: anchors_y[i])
    ys = [anchors_y[i] for i in order]
    hs = [heights[i] for i in order]

    # Forward monotonic push-up
    for k in range(1, n):
        min_y = ys[k - 1] + 0.5 * (hs[k - 1] + hs[k]) + gap
        if ys[k] < min_y:
            ys[k] = min_y

    # Clamp top & backward push-down
    if ys[-1] + 0.5 * hs[-1] > y_max:
        ys[-1] = y_max - 0.5 * hs[-1]
        for k in range(n - 2, -1, -1):
            max_y = ys[k + 1] - 0.5 * (hs[k + 1] + hs[k]) - gap
            if ys[k] > max_y:
                ys[k] = max_y

    # Clamp bottom
    for k in range(n):
        ys[k] = max(y_min + 0.5 * hs[k], min(y_max - 0.5 * hs[k], ys[k]))

    out = [0.0] * n
    for pos, orig_idx in enumerate(order):
        out[orig_idx] = ys[pos]
    return out


@dataclass
class BarGeometry:
    label: str
    value: float
    x: float
    y: float
    w: float
    h: float
    horizontal: bool
    label_x: float
    label_y: float
    value_x: float
    value_y: float


@dataclass
class ChartLayout:
    orientation: str  # 'vertical' or 'horizontal'
    plot_left: float
    plot_bottom: float
    plot_right: float
    plot_top: float
    axis_min: float
    axis_max: float
    ticks: List[float]
    bars: List[BarGeometry]
    label_size_anc: float
    max_scale_distortion: float


def layout_bar_chart(
    labels: List[str],
    values: List[float],
    center_x: float,
    center_y: float,
    box_w: float,
    box_h: float,
    canvas: CanvasSpec,
    reveal: float = 1.0,
    min_label_anc: float = 20.0,
) -> ChartLayout:
    """Deterministic bar chart layout with automatic 16:9 <-> 9:16 orientation pivot & honesty audit."""
    n = len(values)
    if n == 0:
        return ChartLayout("vertical", 0, 0, 0, 0, 0, 1, [0, 1], [], min_label_anc, 0.0)

    # Responsive pivot: vertical bars >4 items automatically pivot to horizontal in 9:16
    horizontal = (canvas.aspect < 1.0) and (n > 4)
    label_size = max(min_label_anc, min(28.0, box_h * 0.055))

    v_max_raw = max(max(values), 1e-6)
    axis_min, axis_max, ticks = compute_nice_ticks(0.0, v_max_raw, max_ticks=5)

    left = center_x - 0.5 * box_w
    right = center_x + 0.5 * box_w
    bottom = center_y - 0.5 * box_h
    top = center_y + 0.5 * box_h

    margin_l = 120.0 if horizontal else 95.0
    margin_b = 55.0 if horizontal else 75.0
    margin_r = 85.0 if horizontal else 30.0
    margin_t = 40.0

    pl = left + margin_l
    pr = right - margin_r
    pb = bottom + margin_b
    pt = top - margin_t
    pw = max(10.0, pr - pl)
    ph = max(10.0, pt - pb)

    bars: List[BarGeometry] = []
    geom_sizes: List[float] = []
    rev = max(0.0, min(1.0, float(reveal)))

    if not horizontal:
        slot_w = pw / float(n)
        bar_w = slot_w * 0.62
        for i, (lab, val) in enumerate(zip(labels, values)):
            frac = max(0.0, (val - axis_min) / max(1e-6, axis_max - axis_min))
            bh = ph * frac * rev
            bx = pl + (i + 0.5) * slot_w
            by = pb + 0.5 * bh
            bars.append(
                BarGeometry(
                    label=str(lab),
                    value=float(val),
                    x=bx,
                    y=by,
                    w=bar_w,
                    h=bh,
                    horizontal=False,
                    label_x=bx,
                    label_y=pb - 34.0,
                    value_x=bx,
                    value_y=pb + bh + 22.0,
                )
            )
            geom_sizes.append(ph * frac)
    else:
        slot_h = ph / float(n)
        bar_h = slot_h * 0.60
        for i, (lab, val) in enumerate(zip(labels, values)):
            frac = max(0.0, (val - axis_min) / max(1e-6, axis_max - axis_min))
            bw = pw * frac * rev
            by = pt - (i + 0.5) * slot_h
            bx = pl + 0.5 * bw
            bars.append(
                BarGeometry(
                    label=str(lab),
                    value=float(val),
                    x=bx,
                    y=by,
                    w=bw,
                    h=bar_h,
                    horizontal=True,
                    label_x=pl - 16.0,
                    label_y=by,
                    value_x=pl + bw + 34.0,
                    value_y=by,
                )
            )
            geom_sizes.append(pw * frac)

    # Value-to-geometry honesty check (Agent 10 invariant: <= 2% error)
    max_g = max(max(geom_sizes), 1e-6)
    max_v = max(max(values), 1e-6)
    max_err = 0.0
    for g_val, d_val in zip(geom_sizes, values):
        if d_val > 1e-6:
            err = abs((g_val / max_g) / (d_val / max_v) - 1.0)
            max_err = max(max_err, err)

    return ChartLayout(
        orientation="horizontal" if horizontal else "vertical",
        plot_left=pl,
        plot_bottom=pb,
        plot_right=pr,
        plot_top=pt,
        axis_min=axis_min,
        axis_max=axis_max,
        ticks=ticks,
        bars=bars,
        label_size_anc=label_size,
        max_scale_distortion=round(max_err, 6),
    )


# ---------------------------------------------------------------------------
# chart.line — Multi-series / Single-series Line Chart (KINE-SSA v4.0)
# ---------------------------------------------------------------------------


def centripetal_catmull_rom(
    points: Sequence[Tuple[float, float]],
    samples_per_segment: int = 16,
    alpha: float = 0.5,
) -> List[Tuple[float, float]]:
    """Evaluate a Centripetal Catmull-Rom spline (default alpha=0.5) passing through all points.

    Uses reflected phantom endpoints so the curve begins cleanly at points[0] and ends at points[-1]
    without cusps or self-intersections.
    """
    n = len(points)
    if n <= 1:
        return [(float(p[0]), float(p[1])) for p in points]
    if n == 2:
        p0, p1 = points[0], points[1]
        steps = max(1, int(samples_per_segment))
        return [
            (
                p0[0] + (p1[0] - p0[0]) * (k / steps),
                p0[1] + (p1[1] - p0[1]) * (k / steps),
            )
            for k in range(steps + 1)
        ]

    # Reflected phantom endpoints
    p_start = (2.0 * points[0][0] - points[1][0], 2.0 * points[0][1] - points[1][1])
    p_end = (2.0 * points[-1][0] - points[-2][0], 2.0 * points[-1][1] - points[-2][1])
    ctrl = [p_start] + [(float(p[0]), float(p[1])) for p in points] + [p_end]

    steps = max(2, int(samples_per_segment))
    out: List[Tuple[float, float]] = []

    def _knot_dt(a: Tuple[float, float], b: Tuple[float, float]) -> float:
        d = math.hypot(b[0] - a[0], b[1] - a[1])
        return max(1e-6, d ** alpha)

    def _lerp_pt(
        a: Tuple[float, float],
        b: Tuple[float, float],
        ta: float,
        tb: float,
        t: float,
    ) -> Tuple[float, float]:
        denom = tb - ta
        if abs(denom) < 1e-12:
            return a
        w1 = (tb - t) / denom
        w2 = (t - ta) / denom
        return (w1 * a[0] + w2 * b[0], w1 * a[1] + w2 * b[1])

    for seg in range(n - 1):
        p0, p1, p2, p3 = ctrl[seg], ctrl[seg + 1], ctrl[seg + 2], ctrl[seg + 3]
        t0 = 0.0
        t1 = t0 + _knot_dt(p0, p1)
        t2 = t1 + _knot_dt(p1, p2)
        t3 = t2 + _knot_dt(p2, p3)

        k_start = 0 if seg == 0 else 1
        for k in range(k_start, steps + 1):
            u = k / float(steps)
            t = t1 + u * (t2 - t1)
            a1 = _lerp_pt(p0, p1, t0, t1, t)
            a2 = _lerp_pt(p1, p2, t1, t2, t)
            a3 = _lerp_pt(p2, p3, t2, t3, t)
            b1 = _lerp_pt(a1, a2, t0, t2, t)
            b2 = _lerp_pt(a2, a3, t1, t3, t)
            c = _lerp_pt(b1, b2, t1, t2, t)
            out.append(c)

    return out


def _polyline_cumulative_lengths(points: Sequence[Tuple[float, float]]) -> List[float]:
    if not points:
        return []
    cum = [0.0]
    for i in range(1, len(points)):
        cum.append(cum[-1] + math.hypot(points[i][0] - points[i - 1][0], points[i][1] - points[i - 1][1]))
    return cum


def _trim_polyline(
    points: Sequence[Tuple[float, float]],
    trim_start: float = 0.0,
    trim_end: float = 1.0,
) -> List[Tuple[float, float]]:
    """Slice a polyline cleanly by normalized arc-length fraction [trim_start, trim_end]."""
    if not points:
        return []
    ts = max(0.0, min(1.0, float(trim_start)))
    te = max(0.0, min(1.0, float(trim_end)))
    if te <= ts:
        return []
    if len(points) == 1:
        return [(float(points[0][0]), float(points[0][1]))]

    cum = _polyline_cumulative_lengths(points)
    total = cum[-1]
    if total <= 1e-9:
        return [(float(points[0][0]), float(points[0][1]))]

    d_start = ts * total
    d_end = te * total

    def _interp_at(dist: float) -> Tuple[float, float]:
        if dist <= 0.0:
            return (float(points[0][0]), float(points[0][1]))
        if dist >= total:
            return (float(points[-1][0]), float(points[-1][1]))
        for i in range(1, len(points)):
            if cum[i] >= dist:
                seg_len = cum[i] - cum[i - 1]
                w = 0.0 if seg_len <= 1e-12 else (dist - cum[i - 1]) / seg_len
                return (
                    points[i - 1][0] + w * (points[i][0] - points[i - 1][0]),
                    points[i - 1][1] + w * (points[i][1] - points[i - 1][1]),
                )
        return (float(points[-1][0]), float(points[-1][1]))

    out: List[Tuple[float, float]] = [_interp_at(d_start)]
    for i in range(1, len(points) - 1):
        if d_start < cum[i] < d_end:
            out.append((float(points[i][0]), float(points[i][1])))
    end_pt = _interp_at(d_end)
    if math.hypot(end_pt[0] - out[-1][0], end_pt[1] - out[-1][1]) > 1e-9 or len(out) == 1:
        out.append(end_pt)
    return out


@dataclass
class LineMarker:
    index: int
    x_label: str
    value: float
    x: float
    y: float
    arc_fraction: float
    visible: bool


@dataclass
class LineSeriesGeometry:
    name: str
    raw_points: List[Tuple[float, float]]
    full_curve_points: List[Tuple[float, float]]
    curve_points: List[Tuple[float, float]]
    area_polygon: List[Tuple[float, float]]
    markers: List[LineMarker]
    label_x: float
    label_y: float


@dataclass
class ChartLineLayout:
    plot_left: float
    plot_bottom: float
    plot_right: float
    plot_top: float
    axis_min: float
    axis_max: float
    ticks: List[float]
    y_tick_positions: List[Tuple[float, float]]
    x_tick_positions: List[Tuple[str, float]]
    series: List[LineSeriesGeometry]
    progress: float
    smooth: bool
    label_size_anc: float
    max_scale_distortion: float


def _normalize_line_series(
    series: Union[
        Dict[str, Sequence[float]],
        Sequence[Tuple[str, Sequence[float]]],
        Sequence[Dict[str, Any]],
        Sequence[float],
    ]
) -> List[Tuple[str, List[float]]]:
    if isinstance(series, dict):
        return [(str(k), [float(v) for v in vals]) for k, vals in series.items()]
    seq = list(series)
    if not seq:
        return []
    first = seq[0]
    if isinstance(first, (int, float)):
        return [("series_0", [float(v) for v in seq])]
    if isinstance(first, dict):
        out: List[Tuple[str, List[float]]] = []
        for idx, item in enumerate(seq):
            name = str(item.get("name", f"series_{idx}"))
            vals = [float(v) for v in item.get("values", [])]
            out.append((name, vals))
        return out
    # Sequence of (name, values)
    return [(str(name), [float(v) for v in vals]) for name, vals in seq]


def compute_line_chart_layout(
    series: Union[
        Dict[str, Sequence[float]],
        Sequence[Tuple[str, Sequence[float]]],
        Sequence[Dict[str, Any]],
        Sequence[float],
    ],
    x_labels: Optional[Sequence[str]] = None,
    center_x: float = 0.0,
    center_y: float = 0.0,
    box_w: float = 1200.0,
    box_h: float = 600.0,
    canvas: Optional[CanvasSpec] = None,
    smooth: bool = True,
    samples_per_segment: int = 16,
    progress: float = 1.0,
    trim_start: float = 0.0,
    trim_end: Optional[float] = None,
    include_area: bool = False,
    zero_baseline: bool = False,
    max_ticks: int = 5,
    min_label_anc: float = 20.0,
) -> ChartLineLayout:
    """Compute a deterministic single- or multi-series line chart layout in ANC-1000.

    Supports Heckbert nice Y-axis ticks, Centripetal Catmull-Rom (alpha=0.5) smoothing,
    arc-length animated draw-on (`progress` / `trim_end`), area-under-curve polygons,
    data-point markers, and sweep-line separated right-edge series labels.
    """
    _ = canvas or CanvasSpec()
    norm_series = _normalize_line_series(series)
    label_size = max(min_label_anc, min(28.0, box_h * 0.055))

    eff_end = float(progress) if trim_end is None else min(float(progress), float(trim_end))
    eff_end = max(0.0, min(1.0, eff_end))
    eff_start = max(0.0, min(1.0, float(trim_start)))

    left = center_x - 0.5 * box_w
    right = center_x + 0.5 * box_w
    bottom = center_y - 0.5 * box_h
    top = center_y + 0.5 * box_h

    margin_l = 95.0
    margin_b = 70.0
    margin_r = 110.0 if len(norm_series) > 1 else 36.0
    margin_t = 40.0

    pl = left + margin_l
    pr = right - margin_r
    pb = bottom + margin_b
    pt = top - margin_t
    pw = max(10.0, pr - pl)
    ph = max(10.0, pt - pb)

    all_vals = [v for _, vals in norm_series for v in vals if math.isfinite(v)]
    if not all_vals:
        return ChartLineLayout(
            plot_left=pl,
            plot_bottom=pb,
            plot_right=pr,
            plot_top=pt,
            axis_min=0.0,
            axis_max=1.0,
            ticks=[0.0, 1.0],
            y_tick_positions=[(0.0, pb), (1.0, pt)],
            x_tick_positions=[],
            series=[],
            progress=eff_end,
            smooth=smooth,
            label_size_anc=label_size,
            max_scale_distortion=0.0,
        )

    v_min_raw = min(all_vals)
    v_max_raw = max(all_vals)
    if zero_baseline and v_min_raw > 0.0:
        v_min_raw = 0.0
    if math.isclose(v_min_raw, v_max_raw, abs_tol=1e-9):
        v_max_raw = v_min_raw + 1.0

    axis_min, axis_max, ticks = compute_nice_ticks(v_min_raw, v_max_raw, max_ticks=max_ticks)
    y_span = max(1e-9, axis_max - axis_min)

    def _y_of(val: float) -> float:
        return pb + ((val - axis_min) / y_span) * ph

    y_tick_positions = [(t, _y_of(t)) for t in ticks]

    max_len = max((len(vals) for _, vals in norm_series), default=0)
    resolved_x_labels = (
        [str(x) for x in x_labels]
        if x_labels is not None
        else [str(i) for i in range(max_len)]
    )
    if len(resolved_x_labels) < max_len:
        resolved_x_labels.extend(str(i) for i in range(len(resolved_x_labels), max_len))

    def _x_of(idx: int, count: int) -> float:
        if count <= 1:
            return pl + 0.5 * pw
        return pl + (idx / float(count - 1)) * pw

    x_tick_positions = [(resolved_x_labels[i], _x_of(i, max_len)) for i in range(max_len)]

    baseline_y = max(pb, min(pt, _y_of(0.0))) if axis_min <= 0.0 <= axis_max else pb

    series_geoms: List[LineSeriesGeometry] = []
    end_y_anchors: List[float] = []
    max_err = 0.0

    for name, vals in norm_series:
        n_pts = len(vals)
        raw_pts = [(_x_of(i, n_pts), _y_of(v)) for i, v in enumerate(vals)]

        # Value-to-geometry honesty check relative to axis_min
        for (_, py), val in zip(raw_pts, vals):
            expected_frac = (val - axis_min) / y_span
            actual_frac = (py - pb) / ph
            if abs(expected_frac) > 1e-6:
                max_err = max(max_err, abs(actual_frac / expected_frac - 1.0))

        if smooth and n_pts >= 3:
            full_curve = centripetal_catmull_rom(raw_pts, samples_per_segment=samples_per_segment, alpha=0.5)
        else:
            full_curve = list(raw_pts)

        cum = _polyline_cumulative_lengths(full_curve)
        total_len = cum[-1] if cum else 0.0

        # Exact arc-length fraction for each data point along full_curve
        marker_fracs: List[float] = []
        if n_pts == 0:
            marker_fracs = []
        elif n_pts == 1 or total_len <= 1e-9:
            marker_fracs = [0.0 for _ in range(n_pts)]
        elif smooth and n_pts >= 3:
            steps = max(2, int(samples_per_segment))
            for i in range(n_pts):
                sample_idx = min(len(cum) - 1, i * steps)
                marker_fracs.append(cum[sample_idx] / total_len)
        else:
            marker_fracs = [cum[i] / total_len for i in range(n_pts)]

        trimmed_curve = _trim_polyline(full_curve, trim_start=eff_start, trim_end=eff_end)

        markers: List[LineMarker] = []
        for i, ((mx, my), val, frac) in enumerate(zip(raw_pts, vals, marker_fracs)):
            vis = (eff_end > eff_start) and (eff_start - 1e-6 <= frac <= eff_end + 1e-6)
            xlab = resolved_x_labels[i] if i < len(resolved_x_labels) else str(i)
            markers.append(
                LineMarker(
                    index=i,
                    x_label=xlab,
                    value=val,
                    x=mx,
                    y=my,
                    arc_fraction=frac,
                    visible=vis,
                )
            )

        area_poly: List[Tuple[float, float]] = []
        if include_area and len(trimmed_curve) >= 2:
            area_poly = (
                [(trimmed_curve[0][0], baseline_y)]
                + list(trimmed_curve)
                + [(trimmed_curve[-1][0], baseline_y)]
            )

        end_anchor_y = trimmed_curve[-1][1] if trimmed_curve else (raw_pts[-1][1] if raw_pts else center_y)
        end_y_anchors.append(end_anchor_y)

        series_geoms.append(
            LineSeriesGeometry(
                name=name,
                raw_points=raw_pts,
                full_curve_points=full_curve,
                curve_points=trimmed_curve,
                area_polygon=area_poly,
                markers=markers,
                label_x=pr + 14.0,
                label_y=end_anchor_y,
            )
        )

    # Collision-free right-edge series labels via sweep-line separation
    if len(series_geoms) > 1:
        sep_ys = sweep_line_separate_labels(
            end_y_anchors,
            [label_size * 1.15] * len(series_geoms),
            y_min=pb,
            y_max=pt,
            gap=6.0,
        )
        for sg, sy in zip(series_geoms, sep_ys):
            sg.label_y = sy

    return ChartLineLayout(
        plot_left=pl,
        plot_bottom=pb,
        plot_right=pr,
        plot_top=pt,
        axis_min=axis_min,
        axis_max=axis_max,
        ticks=ticks,
        y_tick_positions=y_tick_positions,
        x_tick_positions=x_tick_positions,
        series=series_geoms,
        progress=eff_end,
        smooth=smooth,
        label_size_anc=label_size,
        max_scale_distortion=round(max_err, 6),
    )


# ---------------------------------------------------------------------------
# chart.pie — Pie & Donut Chart with Collision-Free Radial Leaders (KINE-SSA v4.0)
# ---------------------------------------------------------------------------


@dataclass
class PieWedgeGeometry:
    label: str
    value: float
    fraction: float
    percentage: float
    percentage_text: str
    start_angle_deg: float
    end_angle_deg: float
    mid_angle_deg: float
    start_angle_rad: float
    end_angle_rad: float
    mid_angle_rad: float
    sweep_angle_deg: float
    inner_radius: float
    outer_radius: float
    centroid_x: float
    centroid_y: float
    anchor_x: float
    anchor_y: float
    elbow_x: float
    elbow_y: float
    label_x: float
    label_y: float
    align: str  # 'left' (label on right side) or 'right' (label on left side)
    polygon_points: List[Tuple[float, float]]


@dataclass
class ChartPieLayout:
    center_x: float
    center_y: float
    outer_radius: float
    inner_radius: float
    inner_ratio: float
    progress: float
    total_value: float
    wedges: List[PieWedgeGeometry]
    label_size_anc: float


def compute_pie_chart_layout(
    labels: Sequence[str],
    values: Sequence[float],
    center_x: float = 0.0,
    center_y: float = 0.0,
    outer_radius: float = 220.0,
    inner_ratio: float = 0.0,
    progress: float = 1.0,
    start_angle_deg: float = 90.0,
    clockwise: bool = True,
    min_label_anc: float = 20.0,
    label_gap: float = 8.0,
    arc_steps_per_rad: int = 16,
) -> ChartPieLayout:
    """Compute a deterministic pie or donut chart layout in ANC-1000.

    Supports `inner_ratio` in [0.0, 0.85], animated sweep `progress` in [0.0, 1.0],
    exact analytical wedge angles, percentage labels, and collision-free radial leaders.
    """
    clamped_inner_ratio = max(0.0, min(0.85, float(inner_ratio)))
    clamped_progress = max(0.0, min(1.0, float(progress)))
    r_out = max(1.0, float(outer_radius))
    r_in = r_out * clamped_inner_ratio
    label_size = max(min_label_anc, min(28.0, r_out * 0.11))

    clean_pairs = [(str(lab), max(0.0, float(val))) for lab, val in zip(labels, values)]
    total = sum(v for _, v in clean_pairs)
    if not clean_pairs or total <= 1e-12:
        return ChartPieLayout(
            center_x=center_x,
            center_y=center_y,
            outer_radius=r_out,
            inner_radius=r_in,
            inner_ratio=clamped_inner_ratio,
            progress=clamped_progress,
            total_value=0.0,
            wedges=[],
            label_size_anc=label_size,
        )

    direction = -1.0 if clockwise else 1.0
    total_sweep_deg = 360.0 * clamped_progress
    cur_angle_deg = float(start_angle_deg)

    elbow_r = r_out + max(24.0, r_out * 0.14)
    label_offset_x = r_out + max(56.0, r_out * 0.30)
    wedges: List[PieWedgeGeometry] = []

    for lab, val in clean_pairs:
        frac = val / total
        pct = frac * 100.0
        sweep_deg = frac * total_sweep_deg
        end_angle_deg = cur_angle_deg + direction * sweep_deg
        mid_angle_deg = 0.5 * (cur_angle_deg + end_angle_deg)

        start_rad = math.radians(cur_angle_deg)
        end_rad = math.radians(end_angle_deg)
        mid_rad = math.radians(mid_angle_deg)

        mid_r = 0.5 * (r_in + r_out)
        cx = center_x + mid_r * math.cos(mid_rad)
        cy = center_y + mid_r * math.sin(mid_rad)

        ax = center_x + r_out * math.cos(mid_rad)
        ay = center_y + r_out * math.sin(mid_rad)
        ex = center_x + elbow_r * math.cos(mid_rad)
        ey = center_y + elbow_r * math.sin(mid_rad)

        on_right = math.cos(mid_rad) >= 0.0
        lx = center_x + label_offset_x if on_right else center_x - label_offset_x
        align = "left" if on_right else "right"

        # Sample polygon outline for outer arc (+ inner arc if donut, else center)
        poly: List[Tuple[float, float]] = []
        sweep_rad = abs(end_rad - start_rad)
        if sweep_rad > 1e-6:
            steps = max(4, int(math.ceil(sweep_rad * arc_steps_per_rad)))
            for k in range(steps + 1):
                a = start_rad + (end_rad - start_rad) * (k / float(steps))
                poly.append((center_x + r_out * math.cos(a), center_y + r_out * math.sin(a)))
            if r_in > 1e-6:
                for k in range(steps, -1, -1):
                    a = start_rad + (end_rad - start_rad) * (k / float(steps))
                    poly.append((center_x + r_in * math.cos(a), center_y + r_in * math.sin(a)))
            else:
                poly.append((center_x, center_y))

        wedges.append(
            PieWedgeGeometry(
                label=lab,
                value=val,
                fraction=frac,
                percentage=pct,
                percentage_text=f"{pct:.1f}%",
                start_angle_deg=cur_angle_deg,
                end_angle_deg=end_angle_deg,
                mid_angle_deg=mid_angle_deg,
                start_angle_rad=start_rad,
                end_angle_rad=end_rad,
                mid_angle_rad=mid_rad,
                sweep_angle_deg=sweep_deg,
                inner_radius=r_in,
                outer_radius=r_out,
                centroid_x=cx,
                centroid_y=cy,
                anchor_x=ax,
                anchor_y=ay,
                elbow_x=ex,
                elbow_y=ey,
                label_x=lx,
                label_y=ey,
                align=align,
                polygon_points=poly,
            )
        )
        cur_angle_deg = end_angle_deg

    # Collision-free radial leader separation on right and left hemispheres independently
    band_half_h = max(r_out * 1.45, len(wedges) * (label_size + label_gap) * 0.6)
    y_min = center_y - band_half_h
    y_max = center_y + band_half_h

    for side in ("left", "right"):
        idxs = [i for i, w in enumerate(wedges) if w.align == side]
        if len(idxs) > 1:
            anchors = [wedges[i].elbow_y for i in idxs]
            heights = [label_size * 1.15 for _ in idxs]
            sep = sweep_line_separate_labels(anchors, heights, y_min=y_min, y_max=y_max, gap=label_gap)
            for i, sy in zip(idxs, sep):
                wedges[i].label_y = sy
                wedges[i].elbow_y = sy

    return ChartPieLayout(
        center_x=center_x,
        center_y=center_y,
        outer_radius=r_out,
        inner_radius=r_in,
        inner_ratio=clamped_inner_ratio,
        progress=clamped_progress,
        total_value=total,
        wedges=wedges,
        label_size_anc=label_size,
    )


# ---------------------------------------------------------------------------
# chart.race — Time-Varying Bar Chart Race with rank_spring (KINE-SSA v4.0)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RaceSnapshot:
    time: float
    values: Dict[str, float]


@dataclass
class RaceBarEntry:
    label: str
    value: float
    rank: float
    prev_rank: int
    next_rank: int
    x: float
    y: float
    w: float
    h: float
    label_x: float
    label_y: float
    value_x: float
    value_y: float
    opacity: float = 1.0


@dataclass
class BarRaceFrame:
    time: float
    plot_left: float
    plot_bottom: float
    plot_right: float
    plot_top: float
    axis_min: float
    axis_max: float
    ticks: List[float]
    bars: List[RaceBarEntry]
    label_size_anc: float
    max_scale_distortion: float


def _normalize_race_snapshots(
    snapshots: Sequence[Union[RaceSnapshot, Tuple[float, Dict[str, float]], Dict[str, Any]]]
) -> List[RaceSnapshot]:
    out: List[RaceSnapshot] = []
    for snap in snapshots:
        if isinstance(snap, RaceSnapshot):
            out.append(RaceSnapshot(float(snap.time), {str(k): float(v) for k, v in snap.values.items()}))
        elif isinstance(snap, dict):
            t = float(snap["time"])
            vals = {str(k): float(v) for k, v in snap["values"].items()}
            out.append(RaceSnapshot(t, vals))
        else:
            t, vals = snap
            out.append(RaceSnapshot(float(t), {str(k): float(v) for k, v in vals.items()}))
    out.sort(key=lambda s: s.time)
    return out


def _rank_snapshot(values: Dict[str, float], all_labels: Sequence[str]) -> Dict[str, int]:
    ordered = sorted(all_labels, key=lambda lab: (-values.get(lab, 0.0), lab))
    return {lab: rank for rank, lab in enumerate(ordered)}


def compute_bar_race_frame(
    snapshots: Sequence[Union[RaceSnapshot, Tuple[float, Dict[str, float]], Dict[str, Any]]],
    time: float,
    center_x: float = 0.0,
    center_y: float = 0.0,
    box_w: float = 1200.0,
    box_h: float = 650.0,
    canvas: Optional[CanvasSpec] = None,
    top_k: int = 10,
    rank_spring: Union[bool, float, Tuple[float, float]] = (0.85, 0.08),
    lock_axis: bool = False,
    min_label_anc: float = 20.0,
) -> BarRaceFrame:
    """Compute a single time-varying bar chart race frame with smooth `rank_spring` interpolation.

    Interpolates values linearly between bracketing keyframe snapshots while interpolating vertical
    rank slots using a closed-form damped harmonic spring (`eval_spring`) so overtaking bars glide
    smoothly past one another without snapping.
    """
    _ = canvas or CanvasSpec()
    snaps = _normalize_race_snapshots(snapshots)
    label_size = max(min_label_anc, min(28.0, box_h * 0.052))

    left = center_x - 0.5 * box_w
    right = center_x + 0.5 * box_w
    bottom = center_y - 0.5 * box_h
    top = center_y + 0.5 * box_h

    margin_l = 140.0
    margin_b = 50.0
    margin_r = 95.0
    margin_t = 40.0

    pl = left + margin_l
    pr = right - margin_r
    pb = bottom + margin_b
    pt = top - margin_t
    pw = max(10.0, pr - pl)
    ph = max(10.0, pt - pb)

    if not snaps:
        return BarRaceFrame(
            time=float(time),
            plot_left=pl,
            plot_bottom=pb,
            plot_right=pr,
            plot_top=pt,
            axis_min=0.0,
            axis_max=1.0,
            ticks=[0.0, 1.0],
            bars=[],
            label_size_anc=label_size,
            max_scale_distortion=0.0,
        )

    all_labels = sorted({lab for s in snaps for lab in s.values.keys()})
    if not all_labels:
        return BarRaceFrame(
            time=float(time),
            plot_left=pl,
            plot_bottom=pb,
            plot_right=pr,
            plot_top=pt,
            axis_min=0.0,
            axis_max=1.0,
            ticks=[0.0, 1.0],
            bars=[],
            label_size_anc=label_size,
            max_scale_distortion=0.0,
        )

    # Locate bracketing snapshots
    t_query = float(time)
    if t_query <= snaps[0].time or len(snaps) == 1:
        s0 = s1 = snaps[0]
        tau = 0.0
    elif t_query >= snaps[-1].time:
        s0 = s1 = snaps[-1]
        tau = 1.0
    else:
        s0 = snaps[0]
        s1 = snaps[-1]
        tau = 0.0
        for idx in range(len(snaps) - 1):
            if snaps[idx].time <= t_query <= snaps[idx + 1].time:
                s0 = snaps[idx]
                s1 = snaps[idx + 1]
                dt = s1.time - s0.time
                tau = 0.0 if dt <= 1e-12 else (t_query - s0.time) / dt
                break

    # Resolve rank_spring interpolation factor
    if isinstance(rank_spring, bool):
        rank_w = eval_spring(tau, settle_norm=0.85, overshoot=0.08).p if rank_spring else tau
    elif isinstance(rank_spring, (int, float)):
        rank_w = eval_spring(tau, settle_norm=float(rank_spring), overshoot=0.08).p
    else:
        settle_norm, overshoot = rank_spring
        rank_w = eval_spring(tau, settle_norm=float(settle_norm), overshoot=float(overshoot)).p

    ranks0 = _rank_snapshot(s0.values, all_labels)
    ranks1 = _rank_snapshot(s1.values, all_labels)

    interp_vals: Dict[str, float] = {}
    smooth_ranks: Dict[str, float] = {}
    for lab in all_labels:
        v0 = s0.values.get(lab, 0.0)
        v1 = s1.values.get(lab, 0.0)
        interp_vals[lab] = (1.0 - tau) * v0 + tau * v1
        r0 = float(ranks0[lab])
        r1 = float(ranks1[lab])
        smooth_ranks[lab] = r0 + (r1 - r0) * rank_w

    visible_slots = max(1, min(int(top_k), len(all_labels)))
    slot_h = ph / float(visible_slots)
    bar_h = slot_h * 0.66

    if lock_axis:
        v_max_raw = max((max(s.values.values(), default=0.0) for s in snaps), default=1e-6)
    else:
        v_max_raw = max(interp_vals.values(), default=1e-6)
    v_max_raw = max(v_max_raw, 1e-6)

    axis_min, axis_max, ticks = compute_nice_ticks(0.0, v_max_raw, max_ticks=5)
    axis_span = max(1e-9, axis_max - axis_min)

    bars: List[RaceBarEntry] = []
    geom_sizes: List[float] = []
    data_vals: List[float] = []

    for lab in sorted(all_labels, key=lambda k: (smooth_ranks[k], k)):
        r = smooth_ranks[lab]
        # Keep bars strictly inside the visible top_k window (smooth fade on [top_k-1, top_k))
        if r >= float(visible_slots) - 1e-6:
            continue
        if r <= float(visible_slots) - 1.0:
            opacity = 1.0
        else:
            opacity = max(0.0, min(1.0, float(visible_slots) - r))

        val = max(0.0, interp_vals[lab])
        frac = max(0.0, (val - axis_min) / axis_span)
        bw = pw * frac
        by = pt - (r + 0.5) * slot_h
        bx = pl + 0.5 * bw

        bars.append(
            RaceBarEntry(
                label=lab,
                value=val,
                rank=r,
                prev_rank=ranks0[lab],
                next_rank=ranks1[lab],
                x=bx,
                y=by,
                w=bw,
                h=bar_h,
                label_x=pl - 16.0,
                label_y=by,
                value_x=pl + bw + 28.0,
                value_y=by,
                opacity=round(opacity, 4),
            )
        )
        geom_sizes.append(bw)
        data_vals.append(val)

    max_err = 0.0
    if geom_sizes and data_vals:
        max_g = max(max(geom_sizes), 1e-9)
        max_v = max(max(data_vals), 1e-9)
        for gv, dv in zip(geom_sizes, data_vals):
            if dv > 1e-6:
                err = abs((gv / max_g) / (dv / max_v) - 1.0)
                max_err = max(max_err, err)

    return BarRaceFrame(
        time=t_query,
        plot_left=pl,
        plot_bottom=pb,
        plot_right=pr,
        plot_top=pt,
        axis_min=axis_min,
        axis_max=axis_max,
        ticks=ticks,
        bars=bars,
        label_size_anc=label_size,
        max_scale_distortion=round(max_err, 6),
    )
