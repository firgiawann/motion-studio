#!/usr/bin/env python3
"""Render a sleek 10.0s 16:9 Cinematic Motion Graphics Showcase GIF via KINE Engine v10.3.2.

Demonstrates Motion Studio v3.0 (KINE Y-UP world space, full-bleed cam3d):
- Act 1 (0.0-2.6s): Dark-Studio Obsidian Hero + Rack-Focus + Oversized Cursor Click-Ignition
- Act 2 (2.6-5.4s): Editorial 3D Parallax Glass & Artwork Room (cam3d, Z=-420 graph paper, organic depth)
- Act 3 (5.4-7.8s): Swiss Kinetic Typography Push + Blueprint 90deg Camera Roll (box=(3600,3600))
- Act 4 (7.8-10.0s): Apple Keynote Obsidian Liquid Glass Finale + Seamless Loop Breath
"""
from __future__ import annotations

import argparse
import math
import subprocess
import sys
import tempfile
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter

REPO_ROOT = Path(__file__).resolve().parents[2]


def _make_editorial_art(out_dir: Path) -> dict[str, Path]:
    """Generate crisp procedural editorial artwork & bokeh textures for cam3d cards."""
    out_dir.mkdir(parents=True, exist_ok=True)
    paths: dict[str, Path] = {}

    # 1. Soft dark-studio cyan/indigo/amber rim aura (full-bleed 1280x720, smooth Gaussian blur)
    aura = Image.new("RGBA", (1280, 720), (6, 8, 14, 255))
    d = ImageDraw.Draw(aura)
    d.ellipse([-120, -140, 720, 560], fill=(32, 118, 240, 95))
    d.ellipse([540, 220, 1340, 860], fill=(118, 128, 248, 82))
    d.ellipse([860, -120, 1440, 380], fill=(245, 158, 11, 52))
    aura = aura.filter(ImageFilter.GaussianBlur(radius=96))
    p_aura = out_dir / "studio_aura.png"
    aura.save(p_aura)
    paths["aura"] = p_aura

    # 2. Warm archival graph paper canvas
    paper = Image.new("RGB", (1200, 1200), (246, 241, 234))
    dp = ImageDraw.Draw(paper)
    for x in range(0, 1200, 32):
        dp.line([(x, 0), (x, 1200)], fill=(231, 224, 214), width=1)
    for y in range(0, 1200, 32):
        dp.line([(0, y), (1200, y)], fill=(231, 224, 214), width=1)
    p_paper = out_dir / "graph_paper.png"
    paper.save(p_paper)
    paths["paper"] = p_paper

    # 3. Blueprint cyanotype drafting grid
    bp = Image.new("RGB", (1200, 1200), (10, 31, 61))
    db = ImageDraw.Draw(bp)
    for x in range(0, 1200, 36):
        c = (28, 72, 128) if x % 144 == 0 else (18, 49, 92)
        db.line([(x, 0), (x, 1200)], fill=c, width=1)
    for y in range(0, 1200, 36):
        c = (28, 72, 128) if y % 144 == 0 else (18, 49, 92)
        db.line([(0, y), (1200, y)], fill=c, width=1)
    p_bp = out_dir / "blueprint_grid.png"
    bp.save(p_bp)
    paths["blueprint"] = p_bp

    # 4. Editorial Sunset / Bauhaus Card Art A
    art_a = Image.new("RGB", (320, 220), (18, 24, 38))
    da = ImageDraw.Draw(art_a)
    for i in range(220):
        t = i / 219.0
        r = int(20 + 215 * (t ** 1.3))
        g = int(26 + 98 * t)
        b = int(52 + 44 * (1 - t))
        da.line([(0, i), (320, i)], fill=(r, g, b))
    da.ellipse([96, 42, 224, 170], fill=(252, 211, 77))
    da.polygon([(0, 220), (125, 118), (245, 220)], fill=(15, 23, 42))
    da.polygon([(145, 220), (248, 134), (320, 220)], fill=(30, 41, 59))
    p_a = out_dir / "art_sunset.png"
    art_a.save(p_a)
    paths["art_a"] = p_a

    # 5. Editorial Neon Prism Card Art B
    art_b = Image.new("RGB", (320, 220), (11, 15, 25))
    db2 = ImageDraw.Draw(art_b)
    db2.line([(0, 128), (138, 108)], fill=(248, 250, 252), width=4)
    colors = [(244, 63, 94), (245, 158, 11), (250, 204, 21), (52, 211, 153), (56, 189, 248), (129, 140, 248)]
    for idx, col in enumerate(colors):
        y2 = 66 + idx * 17
        db2.line([(182, 106), (320, y2)], fill=col, width=7)
    db2.polygon([(160, 44), (104, 166), (216, 166)], outline=(248, 250, 252), fill=(22, 29, 46), width=3)
    p_b = out_dir / "art_prism.png"
    art_b.save(p_b)
    paths["art_b"] = p_b

    # 6. Editorial Swiss Halftone Card Art C
    art_c = Image.new("RGB", (320, 220), (244, 243, 238))
    dc = ImageDraw.Draw(art_c)
    dc.rectangle([20, 20, 300, 200], outline=(17, 17, 17), width=3)
    dc.ellipse([185, 36, 275, 126], fill=(225, 6, 0))
    for gx in range(36, 172, 12):
        for gy in range(44, 184, 12):
            rad = 2 + int(2.2 * math.sin((gx + gy) * 0.04))
            if rad > 0:
                dc.ellipse([gx - rad, gy - rad, gx + rad, gy + rad], fill=(20, 20, 24))
    p_c = out_dir / "art_swiss.png"
    art_c.save(p_c)
    paths["art_c"] = p_c

    return paths


def build_kine_dsl(assets: dict[str, Path]) -> str:
    aura = str(assets["aura"]).replace("\\", "/")
    paper = str(assets["paper"]).replace("\\", "/")
    bp = str(assets["blueprint"]).replace("\\", "/")
    art_a = str(assets["art_a"]).replace("\\", "/")
    art_b = str(assets["art_b"]).replace("\\", "/")
    art_c = str(assets["art_c"]).replace("\\", "/")

    # Note: KINE world coordinates are Y-UP (+Y is UP, -Y is DOWN)
    return f"""; Motion Studio v3.0 — 10.0s 16:9 Cinematic Showcase Reel (KINE v10.3.2)
!canvas 640x360@30 dur=10.0s bg=#06080E

; ============================================================================
; ACT 1 (0.0s - 2.6s): Dark-Studio Hero + Rack-Focus + Oversized Cursor Tap
; ============================================================================
!scene s01 dur=2.6s at=0.0s
#s01_cam cam3d pos=(0,0,760) fov=45
#s01_bg  img src="{aura}" pos=(0,0,-400) box=(3600,2200) fit=cover opacity=1.0
#s01_ring1 circle pos=(-260,110,-120) r=140 fill=#00000000 stroke=#38BDF8 stroke_w=1.5 opacity=0.26
#s01_ring2 circle pos=(280,-120,-80) r=165 fill=#00000000 stroke=#818CF8 stroke_w=1.5 opacity=0.22
#s01_eyebrow text txt="MOTION STUDIO SUITE  //  v3.0" size=15 font="mono" pos=(0,108,0) fill=#38BDF8 opacity=0.0
#s01_title1  text txt="CINEMATIC" size=82 font="sans-bold" pos=(0,34,0) fill=#F8FAFC opacity=0.0
#s01_title2  text txt="MOTION GRAPHICS" size=42 font="sans-bold" pos=(0,-32,0) fill=#94A3B8 opacity=0.0
#s01_pill    rect pos=(0,-112,0) box=(236,46) r=23 fill=#162033 stroke=#38BDF8 stroke_w=2 opacity=0.0
#s01_pill_tx text txt="EXPLORE 6 PILLARS" size=15 font="sans-bold" pos=(0,0) fill=#F8FAFC parent=#s01_pill
#s01_cur     poly pts="0,0 0,-36 9,-26 16,-39 22,-36 15,-23 28,-23" pos=(24,-290,20) fill=#FFFFFF stroke=#0A0A0A stroke_w=2 scale=1.2

; Living ambient rings
> #s01_ring1 scale [0.0s..2.6s] 0.92 -> 1.14 ~cont_drift
> #s01_ring2 scale [0.0s..2.6s] 1.10 -> 0.90 ~cont_drift

; Rack-focus hero entrance
> #s01_eyebrow opacity [0.15s..0.55s] 0.0 -> 0.95 ~ease_out_expo
> #s01_title1  opacity [0.20s..0.60s] 0.0 -> 1.0 ~ease_out_expo
> #s01_title1  pos.y   [0.20s..0.80s] 10 -> 34 ~ease_out_expo
> #s01_title2  opacity [0.35s..0.80s] 0.0 -> 1.0 ~ease_out_expo
> #s01_title2  pos.y   [0.35s..0.95s] -52 -> -32 ~ease_out_expo
> #s01_pill    opacity [0.55s..0.95s] 0.0 -> 1.0 ~ease_out_expo
> #s01_pill    scale   [0.55s..0.95s] 0.84 -> 1.0 ~apple_settle

; Oversized cursor physical entry from off-screen below (-Y) + asymmetric 1:2 click tap
> #s01_cur pos.y [0.95s..1.70s] -290 -> -116 ~ease_out_expo
> #s01_cur scale [1.76s..1.86s] 1.20 -> 0.96 ~heavy_in
> #s01_cur scale [1.86s..2.08s] 0.96 -> 1.20 ~ease_out_expo
> #s01_pill scale [1.78s..1.88s] 1.0 -> 0.92 ~heavy_in
> #s01_pill scale [1.88s..2.10s] 0.92 -> 1.04 ~apple_settle

; Seam 1: Z-Forward Zoom-Through exit (cut mid-motion at 2.60s)
> #s01_cam pos.z [0.0s..2.15s] 780 -> 745 ~cont_drift
> #s01_cam pos.z [2.15s..2.65s] 745 -> 360 ~heavy_in
> #s01_title1 fx.gaussianblur.sigma [0.15s..0.60s] 10.0 -> 0.0 ~silky_out
> #s01_title1 fx.gaussianblur.sigma [2.25s..2.60s] 0.0 -> 9.0 ~heavy_in
> #s01_title2 fx.gaussianblur.sigma [2.25s..2.60s] 0.0 -> 9.0 ~heavy_in

; ============================================================================
; ACT 2 (2.6s - 5.4s): Editorial 3D Parallax Room (cam3d, Z=-420 graph paper)
; ============================================================================
!scene s02 dur=2.8s at=2.6s
#s02_cam cam3d pos=(0,0,760) fov=45
#s02_bg  img src="{paper}" pos=(0,0,-420) box=(3600,3600) fit=cover

; 3 scattered 3D editorial cards across Z-depth (Y-UP: image at +18, caption at -74)
#s02_c1  rect pos=(-255,10,-110) box=(236,204) r=12 fill=#FFFFFF stroke=#141414 stroke_w=2.5 rot=8
#s02_i1  img  src="{art_a}" pos=(0,18) box=(212,138) fit=cover parent=#s02_c1
#s02_t1  text txt="01 // CAM3D DEPTH" size=12 font="mono" pos=(0,-74) fill=#141414 parent=#s02_c1

#s02_c2  rect pos=(0,-8,35) box=(264,224) r=12 fill=#FFFFFF stroke=#141414 stroke_w=2.5 rot=-3
#s02_i2  img  src="{art_b}" pos=(0,20) box=(238,152) fit=cover parent=#s02_c2
#s02_t2  text txt="02 // 19 3D PATTERNS" size=12 font="mono" pos=(0,-82) fill=#141414 parent=#s02_c2

#s02_c3  rect pos=(260,16,-70) box=(236,204) r=12 fill=#FFFFFF stroke=#141414 stroke_w=2.5 rot=-9
#s02_i3  img  src="{art_c}" pos=(0,18) box=(212,138) fit=cover parent=#s02_c3
#s02_t3  text txt="03 // 12 STYLE PACKS" size=12 font="mono" pos=(0,-74) fill=#141414 parent=#s02_c3

#s02_tag rect fixed=true z=10 pos=(0,148) box=(252,26) r=13 fill=#141414 opacity=0.92
#s02_ttx text fixed=true z=11 txt="EDITORIAL SCRAPBOOK  //  CAM3D" size=11 font="mono" pos=(0,148) fill=#FCF7F4

; Z-Forward matched entry (growing into focal plane -> smooth pullback)
> #s02_cam pos.z [2.60s..3.25s] 960 -> 590 ~ease_out_expo
> #s02_cam pos.z [3.25s..4.85s] 590 -> 780 ~balanced_flow
> #s02_cam pos.x [2.60s..4.85s] -55 -> 40 ~smooth_bell
; Living Hold organic sway on cards
> #s02_c1 pos.y [2.60s..5.40s] 2 -> 20 ~cont_drift
> #s02_c2 pos.y [2.60s..5.40s] -14 -> 4 ~cont_drift
> #s02_c3 pos.y [2.60s..5.40s] 24 -> 6 ~cont_drift
; Seam 2: Current LEFT whip-pan exit (x: -1)
> #s02_cam pos.x [4.95s..5.45s] 40 -> 760 ~heavy_in

; ============================================================================
; ACT 3 (5.4s - 7.8s): Swiss Kinetic Push + Blueprint 90deg Roll (box=3600)
; ============================================================================
!scene s03 dur=2.4s at=5.4s
#s03_cam cam3d pos=(0,0,760) fov=45 roll=-90
#s03_bg  img src="{bp}" pos=(0,0,-400) box=(3600,3600) fit=cover

#s03_frame rect pos=(0,10,0) box=(480,236) r=16 fill=#0E2D52 stroke=#38BDF8 stroke_w=2.5 opacity=0.94
#s03_bar   rect pos=(-208,10,4) box=(7,168) r=3 fill=#E10600
#s03_k1    text txt="ANALYZE" size=48 font="sans-bold" pos=(14,64,8) fill=#F0F7FF
#s03_k2    text txt="CRAFT" size=48 font="sans-bold" pos=(14,10,8) fill=#38BDF8
#s03_k3    text txt="RENDER 3D" size=48 font="sans-bold" pos=(14,-44,8) fill=#FACC15
#s03_sub   text txt="90 DEG CAM ROLL  //  OVERSCAN 3600x3600  //  ZERO CORNER LEAK" size=12 font="mono" pos=(0,-142,8) fill=#7DD3FC

; Matched LEFT entry + smooth 90-degree roll into 0-deg Horizon Lock!
> #s03_cam pos.x [5.40s..5.95s] -580 -> 0 ~ease_out_expo
> #s03_cam roll  [5.40s..6.65s] -90 -> 0 ~silky_out
> #s03_cam pos.z [5.40s..7.30s] 660 -> 780 ~balanced_flow
> #s03_k1  opacity [5.55s..5.90s] 0.0 -> 1.0 ~ease_out_expo
> #s03_k2  opacity [5.90s..6.25s] 0.0 -> 1.0 ~ease_out_expo
> #s03_k3  opacity [6.25s..6.60s] 0.0 -> 1.0 ~ease_out_expo
; Seam 3: Inverse Z pullback exit (z: -1, shrinking away)
> #s03_cam pos.z [7.35s..7.85s] 780 -> 1280 ~heavy_in

; ============================================================================
; ACT 4 (7.8s - 10.0s): Apple Keynote Obsidian Liquid Glass Finale
; ============================================================================
!scene s04 dur=2.2s at=7.8s
#s04_cam  cam3d pos=(0,0,580) fov=45
#s04_bg   img src="{aura}" pos=(0,0,-400) box=(3600,2200) fit=cover opacity=1.0
#s04_card rect pos=(0,0,0) box=(500,256) r=26 fill=#141A26 stroke=#38BDF8 stroke_w=2 opacity=0.94
#s04_shim rect pos=(-160,72,2) box=(220,16) r=8 fill=#FFFFFF opacity=0.14 rot=24
#s04_hd   text txt="MOTION STUDIO" size=44 font="sans-bold" pos=(0,54,6) fill=#F8FAFC
#s04_ver  text txt="v3.0  //  6 PILLARS  //  OPEN SOURCE" size=14 font="mono" pos=(0,12,6) fill=#38BDF8

#s04_p1   rect pos=(-148,-56,6) box=(124,36) r=18 fill=#2563EB
#s04_p1t  text txt="6 SKILLS" size=13 font="sans-bold" pos=(0,0) fill=#FFFFFF parent=#s04_p1
#s04_p2   rect pos=(0,-56,6) box=(142,36) r=18 fill=#10B981
#s04_p2t  text txt="120 PRESETS" size=13 font="sans-bold" pos=(0,0) fill=#06130E parent=#s04_p2
#s04_p3   rect pos=(152,-56,6) box=(132,36) r=18 fill=#F59E0B
#s04_p3t  text txt="KINE + TS" size=13 font="sans-bold" pos=(0,0) fill=#111111 parent=#s04_p3
#s04_fade rect fixed=true z=20 pos=(0,0) box=(1400,900) fill=#06080E opacity=0.0

; Inverse Z arrival (580 -> 760, matched z: -1 direction!) + Living Hold
> #s04_cam pos.z [7.80s..8.55s] 580 -> 760 ~heavy_out
> #s04_cam pos.z [8.55s..9.65s] 760 -> 735 ~cont_drift
> #s04_shim pos.x [8.00s..9.50s] -190 -> 190 ~smooth_bell
> #s04_p1  scale [8.10s..8.45s] 0.84 -> 1.0 ~apple_settle
> #s04_p2  scale [8.20s..8.55s] 0.84 -> 1.0 ~apple_settle
> #s04_p3  scale [8.30s..8.65s] 0.84 -> 1.0 ~apple_settle
; Seamless 0.35s breath fade into obsidian #06080E (matches Frame 0)
> #s04_fade opacity [9.65s..10.0s] 0.0 -> 1.0 ~silky_out
"""


def main() -> int:
    parser = argparse.ArgumentParser(description="Build 10s 16:9 cinematic README showcase GIF via KINE v10.3.2")
    parser.add_argument("--out-gif", type=Path, default=REPO_ROOT / "examples" / "showcase-15s" / "preview.gif")
    parser.add_argument("--qa-sheet", type=Path, default=Path("/tmp/cinematic_qa_sheet.jpg"))
    args = parser.parse_args()

    with tempfile.TemporaryDirectory(prefix="motion_cinema_") as td:
        td_path = Path(td)
        assets = _make_editorial_art(td_path / "assets")
        kine_file = td_path / "cinematic.kine"
        kine_file.write_text(build_kine_dsl(assets), encoding="utf-8")

        raw_mp4 = td_path / "cinematic_raw.mp4"
        fin_mp4 = td_path / "cinematic_35mm.mp4"

        subprocess.run(
            [sys.executable, "-m", "kine", "render", str(kine_file), "-o", str(raw_mp4), "--workers", "0"],
            check=True,
        )
        # Subtle 35mm analog color/vignette polish
        subprocess.run(
            [
                "ffmpeg", "-y", "-v", "error", "-i", str(raw_mp4),
                "-vf", "eq=contrast=1.05:saturation=1.04,vignette=PI/5.2",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "16",
                str(fin_mp4),
            ],
            check=True,
        )
        # High-craft palettegen GIF (440x248 @ 12fps, crisp & lightweight ~2 MB)
        args.out_gif.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [
                "ffmpeg", "-y", "-v", "error", "-i", str(fin_mp4),
                "-vf",
                "fps=12,scale=440:-1:flags=lanczos,split[s0][s1];"
                "[s0]palettegen=max_colors=96:stats_mode=diff[p];"
                "[s1][p]paletteuse=dither=bayer:bayer_scale=2:diff_mode=rectangle",
                str(args.out_gif),
            ],
            check=True,
        )
        # 12-frame QA contact sheet (4x3 grid)
        args.qa_sheet.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [
                "ffmpeg", "-y", "-v", "error", "-i", str(fin_mp4),
                "-vf", "fps=1.2,scale=320:180,tile=4x3:margin=6:padding=6:color=#0B0F17",
                "-frames:v", "1", str(args.qa_sheet),
            ],
            check=True,
        )
        size_kb = args.out_gif.stat().st_size / 1024.0
        print(f"OK: wrote {args.out_gif} ({size_kb:.1f} KB) and QA sheet {args.qa_sheet}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
