#!/usr/bin/env python3
"""Motion Studio v3.0 — 15.0s Showcase Reel Builder (KINE Engine v10.3.2).

Generates procedural vector/editorial RGBA assets, writes `showcase.kine`,
synthesizes $0 procedural BGM (`mood="keynote"`) + event-driven material Foley SFX,
renders `720x1280@30` (450 frames) via KINE Engine v10.3.2, applies the 35mm
indie-film finishing pass (no `-shortest`, `-video_track_timescale 90000`),
builds the Dark Studio Glass HTML preview with 5 scene pills, runs `eval-video --finish`,
`window` (t=2.4..3.6), optical `flow-audit`, and a 16-frame + Transition-Peak QA sheet.
"""
from __future__ import annotations

import argparse
import json
import math
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_DIR = Path(__file__).resolve().parent

from kine.flow_audit import audit_video_flow
from motion_studio.preview import build_mobile_preview_html, probe_video
from motion_studio.qa_geometry import evaluate_video
from motion_studio.rigging import apply_analog_35mm_finish, contrast_ratio, readable_ink
from motion_studio.sound import SR, synth_bgm, synth_sfx, write_wav_mono
from motion_studio.typography import resolve_bundled_font
from motion_studio.window import inspect_window


# ---------------------------------------------------------------------------
# Font helpers
# ---------------------------------------------------------------------------

def _font_path(name: str, fallback_alias: str = "sans-bold") -> str:
    p = resolve_bundled_font(name, repo_root=REPO_ROOT)
    return str(p) if p and p.is_file() else fallback_alias


def _pil_font(name: str, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    p = resolve_bundled_font(name, repo_root=REPO_ROOT)
    if p and p.is_file():
        return ImageFont.truetype(str(p), size=size)
    return ImageFont.load_default()


def _hex_rgba(hex_color: str, alpha: int = 255) -> Tuple[int, int, int, int]:
    h = hex_color.strip().lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), alpha)


# ---------------------------------------------------------------------------
# Procedural high-craft RGBA visual assets (cached in <out_dir>/assets/)
# ---------------------------------------------------------------------------

def _make_radial_studio_glow(
    dst: Path,
    size: Tuple[int, int],
    center_rgb: Tuple[int, int, int],
    outer_rgb: Tuple[int, int, int],
    peak_alpha: float = 0.42,
    center_y_frac: float = 0.44,
    radius_x: float = 0.72,
    radius_y: float = 0.52,
) -> Path:
    """Create a smooth Gaussian-like dark-studio ambient glow (never a flat hard circle)."""
    w, h = size
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    nx = (xx / w - 0.5) / max(0.05, radius_x)
    ny = (yy / h - center_y_frac) / max(0.05, radius_y)
    r2 = nx * nx + ny * ny
    falloff = np.exp(-2.15 * r2)
    a = np.clip(falloff * peak_alpha, 0.0, 1.0)
    rgb = np.zeros((h, w, 3), dtype=np.float32)
    for c in range(3):
        rgb[..., c] = outer_rgb[c] * (1.0 - falloff) + center_rgb[c] * falloff
    rgba = np.dstack([rgb, a * 255.0]).astype(np.uint8)
    Image.fromarray(rgba, "RGBA").save(dst)
    return dst


def _make_oversized_cursor(dst: Path, size: int = 260) -> Path:
    """Draw a crisp oversized Apple Keynote vector pointer with TIP anchored at exact image center!

    Placing the pointer tip at (size/2, size/2) guarantees KINE center-anchored scale
    compresses strictly around the tip (`transformOrigin: 21% 14%` equivalent) with zero drift.
    """
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    cx, cy = size // 2, size // 2
    s = size * 0.42

    # Crisp classic pointer polygon starting right at (cx, cy)
    pts = [
        (cx, cy),
        (cx, cy + s * 0.98),
        (cx + s * 0.25, cy + s * 0.74),
        (cx + s * 0.43, cy + s * 1.08),
        (cx + s * 0.58, cy + s * 1.00),
        (cx + s * 0.40, cy + s * 0.67),
        (cx + s * 0.72, cy + s * 0.66),
    ]

    # Soft dark drop shadow
    sh = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    sd = ImageDraw.Draw(sh)
    sh_pts = [(x + 4, y + 7) for x, y in pts]
    sd.polygon(sh_pts, fill=(0, 0, 0, 155))
    sh = sh.filter(ImageFilter.GaussianBlur(radius=6))
    im.alpha_composite(sh)

    # Thick crisp white outline + jet black fill (draws at 2x AA-like smoothness via polygon + line)
    d = ImageDraw.Draw(im)
    # Outer white halo via dilated mask
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).polygon(pts, fill=255)
    outer_mask = mask.filter(ImageFilter.MaxFilter(11))
    white_layer = Image.new("RGBA", (size, size), (255, 255, 255, 0))
    white_layer.putalpha(outer_mask)
    im.alpha_composite(white_layer)

    d = ImageDraw.Draw(im)
    d.polygon(pts, fill=(15, 23, 42, 255))
    # Subtle highlight ridge on left bevel
    d.line([pts[0], pts[1]], fill=(248, 250, 252, 210), width=2)
    d.line([pts[0], pts[-1]], fill=(248, 250, 252, 210), width=2)
    im.save(dst)
    return dst


def _make_polaroid_card(
    dst: Path,
    art_kind: str,
    caption: str,
    tag: str,
    accent_hex: str,
    tape_hex: str,
) -> Path:
    """Create a rich, tactile 560x660 RGBA Editorial Scrapbook Polaroid card with soft shadow & tape."""
    w, h = 560, 660
    pad = 42
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))

    # Soft diffused editorial shadow behind card
    sh = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle(
        [pad + 6, pad + 14, w - pad + 6, h - pad + 10], radius=10, fill=(20, 16, 12, 68)
    )
    sh = sh.filter(ImageFilter.GaussianBlur(radius=14))
    im.alpha_composite(sh)

    # Polaroid paper body (#FFFFFF warm white + hairline paper edge)
    d = ImageDraw.Draw(im)
    card_box = [pad, pad, w - pad, h - pad]
    d.rounded_rectangle(card_box, radius=8, fill=(255, 254, 252, 255), outline=(226, 218, 208, 255), width=2)

    # Inner photo window
    px0, py0, px1, py1 = pad + 26, pad + 28, w - pad - 26, h - pad - 118
    pw, ph = px1 - px0, py1 - py0
    photo = Image.new("RGB", (pw, ph), (20, 24, 38))
    pd = ImageDraw.Draw(photo)

    yy, xx = np.mgrid[0:ph, 0:pw].astype(np.float32)
    u = xx / max(1, pw - 1)
    v = yy / max(1, ph - 1)

    if art_kind == "sunset":
        # Warm editorial coral/amber gradient + halftone sun + layered indigo mountains
        r = np.clip(248 * (1 - v) + 219 * v, 0, 255)
        g = np.clip(164 * (1 - v) + 74 * v, 0, 255)
        b = np.clip(92 * (1 - v) + 108 * v, 0, 255)
        photo = Image.fromarray(np.dstack([r, g, b]).astype(np.uint8), "RGB")
        pd = ImageDraw.Draw(photo)
        # Vintage sun disc
        pd.ellipse([pw * 0.28, ph * 0.14, pw * 0.72, ph * 0.14 + pw * 0.44], fill=(254, 240, 199))
        # Halftone horizontal scanlines across lower sun
        for sy in range(int(ph * 0.36), int(ph * 0.60), 11):
            pd.rectangle([0, sy, pw, sy + 4], fill=(232, 108, 96))
        # Layered silhouettes
        pd.polygon([(0, ph), (0, ph * 0.68), (pw * 0.34, ph * 0.48), (pw * 0.68, ph * 0.72), (pw, ph * 0.56), (pw, ph)], fill=(45, 36, 68))
        pd.polygon([(0, ph), (0, ph * 0.80), (pw * 0.46, ph * 0.65), (pw * 0.82, ph * 0.82), (pw, ph * 0.74), (pw, ph)], fill=(20, 18, 36))

    elif art_kind == "waves":
        # Cobalt / cyan depth contours & geometric wireframe rings
        r = np.clip(14 * (1 - v) + 29 * v, 0, 255)
        g = np.clip(58 * (1 - v) + 148 * v, 0, 255)
        b = np.clip(122 * (1 - v) + 214 * v, 0, 255)
        photo = Image.fromarray(np.dstack([r, g, b]).astype(np.uint8), "RGB")
        pd = ImageDraw.Draw(photo)
        for i in range(7):
            off = i * 44
            pts = []
            for x in range(0, pw + 12, 12):
                y = int(ph * 0.24 + off + math.sin(x * 0.025 + i * 0.7) * 26)
                pts.append((x, y))
            pd.line(pts, fill=(186, 230, 253) if i % 2 == 0 else (56, 189, 248), width=4)
        pd.ellipse([pw * 0.56, ph * 0.14, pw * 0.86, ph * 0.14 + pw * 0.30], fill=(250, 204, 21))

    elif art_kind == "vinyl":
        # Warm emerald/cream tabletop + spinning vinyl record & tonearm
        r = np.clip(16 * (1 - v) + 6 * v, 0, 255)
        g = np.clip(112 * (1 - v) + 78 * v, 0, 255)
        b = np.clip(96 * (1 - v) + 72 * v, 0, 255)
        photo = Image.fromarray(np.dstack([r, g, b]).astype(np.uint8), "RGB")
        pd = ImageDraw.Draw(photo)
        cx_p, cy_p = pw // 2, ph // 2
        rad = int(min(pw, ph) * 0.40)
        pd.ellipse([cx_p - rad, cy_p - rad, cx_p + rad, cy_p + rad], fill=(17, 17, 20), outline=(52, 52, 60), width=3)
        for gr in range(rad - 18, 48, -14):
            pd.ellipse([cx_p - gr, cy_p - gr, cx_p + gr, cy_p + gr], outline=(42, 44, 52), width=2)
        lbl = int(rad * 0.38)
        pd.ellipse([cx_p - lbl, cy_p - lbl, cx_p + lbl, cy_p + lbl], fill=(245, 158, 11))
        pd.ellipse([cx_p - 10, cy_p - 10, cx_p + 10, cy_p + 10], fill=(252, 247, 244))
        # Tonearm
        pd.line([(pw * 0.84, ph * 0.16), (pw * 0.68, ph * 0.62)], fill=(241, 245, 249), width=6)
        pd.ellipse([pw * 0.79, ph * 0.11, pw * 0.89, ph * 0.21], fill=(226, 232, 240))

    else:
        # Hero prism: editorial indigo/violet + luminous prism triangle + chromatic rays
        r = np.clip(22 * (1 - v) + 67 * v, 0, 255)
        g = np.clip(24 * (1 - v) + 38 * v, 0, 255)
        b = np.clip(58 * (1 - v) + 128 * v, 0, 255)
        photo = Image.fromarray(np.dstack([r, g, b]).astype(np.uint8), "RGB")
        pd = ImageDraw.Draw(photo)
        # Spectrum fan right
        colors = [(244, 63, 94), (251, 146, 60), (250, 204, 21), (52, 211, 153), (56, 189, 248)]
        for idx, col in enumerate(colors):
            y_end = int(ph * (0.34 + idx * 0.085))
            pd.polygon([(pw * 0.54, ph * 0.46), (pw, y_end - 12), (pw, y_end + 12)], fill=col)
        # White incident beam left
        pd.polygon([(0, ph * 0.56), (pw * 0.44, ph * 0.46), (pw * 0.44, ph * 0.49), (0, ph * 0.61)], fill=(248, 250, 252))
        # Glass prism triangle
        tri = [(pw * 0.50, ph * 0.20), (pw * 0.22, ph * 0.76), (pw * 0.78, ph * 0.76)]
        pd.polygon(tri, fill=(30, 41, 82), outline=(224, 242, 254), width=5)

    # Subtle paper vignette/grain on photo
    rng = np.random.default_rng(abs(hash(art_kind)) % 10000)
    arr = np.asarray(photo, dtype=np.float32) + rng.normal(0.0, 3.2, (ph, pw, 3))
    photo = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")
    im.paste(photo, (px0, py0))

    # Crisp inner photo border
    d = ImageDraw.Draw(im)
    d.rectangle([px0, py0, px1, py1], outline=(214, 206, 196, 255), width=2)

    # Small colored tag pill in top-left of photo
    ink_tag = readable_ink(accent_hex, "#FFFFFF")
    d.rounded_rectangle([px0 + 16, py0 + 16, px0 + 132, py0 + 48], radius=16, fill=_hex_rgba(accent_hex, 242))
    f_tag = _pil_font("JetBrainsMono-Regular.ttf", 17)
    d.text((px0 + 74, py0 + 32), tag, font=f_tag, fill=_hex_rgba(ink_tag), anchor="mm")

    # Polaroid caption bar below photo
    f_cap = _pil_font("SpaceGrotesk-Bold.ttf", 26)
    f_sub = _pil_font("JetBrainsMono-Regular.ttf", 15)
    d.text((px0 + 4, py1 + 36), caption, font=f_cap, fill=(24, 24, 27, 255), anchor="lm")
    d.text((px1 - 4, py1 + 36), "CAM3D", font=f_sub, fill=(100, 116, 139, 255), anchor="rm")
    d.line([(px0, py1 + 66), (px1, py1 + 66)], fill=(230, 224, 216, 255), width=2)

    # Semi-translucent washi masking tape across top center
    tape_rgba = _hex_rgba(tape_hex, 196)
    tape_im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    td = ImageDraw.Draw(tape_im)
    td.rectangle([w // 2 - 74, pad - 18, w // 2 + 74, pad + 18], fill=tape_rgba)
    tape_im = tape_im.rotate(-4 if art_kind in ("sunset", "vinyl") else 3, center=(w // 2, pad), resample=Image.Resampling.BICUBIC)
    im.alpha_composite(tape_im)

    im.save(dst)
    return dst


def _make_blueprint_schematic(dst: Path, size: int = 1100) -> Path:
    """Create crisp transparent cyanotype technical drafting schematic overlay (for 90 deg camera roll)."""
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    cx, cy = size // 2, size // 2
    cyan = (56, 189, 248, 225)
    pale = (186, 230, 253, 185)
    dim = (125, 211, 252, 110)

    # Concentric technical compass rings
    for rad, col, wid in [(430, dim, 2), (345, cyan, 3), (255, pale, 2), (165, dim, 2)]:
        d.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], outline=col, width=wid)

    # Degree tick marks around outer 345px ring (every 15 deg, longer at 90 deg cardinals)
    for deg in range(0, 360, 15):
        ang = math.radians(deg)
        r_in = 326 if deg % 90 == 0 else (334 if deg % 45 == 0 else 338)
        r_out = 364 if deg % 90 == 0 else 353
        x0, y0 = cx + math.cos(ang) * r_in, cy + math.sin(ang) * r_in
        x1, y1 = cx + math.cos(ang) * r_out, cy + math.sin(ang) * r_out
        d.line([(x0, y0), (x1, y1)], fill=cyan if deg % 45 == 0 else pale, width=3 if deg % 90 == 0 else 2)

    # Orthogonal crosshairs & corner registration brackets
    d.line([(cx - 490, cy), (cx - 280, cy)], fill=pale, width=2)
    d.line([(cx + 280, cy), (cx + 490, cy)], fill=pale, width=2)
    d.line([(cx, cy - 490), (cx, cy - 280)], fill=pale, width=2)
    d.line([(cx, cy + 280), (cx, cy + 490)], fill=pale, width=2)

    # Outer architectural frame & corner ticks
    m = 90
    d.rectangle([m, m, size - m, size - m], outline=dim, width=2)
    for bx, by, sx, sy in [(m, m, 1, 1), (size - m, m, -1, 1), (m, size - m, 1, -1), (size - m, size - m, -1, -1)]:
        d.line([(bx, by), (bx + sx * 42, by)], fill=cyan, width=4)
        d.line([(bx, by), (bx, by + sy * 42)], fill=cyan, width=4)

    # 90-degree arc indicator in top-right quadrant
    d.arc([cx - 392, cy - 392, cx + 392, cy + 392], start=-90, end=0, fill=(56, 189, 248, 255), width=5)

    # Crisp drafting annotations
    f_mono = _pil_font("JetBrainsMono-Regular.ttf", 22)
    d.text((cx, m + 28), "OVERSCAN 3600 x 3600  //  FOV 45 DEG", font=f_mono, fill=pale, anchor="mm")
    d.text((cx, size - m - 28), "ROLL -90 -> 0 DEG  //  HORIZON LOCK", font=f_mono, fill=cyan, anchor="mm")
    d.text((cx + 398, cy - 26), "0 DEG", font=f_mono, fill=pale, anchor="lm")
    d.text((cx - 398, cy - 26), "-90 DEG", font=f_mono, fill=pale, anchor="rm")

    im.save(dst)
    return dst


def _make_dark_studio_glass_card(dst: Path, w: int = 620, h: int = 740) -> Path:
    """Create a calibrated Dark-Studio Frosted Liquid Glass card with crisp diagonal bevel & rim."""
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    pad = 44
    rx0, ry0, rx1, ry1 = pad, pad, w - pad, h - pad
    cw, ch = rx1 - rx0, ry1 - ry0
    radius = 40

    # Deep calibrated dark-studio elevation shadow
    sh = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle([rx0, ry0 + 18, rx1, ry1 + 22], radius=radius, fill=(2, 6, 16, 165))
    sh = sh.filter(ImageFilter.GaussianBlur(radius=22))
    im.alpha_composite(sh)

    # Rounded mask for glass interior
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle([rx0, ry0, rx1, ry1], radius=radius, fill=255)
    m_arr = np.asarray(mask, dtype=np.float32) / 255.0

    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    u = np.clip((xx - rx0) / max(1, cw), 0.0, 1.0)
    v = np.clip((yy - ry0) / max(1, ch), 0.0, 1.0)

    # Calibrated dark obsidian frosted glass body (never washed out!)
    rng = np.random.default_rng(30)
    frost_noise = rng.normal(0.0, 2.4, (h, w, 1)).astype(np.float32)

    base_r = 19.0 + 14.0 * (1.0 - v) + 12.0 * (1.0 - u)
    base_g = 26.0 + 19.0 * (1.0 - v) + 15.0 * (1.0 - u)
    base_b = 44.0 + 28.0 * (1.0 - v) + 24.0 * (1.0 - u)

    # Crisp diagonal specular highlight band across upper-left to mid-right
    diag_dist = np.abs((u * 1.15 + v * 0.85) - 0.62)
    spec_band = np.clip(1.0 - diag_dist * 6.5, 0.0, 1.0) ** 2.2 * 44.0
    # Secondary subtle sharp bevel streak
    diag_dist2 = np.abs((u * 1.15 + v * 0.85) - 0.72)
    spec_line = np.clip(1.0 - diag_dist2 * 28.0, 0.0, 1.0) * 58.0

    # Top inner milky edge wash
    top_wash = np.exp(-v * 9.0) * 26.0

    rgb = np.dstack([
        np.clip(base_r + spec_band + spec_line + top_wash + frost_noise[..., 0], 0, 255),
        np.clip(base_g + spec_band * 1.08 + spec_line * 1.06 + top_wash * 1.05 + frost_noise[..., 0], 0, 255),
        np.clip(base_b + spec_band * 1.22 + spec_line * 1.15 + top_wash * 1.20 + frost_noise[..., 0], 0, 255),
    ])

    # Luminous Fresnel 1.5px rim stronger at top-left, subtle at bottom-right
    eroded = np.asarray(mask.filter(ImageFilter.MinFilter(5)), dtype=np.float32) / 255.0
    rim = np.clip(m_arr - eroded, 0.0, 1.0)
    rim_weight = 0.35 + 0.65 * np.clip(1.2 - (u * 0.65 + v * 0.65), 0.0, 1.0)
    rgb[..., 0] = np.clip(rgb[..., 0] + rim * rim_weight * 145.0, 0, 255)
    rgb[..., 1] = np.clip(rgb[..., 1] + rim * rim_weight * 185.0, 0, 255)
    rgb[..., 2] = np.clip(rgb[..., 2] + rim * rim_weight * 235.0, 0, 255)

    alpha = np.clip(m_arr * (222.0 + rim * 33.0), 0, 255)
    glass = Image.fromarray(np.dstack([rgb, alpha]).astype(np.uint8), "RGBA")
    im.alpha_composite(glass)

    # Subtle internal horizontal hairline divider
    d = ImageDraw.Draw(im)
    d.line([(rx0 + 44, ry0 + 305), (rx1 - 44, ry0 + 305)], fill=(148, 163, 184, 65), width=2)

    im.save(dst)
    return dst


def _make_diagonal_sheen(dst: Path, w: int = 320, h: int = 620) -> Path:
    """Thin diagonal light sheen sweep for Living Hold on Act 5 glass card."""
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    u = xx / max(1, w - 1)
    v = yy / max(1, h - 1)
    band = np.exp(-((u * 1.4 - v * 0.45 - 0.25) / 0.14) ** 2)
    edge_y = np.maximum(0.0, np.sin(v * math.pi)) ** 0.7
    a = np.clip(band * edge_y * 72.0, 0, 255)
    rgb = np.full((h, w, 3), [210, 232, 255], dtype=np.uint8)
    Image.fromarray(np.dstack([rgb, a.astype(np.uint8)]), "RGBA").save(dst)
    return dst


def generate_assets(assets_dir: Path) -> Dict[str, str]:
    assets_dir.mkdir(parents=True, exist_ok=True)
    files = {
        "studio_glow_1": _make_radial_studio_glow(
            assets_dir / "s01_studio_glow.png", (720, 1280), (41, 121, 255), (11, 15, 25), peak_alpha=0.34, center_y_frac=0.46
        ),
        "pill_glow": _make_radial_studio_glow(
            assets_dir / "s01_pill_glow.png", (520, 240), (56, 189, 248), (11, 15, 25), peak_alpha=0.62, center_y_frac=0.50, radius_x=0.42, radius_y=0.38
        ),
        "cursor": _make_oversized_cursor(assets_dir / "s01_cursor.png", size=260),
        "pol1": _make_polaroid_card(assets_dir / "s02_pol1.png", "sunset", "01 / SUNSET", "SCRAPBOOK", "#E11D48", "#FDE68A"),
        "pol2": _make_polaroid_card(assets_dir / "s02_pol2.png", "waves", "02 / DEPTH", "PARALLAX", "#0284C7", "#BAE6FD"),
        "pol3": _make_polaroid_card(assets_dir / "s02_pol3.png", "vinyl", "03 / FOLEY", "AUDIO $0", "#059669", "#FBCFE8"),
        "pol4": _make_polaroid_card(assets_dir / "s02_pol4.png", "prism", "04 / CAM3D", "HERO RIG", "#4F46E5", "#DDD6FE"),
        "blueprint_rig": _make_blueprint_schematic(assets_dir / "s04_blueprint_rig.png", size=1100),
        "studio_glow_5": _make_radial_studio_glow(
            assets_dir / "s05_studio_glow.png", (720, 1280), (56, 189, 248), (11, 15, 25), peak_alpha=0.28, center_y_frac=0.42
        ),
        "glass_card": _make_dark_studio_glass_card(assets_dir / "s05_glass_card.png", w=620, h=740),
        "glass_sheen": _make_diagonal_sheen(assets_dir / "s05_glass_sheen.png", w=320, h=620),
    }
    return {k: f"assets/{p.name}" for k, p in files.items()}


# ---------------------------------------------------------------------------
# .kine DSL Generator (KINE Engine v10.3.2)
# ---------------------------------------------------------------------------

def build_kine_dsl(assets: Dict[str, str]) -> Tuple[str, Dict[str, object]]:
    f_display = _font_path("SpaceGrotesk-Bold.ttf", "sans-bold")
    f_sans_bold = _font_path("Inter-Bold.otf", "sans-bold")
    f_sans_reg = _font_path("Inter-Regular.otf", "sans")
    f_mono = _font_path("JetBrainsMono-Regular.ttf", "mono-bold")
    f_arimo_bold = _font_path("Arimo-Bold.ttf", "sans-bold")

    # WCAG readable_ink verification for every pill surface
    pill_s1_bg = "#2997FF"
    pill_s1_ink = readable_ink(pill_s1_bg, "#0B0F19", min_ratio=4.5)

    p5_1_bg = "#1D4ED8"
    p5_1_ink = readable_ink(p5_1_bg, "#FFFFFF", min_ratio=4.5)

    p5_2_bg = "#0F766E"
    p5_2_ink = readable_ink(p5_2_bg, "#FFFFFF", min_ratio=4.5)

    p5_3_bg = "#38BDF8"
    p5_3_ink = readable_ink(p5_3_bg, "#0B0F19", min_ratio=4.5)

    wcag_audit = {
        "act1_cta_pill": {"bg": pill_s1_bg, "ink": pill_s1_ink, "ratio": round(contrast_ratio(pill_s1_bg, pill_s1_ink), 2)},
        "act5_pill_1": {"bg": p5_1_bg, "ink": p5_1_ink, "ratio": round(contrast_ratio(p5_1_bg, p5_1_ink), 2)},
        "act5_pill_2": {"bg": p5_2_bg, "ink": p5_2_ink, "ratio": round(contrast_ratio(p5_2_bg, p5_2_ink), 2)},
        "act5_pill_3": {"bg": p5_3_bg, "ink": p5_3_ink, "ratio": round(contrast_ratio(p5_3_bg, p5_3_ink), 2)},
    }

    dsl = f"""; Motion Studio v3.0 — 15.0s Showcase Reel (KINE Engine v10.3.2)
; 720x1280 (9:16) @ 30fps = 450 frames | 5 Acts x 3.0s | 4 Vector-Law Seams
!canvas 720x1280@30 dur=15.0s bg=#0B0F19

; Calibrated curves (safe across v10.3.x)
~ease_out_expo bezier(0.16, 1.0, 0.30, 1.0)
~swiss_cut     bezier(0.77, 0.0, 0.175, 1.0)
~heavy_out     bezier(0.19, 1.0, 0.22, 1.0)
~balanced_flow bezier(0.45, 0.0, 0.30, 1.0)
~silky_out     bezier(0.22, 0.0, 0.12, 1.0)
~soft_exit     bezier(0.68, 0.0, 0.42, 1.0)
~cont_drift    bezier(0.35, 0.05, 0.35, 0.95)
~app_switch    bezier(0.32, 0.72, 0.0, 1.0)

; ============================================================================
; ACT 1 (0.00s - 3.00s): Apple Keynote Dark-Studio + Oversized Cursor Ignition
; Seam 1 Exit: Z forward zoom-through (1.0 -> 1.2+, axis z dir +1, blur peak 10px)
; ============================================================================
!scene s01 dur=3.0s at=0.0s bg=#0B0F19
#s01_cam cam3d pos=(0,0,1245) fov=45

; Overscanned 3D dark-studio background (pos.z=-400 prevents any Z-occlusion)
#s01_bg       rect pos=(0,0,-400) box=(3600,3600) fill=#0B0F19
#s01_glow     img  src="{assets['studio_glow_1']}" pos=(0,20,-340) box=(960,1520) fit=cover opacity=0.95
#s01_rule_top rect pos=(0,395,-120) box=(440,2) fill=#1E293B opacity=0.9
#s01_rule_bot rect pos=(0,-395,-120) box=(440,2) fill=#1E293B opacity=0.9

; Eyebrow badge
#s01_badge_bg rect pos=(0,235,-10) box=(285,44) r=22 fill=#111827 stroke=#334155 stroke_w=1.8 opacity=0.0
#s01_badge_tx text txt="KEYNOTE DARK-STUDIO" size=17 font="{f_mono}" pos=(0,235,-6) fill=#7DD3FC opacity=0.0

; Crisp hero typography
#s01_h1 text txt="MOTION" size=82 font="{f_display}" pos=(0,120,0) fill=#F8FAFC opacity=0.0
#s01_h2 text txt="STUDIO" size=82 font="{f_display}" pos=(0,34,0) fill=#F8FAFC opacity=0.0
#s01_h3 text txt="v3.0" size=58 font="{f_display}" pos=(0,-48,6) fill=#38BDF8 opacity=0.0
#s01_sub text txt="CRAFT · CAM3D · FOLEY · SEAMS" size=18 font="{f_mono}" pos=(0,-108,0) fill=#94A3B8 opacity=0.0

; Glowing ignition pill button + halo + click ripple
#s01_pill_halo img  src="{assets['pill_glow']}" pos=(0,-212,-14) box=(420,190) fit=contain opacity=0.0
#s01_pill      rect pos=(0,-212,4) box=(304,84) r=42 fill={pill_s1_bg} stroke=#BAE6FD stroke_w=2.0 opacity=0.0
#s01_pill_txt  text txt="IGNITE REEL" size=24 font="{f_sans_bold}" pos=(0,-212,8) fill={pill_s1_ink} opacity=0.0
#s01_ripple    circle pos=(92,-220,12) r=48 fill=#00000000 stroke=#7DD3FC stroke_w=4.0 scale=0.20 opacity=0.0

; Oversized vector cursor (tip-anchored at image center; physical entry from off-screen below!)
#s01_cursor img src="{assets['cursor']}" pos=(175,-660,36) box=(186,186) fit=contain scale=1.0 opacity=1.0

; Wrapper-level focus-snap & peak 10px blur on text zoom-through exit
#s01_blur fx.blur sigma=8.0

; Act 1 Choreography Tracks (Global timeline seconds)
> #s01_blur sigma [0.00s..0.46s] 8.0 -> 0.0 ~ease_out_expo
> #s01_blur sigma [2.58s..3.00s] 0.0 -> 10.0 ~soft_exit

; Continuous Living Hold camera breathe -> Z forward zoom-through (1.0 -> ~1.25x)
> #s01_cam pos.z [0.00s..2.38s] 1280 -> 1150 ~cont_drift
> #s01_cam pos.z [2.38s..3.00s] 1150 -> 920 ~soft_exit

; Staggered kinetic hero reveal
> #s01_badge_bg opacity [0.08s..0.40s] 0.0 -> 1.0 ~ease_out_expo
> #s01_badge_tx opacity [0.08s..0.40s] 0.0 -> 1.0 ~ease_out_expo
> #s01_h1 pos.y [0.06s..0.56s] 72 -> 126 ~ease_out_expo
> #s01_h1 opacity [0.06s..0.34s] 0.0 -> 1.0 ~ease_out_expo
> #s01_h2 pos.y [0.16s..0.66s] -16 -> 36 ~ease_out_expo
> #s01_h2 opacity [0.16s..0.44s] 0.0 -> 1.0 ~ease_out_expo
> #s01_h3 pos.y [0.28s..0.78s] -92 -> -46 ~ease_out_expo
> #s01_h3 opacity [0.28s..0.54s] 0.0 -> 1.0 ~ease_out_expo
> #s01_sub opacity [0.42s..0.82s] 0.0 -> 1.0 ~ease_out_expo

; Pill entrance + subtle breathing glow
> #s01_pill pos.y [0.46s..0.96s] -262 -> -212 ~ease_out_expo
> #s01_pill_txt pos.y [0.46s..0.96s] -262 -> -212 ~ease_out_expo
> #s01_pill opacity [0.46s..0.78s] 0.0 -> 1.0 ~ease_out_expo
> #s01_pill_txt opacity [0.46s..0.78s] 0.0 -> 1.0 ~ease_out_expo
> #s01_pill_halo opacity [0.55s..1.40s] 0.0 -> 0.55 ~silky_out
> #s01_pill_halo opacity [1.98s..2.18s] 0.55 -> 0.95 ~ease_out_expo

; Oversized cursor physical glide from off-screen below -> pill click (1:2 tap!)
> #s01_cursor pos.x [0.85s..1.84s] 175 -> 92 ~silky_out
> #s01_cursor pos.y [0.85s..1.84s] -660 -> -220 ~ease_out_expo
; Press down 0.10s (1.0 -> 0.84)
> #s01_cursor scale [1.92s..2.02s] 1.0 -> 0.84 ~ease_out_expo
> #s01_pill   scale [1.92s..2.02s] 1.0 -> 0.90 ~ease_out_expo
> #s01_pill_txt scale [1.92s..2.02s] 1.0 -> 0.90 ~ease_out_expo
; Release up 0.22s (0.84 -> 1.0) + ripple burst
> #s01_cursor scale [2.02s..2.24s] 0.84 -> 1.0 ~silky_out
> #s01_pill   scale [2.02s..2.26s] 0.90 -> 1.02 ~silky_out
> #s01_pill_txt scale [2.02s..2.26s] 0.90 -> 1.02 ~silky_out
> #s01_ripple scale [2.00s..2.46s] 0.20 -> 3.0 ~ease_out_expo
> #s01_ripple opacity [2.00s..2.08s] 0.0 -> 0.85 ~linear
> #s01_ripple opacity [2.08s..2.46s] 0.85 -> 0.0 ~silky_out

; ============================================================================
; ACT 2 (3.00s - 6.00s): Editorial Scrapbook 3D Polaroid Room (cam3d)
; Seam 1 Entry: Z forward zoom-through (0.75 -> 1.0, axis z dir +1)
; Seam 2 Exit:  Left sweep (The Current, axis x dir -1)
; ============================================================================
!scene s02 dur=3.0s at=3.0s bg=#FCF7F4
#s02_cam cam3d pos=(38,-22,1500) fov=45 roll=-7.0

; World-space 3D cream graph paper at Z=-400 (ZERO occlusion of Z=-180..+40 Polaroids!)
#s02_bg   rect pos=(0,0,-400) box=(3600,3600) fill=#FCF7F4
#s02_grid grid pos=(0,0,-390) box=(3600,3600) step=54 stroke_w=1.2 fill=#E4D9CE opacity=0.80

; 4 colorful editorial Polaroid cards organically scattered across Z=-180..+40
#s02_pol1 img src="{assets['pol1']}" pos=(-150,235,-180) box=(285,336) fit=contain rot=-14 scale=0.84 opacity=0.0
#s02_pol2 img src="{assets['pol2']}" pos=(155,175,-100)  box=(276,325) fit=contain rot=12  scale=0.84 opacity=0.0
#s02_pol3 img src="{assets['pol3']}" pos=(-135,-180,-30) box=(276,325) fit=contain rot=-10 scale=0.84 opacity=0.0
#s02_pol4 img src="{assets['pol4']}" pos=(32,-20,40)     box=(310,366) fit=contain rot=8   scale=0.92 opacity=1.0

; Clean top editorial title bar (Z=+70, clears all Polaroids cleanly)
#s02_hdr_bg  rect pos=(0,408,70) box=(360,52) r=26 fill=#141414 opacity=0.92
#s02_hdr_txt text txt="EDITORIAL 3D ROOM" size=20 font="{f_mono}" pos=(0,408,74) fill=#FCF7F4 opacity=1.0

#s02_blur fx.blur sigma=10.0

; Act 2 Choreography
> #s02_blur sigma [3.00s..3.36s] 10.0 -> 0.0 ~ease_out_expo
> #s02_blur sigma [5.72s..6.00s] 0.0 -> 12.0 ~soft_exit

; Seam 1 Z forward entry (cam3d 1500 -> 880 = spotlight dolly IN onto hero pol4!)
> #s02_cam pos.z [3.00s..3.62s] 1500 -> 880 ~ease_out_expo
; Balanced-flow pullback revealing all 4 scattered 3D Polaroids + Horizon Lock (roll -7 -> 0)
> #s02_cam pos.z [3.62s..5.68s] 880 -> 1280 ~balanced_flow
> #s02_cam pos.x [3.62s..5.65s] 38 -> -10 ~balanced_flow
> #s02_cam pos.y [3.62s..5.65s] -22 -> 18 ~balanced_flow
> #s02_cam roll  [3.50s..4.75s] -7.0 -> 0.0 ~silky_out
; Seam 2 Left Sweep Exit (tight mid-motion whip right at t_cut=6.0s — ZERO blank frames!)
> #s02_cam pos.x [5.68s..6.00s] -10 -> 340 ~soft_exit

; Staggered Polaroid ink_stamp drops + Living Hold phase-shifted micro-motion
> #s02_pol1 opacity [3.18s..3.36s] 0.0 -> 1.0 ~ease_out_expo
> #s02_pol1 scale   [3.18s..3.60s] 1.16 -> 1.0 ~ease_out_expo
> #s02_pol1 pos.y   [3.60s..5.68s] 235 -> 260 ~cont_drift
> #s02_pol1 rot     [3.60s..5.68s] -14 -> -10.5 ~cont_drift

> #s02_pol2 opacity [3.58s..3.76s] 0.0 -> 1.0 ~ease_out_expo
> #s02_pol2 scale   [3.58s..4.00s] 1.16 -> 1.0 ~ease_out_expo
> #s02_pol2 pos.y   [4.00s..5.68s] 175 -> 150 ~cont_drift
> #s02_pol2 rot     [4.00s..5.68s] 12 -> 15.5 ~cont_drift

> #s02_pol3 opacity [3.98s..4.16s] 0.0 -> 1.0 ~ease_out_expo
> #s02_pol3 scale   [3.98s..4.40s] 1.16 -> 1.0 ~ease_out_expo
> #s02_pol3 pos.y   [4.40s..5.68s] -180 -> -155 ~cont_drift
> #s02_pol3 rot     [4.40s..5.68s] -10 -> -6.5 ~cont_drift

> #s02_pol4 scale   [3.00s..3.52s] 0.92 -> 1.02 ~ease_out_expo
> #s02_pol4 scale   [3.52s..4.55s] 1.02 -> 0.96 ~balanced_flow
> #s02_pol4 pos.y   [4.35s..5.68s] -20 -> 2 ~cont_drift
> #s02_pol4 rot     [4.35s..5.68s] 8 -> 4.5 ~cont_drift

; ============================================================================
; ACT 3 (6.00s - 9.00s): Swiss International Kinetic Type & 0.30s Beat Cycling
; Seam 2 Entry: Left sweep (The Current, axis x dir -1, fast-start ~ease_out_expo)
; Seam 3 Exit:  Left sweep (The Current, axis x dir -1, ~soft_exit)
; ============================================================================
!scene s03 dur=3.0s at=6.0s bg=#F4F3EE
#s03_cam cam2d pos=(-340,0) zoom=1.0

; Strict Swiss archival paper + architectural grid rules (zero shadow, vertical rule clears cycling band!)
#s03_bg      rect pos=(0,0) box=(3600,3600) fill=#F4F3EE z=-10
#s03_rv_top  rect pos=(-186,415) box=(2.0,170) fill=#1A1A1A z=1
#s03_rv_mid  rect pos=(-186,118) box=(2.0,426) fill=#1A1A1A z=1
#s03_rh1     rect pos=(0,330)  box=(564,2.0)  fill=#1A1A1A z=1
#s03_rh2     rect pos=(0,-95)  box=(564,2.0)  fill=#1A1A1A z=1
#s03_rh3     rect pos=(0,-315) box=(564,2.0)  fill=#1A1A1A z=1

; Top Swiss red index square + metadata header
#s03_idx_sq rect pos=(-222,386) box=(58,58) fill=#E10600 z=3
#s03_idx_tx text txt="03" size=28 font="{f_display}" pos=(-222,386) fill=#FFFFFF z=4
#s03_meta_1 text txt="SWISS INTERNATIONAL" size=20 font="{f_mono}" pos=(32,398) fill=#111111 z=4
#s03_meta_2 text txt="THE CURRENT  //  LEFT" size=16 font="{f_mono}" pos=(32,368) fill=#E10600 z=4

; Kinetic headline push (upper Swiss grid band)
#s03_k1 text txt="PRECISION" size=64 font="{f_display}" pos=(18,195) fill=#111111 z=5
#s03_k2 text txt="IN EVERY"  size=64 font="{f_display}" pos=(18,118) fill=#E10600 z=5 opacity=0.0
#s03_k3 text txt="FRAME."    size=64 font="{f_display}" pos=(18,40)  fill=#111111 z=5 opacity=0.0
#s03_red_bar rect pos=(-222,120) box=(12,210) fill=#E10600 z=4

; Dedicated clean text-only fast word cycling band (0.30s beats, 100% unobstructed!)
#s03_cy1 text txt="CURVES"    size=76 font="{f_display}"    pos=(0,-206) fill=#111111 z=6 scale=0.88 opacity=0.0
#s03_cy2 text txt="CAM3D"     size=76 font="{f_sans_bold}"  pos=(0,-206) fill=#E10600 z=6 scale=0.88 opacity=0.0
#s03_cy3 text txt="FOLEY"     size=72 font="{f_mono}"       pos=(0,-206) fill=#111111 z=6 scale=0.88 opacity=0.0
#s03_cy4 text txt="SEAMS"     size=76 font="{f_display}"    pos=(0,-206) fill=#E10600 z=6 scale=0.88 opacity=0.0
#s03_cy5 text txt="12 STYLES" size=66 font="{f_arimo_bold}" pos=(0,-206) fill=#111111 z=6 scale=0.88 opacity=0.0

; Beat progress rule along bottom divider (Living Hold)
#s03_prog rect pos=(-240,-315) box=(10,8) fill=#E10600 z=5
#s03_foot text txt="0.30s BEAT CYCLING  //  STRICT GRID" size=15 font="{f_mono}" pos=(0,-372) fill=#475569 z=4

#s03_blur fx.blur sigma=10.0 z=20

; Act 3 Choreography
> #s03_blur sigma [6.00s..6.26s] 10.0 -> 0.0 ~ease_out_expo
> #s03_blur sigma [8.74s..9.00s] 0.0 -> 10.0 ~soft_exit

; Seam 2 entry (fast-start decelerating sweep LEFT into frame — zero blank!) & Seam 3 exit (tight whip LEFT!)
> #s03_cam pos.x [6.00s..6.36s] -340 -> 0 ~ease_out_expo
> #s03_cam zoom  [6.36s..8.68s] 1.00 -> 1.06 ~cont_drift
> #s03_cam pos.x [8.70s..9.00s] 0 -> 340 ~soft_exit

; Kinetic push reveal (~swiss_cut decisive motion)
> #s03_k1 pos.y   [6.35s..6.65s] 195 -> 212 ~swiss_cut
> #s03_k2 opacity [6.28s..6.42s] 0.0 -> 1.0 ~ease_out_expo
> #s03_k2 pos.x   [6.28s..6.62s] 140 -> 18 ~swiss_cut
> #s03_k3 opacity [6.48s..6.62s] 0.0 -> 1.0 ~ease_out_expo
> #s03_k3 pos.x   [6.48s..6.84s] 140 -> 18 ~swiss_cut
> #s03_red_bar scale.y [6.20s..6.75s] 0.05 -> 1.0 ~swiss_cut

; Clean 0.30s text-only beat cycling (zero overlap between beats!)
; Beat 1: CURVES [7.10..7.40]
> #s03_cy1 opacity [7.09s..7.11s] 0.0 -> 1.0 ~linear
> #s03_cy1 scale   [7.10s..7.22s] 0.88 -> 1.0 ~ease_out_expo
> #s03_cy1 opacity [7.38s..7.40s] 1.0 -> 0.0 ~linear
; Beat 2: CAM3D [7.40..7.70]
> #s03_cy2 opacity [7.39s..7.41s] 0.0 -> 1.0 ~linear
> #s03_cy2 scale   [7.40s..7.52s] 0.88 -> 1.0 ~ease_out_expo
> #s03_cy2 opacity [7.68s..7.70s] 1.0 -> 0.0 ~linear
; Beat 3: FOLEY [7.70..8.00]
> #s03_cy3 opacity [7.69s..7.71s] 0.0 -> 1.0 ~linear
> #s03_cy3 scale   [7.70s..7.82s] 0.88 -> 1.0 ~ease_out_expo
> #s03_cy3 opacity [7.98s..8.00s] 1.0 -> 0.0 ~linear
; Beat 4: SEAMS [8.00..8.30]
> #s03_cy4 opacity [7.99s..8.01s] 0.0 -> 1.0 ~linear
> #s03_cy4 scale   [8.00s..8.12s] 0.88 -> 1.0 ~ease_out_expo
> #s03_cy4 opacity [8.28s..8.30s] 1.0 -> 0.0 ~linear
; Beat 5: 12 STYLES [8.30..8.98]
> #s03_cy5 opacity [8.29s..8.31s] 0.0 -> 1.0 ~linear
> #s03_cy5 scale   [8.30s..8.44s] 0.88 -> 1.0 ~ease_out_expo

; Bottom red progress bar sweeps smoothly across beats
> #s03_prog pos.x [7.10s..8.58s] -240 -> 0 ~linear
> #s03_prog box.w [7.10s..8.58s] 20 -> 500 ~linear

; ============================================================================
; ACT 4 (9.00s - 12.00s): Blueprint Technical 90-Degree Camera Roll
; Overscan box=(3600,3600) -> ZERO corner leakage across full 90 deg roll!
; Seam 3 Entry: Left sweep (axis x dir -1) + REAL 90 deg cam3d roll (-90 -> 0)
; Seam 4 Exit:  Inverse Z pullback (1.0 -> 0.8, axis z dir -1)
; ============================================================================
!scene s04 dur=3.0s at=9.0s bg=#0A2342
#s04_cam cam3d pos=(-240,0,1240) fov=45 roll=-90.0

; Full 3600x3600 cyanotype drafting ground + major/minor blueprint grid
#s04_bg         rect pos=(0,0,-400) box=(3600,3600) fill=#0A2342
#s04_grid_minor grid pos=(0,0,-395) box=(3600,3600) step=36  stroke_w=0.9 fill=#143966 opacity=0.62
#s04_grid_major grid pos=(0,0,-390) box=(3600,3600) step=144 stroke_w=1.8 fill=#1D4E89 opacity=0.95

; 3D Blueprint schematic rig rotating with the 90 deg camera roll
#s04_rig       img    src="{assets['blueprint_rig']}" pos=(0,0,-30) box=(780,780) fit=contain opacity=0.95
#s04_pulse_rng circle pos=(0,0,15) r=185 fill=#00000000 stroke=#38BDF8 stroke_w=3.2 opacity=0.78

; Crisp blueprint headline & spec block (locks cleanly upright at 0 deg Horizon Lock!)
#s04_eyebrow text txt="ACT 04  //  BLUEPRINT TECHNICAL" size=18 font="{f_mono}" pos=(0,126,30) fill=#7DD3FC
#s04_title1  text txt="90 DEG" size=72 font="{f_display}" pos=(0,46,35) fill=#F0F7FF
#s04_title2  text txt="CAM ROLL" size=72 font="{f_display}" pos=(0,-36,35) fill=#38BDF8
#s04_spec_bg rect pos=(0,-122,26) box=(334,44) r=8 fill=#0D2F59 stroke=#38BDF8 stroke_w=1.6
#s04_spec_tx text txt="ZERO CORNER LEAKAGE" size=18 font="{f_mono}" pos=(0,-122,32) fill=#F0F7FF

#s04_blur fx.blur sigma=10.0

; Act 4 Choreography
; Rack-focus settle (~silky_out) as 90 deg roll lands cleanly onto 0 deg Horizon Lock
> #s04_blur sigma [9.00s..9.72s] 10.0 -> 0.0 ~silky_out
> #s04_blur sigma [11.62s..12.00s] 0.0 -> 12.0 ~soft_exit

; Seam 3 Left Sweep Entry + TRUE 90-degree cam3d roll (-90 -> 0 deg via `roll` property!)
> #s04_cam pos.x [9.00s..9.48s] -240 -> 0 ~ease_out_expo
> #s04_cam roll  [9.02s..10.52s] -90.0 -> 0.0 ~balanced_flow
; Living Hold subtle push-in during upright read -> Seam 4 Inverse Z pullback (scale 1.0 -> ~0.8)
> #s04_cam pos.z [9.00s..11.50s] 1240 -> 1090 ~balanced_flow
> #s04_cam pos.z [11.50s..12.00s] 1090 -> 1465 ~soft_exit

; Living Hold radar ring pulse
> #s04_pulse_rng scale [10.45s..11.52s] 0.94 -> 1.16 ~silky_out
> #s04_pulse_rng opacity [10.45s..11.52s] 0.88 -> 0.28 ~silky_out

; ============================================================================
; ACT 5 (12.00s - 15.00s): Dark-Studio Glass Finale + Seamless Loop Lockup
; Seam 4 Entry: Inverse Z zoom-through (1.25 -> 1.0, axis z dir -1, ~heavy_out)
; Finale: 0.35s clean obsidian breath ending matching Frame 0 (#0B0F19)
; ============================================================================
!scene s05 dur=3.0s at=12.0s bg=#0B0F19
#s05_cam cam3d pos=(0,0,965) fov=45

#s05_bg   rect pos=(0,0,-400) box=(3600,3600) fill=#0B0F19
#s05_glow img  src="{assets['studio_glow_5']}" pos=(0,25,-340) box=(960,1520) fit=cover opacity=0.95

; Dark-Studio Frosted Liquid Glass Hero Card + Living Hold sheen sweep
#s05_card  img src="{assets['glass_card']}"  pos=(0,18,0) box=(492,588) fit=contain opacity=1.0
#s05_sheen img src="{assets['glass_sheen']}" pos=(-210,18,6) box=(240,480) fit=contain opacity=0.0

; Crisp high-contrast finale typography over glass
#s05_eyebrow text txt="MOTION STUDIO SUITE" size=18 font="{f_mono}" pos=(0,205,14) fill=#7DD3FC
#s05_title   text txt="v3.0 READY" size=64 font="{f_display}" pos=(0,126,18) fill=#F8FAFC
#s05_sub     text txt="ANALYZE · CRAFT · RENDER" size=18 font="{f_sans_reg}" pos=(0,62,14) fill=#CBD5E1

; 3 WCAG readable_ink()-verified feature pills
#s05_p1_bg rect pos=(0,-28,12)  box=(330,62) r=31 fill={p5_1_bg} opacity=0.0
#s05_p1_tx text txt="6 PILLARS" size=24 font="{f_sans_bold}" pos=(0,-28,18) fill={p5_1_ink} opacity=0.0

#s05_p2_bg rect pos=(0,-106,12) box=(330,62) r=31 fill={p5_2_bg} opacity=0.0
#s05_p2_tx text txt="120 PRESETS" size=24 font="{f_sans_bold}" pos=(0,-106,18) fill={p5_2_ink} opacity=0.0

#s05_p3_bg rect pos=(0,-184,12) box=(330,62) r=31 fill={p5_3_bg} opacity=0.0
#s05_p3_tx text txt="KINE v10.3.2" size=24 font="{f_sans_bold}" pos=(0,-184,18) fill={p5_3_ink} opacity=0.0

#s05_loop_tx text txt="SEAMLESS LOOP  //  CPU-SIMD" size=16 font="{f_mono}" pos=(0,-365,10) fill=#64748B opacity=0.0

; 0.35s Clean Breath Seamless Loop Veil (exact match to Frame 0 bg=#0B0F19)
#s05_breath rect pos=(0,0) box=(3600,3600) fill=#0B0F19 fixed=true z=100 opacity=0.0

#s05_blur fx.blur sigma=12.0

; Act 5 Choreography
> #s05_blur sigma [12.00s..12.44s] 12.0 -> 0.0 ~heavy_out

; Inverse Z Zoom-Through arrival (1.25x -> 1.0x via cam3d 965 -> 1215 on ~heavy_out) + Living Hold breathe
> #s05_cam pos.z [12.00s..12.66s] 965 -> 1215 ~heavy_out
> #s05_cam pos.z [12.66s..14.65s] 1215 -> 1140 ~cont_drift

; Staggered WCAG pill reveals
> #s05_p1_bg opacity [12.34s..12.62s] 0.0 -> 1.0 ~ease_out_expo
> #s05_p1_tx opacity [12.34s..12.62s] 0.0 -> 1.0 ~ease_out_expo
> #s05_p1_bg pos.y   [12.34s..12.66s] -52 -> -28 ~ease_out_expo
> #s05_p1_tx pos.y   [12.34s..12.66s] -52 -> -28 ~ease_out_expo

> #s05_p2_bg opacity [12.46s..12.74s] 0.0 -> 1.0 ~ease_out_expo
> #s05_p2_tx opacity [12.46s..12.74s] 0.0 -> 1.0 ~ease_out_expo
> #s05_p2_bg pos.y   [12.46s..12.78s] -130 -> -106 ~ease_out_expo
> #s05_p2_tx pos.y   [12.46s..12.78s] -130 -> -106 ~ease_out_expo

> #s05_p3_bg opacity [12.58s..12.86s] 0.0 -> 1.0 ~ease_out_expo
> #s05_p3_tx opacity [12.58s..12.86s] 0.0 -> 1.0 ~ease_out_expo
> #s05_p3_bg pos.y   [12.58s..12.90s] -208 -> -184 ~ease_out_expo
> #s05_p3_tx pos.y   [12.58s..12.90s] -208 -> -184 ~ease_out_expo

> #s05_loop_tx opacity [12.80s..13.20s] 0.0 -> 1.0 ~silky_out

; Living Hold specular light sweep across glass card
> #s05_sheen pos.x   [12.85s..14.45s] -210 -> 210 ~balanced_flow
> #s05_sheen opacity [12.85s..13.35s] 0.0 -> 0.55 ~silky_out
> #s05_sheen opacity [13.90s..14.50s] 0.55 -> 0.0 ~silky_out

; 0.35s clean breath fade into exact Frame 0 obsidian (#0B0F19)
> #s05_breath opacity [14.65s..15.00s] 0.0 -> 0.94 ~silky_out
"""
    return dsl, wcag_audit


# ---------------------------------------------------------------------------
# $0 Procedural Sound Design (Keynote BGM + Event-Driven Foley SFX)
# ---------------------------------------------------------------------------

FOLEY_EVENTS: List[Tuple[float, str, float, int]] = [
    # (time_sec, sfx_kind, gain, seed)
    (0.08, "glass_contact", 0.26, 11),
    (2.02, "click", 0.80, 12),          # Act 1 oversized cursor tap apex
    (2.08, "pop", 0.42, 13),            # Pill ripple ignition
    (2.74, "whoosh", 0.58, 14),         # Seam 1 Z zoom-through
    (3.22, "ink_stamp", 0.58, 21),      # Act 2 Polaroid 1 drop
    (3.62, "ink_stamp", 0.56, 22),      # Polaroid 2 drop
    (4.02, "ink_stamp", 0.58, 23),      # Polaroid 3 drop
    (4.42, "ink_stamp", 0.62, 24),      # Hero Polaroid 4 spotlight settle
    (5.76, "paper_feed", 0.66, 25),     # Seam 2 sweep LEFT into Swiss
    (7.10, "tick", 0.64, 31),           # Act 3 CURVES
    (7.40, "tick", 0.64, 32),           # CAM3D
    (7.70, "paper_feed", 0.56, 33),     # FOLEY
    (8.00, "tick", 0.64, 34),           # SEAMS
    (8.30, "ink_stamp", 0.66, 35),      # 12 STYLES
    (8.76, "whoosh", 0.62, 36),         # Seam 3 sweep LEFT into Blueprint
    (9.18, "whoosh", 0.50, 41),         # Act 4 90 deg roll sweep
    (10.42, "hinge_latch", 0.74, 42),   # 90 deg roll locks onto 0 deg Horizon Lock
    (11.76, "air_valve", 0.58, 43),     # Seam 4 Inverse Z pullback
    (12.22, "chime", 0.66, 51),         # Act 5 Dark-Studio Glass arrival
    (12.54, "glass_contact", 0.42, 52), # WCAG pills settle
]


def build_audio_master(out_wav: Path, duration_sec: float = 15.0) -> Path:
    n_total = int(round(duration_sec * SR))
    bgm = synth_bgm(duration_sec, mood="keynote", bpm=116.0, seed=42)
    mix = np.zeros(n_total, dtype=np.float64)
    mix[: min(len(bgm), n_total)] = bgm[: min(len(bgm), n_total)] * 0.46

    # Gentle 0.18s fade-in at start so loop wrap never clicks
    fi = int(round(0.18 * SR))
    mix[:fi] *= np.linspace(0.0, 1.0, fi)

    for t_sec, kind, gain, seed in FOLEY_EVENTS:
        sfx = synth_sfx(kind, seed=seed)
        idx = int(round(t_sec * SR))
        if 0 <= idx < n_total:
            end = min(n_total, idx + len(sfx))
            mix[idx:end] += sfx[: end - idx] * gain

    peak = float(np.abs(mix).max()) if len(mix) else 0.0
    if peak > 0.92:
        mix *= 0.92 / peak
    return write_wav_mono(out_wav, mix, sr=SR)


# ---------------------------------------------------------------------------
# Dual-Mode Visual QA Contact Sheet (16 Scene Frames + 12 Seam Peak Frames)
# ---------------------------------------------------------------------------

def build_qa_contact_sheet(mp4_path: Path, out_jpg: Path) -> Path:
    """Build a crisp labeled 24-frame QA sheet covering all 5 acts + Transition-Peak (t_cut +/- 0.15s)."""
    # 16 evenly representative scene beats + 8 exact transition-peak checks (24 tiles = 6 cols x 4 rows)
    timestamps: List[Tuple[str, float]] = [
        # Row 1: Act 1 + Seam 1 Peak
        ("A1 0.50s", 0.50),
        ("A1 1.50s Cursor", 1.50),
        ("A1 2.02s TAP", 2.02),
        ("S1 2.85s (-0.15)", 2.85),
        ("S1 3.00s CUT", 3.00),
        ("S1 3.15s (+0.15)", 3.15),
        # Row 2: Act 2 + Seam 2 Peak
        ("A2 3.80s Dolly", 3.80),
        ("A2 4.65s 3D Room", 4.65),
        ("A2 5.35s Hold", 5.35),
        ("S2 5.85s (-0.15)", 5.85),
        ("S2 6.00s CUT", 6.00),
        ("S2 6.15s (+0.15)", 6.15),
        # Row 3: Act 3 + Seam 3 Peak
        ("A3 6.75s Swiss", 6.75),
        ("A3 7.45s CAM3D", 7.45),
        ("A3 8.40s 12STY", 8.40),
        ("S3 8.85s (-0.15)", 8.85),
        ("S3 9.00s CUT", 9.00),
        ("S3 9.15s (+0.15)", 9.15),
        # Row 4: Act 4 Roll + Seam 4 Peak + Act 5 Finale
        ("A4 9.55s -45deg", 9.55),
        ("A4 10.90s Lock0", 10.90),
        ("S4 11.85s (-0.15)", 11.85),
        ("S4 12.15s (+0.15)", 12.15),
        ("A5 13.60s Glass", 13.60),
        ("A5 14.90s Breath", 14.90),
    ]

    tile_w, tile_h = 216, 384
    label_h = 30
    cols, rows = 6, 4
    pad = 8
    header_h = 44
    sheet_w = cols * tile_w + (cols + 1) * pad
    sheet_h = header_h + rows * (tile_h + label_h) + (rows + 1) * pad

    sheet = Image.new("RGB", (sheet_w, sheet_h), (12, 15, 22))
    draw = ImageDraw.Draw(sheet)
    f_hdr = _pil_font("SpaceGrotesk-Bold.ttf", 20)
    f_lbl = _pil_font("JetBrainsMono-Regular.ttf", 14)
    draw.text(
        (pad, 12),
        "MOTION STUDIO v3.0 SHOWCASE (15.0s) — 16 SCENE + TRANSITION-PEAK (t_cut +/- 0.15s) QA SHEET",
        font=f_hdr,
        fill=(241, 245, 249),
    )

    tmp_dir = out_jpg.parent / "_qa_frames_tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    try:
        for idx, (lbl, t_sec) in enumerate(timestamps):
            frame_png = tmp_dir / f"f_{idx:02d}.png"
            subprocess.run(
                [
                    "ffmpeg", "-y", "-v", "error",
                    "-ss", f"{t_sec:.3f}",
                    "-i", str(mp4_path),
                    "-frames:v", "1",
                    str(frame_png),
                ],
                check=True,
            )
            with Image.open(frame_png) as im:
                thumb = im.convert("RGB").resize((tile_w, tile_h), Image.Resampling.LANCZOS)
            r = idx // cols
            c = idx % cols
            x0 = pad + c * (tile_w + pad)
            y0 = header_h + pad + r * (tile_h + label_h + pad)
            is_seam = lbl.startswith("S")
            bar_col = (30, 58, 138) if is_seam else (24, 30, 44)
            draw.rectangle([x0, y0, x0 + tile_w, y0 + label_h], fill=bar_col)
            draw.text((x0 + 6, y0 + 7), lbl, font=f_lbl, fill=(224, 242, 254) if is_seam else (226, 232, 240))
            sheet.paste(thumb, (x0, y0 + label_h))
            draw.rectangle([x0, y0, x0 + tile_w - 1, y0 + label_h + tile_h - 1], outline=(51, 65, 85), width=1)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_jpg, quality=92)
    return out_jpg


# ---------------------------------------------------------------------------
# Main Build Pipeline
# ---------------------------------------------------------------------------

def main() -> int:
    parser = argparse.ArgumentParser(description="Build & QA the 15.0s Motion Studio v3.0 KINE Showcase Reel")
    parser.add_argument("--out-dir", type=Path, default=Path("/tmp/showcase_15s_out"))
    parser.add_argument("--workers", type=int, default=0, help="KINE render workers (0 = auto CPU cores)")
    args = parser.parse_args()

    out_dir = args.out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    t_start = time.perf_counter()

    # 1. Generate procedural assets
    assets = generate_assets(out_dir / "assets")

    # 2. Write showcase.kine & copy Vector Ledger
    kine_src, wcag_audit = build_kine_dsl(assets)
    kine_path = out_dir / "showcase.kine"
    kine_path.write_text(kine_src, encoding="utf-8")

    ledger_src = SCRIPT_DIR / "ledger.json"
    ledger_dst = out_dir / "ledger.json"
    if ledger_src.is_file():
        shutil.copy2(ledger_src, ledger_dst)

    # 3. Run kine verify (non-fatal diagnostic capture)
    verify_proc = subprocess.run(
        [sys.executable, "-m", "kine", "verify", str(kine_path)],
        capture_output=True,
        text=True,
    )

    # 4. Render silent video via KINE Engine v10.3.2
    silent_mp4 = out_dir / "showcase_silent.mp4"
    t_render_0 = time.perf_counter()
    subprocess.run(
        [
            sys.executable, "-m", "kine", "render",
            str(kine_path),
            "-o", str(silent_mp4),
            "--workers", str(args.workers),
        ],
        check=True,
    )
    render_sec = round(time.perf_counter() - t_render_0, 2)

    # 5. Synthesize $0 BGM + aligned Foley SFX
    audio_wav = build_audio_master(out_dir / "audio_master.wav", duration_sec=15.0)

    # 6. Apply 35mm indie-film finishing pass (NO -shortest, WITH -video_track_timescale 90000)
    final_mp4 = out_dir / "motion_studio_showcase_15s.mp4"
    apply_analog_35mm_finish(
        video_in=silent_mp4,
        audio_in=audio_wav,
        dst=final_mp4,
        fade_sec=0.65,
        noise_strength=4,
    )

    # 7. Build Dark Studio Glass web preview shell with 5 clickable scene pills
    scenes_meta = [
        {"label": "Act 1 · Keynote Click", "t": 0.0},
        {"label": "Act 2 · 3D Polaroid", "t": 3.0},
        {"label": "Act 3 · Swiss Beats", "t": 6.0},
        {"label": "Act 4 · 90° Roll", "t": 9.0},
        {"label": "Act 5 · Glass Finale", "t": 12.0},
    ]
    preview_html = build_mobile_preview_html(
        mp4_path=final_mp4,
        out_html=out_dir / "preview.html",
        title="Motion Studio v3.0 — 15s Showcase Reel",
        subtitle="KINE Engine v10.3.2 · 5 Acts · $0 Foley Audio · 4 Vector-Law Seams",
        scenes=scenes_meta,
        max_h=960,
        crf=24,
    )

    # 8. QA: eval-video --finish, window (2.4..3.6), optical flow-audit, and 24-frame QA sheet
    eval_rep = evaluate_video(final_mp4, include_finish=True)
    (out_dir / "eval_video.json").write_text(json.dumps(eval_rep, indent=2), encoding="utf-8")

    window_rep = inspect_window(
        final_mp4,
        start_sec=2.4,
        end_sec=3.6,
        out_dir=out_dir / "window",
        beats=[2.74, 3.00, 3.22],
    )

    flow_rep = audit_video_flow(final_mp4, block_size=10)
    (out_dir / "flow_audit.json").write_text(json.dumps(flow_rep, indent=2), encoding="utf-8")

    qa_sheet = build_qa_contact_sheet(final_mp4, out_dir / "qa_contact_sheet.jpg")

    # Also verify exact frame count via ffprobe
    ffprobe_proc = subprocess.run(
        [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration,size:stream=codec_type,codec_name,width,height,r_frame_rate,nb_frames,time_base",
            "-of", "json",
            str(final_mp4),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    ffprobe_info = json.loads(ffprobe_proc.stdout)

    summary = {
        "status": "OK",
        "total_pipeline_sec": round(time.perf_counter() - t_start, 2),
        "kine_render_sec": render_sec,
        "kine_verify_rc": verify_proc.returncode,
        "wcag_audit": wcag_audit,
        "outputs": {
            "kine": str(kine_path),
            "ledger": str(ledger_dst),
            "mp4": str(final_mp4),
            "preview_html": str(preview_html),
            "qa_contact_sheet": str(qa_sheet),
            "window_sheet": str(out_dir / "window" / "window_sheet.jpg"),
        },
        "ffprobe": ffprobe_info,
        "eval_video": eval_rep,
        "window_2_4_to_3_6": {
            "frame_count": window_rep.get("frame_count"),
            "mean_diff": window_rep.get("mean_diff"),
            "max_diff": window_rep.get("max_diff"),
            "motion_at_beats": window_rep.get("motion_at_beats"),
        },
        "flow_audit_summary": flow_rep.get("summary", {}),
    }
    (out_dir / "build_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
