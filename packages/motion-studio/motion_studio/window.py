"""Native-Rate Micro-Window Motion Inspector (<= 3.0s).

Extracts native-rate frames in a short window [start_sec, end_sec], computes
frame-to-frame 64x36 grayscale motion delta (`diff_prev`), evaluates optional
beat-locked motion concentration (`motion_at_beats`), and writes a labeled
contact sheet (`window_sheet.jpg`) plus structured `window.json`.

Adapted from kunchenguid/reav (MIT License).
"""
from __future__ import annotations

import json
import math
import re
import subprocess
import tempfile
from fractions import Fraction
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

import numpy as np
from PIL import Image, ImageDraw

from .finish import _fit_thumb, _format_ts, _load_font

MAX_WINDOW_SEC = 3.0
_PTS_RE = re.compile(r"pts_time:([0-9]+(?:\.[0-9]+)?)")


def _probe_fps(video_path: Path) -> float:
    proc = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=r_frame_rate,avg_frame_rate",
            "-of",
            "json",
            str(video_path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    info = json.loads(proc.stdout)
    streams = info.get("streams") or []
    if not streams:
        return 30.0
    st = streams[0]
    for key in ("avg_frame_rate", "r_frame_rate"):
        raw = str(st.get(key, "")).strip()
        if raw and raw not in {"0/0", "N/A"}:
            try:
                val = float(Fraction(raw))
                if val > 0:
                    return round(val, 4)
            except (ValueError, ZeroDivisionError):
                continue
    return 30.0


def inspect_window(
    video_path: str | Path,
    start_sec: float,
    end_sec: float,
    out_dir: str | Path,
    beats: Optional[Sequence[float]] = None,
) -> Dict[str, Any]:
    """Decode native-rate frames in [start_sec, end_sec], measure diff_prev & motion_at_beats, save sheet + JSON."""
    start = float(start_sec)
    end = float(end_sec)
    dur = end - start
    if start < 0.0:
        raise ValueError(f"start_sec must be >= 0 (got {start})")
    if dur <= 0.0:
        raise ValueError(f"Window duration must be > 0 seconds (got {dur:.4f}s from {start}..{end})")
    if dur > MAX_WINDOW_SEC + 1e-9:
        raise ValueError(
            f"Window duration must be <= {MAX_WINDOW_SEC:.1f} seconds (got {dur:.4f}s); "
            "split longer ranges into <=3.0s micro-windows."
        )

    vp = Path(video_path)
    if not vp.is_file():
        raise FileNotFoundError(f"video not found: {vp}")

    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    fps = _probe_fps(vp)

    frames_meta: List[Dict[str, Any]] = []
    thumbs: List[Image.Image] = []

    with tempfile.TemporaryDirectory(prefix="motion_window_") as td:
        td_path = Path(td)
        vf = f"trim=start={start:.6f}:end={end:.6f},showinfo"
        cmd = [
            "ffmpeg",
            "-v",
            "info",
            "-i",
            str(vp),
            "-vf",
            vf,
            "-fps_mode",
            "passthrough",
            str(td_path / "w_%05d.png"),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=True)
        frame_files = sorted(td_path.glob("w_*.png"))

        pts_matches = [float(m) for m in _PTS_RE.findall(proc.stderr)]
        use_pts = len(pts_matches) == len(frame_files)

        prev_gray: Optional[np.ndarray] = None
        for idx, fp in enumerate(frame_files):
            with Image.open(fp) as im:
                rgb_im = im.convert("RGB")
                gray64 = np.asarray(
                    rgb_im.convert("L").resize((64, 36), Image.Resampling.BILINEAR),
                    dtype=np.float32,
                )
                thumb = _fit_thumb(rgb_im, target_w=260, max_h=260)

            if prev_gray is None:
                diff_prev = 0.0
            else:
                diff_prev = float(np.mean(np.abs(gray64 - prev_gray)))
            prev_gray = gray64

            t_sec = pts_matches[idx] if use_pts else (start + idx / fps)
            frames_meta.append(
                {
                    "index": idx,
                    "time_sec": round(float(t_sec), 4),
                    "timestamp": _format_ts(t_sec),
                    "diff_prev": round(diff_prev, 3),
                    "is_beat": False,
                }
            )
            thumbs.append(thumb)

    # Beat matching and motion_at_beats computation
    in_window_beats: List[float] = []
    motion_at_beats: Optional[float] = None
    if beats is not None:
        beat_tol = max(0.75 / max(fps, 1.0), 0.04)
        in_window_beats = sorted(
            round(float(b), 4)
            for b in beats
            if (start - beat_tol) <= float(b) <= (end + beat_tol)
        )
        if frames_meta and in_window_beats:
            for b in in_window_beats:
                nearest_idx = min(
                    range(len(frames_meta)),
                    key=lambda i: abs(frames_meta[i]["time_sec"] - b),
                )
                if abs(frames_meta[nearest_idx]["time_sec"] - b) <= beat_tol:
                    frames_meta[nearest_idx]["is_beat"] = True

    inter_diffs = [f["diff_prev"] for f in frames_meta[1:]] if len(frames_meta) > 1 else [0.0]
    mean_diff = float(np.mean(inter_diffs)) if inter_diffs else 0.0
    max_diff = float(np.max(inter_diffs)) if inter_diffs else 0.0

    if beats is not None:
        beat_diffs = [f["diff_prev"] for f in frames_meta if f["is_beat"] and f["index"] > 0]
        if not beat_diffs:
            beat_diffs = [f["diff_prev"] for f in frames_meta if f["is_beat"]]
        if beat_diffs and mean_diff > 1e-6:
            motion_at_beats = round(float(np.mean(beat_diffs)) / mean_diff, 4)
        elif in_window_beats:
            motion_at_beats = 0.0

    # Render labeled contact sheet: window_sheet.jpg
    sheet_path = out_path / "window_sheet.jpg"
    _render_window_sheet(
        vp=vp,
        start_sec=start,
        end_sec=end,
        fps=fps,
        mean_diff=mean_diff,
        motion_at_beats=motion_at_beats,
        frames_meta=frames_meta,
        thumbs=thumbs,
        out_jpg=sheet_path,
    )

    json_path = out_path / "window.json"
    summary: Dict[str, Any] = {
        "video": str(vp),
        "start_sec": round(start, 4),
        "end_sec": round(end, 4),
        "duration_sec": round(dur, 4),
        "fps": fps,
        "frame_count": len(frames_meta),
        "mean_diff": round(mean_diff, 3),
        "max_diff": round(max_diff, 3),
        "motion_at_beats": motion_at_beats,
        "beats_in_window": in_window_beats,
        "sheet_path": str(sheet_path),
        "json_path": str(json_path),
        "frames": frames_meta,
    }
    json_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return summary


def _render_window_sheet(
    vp: Path,
    start_sec: float,
    end_sec: float,
    fps: float,
    mean_diff: float,
    motion_at_beats: Optional[float],
    frames_meta: List[Dict[str, Any]],
    thumbs: List[Image.Image],
    out_jpg: Path,
) -> None:
    bg = (14, 17, 23)
    bar_bg = (24, 30, 41)
    cell_hdr_bg = (28, 35, 48)
    beat_accent = (245, 158, 11)
    border_norm = (48, 56, 70)
    text_main = (238, 242, 246)
    text_muted = (156, 163, 175)

    font_title = _load_font(15, bold=True)
    font_label = _load_font(11, bold=True)

    pad = 12
    gutter = 10
    top_banner = 44
    label_h = 22

    if not thumbs:
        canvas = Image.new("RGB", (640, 120), bg)
        draw = ImageDraw.Draw(canvas)
        draw.rectangle([0, 0, 640, top_banner], fill=bar_bg)
        draw.text((pad, 12), f"WINDOW {vp.name} [{_format_ts(start_sec)}..{_format_ts(end_sec)}] (0 frames)", fill=text_main, font=font_title)
        canvas.save(out_jpg, format="JPEG", quality=88, optimize=True)
        return

    cols = min(6, max(1, len(thumbs)))
    rows = math.ceil(len(thumbs) / cols)
    cell_w = max(im.width for im in thumbs)
    cell_h = max(im.height for im in thumbs)

    canvas_w = pad * 2 + cols * cell_w + (cols - 1) * gutter
    canvas_h = top_banner + pad + rows * (label_h + cell_h) + (rows - 1) * gutter + pad

    sheet = Image.new("RGB", (canvas_w, canvas_h), bg)
    draw = ImageDraw.Draw(sheet)

    beat_str = f"  |  motion_at_beats={motion_at_beats:.2f}x" if motion_at_beats is not None else ""
    header_txt = (
        f"WINDOW: {vp.name}  [{_format_ts(start_sec)} - {_format_ts(end_sec)}]  "
        f"{len(thumbs)}f @ {fps:.2f}fps  |  mean_d={mean_diff:.2f}{beat_str}"
    )
    draw.rectangle([0, 0, canvas_w, top_banner], fill=bar_bg)
    draw.text((pad, 13), header_txt, fill=text_main, font=font_title)

    for idx, (meta, im) in enumerate(zip(frames_meta, thumbs)):
        r = idx // cols
        c = idx % cols
        x0 = pad + c * (cell_w + gutter)
        y0 = top_banner + pad + r * (label_h + cell_h + gutter)

        is_beat = bool(meta.get("is_beat"))
        hdr_fill = (66, 46, 16) if is_beat else cell_hdr_bg
        outline = beat_accent if is_beat else border_norm

        draw.rectangle([x0, y0, x0 + cell_w - 1, y0 + label_h], fill=hdr_fill)
        beat_tag = " *BEAT" if is_beat else ""
        label = f"F{meta['index']:02d} {meta['timestamp']} | d={meta['diff_prev']:.1f}{beat_tag}"
        draw.text((x0 + 6, y0 + 4), label, fill=beat_accent if is_beat else text_muted, font=font_label)

        img_y = y0 + label_h
        px = x0 + (cell_w - im.width) // 2
        py = img_y + (cell_h - im.height) // 2
        sheet.paste(im, (px, py))
        draw.rectangle([x0, y0, x0 + cell_w - 1, img_y + cell_h - 1], outline=outline, width=2 if is_beat else 1)

    sheet.save(out_jpg, format="JPEG", quality=88, optimize=True)
