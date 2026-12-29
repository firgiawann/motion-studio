# Motion Studio v3.0 — Cinematic & 15.0s KINE Showcase (`examples/showcase-15s`)

<p align="center">
  <img src="./preview.gif" alt="Motion Studio v3.0 Cinematic 16:9 Showcase" width="88%" />
</p>

Two reproducible, CPU-only showcase pipelines built with **KINE Engine v10.3.2** and **Motion Studio v3.0** (`motion-craft`, `motion-kine`, `motion-analyze`, `motion-director`):
1. **`build_cinematic_gif.py`** — 10.0s `16:9` cinematic motion graphics reel (4 acts: Dark-Studio Aura, `cam3d` Polaroid Parallax, 90° Blueprint Roll, Liquid Glass Specular Card) → `preview.gif`.
2. **`build_showcase.py`** — 15.0s `9:16` vertical reel (`450 frames @ 30fps`, `720×1280`) with `$0` BGM + 20 Foley SFX, 4-seam Vector Ledger (`motion audit-seams` PASS 4/4), and Dark Studio Glass web preview.

## What `build_showcase.py` Demonstrates

| Act | Time | Style Pack & Technique | Seam & Foley |
| :--- | :--- | :--- | :--- |
| **Act 1** | `0.0–3.0s` | **Apple Keynote Dark-Studio** (`#0B0F19`, `box=(3600,3600)`) + **Oversized Tip-Anchored Cursor** physical entry & asymmetric `1:2` tap (`scale 1→0.84→1`) | `click`, `pop`, `whoosh` → **Seam 1 (`z: +1 → +1`)** Z zoom-through (`fx.blur` peak `10px`) |
| **Act 2** | `3.0–6.0s` | **Editorial Scrapbook 3D Polaroid Room** (`cam3d`, cream graph paper at `pos=(0,0,-400)` for zero Z-occlusion, 4 organic Polaroids across `Z=-180..+40`, `~balanced_flow` pullback + Living Hold) | `ink_stamp` ×4, `paper_feed` → **Seam 2 (`x: -1 → -1`)** Left Sweep (*The Current*) |
| **Act 3** | `6.0–9.0s` | **Swiss International** (`#F4F3EE` + vermilion `#E10600` strict grid, `~swiss_cut` kinetic push + clean text-only `0.30s` beat cycling: `CURVES / CAM3D / FOLEY / SEAMS / 12 STYLES`) | `tick`, `paper_feed`, `ink_stamp`, `whoosh` → **Seam 3 (`x: -1 → -1`)** Left Sweep |
| **Act 4** | `9.0–12.0s` | **Blueprint Technical 90° Camera Roll** (`#0A2342` cyanotype grid on `box=(3600,3600)`, smooth `-90° → 0°` Horizon Lock roll + rack-focus settle `~silky_out`, zero corner leakage) | `whoosh`, `hinge_latch`, `air_valve` → **Seam 4 (`z: -1 → -1`)** Inverse Z pullback |
| **Act 5** | `12.0–15.0s` | **Dark-Studio Liquid Glass Finale** (Inverse Z arrival `1.25→1.0` `~heavy_out`, frosted glass card with diagonal highlight, WCAG `readable_ink` pills, `0.35s` clean breath loop lockup) | `chime`, `glass_contact` → seamless wrap to Frame 0 (`#0B0F19`) |

## Quick Re-Render on Any VM

```bash
# 1. Verify local toolchain (ffmpeg, KINE v10.3.2, SIMD, bundled fonts)
.venv/bin/python -m motion_studio.cli doctor --json

# 2a. Re-render the 16:9 Cinematic Showcase GIF (used in README)
.venv/bin/python examples/showcase-15s/build_cinematic_gif.py --out-gif examples/showcase-15s/preview.gif

# 2b. Re-render the full 15s 9:16 Showcase Reel + $0 BGM/Foley + preview HTML + QA sheets
.venv/bin/python examples/showcase-15s/build_showcase.py --out-dir /tmp/showcase_15s_out
```

### Outputs Produced in `/tmp/showcase_15s_out/`
- `motion_studio_showcase_15s.mp4` — Final 15.0s `720×1280@30` H.264 + AAC MP4 (`35mm` subtle finish, `-video_track_timescale 90000`, no `-shortest`)
- `preview.html` — Self-contained Dark Studio Glass web preview with 5 clickable act pills
- `showcase.kine` & `ledger.json` — Generated `.kine` DSL source and 4-seam Vector Ledger
- `qa_contact_sheet.jpg` — 24-frame labeled QA sheet (16 scene beats + `t_cut ± 0.15s` transition peaks)
- `window/window_sheet.jpg` & `window/window.json` — Native-rate micro-window inspection across Seam 1 (`t=2.4..3.6s`)
- `eval_video.json` & `flow_audit.json` — `motion eval-video --finish` and optical flow Living Hold telemetry
