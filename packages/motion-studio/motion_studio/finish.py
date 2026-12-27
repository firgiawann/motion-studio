"""Picture & Audio Finish Fingerprinting + Side-by-Side Compare Pairs Sheet.

Measures grain-suppressed tonal/shading texture, Hasler-Susstrunk colourfulness,
and 5-band stereo audio spectral balance strictly relative to a reference video.

Adapted from kunchenguid/reav (MIT License).
"""
from __future__ import annotations

import io
import json
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
from PIL import Image, ImageDraw, ImageFont

from . import find_repo_root


def _load_font(size: int, bold: bool = False) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    root = find_repo_root()
    candidates = (
        [
            root / "assets" / "fonts" / "JetBrainsMono-Regular.ttf",
            root / "assets" / "fonts" / "Inter-Bold.otf",
            root / "assets" / "fonts" / "Arimo-Bold.ttf",
        ]
        if bold
        else [
            root / "assets" / "fonts" / "JetBrainsMono-Regular.ttf",
            root / "assets" / "fonts" / "Inter-Regular.otf",
            root / "assets" / "fonts" / "Arimo-Regular.ttf",
        ]
    )
    for path in candidates:
        if path.is_file():
            try:
                return ImageFont.truetype(str(path), size=size)
            except OSError:
                continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def _format_ts(sec: float) -> str:
    sec = max(0.0, float(sec))
    mins = int(sec // 60)
    rem = sec - mins * 60
    return f"{mins}:{rem:06.3f}"


def _probe_duration(video_path: Path) -> float:
    proc = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "json",
            str(video_path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    info = json.loads(proc.stdout)
    return max(0.0, float(info.get("format", {}).get("duration", 0.0)))


def measure_texture(rgb: np.ndarray) -> Optional[Dict[str, float]]:
    """Measure grain-suppressed tonal depth, shading vs flat share, and Hasler-Susstrunk colourfulness.

    Applies a 5x5 median filter followed by a 3x3 mean filter using
    ``numpy.lib.stride_tricks.sliding_window_view`` to suppress film grain and compression
    noise before computing tonal entropy and spatial gradients.

    Returns ``None`` for black frames (``y.max() < 16``).
    """
    arr = np.asarray(rgb, dtype=np.float64)
    if arr.ndim != 3 or arr.shape[2] < 3 or arr.shape[0] == 0 or arr.shape[1] == 0:
        return None

    r = arr[..., 0]
    g = arr[..., 1]
    b = arr[..., 2]
    y = 0.299 * r + 0.587 * g + 0.114 * b

    if float(y.max()) < 16.0:
        return None

    h, w = y.shape
    # 5x5 median filter (edge-padded) via sliding_window_view
    y_pad5 = np.pad(y, 2, mode="edge")
    win5 = sliding_window_view(y_pad5, (5, 5)).reshape(h, w, 25)
    med5 = np.partition(win5, 12, axis=-1)[..., 12]

    # 3x3 mean filter (edge-padded) via sliding_window_view
    med_pad3 = np.pad(med5, 1, mode="edge")
    smooth = sliding_window_view(med_pad3, (3, 3)).mean(axis=(-2, -1))

    # Tonal entropy in bits (0..8)
    quant = np.clip(np.rint(smooth), 0, 255).astype(np.uint8)
    hist = np.bincount(quant.ravel(), minlength=256).astype(np.float64)
    total = float(hist.sum())
    probs = hist[hist > 0] / total
    tones_bits = float(-np.sum(probs * np.log2(probs)))

    # Local gradient magnitude separates flat fills, soft shading, and hard edges
    if h > 1 and w > 1:
        gy, gx = np.gradient(smooth)
        grad = np.hypot(gx, gy)
    else:
        grad = np.zeros_like(smooth)

    flat_share = float(np.mean(grad < 0.35))
    shaded_share = float(np.mean((grad >= 0.35) & (grad < 8.0)))

    # Hasler-Susstrunk (2003) colourfulness metric
    rg = r - g
    yb = 0.5 * (r + g) - b
    sigma_rgyb = float(np.hypot(np.std(rg), np.std(yb)))
    mu_rgyb = float(np.hypot(np.mean(rg), np.mean(yb)))
    colourfulness = sigma_rgyb + 0.3 * mu_rgyb

    return {
        "tones_bits": round(tones_bits, 3),
        "shaded_share": round(shaded_share, 4),
        "flat_share": round(flat_share, 4),
        "colourfulness": round(colourfulness, 3),
    }


def measure_audio_finish(video_path: str | Path) -> Dict[str, Any]:
    """Decode stereo PCM via ffmpeg and compute 5-band normalized spectrum energy + stereo width."""
    vp = Path(video_path)
    if not vp.is_file():
        raise FileNotFoundError(f"video not found: {vp}")

    probe = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "a",
            "-show_entries",
            "stream=codec_type",
            "-of",
            "csv=p=0",
            str(vp),
        ],
        capture_output=True,
        text=True,
    )
    if probe.returncode != 0 or not probe.stdout.strip():
        return {"has_audio": False}

    sr = 48000
    proc = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            str(vp),
            "-vn",
            "-ac",
            "2",
            "-ar",
            str(sr),
            "-f",
            "s16le",
            "pipe:1",
        ],
        capture_output=True,
    )
    if proc.returncode != 0 or len(proc.stdout) < 4:
        return {"has_audio": False}

    raw = np.frombuffer(proc.stdout, dtype=np.int16)
    usable = (len(raw) // 2) * 2
    if usable < 2:
        return {"has_audio": False}

    stereo = raw[:usable].reshape(-1, 2).astype(np.float64) / 32768.0
    left = stereo[:, 0]
    right = stereo[:, 1]
    mono = 0.5 * (left + right)
    side = 0.5 * (left - right)

    rms_mid = float(np.sqrt(np.mean(mono * mono)))
    rms_side = float(np.sqrt(np.mean(side * side)))
    denom = rms_mid + rms_side
    stereo_width = (rms_side / denom) if denom > 1e-12 else 0.0

    # Averaged Hann-windowed power spectrum across stereo channels
    n = len(mono)
    n_fft = 4096 if n >= 4096 else max(64, 1 << (n - 1).bit_length())
    hop = max(1, n_fft // 2)
    win = np.hanning(n_fft)

    power_acc = np.zeros(n_fft // 2 + 1, dtype=np.float64)
    chunks = 0
    if n <= n_fft:
        for ch in (left, right):
            padded = np.zeros(n_fft, dtype=np.float64)
            padded[:n] = ch
            spec = np.fft.rfft(padded * win)
            power_acc += (spec.real * spec.real + spec.imag * spec.imag)
            chunks += 1
    else:
        for start in range(0, n - n_fft + 1, hop):
            for ch in (left, right):
                seg = ch[start : start + n_fft] * win
                spec = np.fft.rfft(seg)
                power_acc += (spec.real * spec.real + spec.imag * spec.imag)
                chunks += 1

    if chunks > 0:
        power_acc /= float(chunks)

    freqs = np.fft.rfftfreq(n_fft, d=1.0 / sr)
    band_defs: Tuple[Tuple[str, float, float], ...] = (
        ("sub", 0.0, 60.0),
        ("bass", 60.0, 250.0),
        ("mid", 250.0, 2000.0),
        ("presence", 2000.0, 6000.0),
        ("air", 6000.0, float("inf")),
    )
    raw_energy: Dict[str, float] = {}
    for name, lo, hi in band_defs:
        if lo == 0.0:
            mask = (freqs > 0.0) & (freqs < hi)
        elif hi == float("inf"):
            mask = freqs >= lo
        else:
            mask = (freqs >= lo) & (freqs < hi)
        raw_energy[name] = float(np.sum(power_acc[mask]))

    total_energy = sum(raw_energy.values())
    if total_energy > 1e-18:
        bands = {k: round(v / total_energy, 4) for k, v in raw_energy.items()}
    else:
        bands = {k: 0.0 for k in raw_energy}

    return {
        "has_audio": True,
        "sample_rate": sr,
        "duration_sec": round(n / float(sr), 3),
        "bands": bands,
        "stereo_width": round(stereo_width, 4),
    }


def measure_finish(video_path: str | Path) -> Dict[str, Any]:
    """Sample fps=2 frames scaled to 320px wide (fallback 1st frame) and measure picture & audio finish."""
    vp = Path(video_path)
    if not vp.is_file():
        raise FileNotFoundError(f"video not found: {vp}")

    metrics: List[Dict[str, float]] = []
    with tempfile.TemporaryDirectory(prefix="motion_finish_") as td:
        td_path = Path(td)
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-i",
                str(vp),
                "-vf",
                "fps=2,scale=320:-2",
                str(td_path / "f_%05d.png"),
            ],
            capture_output=True,
            check=True,
        )
        frame_files = sorted(td_path.glob("f_*.png"))
        if not frame_files:
            subprocess.run(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-i",
                    str(vp),
                    "-frames:v",
                    "1",
                    "-vf",
                    "scale=320:-2",
                    str(td_path / "f_00001.png"),
                ],
                capture_output=True,
                check=True,
            )
            frame_files = sorted(td_path.glob("f_*.png"))

        for fp in frame_files:
            with Image.open(fp) as im:
                arr = np.asarray(im.convert("RGB"))
            m = measure_texture(arr)
            if m is not None:
                metrics.append(m)

    if metrics:
        picture = {
            "frames_sampled": len(metrics),
            "tones_bits": round(float(np.median([m["tones_bits"] for m in metrics])), 3),
            "shaded_share": round(float(np.median([m["shaded_share"] for m in metrics])), 4),
            "flat_share": round(float(np.median([m["flat_share"] for m in metrics])), 4),
            "colourfulness": round(float(np.median([m["colourfulness"] for m in metrics])), 3),
        }
    else:
        picture = {
            "frames_sampled": 0,
            "tones_bits": 0.0,
            "shaded_share": 0.0,
            "flat_share": 0.0,
            "colourfulness": 0.0,
        }

    return {
        "video": str(vp),
        "picture": picture,
        "audio": measure_audio_finish(vp),
    }


def compare_finish(ref_finish: Dict[str, Any], made_finish: Dict[str, Any]) -> Dict[str, Any]:
    """Compare picture and audio finish strictly relative to reference (never absolute pass/fail)."""
    ref_pic = ref_finish.get("picture", {})
    made_pic = made_finish.get("picture", {})

    d_tones = round(float(made_pic.get("tones_bits", 0.0)) - float(ref_pic.get("tones_bits", 0.0)), 3)
    d_shaded = round(float(made_pic.get("shaded_share", 0.0)) - float(ref_pic.get("shaded_share", 0.0)), 4)
    d_flat = round(float(made_pic.get("flat_share", 0.0)) - float(ref_pic.get("flat_share", 0.0)), 4)
    d_color = round(float(made_pic.get("colourfulness", 0.0)) - float(ref_pic.get("colourfulness", 0.0)), 3)

    picture_deltas = {
        "tones_bits": d_tones,
        "shaded_share": d_shaded,
        "flat_share": d_flat,
        "colourfulness": d_color,
    }

    gaps: List[str] = []
    if abs(d_tones) >= 0.8:
        direction = "narrower" if d_tones < 0 else "wider"
        gaps.append(
            f"Tonal depth is {direction} than reference "
            f"({made_pic.get('tones_bits', 0.0):.2f} vs {ref_pic.get('tones_bits', 0.0):.2f} bits, delta {d_tones:+.2f})."
        )
    if abs(d_shaded) >= 0.12:
        direction = "lower" if d_shaded < 0 else "higher"
        gaps.append(
            f"Shaded surface share is {direction} than reference "
            f"({made_pic.get('shaded_share', 0.0):.1%} vs {ref_pic.get('shaded_share', 0.0):.1%}, delta {d_shaded:+.1%})."
        )
    if abs(d_flat) >= 0.15:
        direction = "lower" if d_flat < 0 else "higher"
        gaps.append(
            f"Flat-fill share is {direction} than reference "
            f"({made_pic.get('flat_share', 0.0):.1%} vs {ref_pic.get('flat_share', 0.0):.1%}, delta {d_flat:+.1%})."
        )
    if abs(d_color) >= 10.0:
        direction = "lower" if d_color < 0 else "higher"
        gaps.append(
            f"Colourfulness is {direction} than reference "
            f"({made_pic.get('colourfulness', 0.0):.1f} vs {ref_pic.get('colourfulness', 0.0):.1f}, delta {d_color:+.1f})."
        )

    ref_aud = ref_finish.get("audio", {})
    made_aud = made_finish.get("audio", {})
    audio_deltas: Dict[str, Any] = {}

    ref_has = bool(ref_aud.get("has_audio"))
    made_has = bool(made_aud.get("has_audio"))
    if ref_has and not made_has:
        gaps.append("Reference includes an audio stream, while rendered video has no audio stream.")
    elif not ref_has and made_has:
        gaps.append("Rendered video includes an audio stream, while reference has no audio stream.")
    elif ref_has and made_has:
        ref_sw = float(ref_aud.get("stereo_width", 0.0))
        made_sw = float(made_aud.get("stereo_width", 0.0))
        d_sw = round(made_sw - ref_sw, 4)
        ref_bands = ref_aud.get("bands", {})
        made_bands = made_aud.get("bands", {})
        band_deltas: Dict[str, float] = {}
        for bname in ("sub", "bass", "mid", "presence", "air"):
            db = round(float(made_bands.get(bname, 0.0)) - float(ref_bands.get(bname, 0.0)), 4)
            band_deltas[bname] = db
            if abs(db) >= 0.15:
                direction = "lower" if db < 0 else "higher"
                gaps.append(
                    f"Audio '{bname}' energy is {direction} than reference "
                    f"({float(made_bands.get(bname, 0.0)):.1%} vs {float(ref_bands.get(bname, 0.0)):.1%}, delta {db:+.1%})."
                )
        if abs(d_sw) >= 0.12:
            direction = "narrower" if d_sw < 0 else "wider"
            gaps.append(
                f"Stereo width is {direction} than reference "
                f"({made_sw:.2f} vs {ref_sw:.2f}, delta {d_sw:+.2f})."
            )
        audio_deltas = {
            "stereo_width": d_sw,
            "bands": band_deltas,
        }

    return {
        "picture_deltas": picture_deltas,
        "audio_deltas": audio_deltas,
        "gaps": gaps,
    }


def _extract_frame_at(video_path: Path, timestamp_sec: float) -> Image.Image:
    def _grab(ts: Optional[float]) -> bytes:
        cmd = ["ffmpeg", "-v", "error"]
        if ts is not None:
            cmd += ["-ss", f"{max(0.0, ts):.4f}"]
        cmd += ["-i", str(video_path), "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "pipe:1"]
        proc = subprocess.run(cmd, capture_output=True)
        return proc.stdout if proc.returncode == 0 else b""

    raw = _grab(timestamp_sec)
    if not raw:
        raw = _grab(None)
    if not raw:
        raise RuntimeError(f"Failed to decode frame from {video_path} at t={timestamp_sec:.3f}s")
    return Image.open(io.BytesIO(raw)).convert("RGB")


def _fit_thumb(img: Image.Image, target_w: int = 440, max_h: int = 440) -> Image.Image:
    w, h = img.size
    if w <= 0 or h <= 0:
        return Image.new("RGB", (target_w, target_w), (18, 22, 30))
    scale = min(target_w / float(w), max_h / float(h))
    nw = max(1, int(round(w * scale)))
    nh = max(1, int(round(h * scale)))
    return img.resize((nw, nh), Image.Resampling.LANCZOS)


def build_compare_pairs_sheet(
    ref_path: str | Path,
    made_path: str | Path,
    out_jpg: str | Path,
    count: int = 6,
) -> Path:
    """Extract `count` evenly spaced frames from REF and MADE and render a side-by-side JPEG."""
    rp = Path(ref_path)
    mp = Path(made_path)
    out = Path(out_jpg)
    if not rp.is_file():
        raise FileNotFoundError(f"reference video not found: {rp}")
    if not mp.is_file():
        raise FileNotFoundError(f"video not found: {mp}")

    n = max(1, int(count))
    ref_dur = _probe_duration(rp)
    made_dur = _probe_duration(mp)

    def _sample_times(dur: float) -> List[float]:
        if dur <= 0.0:
            return [0.0] * n
        if n == 1:
            return [round(dur * 0.5, 4)]
        # Sample inside [4%, 96%] to avoid EOF black/padding frames
        lo = dur * 0.04
        hi = dur * 0.96
        return [round(lo + (hi - lo) * i / float(n - 1), 4) for i in range(n)]

    ref_times = _sample_times(ref_dur)
    made_times = _sample_times(made_dur)

    pairs: List[Tuple[float, Image.Image, float, Image.Image]] = []
    for rt, mt in zip(ref_times, made_times):
        r_im = _fit_thumb(_extract_frame_at(rp, rt))
        m_im = _fit_thumb(_extract_frame_at(mp, mt))
        pairs.append((rt, r_im, mt, m_im))

    cell_w = max(max(p[1].width, p[3].width) for p in pairs)
    cell_h = max(max(p[1].height, p[3].height) for p in pairs)

    pad = 16
    gutter = 14
    top_banner = 46
    row_header = 26
    canvas_w = pad * 2 + cell_w * 2 + gutter
    canvas_h = top_banner + pad + n * (row_header + cell_h + pad)

    bg = (14, 17, 23)
    bar_bg = (24, 30, 41)
    border_ref = (96, 165, 250)
    border_made = (52, 211, 153)
    text_main = (238, 242, 246)
    text_muted = (156, 163, 175)

    sheet = Image.new("RGB", (canvas_w, canvas_h), bg)
    draw = ImageDraw.Draw(sheet)
    font_title = _load_font(16, bold=True)
    font_hdr = _load_font(13, bold=True)

    draw.rectangle([0, 0, canvas_w, top_banner], fill=bar_bg)
    draw.text(
        (pad, 14),
        f"COMPARE PAIRS ({n})  |  LEFT: REF ({rp.name})  vs  RIGHT: MADE ({mp.name})",
        fill=text_main,
        font=font_title,
    )

    y = top_banner + pad
    for idx, (rt, r_im, mt, m_im) in enumerate(pairs, start=1):
        # Row header strip
        draw.rectangle([pad, y, canvas_w - pad, y + row_header], fill=bar_bg)
        left_x = pad
        right_x = pad + cell_w + gutter
        draw.text((left_x + 8, y + 5), f"#{idx:02d} REF  {_format_ts(rt)}", fill=border_ref, font=font_hdr)
        draw.text((right_x + 8, y + 5), f"#{idx:02d} MADE {_format_ts(mt)}", fill=border_made, font=font_hdr)
        draw.text(
            (canvas_w - pad - 140, y + 5),
            f"dt={mt - rt:+.3f}s",
            fill=text_muted,
            font=font_hdr,
        )

        img_y = y + row_header
        # Center thumbnails inside each cell
        rx = left_x + (cell_w - r_im.width) // 2
        ry = img_y + (cell_h - r_im.height) // 2
        mx = right_x + (cell_w - m_im.width) // 2
        my = img_y + (cell_h - m_im.height) // 2

        draw.rectangle([left_x, img_y, left_x + cell_w - 1, img_y + cell_h - 1], outline=(48, 56, 70), width=1)
        draw.rectangle([right_x, img_y, right_x + cell_w - 1, img_y + cell_h - 1], outline=(48, 56, 70), width=1)
        sheet.paste(r_im, (rx, ry))
        sheet.paste(m_im, (mx, my))

        y = img_y + cell_h + pad

    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out, format="JPEG", quality=90, optimize=True)
    return out
