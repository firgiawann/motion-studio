"""Fast Flat-Color Timing Animatic Builder with Reading-Pace & Cut-Contrast Audit.

Renders a fast timing MP4 from a shot recipe (flat-color cards + wrapped text +
soft procedural beat clicks encoded with `-video_track_timescale 90000`) and
writes an EDL CSV beside the MP4.

Adapted from kunchenguid/reav (MIT License).
"""
from __future__ import annotations

import csv
import subprocess
import tempfile
import textwrap
import wave
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np
from PIL import Image, ImageColor, ImageDraw

from .finish import _format_ts, _load_font

READING_PACE_MAX_WPS = 3.0
MIN_NEIGHBOR_LUMA_DELTA = 12.0


def _parse_rgb(color: Any) -> Tuple[int, int, int]:
    if isinstance(color, (list, tuple)) and len(color) >= 3:
        return (
            max(0, min(255, int(color[0]))),
            max(0, min(255, int(color[1]))),
            max(0, min(255, int(color[2]))),
        )
    if isinstance(color, str) and color.strip():
        try:
            rgb = ImageColor.getrgb(color.strip())
            return (int(rgb[0]), int(rgb[1]), int(rgb[2]))
        except ValueError:
            pass
    return (24, 28, 38)


def _luma(rgb: Tuple[int, int, int]) -> float:
    return 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]


def analyze_animatic_recipe(recipe: Dict[str, Any]) -> Dict[str, Any]:
    """Validate an animatic recipe and compute reading-pace & neighboring-shot contrast warnings."""
    fps = int(recipe.get("fps", 30))
    width = max(2, int(recipe.get("width", 1080)) & ~1)
    height = max(2, int(recipe.get("height", 1920)) & ~1)
    if fps <= 0:
        raise ValueError(f"fps must be > 0 (got {fps})")

    raw_shots = recipe.get("shots") or []
    if not isinstance(raw_shots, list) or not raw_shots:
        raise ValueError("Animatic recipe must include a non-empty 'shots' list.")

    shots: List[Dict[str, Any]] = []
    reading_pace_warnings: List[str] = []
    contrast_warnings: List[str] = []

    for idx, raw in enumerate(raw_shots, start=1):
        start = float(raw.get("start", 0.0))
        end = float(raw.get("end", 0.0))
        dur = end - start
        if dur <= 0.0:
            raise ValueError(f"Shot {idx} has non-positive duration ({start}..{end})")
        label = str(raw.get("label", f"Shot {idx}"))
        color_str = str(raw.get("color", "#181C26"))
        rgb = _parse_rgb(raw.get("color", "#181C26"))
        lum = _luma(rgb)
        text = str(raw.get("text", "") or "").strip()
        words = len(text.split()) if text else 0
        wps = words / dur if dur > 0 else 0.0

        if words > 0 and wps > READING_PACE_MAX_WPS:
            reading_pace_warnings.append(
                f"Shot {idx} ('{label}'): {words} words in {dur:.2f}s ({wps:.2f} wps > {READING_PACE_MAX_WPS:.1f} wps)."
            )

        shots.append(
            {
                "index": idx,
                "start": start,
                "end": end,
                "duration": dur,
                "label": label,
                "color": color_str,
                "rgb": rgb,
                "luma": round(lum, 2),
                "text": text,
                "words": words,
                "wps": round(wps, 3),
            }
        )

    shots.sort(key=lambda s: (s["start"], s["index"]))
    for i in range(len(shots) - 1):
        a = shots[i]
        b = shots[i + 1]
        delta = abs(a["luma"] - b["luma"])
        if delta < MIN_NEIGHBOR_LUMA_DELTA:
            contrast_warnings.append(
                f"Low cut contrast between shot {a['index']} ('{a['label']}', luma={a['luma']:.1f}) "
                f"and shot {b['index']} ('{b['label']}', luma={b['luma']:.1f}): "
                f"delta={delta:.1f} < {MIN_NEIGHBOR_LUMA_DELTA:.0f}."
            )

    beats = [float(b) for b in (recipe.get("beats") or [])]
    total_dur = max(s["end"] for s in shots)

    return {
        "fps": fps,
        "width": width,
        "height": height,
        "duration_sec": round(total_dur, 4),
        "shot_count": len(shots),
        "shots": shots,
        "beats": beats,
        "reading_pace_warnings": reading_pace_warnings,
        "contrast_warnings": contrast_warnings,
    }


def _render_card(
    width: int,
    height: int,
    rgb: Tuple[int, int, int],
    label: str,
    text: str,
    header_left: str,
    header_right: str,
) -> Image.Image:
    im = Image.new("RGB", (width, height), rgb)
    draw = ImageDraw.Draw(im)

    lum = _luma(rgb)
    ink = (244, 246, 250) if lum < 140.0 else (18, 22, 30)
    muted = (200, 208, 220) if lum < 140.0 else (68, 76, 92)
    bar_fill = (
        max(0, rgb[0] - 18),
        max(0, rgb[1] - 18),
        max(0, rgb[2] - 18),
    ) if lum >= 40 else (rgb[0] + 18, rgb[1] + 18, rgb[2] + 18)

    scale = min(width, height) / 720.0
    pad = max(16, int(round(32 * scale)))
    bar_h = max(32, int(round(48 * scale)))

    font_hdr = _load_font(max(12, int(round(18 * scale))), bold=True)
    font_label = _load_font(max(18, int(round(42 * scale))), bold=True)
    font_body = _load_font(max(14, int(round(26 * scale))), bold=False)

    draw.rectangle([0, 0, width, bar_h], fill=bar_fill)
    draw.text((pad, max(6, (bar_h - int(18 * scale)) // 2)), header_left, fill=muted, font=font_hdr)
    r_bbox = draw.textbbox((0, 0), header_right, font=font_hdr)
    rw = r_bbox[2] - r_bbox[0]
    draw.text((max(pad, width - pad - rw), max(6, (bar_h - int(18 * scale)) // 2)), header_right, fill=muted, font=font_hdr)

    # Center label + optional wrapped body copy
    wrap_chars = max(16, int((width - 2 * pad) / max(8.0, 14.5 * scale)))
    label_lines = textwrap.wrap(label, width=max(12, wrap_chars - 4)) or [label]
    body_lines = textwrap.wrap(text, width=wrap_chars) if text else []

    label_step = max(22, int(round(52 * scale)))
    body_step = max(18, int(round(34 * scale)))
    gap_mid = max(12, int(round(26 * scale))) if body_lines else 0
    block_h = len(label_lines) * label_step + gap_mid + len(body_lines) * body_step
    cur_y = max(bar_h + pad, (height - block_h) // 2)

    for line in label_lines:
        bb = draw.textbbox((0, 0), line, font=font_label)
        lw = bb[2] - bb[0]
        draw.text(((width - lw) // 2, cur_y), line, fill=ink, font=font_label)
        cur_y += label_step

    if body_lines:
        cur_y += gap_mid
        for line in body_lines:
            bb = draw.textbbox((0, 0), line, font=font_body)
            lw = bb[2] - bb[0]
            draw.text(((width - lw) // 2, cur_y), line, fill=muted, font=font_body)
            cur_y += body_step

    return im


def _write_beat_clicks_wav(wav_path: Path, duration_sec: float, beats: List[float], sr: int = 44100) -> None:
    n_samples = max(1, int(round(duration_sec * sr)))
    buf = np.zeros(n_samples, dtype=np.float64)

    click_len = int(round(0.028 * sr))
    t_click = np.arange(click_len, dtype=np.float64) / float(sr)
    click_wave = 0.32 * np.sin(2.0 * np.pi * 920.0 * t_click) * np.exp(-t_click / 0.006)
    # Soft 1ms fade-in to avoid harsh DC click pop
    fade_in = min(click_len, max(1, int(0.001 * sr)))
    click_wave[:fade_in] *= np.linspace(0.0, 1.0, fade_in)

    for b in beats:
        if 0.0 <= b < duration_sec:
            i0 = int(round(b * sr))
            i1 = min(n_samples, i0 + click_len)
            if i1 > i0:
                buf[i0:i1] += click_wave[: i1 - i0]

    pcm = np.clip(buf, -0.98, 0.98)
    pcm16 = (pcm * 32767.0).astype("<i2")
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm16.tobytes())


def build_animatic(recipe: Dict[str, Any], out_mp4: str | Path) -> Dict[str, Any]:
    """Render a fast flat-color timing MP4 with beat clicks and write `<stem>.edl.csv` beside it."""
    analysis = analyze_animatic_recipe(recipe)
    fps: int = analysis["fps"]
    width: int = analysis["width"]
    height: int = analysis["height"]
    total_dur: float = analysis["duration_sec"]
    shots: List[Dict[str, Any]] = analysis["shots"]
    beats: List[float] = analysis["beats"]

    out_path = Path(out_mp4)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    edl_path = out_path.with_name(f"{out_path.stem}.edl.csv")

    with tempfile.TemporaryDirectory(prefix="motion_animatic_") as td:
        td_path = Path(td)
        segments: List[Tuple[Path, float]] = []
        cursor = 0.0

        for idx, shot in enumerate(shots):
            if shot["start"] > cursor + 1e-3:
                gap_dur = shot["start"] - cursor
                gap_png = td_path / f"gap_{idx:03d}.png"
                gap_im = _render_card(
                    width=width,
                    height=height,
                    rgb=(14, 17, 23),
                    label="GAP",
                    text="",
                    header_left=f"GAP | {_format_ts(cursor)} - {_format_ts(shot['start'])}",
                    header_right=f"{gap_dur:.2f}s",
                )
                gap_im.save(gap_png, format="PNG")
                segments.append((gap_png, gap_dur))
                cursor = shot["start"]

            seg_dur = max(1.0 / fps, shot["end"] - max(cursor, shot["start"]))
            card_png = td_path / f"shot_{idx:03d}.png"
            card_im = _render_card(
                width=width,
                height=height,
                rgb=shot["rgb"],
                label=shot["label"],
                text=shot["text"],
                header_left=f"SHOT {shot['index']:02d} | {_format_ts(shot['start'])} - {_format_ts(shot['end'])}",
                header_right=f"{shot['duration']:.2f}s | L={shot['luma']:.0f}",
            )
            card_im.save(card_png, format="PNG")
            segments.append((card_png, seg_dur))
            cursor = max(cursor, shot["end"])

        concat_txt = td_path / "concat.txt"
        lines: List[str] = []
        for png_path, dur in segments:
            safe_p = str(png_path).replace("'", "'\\''")
            lines.append(f"file '{safe_p}'")
            lines.append(f"duration {dur:.6f}")
        if segments:
            last_safe = str(segments[-1][0]).replace("'", "'\\''")
            lines.append(f"file '{last_safe}'")
        concat_txt.write_text("\n".join(lines) + "\n", encoding="utf-8")

        wav_path = td_path / "beats.wav"
        _write_beat_clicks_wav(wav_path, duration_sec=total_dur, beats=beats)

        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-v",
                "error",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(concat_txt),
                "-i",
                str(wav_path),
                "-r",
                str(fps),
                "-fps_mode",
                "cfr",
                "-t",
                f"{total_dur:.6f}",
                "-c:v",
                "libx264",
                "-preset",
                "ultrafast",
                "-crf",
                "24",
                "-pix_fmt",
                "yuv420p",
                "-video_track_timescale",
                "90000",
                "-c:a",
                "aac",
                "-b:a",
                "128k",
                "-movflags",
                "+faststart",
                str(out_path),
            ],
            capture_output=True,
            text=True,
            check=True,
        )

    # Write EDL CSV beside the MP4
    with edl_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["shot", "label", "start_sec", "end_sec", "duration_sec", "color", "luma", "words", "wps", "text"])
        for shot in shots:
            writer.writerow(
                [
                    shot["index"],
                    shot["label"],
                    f"{shot['start']:.3f}",
                    f"{shot['end']:.3f}",
                    f"{shot['duration']:.3f}",
                    shot["color"],
                    f"{shot['luma']:.2f}",
                    shot["words"],
                    f"{shot['wps']:.3f}",
                    shot["text"],
                ]
            )

    return {
        "output": str(out_path),
        "edl_csv": str(edl_path),
        "duration_sec": total_dur,
        "fps": fps,
        "width": width,
        "height": height,
        "shot_count": len(shots),
        "reading_pace_warnings": analysis["reading_pace_warnings"],
        "contrast_warnings": analysis["contrast_warnings"],
    }
