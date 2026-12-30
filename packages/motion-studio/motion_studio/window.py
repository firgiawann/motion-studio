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


def _probe_duration_and_audio(video_path: Path) -> tuple[float, bool]:
    proc = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration:stream=codec_type",
            "-of",
            "json",
            str(video_path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    info = json.loads(proc.stdout)
    dur = float((info.get("format") or {}).get("duration") or 0.0)
    has_audio = any(s.get("codec_type") == "audio" for s in (info.get("streams") or []))
    return dur, has_audio


def _render_paged_grid(
    title: str,
    items: List[tuple[str, Image.Image, bool]],
    out_jpg: Path,
    *,
    cols: int = 4,
) -> None:
    bg = (14, 17, 23)
    bar_bg = (24, 30, 41)
    cell_hdr_bg = (28, 35, 48)
    accent = (245, 158, 11)
    border_norm = (48, 56, 70)
    text_main = (238, 242, 246)
    text_muted = (176, 184, 196)

    font_title = _load_font(15, bold=True)
    font_label = _load_font(11, bold=True)
    pad, gutter, top_banner, label_h = 12, 10, 44, 22

    if not items:
        return

    c_cnt = min(cols, max(1, len(items)))
    rows = math.ceil(len(items) / c_cnt)
    cell_w = max(im.width for _, im, _ in items)
    cell_h = max(im.height for _, im, _ in items)
    canvas_w = pad * 2 + c_cnt * cell_w + (c_cnt - 1) * gutter
    canvas_h = top_banner + pad + rows * (label_h + cell_h) + (rows - 1) * gutter + pad

    sheet = Image.new("RGB", (canvas_w, canvas_h), bg)
    draw = ImageDraw.Draw(sheet)
    draw.rectangle([0, 0, canvas_w, top_banner], fill=bar_bg)
    draw.text((pad, 13), title, fill=text_main, font=font_title)

    for idx, (label, im, highlight) in enumerate(items):
        r, c = divmod(idx, c_cnt)
        x0 = pad + c * (cell_w + gutter)
        y0 = top_banner + pad + r * (label_h + cell_h + gutter)
        hdr_fill = (66, 42, 14) if highlight else cell_hdr_bg
        outline = accent if highlight else border_norm

        draw.rectangle([x0, y0, x0 + cell_w - 1, y0 + label_h], fill=hdr_fill)
        draw.text((x0 + 6, y0 + 4), label, fill=accent if highlight else text_muted, font=font_label)
        img_y = y0 + label_h
        px = x0 + (cell_w - im.width) // 2
        py = img_y + (cell_h - im.height) // 2
        sheet.paste(im, (px, py))
        draw.rectangle([x0, y0, x0 + cell_w - 1, img_y + cell_h - 1], outline=outline, width=2 if highlight else 1)

    sheet.save(out_jpg, format="JPEG", quality=88, optimize=True)


def dedup_spike_peaks(
    raw_spikes: Sequence[Dict[str, Any]],
    *,
    min_gap_sec: float = 0.15,
    max_spikes: int = 24,
    frame_dt: float = 1.0 / 15.0,
) -> List[Dict[str, Any]]:
    """Deduplicate adjacent motion spikes via local-maxima + 1D non-maximum suppression.

    1. Keep local maxima across contiguous above-threshold runs (so ramps/shoulders collapse to their peak).
    2. Greedily select peaks by descending `diff_prev` while enforcing `abs(t_a - t_b) >= min_gap_sec`.
    3. Cap to `max_spikes` strongest peaks (when `max_spikes > 0`) and return chronologically sorted.
    """
    if not raw_spikes:
        return []

    ordered = sorted(raw_spikes, key=lambda s: float(s["time_sec"]))
    adj_tol = max(frame_dt * 1.5, 1e-4)
    local_maxima: List[Dict[str, Any]] = []
    n = len(ordered)
    for idx, cur in enumerate(ordered):
        cur_d = float(cur["diff_prev"])
        cur_t = float(cur["time_sec"])
        ge_left = True
        if idx > 0 and abs(cur_t - float(ordered[idx - 1]["time_sec"])) <= adj_tol:
            ge_left = cur_d >= float(ordered[idx - 1]["diff_prev"])
        ge_right = True
        if idx + 1 < n and abs(float(ordered[idx + 1]["time_sec"]) - cur_t) <= adj_tol:
            ge_right = cur_d >= float(ordered[idx + 1]["diff_prev"])
        if ge_left and ge_right:
            local_maxima.append(cur)

    candidates = local_maxima if local_maxima else ordered
    by_strength = sorted(candidates, key=lambda s: (-float(s["diff_prev"]), float(s["time_sec"])))

    gap = max(0.0, float(min_gap_sec))
    kept: List[Dict[str, Any]] = []
    for cand in by_strength:
        ct = float(cand["time_sec"])
        if gap > 0.0 and any(abs(ct - float(k["time_sec"])) < gap - 1e-9 for k in kept):
            continue
        kept.append(cand)
        if max_spikes > 0 and len(kept) >= max_spikes:
            break

    kept.sort(key=lambda s: float(s["time_sec"]))
    return kept


def build_slowmo_contact_sheets(
    video_path: str | Path,
    out_dir: str | Path,
    *,
    speed: float = 0.5,
    sample_fps: float = 4.0,
    per_page: int = 20,
    spike_threshold: float = 12.0,
    keep_slowmo: bool = False,
    max_spikes: int = 24,
    min_gap_sec: float = 0.15,
) -> Dict[str, Any]:
    """Deep 0.5x slow-motion contact-sheet extraction + automatic sub-100ms spike detector.

    Converts/samples the full video at dense slow-mo cadence (default 0.5x @ 2fps slowed = 4fps real-time,
    paginated 20 frames/sheet so thumbnails stay sharp) AND scans at 15fps to catch fast flashes,
    inverted impacts, and sudden cuts onto `spikes_sheet.jpg` so nothing gets missed during teardown.
    """
    vp = Path(video_path)
    if not vp.is_file():
        raise FileNotFoundError(f"video not found: {vp}")
    if speed <= 0.0 or speed > 1.0:
        raise ValueError(f"speed must be in (0, 1.0] (got {speed})")
    if sample_fps <= 0.0:
        raise ValueError(f"sample_fps must be > 0 (got {sample_fps})")

    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    fps = _probe_fps(vp)
    dur_sec, has_audio = _probe_duration_and_audio(vp)

    slowmo_mp4: Optional[Path] = None
    if keep_slowmo:
        slowmo_mp4 = out_path / f"slowmo_{speed:g}x.mp4"
        pts_mult = 1.0 / speed
        sm_cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(vp), "-vf", f"setpts={pts_mult:.4f}*PTS"]
        if has_audio and 0.5 <= speed <= 2.0:
            sm_cmd.extend(["-af", f"atempo={speed:.4f}", "-c:a", "aac", "-b:a", "128k"])
        else:
            sm_cmd.append("-an")
        sm_cmd.extend(["-c:v", "libx264", "-crf", "23", "-pix_fmt", "yuv420p", str(slowmo_mp4)])
        subprocess.run(sm_cmd, check=True)

    # 1. Fast 15fps full-timeline scan to catch micro-flashes / cuts / lightning hits
    scan_fps = 15.0
    sw, sh = 160, 90
    raw = subprocess.check_output(
        [
            "ffmpeg", "-v", "error", "-i", str(vp),
            "-vf", f"fps={scan_fps},scale={sw}:{sh}",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
        ]
    )
    n_scan = len(raw) // (sw * sh * 3)
    raw_spikes: List[Dict[str, Any]] = []
    if n_scan > 1:
        arr = np.frombuffer(raw[: n_scan * sw * sh * 3], dtype=np.uint8).reshape(n_scan, sh, sw, 3).astype(np.float32)
        diffs = np.mean(np.abs(arr[1:] - arr[:-1]), axis=(1, 2, 3))
        lumas = np.mean(arr, axis=(1, 2, 3))
        for i, d_val in enumerate(diffs):
            if float(d_val) >= float(spike_threshold):
                t_hit = (i + 1) / scan_fps
                raw_spikes.append(
                    {
                        "time_sec": round(t_hit, 4),
                        "slowmo_time_sec": round(t_hit / speed, 4),
                        "timestamp": _format_ts(t_hit),
                        "diff_prev": round(float(d_val), 2),
                        "luma_before": round(float(lumas[i]), 1),
                        "luma_after": round(float(lumas[i + 1]), 1),
                    }
                )

    spikes = dedup_spike_peaks(
        raw_spikes,
        min_gap_sec=min_gap_sec,
        max_spikes=max_spikes,
        frame_dt=1.0 / scan_fps,
    )

    # 2. Extract dense slow-mo equivalent frames (sample_fps real-time = sample_fps * speed on slowed video)
    sheet_paths: List[str] = []
    spikes_sheet_path: Optional[Path] = None
    with tempfile.TemporaryDirectory(prefix="motion_slowmo_") as td:
        td_path = Path(td)
        subprocess.run(
            [
                "ffmpeg", "-y", "-v", "error", "-i", str(vp),
                "-vf", f"fps={sample_fps:.4f}",
                str(td_path / "s_%05d.jpg"),
            ],
            check=True,
        )
        files = sorted(td_path.glob("s_*.jpg"))
        spike_times = [s["time_sec"] for s in spikes]
        tol = 0.65 / sample_fps

        items: List[tuple[str, Image.Image, bool]] = []
        for idx, fp in enumerate(files):
            t_real = idx / sample_fps
            t_slow = t_real / speed
            near_spike = any(abs(st - t_real) <= tol for st in spike_times)
            with Image.open(fp) as im:
                thumb = _fit_thumb(im.convert("RGB"), target_w=320, max_h=320)
            tag = " *SPIKE" if near_spike else ""
            lbl = f"{_format_ts(t_real)} ({speed:g}x:{_format_ts(t_slow)}){tag}"
            items.append((lbl, thumb, near_spike))

        page_size = max(4, int(per_page))
        total_pages = max(1, math.ceil(len(items) / page_size))
        for p_idx in range(total_pages):
            chunk = items[p_idx * page_size : (p_idx + 1) * page_size]
            if not chunk:
                continue
            p_file = out_path / f"slowmo_sheet_{p_idx + 1:02d}.jpg"
            t_a = (p_idx * page_size) / sample_fps
            t_b = min(dur_sec, ((p_idx * page_size) + len(chunk) - 1) / sample_fps)
            title = (
                f"SLOWMO {speed:g}x SHEET {p_idx + 1}/{total_pages}: {vp.name}  "
                f"[{_format_ts(t_a)} - {_format_ts(t_b)}]  ({sample_fps:g}fps sample, {len(spikes)} spikes)"
            )
            _render_paged_grid(title, chunk, p_file, cols=4)
            sheet_paths.append(str(p_file))

        # 3. Render dedicated micro-spike sheet (up to 16 strongest spikes) so 67ms flashes are never missed
        if spikes:
            top_spikes = sorted(
                sorted(spikes, key=lambda s: (-float(s["diff_prev"]), float(s["time_sec"])))[:16],
                key=lambda s: float(s["time_sec"]),
            )
            spike_items: List[tuple[str, Image.Image, bool]] = []
            for s_idx, sp in enumerate(top_spikes):
                sp_img = td_path / f"spike_{s_idx:02d}.jpg"
                subprocess.run(
                    [
                        "ffmpeg", "-y", "-v", "error", "-ss", f"{sp['time_sec']:.4f}",
                        "-i", str(vp), "-frames:v", "1", str(sp_img),
                    ],
                    check=True,
                )
                if sp_img.is_file():
                    with Image.open(sp_img) as im:
                        thumb = _fit_thumb(im.convert("RGB"), target_w=320, max_h=320)
                    lbl = f"SPIKE {sp['timestamp']} | d={sp['diff_prev']:.1f} L:{sp['luma_before']:.0f}->{sp['luma_after']:.0f}"
                    spike_items.append((lbl, thumb, True))
            if spike_items:
                spikes_sheet_path = out_path / "spikes_sheet.jpg"
                _render_paged_grid(
                    f"DETECTED MICRO-SPIKES (d >= {spike_threshold:g} @ 15fps): {vp.name}",
                    spike_items,
                    spikes_sheet_path,
                    cols=4,
                )

    json_path = out_path / "slowmo_sheet.json"
    summary: Dict[str, Any] = {
        "video": str(vp),
        "duration_sec": round(dur_sec, 4),
        "fps": fps,
        "speed": speed,
        "sample_fps": sample_fps,
        "frame_count": len(items),
        "sheets": sheet_paths,
        "spikes_total": len(raw_spikes),
        "spikes_count": len(spikes),
        "spikes_sheet": str(spikes_sheet_path) if spikes_sheet_path else None,
        "slowmo_mp4": str(slowmo_mp4) if slowmo_mp4 else None,
        "spikes": spikes,
        "json_path": str(json_path),
    }
    file_summary = dict(summary)
    file_summary["all_spikes"] = raw_spikes
    json_path.write_text(json.dumps(file_summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return summary
