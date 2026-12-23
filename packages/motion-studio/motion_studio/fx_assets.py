"""Optical FX & Asset Generators: Bokeh, Zero-Shadow iOS 26 Liquid Glass Clock, 8 IG Filters & 3D LUTs."""
from __future__ import annotations

from pathlib import Path
from typing import Dict, Optional, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

from .typography import resolve_bundled_font


def cover_crop(img: Image.Image, tw: int, th: int, align_y: float = 0.5) -> Image.Image:
    sw, sh = img.size
    scale = max(tw / sw, th / sh)
    nw, nh = int(round(sw * scale)), int(round(sh * scale))
    im = img.resize((nw, nh), Image.Resampling.LANCZOS)
    x0 = (nw - tw) // 2
    y0 = int(round((nh - th) * align_y))
    return im.crop((x0, y0, x0 + tw, y0 + th))


def make_bokeh_backdrop(
    src_path: str | Path,
    dst_path: str | Path,
    width: int = 1080,
    height: int = 1440,
    blur_r: float = 36.0,
    brightness: float = 0.72,
) -> Path:
    im = ImageOps.exif_transpose(Image.open(src_path)).convert("RGB")
    im = cover_crop(im, width, height, align_y=0.25)
    im = im.filter(ImageFilter.GaussianBlur(radius=blur_r))
    im = ImageEnhance.Brightness(im).enhance(brightness)
    dst = Path(dst_path)
    dst.parent.mkdir(parents=True, exist_ok=True)
    im.save(dst, quality=92)
    return dst


def build_liquid_glass_clock(
    portrait_path: str | Path,
    dst_path: str | Path,
    top_str: str = "22",
    bot_str: str = "03",
    width: int = 540,
    height: int = 720,
    font_size: int = 160,
) -> Path:
    """5-pass prismatic refractive iOS 26 Liquid Glass clock PNG with ZERO drop shadow."""
    portrait = ImageOps.exif_transpose(Image.open(portrait_path)).convert("RGBA")
    mag_w, mag_h = int(width * 1.08), int(height * 1.08)
    mag = cover_crop(portrait, mag_w, mag_h, align_y=0.18)
    mx0, my0 = (mag_w - width) // 2, (mag_h - height) // 2
    arr = np.asarray(mag.crop((mx0, my0, mx0 + width, my0 + height)), dtype=np.float32)

    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    nx = (xx - width * 0.5) / (width * 0.5)
    ny = (yy - height * 0.35) / (height * 0.5)
    disp = 14.0 * np.exp(-(nx * nx + ny * ny) * 1.4)
    sx = np.clip((xx - nx * disp).astype(np.int32), 0, width - 1)
    sy = np.clip((yy - ny * disp).astype(np.int32), 0, height - 1)
    refr = Image.fromarray(arr[sy, sx].astype(np.uint8), "RGBA").filter(ImageFilter.GaussianBlur(radius=3.5))
    r_arr = np.asarray(refr, dtype=np.float32)

    grad_y = np.linspace(0.34, 0.14, height, dtype=np.float32)[:, None, None]
    diag = np.clip(1.0 - np.abs((xx / width * 1.3 + yy / height * 0.8) - 0.95) * 4.5, 0.0, 1.0)[..., None] * 0.36
    glass_rgb = np.clip(r_arr[..., :3] * 1.08 + 255.0 * (grad_y + diag), 0, 255)

    fp = resolve_bundled_font("Inter-Bold.otf")
    font = ImageFont.truetype(str(fp), font_size) if fp else ImageFont.load_default()
    mask = Image.new("L", (width, height), 0)
    md = ImageDraw.Draw(mask)
    md.text((width // 2, int(height * 0.28)), top_str, font=font, fill=255, anchor="mm")
    md.text((width // 2, int(height * 0.50)), bot_str, font=font, fill=255, anchor="mm")

    m_arr = np.asarray(mask, dtype=np.float32) / 255.0
    eroded = np.asarray(mask.filter(ImageFilter.MinFilter(5)), dtype=np.float32) / 255.0
    rim = np.clip(m_arr - eroded, 0.0, 1.0)[..., None]
    final_rgb = np.clip(glass_rgb + rim * 120.0, 0, 255)
    out = np.dstack([final_rgb, m_arr * 255.0]).astype(np.uint8)

    dst = Path(dst_path)
    dst.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(out, "RGBA").save(dst)
    return dst


IG_FILTER_RECIPES: Dict[str, Tuple[Tuple[float, float, float], Tuple[float, float, float], float]] = {
    "paris": ((1.06, 1.01, 1.02), (10, 4, 8), 0.92),
    "los_angeles": ((1.10, 1.04, 0.90), (8, 5, -6), 1.12),
    "oslo": ((0.92, 0.97, 1.08), (-4, 0, 10), 0.78),
    "cairo": ((1.14, 1.02, 0.84), (12, 4, -10), 1.08),
    "lagos": ((1.12, 0.96, 1.08), (10, -2, 12), 1.18),
    "melbourne": ((0.98, 1.00, 1.02), (-4, -2, 2), 1.15),
    "tokyo": ((1.0, 1.0, 1.0), (0, 0, 0), 0.0),
    "rio_de_janeiro": ((1.18, 0.92, 1.12), (14, -6, 16), 1.25),
}


def generate_ig_filters(src_path: str | Path, out_dir: str | Path) -> Dict[str, Path]:
    im = ImageOps.exif_transpose(Image.open(src_path)).convert("RGB")
    out_p = Path(out_dir)
    out_p.mkdir(parents=True, exist_ok=True)
    written: Dict[str, Path] = {}
    for name, (gains, bias, sat) in IG_FILTER_RECIPES.items():
        graded = ImageEnhance.Color(im).enhance(sat)
        arr = np.asarray(graded, dtype=np.float32)
        for ch in range(3):
            arr[..., ch] = arr[..., ch] * gains[ch] + bias[ch]
        if name == "tokyo":
            arr = (arr - 128.0) * 1.22 + 128.0
        dst = out_p / f"{name}.jpg"
        Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)).save(dst, quality=90)
        written[name] = dst
    return written


def write_cube_lut(
    dst_path: str | Path,
    title: str,
    gains: Tuple[float, float, float],
    bias: Tuple[float, float, float] = (0.0, 0.0, 0.0),
    contrast: float = 1.0,
    saturation: float = 1.0,
    size: int = 9,
) -> Path:
    """Generate a compact standard Adobe .cube 3D LUT file."""
    lines = [f'TITLE "{title}"', f"LUT_3D_SIZE {size}", "DOMAIN_MIN 0.0 0.0 0.0", "DOMAIN_MAX 1.0 1.0 1.0"]
    steps = np.linspace(0.0, 1.0, size)
    for b in steps:
        for g in steps:
            for r in steps:
                luma = 0.2126 * r + 0.7152 * g + 0.0722 * b
                rr = luma + (r - luma) * saturation
                gg = luma + (g - luma) * saturation
                bb = luma + (b - luma) * saturation
                rr = np.clip(((rr - 0.5) * contrast + 0.5) * gains[0] + bias[0], 0.0, 1.0)
                gg = np.clip(((gg - 0.5) * contrast + 0.5) * gains[1] + bias[1], 0.0, 1.0)
                bb = np.clip(((bb - 0.5) * contrast + 0.5) * gains[2] + bias[2], 0.0, 1.0)
                lines.append(f"{rr:.5f} {gg:.5f} {bb:.5f}")
    out_p = Path(dst_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out_p
