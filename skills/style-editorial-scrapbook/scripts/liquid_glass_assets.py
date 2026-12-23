#!/usr/bin/env python3
"""
Editorial Scrapbook & iOS 26 Liquid Glass Asset Generator.

Provides importable functions and CLI subcommands for:
1. `bokeh`      — Pre-baked 1080x1440 (or custom) soft bokeh backdrop with optional color tint.
2. `clock`      — Zero-shadow refractive iOS 26 Liquid Glass clock PNGs (magnifying lens warp,
                  milky-pearl wash, diagonal glass sheen, dual chromatic specular Fresnel rim).
3. `ig-filters` — All 8 authentic Instagram Story color grades (Paris, Los Angeles, Oslo, Cairo,
                  Lagos, Melbourne, Tokyo, Rio de Janeiro).
"""
from __future__ import annotations

import argparse
from pathlib import Path
from typing import Dict, Optional, Sequence, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps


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
    align_y: float = 0.25,
    tint: Optional[Tuple[int, int, int, float]] = None,
) -> Path:
    im = ImageOps.exif_transpose(Image.open(src_path)).convert("RGB")
    im = cover_crop(im, width, height, align_y=align_y)
    im = im.filter(ImageFilter.GaussianBlur(radius=blur_r))
    im = ImageEnhance.Brightness(im).enhance(brightness)
    if tint is not None:
        arr = np.asarray(im, dtype=np.float32)
        tr, tg, tb, ta = tint
        arr[..., 0] = arr[..., 0] * (1.0 - ta) + tr * ta
        arr[..., 1] = arr[..., 1] * (1.0 - ta) + tg * ta
        arr[..., 2] = arr[..., 2] * (1.0 - ta) + tb * ta
        im = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
    dst = Path(dst_path)
    dst.parent.mkdir(parents=True, exist_ok=True)
    im.save(dst, quality=92)
    return dst


def _load_font(font_path: Optional[str | Path], size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = []
    if font_path:
        candidates.append(Path(font_path))
    candidates.extend([
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        Path("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"),
    ])
    for cand in candidates:
        if cand.exists():
            return ImageFont.truetype(str(cand), size)
    return ImageFont.load_default()


def build_liquid_glass_clock(
    portrait_path: str | Path,
    dst_path: str | Path,
    top_str: str = "22",
    bot_str: str = "03",
    font_path: Optional[str | Path] = None,
    width: int = 1080,
    height: int = 1440,
    font_size: int = 320,
) -> Path:
    """Build a zero-shadow prismatic refractive iOS 26 Liquid Glass clock PNG."""
    portrait = ImageOps.exif_transpose(Image.open(portrait_path)).convert("RGBA")
    mag_w, mag_h = int(width * 1.08), int(height * 1.08)
    mag = cover_crop(portrait, mag_w, mag_h, align_y=0.18)
    mx0 = (mag_w - width) // 2
    my0 = (mag_h - height) // 2
    mag_crop = mag.crop((mx0, my0, mx0 + width, my0 + height))

    arr = np.asarray(mag_crop, dtype=np.float32)
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    nx = (xx - width * 0.5) / (width * 0.5)
    ny = (yy - height * 0.35) / (height * 0.5)
    r2 = nx * nx + ny * ny
    disp = 14.0 * np.exp(-r2 * 1.4)
    sx = np.clip((xx - nx * disp).astype(np.int32), 0, width - 1)
    sy = np.clip((yy - ny * disp).astype(np.int32), 0, height - 1)
    refracted = arr[sy, sx]

    refr_im = Image.fromarray(refracted.astype(np.uint8), "RGBA").filter(
        ImageFilter.GaussianBlur(radius=3.5)
    )
    r_arr = np.asarray(refr_im, dtype=np.float32)
    grad_y = np.linspace(0.34, 0.14, height, dtype=np.float32)[:, None, None]
    diag = (
        np.clip(1.0 - np.abs((xx / width * 1.3 + yy / height * 0.8) - 0.95) * 4.5, 0.0, 1.0)[..., None]
        * 0.36
    )
    glass_fill = np.clip(r_arr[..., :3] * 1.08 + 255.0 * (grad_y + diag), 0, 255)

    font = _load_font(font_path, font_size)
    mask = Image.new("L", (width, height), 0)
    md = ImageDraw.Draw(mask)
    md.text((width // 2, int(height * 0.24)), top_str, font=font, fill=255, anchor="mm")
    md.text((width // 2, int(height * 0.434)), bot_str, font=font, fill=255, anchor="mm")

    m_arr = np.asarray(mask, dtype=np.float32) / 255.0
    eroded = np.asarray(mask.filter(ImageFilter.MinFilter(7)), dtype=np.float32) / 255.0
    rim = np.clip(m_arr - eroded, 0.0, 1.0)
    rim_up = np.clip(m_arr - np.roll(np.roll(m_arr, 5, axis=0), 4, axis=1), 0.0, 1.0) * m_arr
    rim_dn = np.clip(m_arr - np.roll(np.roll(m_arr, -4, axis=0), -4, axis=1), 0.0, 1.0) * m_arr

    out = np.zeros((height, width, 4), dtype=np.float32)
    out[..., :3] = glass_fill
    out[..., 0] = np.clip(out[..., 0] + rim * 120 + rim_up * 165 + rim_dn * 55, 0, 255)
    out[..., 1] = np.clip(out[..., 1] + rim * 130 + rim_up * 165 + rim_dn * 105, 0, 255)
    out[..., 2] = np.clip(out[..., 2] + rim * 145 + rim_up * 175 + rim_dn * 145, 0, 255)
    out[..., 3] = np.clip((m_arr * 0.88 + rim * 0.12) * 255.0, 0, 255)

    dst = Path(dst_path)
    dst.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(out.astype(np.uint8), "RGBA").save(dst)
    return dst


IG_STORY_FILTERS: Dict[str, dict] = {
    "paris": dict(contrast=0.95, brightness=1.09, sat=0.98, wash=((255, 245, 242), (255, 232, 236), 0.16)),
    "los_angeles": dict(contrast=1.09, brightness=1.01, sat=1.26, sepia=0.18, wash=((255, 190, 96), (255, 136, 86), 0.18)),
    "oslo": dict(contrast=1.15, brightness=0.99, sat=0.76, wash=((135, 198, 255), (30, 72, 138), 0.22)),
    "cairo": dict(contrast=1.12, brightness=0.96, sat=1.28, sepia=0.28, wash=((255, 168, 72), (120, 56, 26), 0.20)),
    "lagos": dict(contrast=1.10, brightness=1.04, sat=1.22, sepia=0.12, wash=((255, 196, 154), (190, 98, 128), 0.18)),
    "melbourne": dict(contrast=1.16, brightness=1.03, sat=0.92, wash=((232, 240, 248), (198, 212, 224), 0.12)),
    "tokyo": dict(contrast=1.28, brightness=1.01, bw=True, wash=((235, 235, 240), (30, 30, 38), 0.12)),
    "rio": dict(contrast=1.10, brightness=0.99, sat=1.36, wash=((255, 152, 78), (154, 82, 245), 0.26)),
}


def apply_ig_story_filter(
    src_path: str | Path,
    dst_path: str | Path,
    filter_name: str,
    width: int = 1080,
    height: int = 1440,
    align_y: float = 0.22,
) -> Path:
    key = filter_name.lower().replace(" ", "_")
    if key == "rio_de_janeiro":
        key = "rio"
    if key not in IG_STORY_FILTERS:
        raise ValueError(f"Unknown filter '{filter_name}'. Choose from: {sorted(IG_STORY_FILTERS)}")
    cfg = IG_STORY_FILTERS[key]
    im = cover_crop(ImageOps.exif_transpose(Image.open(src_path)).convert("RGB"), width, height, align_y=align_y)
    if cfg.get("bw", False):
        im = ImageOps.grayscale(im).convert("RGB")
    sat = cfg.get("sat", 1.0)
    if sat != 1.0 and not cfg.get("bw", False):
        im = ImageEnhance.Color(im).enhance(sat)
    if cfg.get("contrast", 1.0) != 1.0:
        im = ImageEnhance.Contrast(im).enhance(cfg["contrast"])
    if cfg.get("brightness", 1.0) != 1.0:
        im = ImageEnhance.Brightness(im).enhance(cfg["brightness"])

    arr = np.asarray(im, dtype=np.float32)
    sepia = cfg.get("sepia", 0.0)
    if sepia > 0:
        r, g, b = arr[..., 0], arr[..., 1], arr[..., 2]
        sr = np.clip(0.393 * r + 0.769 * g + 0.189 * b, 0, 255)
        sg = np.clip(0.349 * r + 0.686 * g + 0.168 * b, 0, 255)
        sb = np.clip(0.272 * r + 0.534 * g + 0.131 * b, 0, 255)
        arr[..., 0] = r * (1 - sepia) + sr * sepia
        arr[..., 1] = g * (1 - sepia) + sg * sepia
        arr[..., 2] = b * (1 - sepia) + sb * sepia

    wash = cfg.get("wash")
    if wash is not None:
        c0, c1, st = wash
        gy = np.linspace(0.0, 1.0, height, dtype=np.float32)[:, None, None]
        col = np.array(c0, dtype=np.float32) * (1 - gy) + np.array(c1, dtype=np.float32) * gy
        arr = arr * (1 - st) + col * st

    dst = Path(dst_path)
    dst.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)).save(dst, quality=93)
    return dst


def generate_all_ig_filters(
    src_path: str | Path,
    out_dir: str | Path,
    names: Optional[Sequence[str]] = None,
    width: int = 1080,
    height: int = 1440,
) -> list[Path]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    keys = list(names) if names else list(IG_STORY_FILTERS.keys())
    return [apply_ig_story_filter(src_path, out / f"ig_{k}.jpg", k, width, height) for k in keys]


def _cli() -> None:
    ap = argparse.ArgumentParser(description="Editorial Scrapbook & Liquid Glass Asset Generator")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_b = sub.add_parser("bokeh", help="Generate blurred bokeh backdrop")
    p_b.add_argument("src", type=Path)
    p_b.add_argument("dst", type=Path)
    p_b.add_argument("--width", type=int, default=1080)
    p_b.add_argument("--height", type=int, default=1440)
    p_b.add_argument("--blur", type=float, default=36.0)
    p_b.add_argument("--brightness", type=float, default=0.72)

    p_c = sub.add_parser("clock", help="Generate zero-shadow iOS 26 Liquid Glass clock PNGs")
    p_c.add_argument("portrait", type=Path)
    p_c.add_argument("out_dir", type=Path)
    p_c.add_argument("--hours", default="22")
    p_c.add_argument("--minutes", nargs="+", default=["03", "04", "05", "06"])
    p_c.add_argument("--font", type=Path, default=None)
    p_c.add_argument("--width", type=int, default=1080)
    p_c.add_argument("--height", type=int, default=1440)
    p_c.add_argument("--font-size", type=int, default=320)

    p_ig = sub.add_parser("ig-filters", help="Generate all 8 Instagram Story filter grades")
    p_ig.add_argument("src", type=Path)
    p_ig.add_argument("out_dir", type=Path)
    p_ig.add_argument("--width", type=int, default=1080)
    p_ig.add_argument("--height", type=int, default=1440)

    args = ap.parse_args()
    if args.cmd == "bokeh":
        make_bokeh_backdrop(args.src, args.dst, args.width, args.height, args.blur, args.brightness)
        print(f"[OK] Bokeh backdrop -> {args.dst}")
    elif args.cmd == "clock":
        for mm in args.minutes:
            dst = args.out_dir / f"clock_{args.hours}_{mm}.png"
            build_liquid_glass_clock(
                args.portrait, dst, args.hours, mm, args.font, args.width, args.height, args.font_size
            )
            print(f"[OK] Liquid Glass clock -> {dst}")
    elif args.cmd == "ig-filters":
        files = generate_all_ig_filters(args.src, args.out_dir, width=args.width, height=args.height)
        print(f"[OK] Generated {len(files)} IG Story filter grades in {args.out_dir}")


if __name__ == "__main__":
    _cli()
