# Knowledge 01: Motion Director & Camera Craft

## Skill: `motion-director`

```markdown
---
name: motion-director
description: Unified motion graphics orchestration and adaptive chunked workflow (replaces chunked-3s). Plans and directs -Ndetik blocks (-1detik, -2detik, -3detik, default 3s) with 10-frame micro-iterations at 30fps, Zero-Laziness Law, optical flow audits, cam3d Z-depth checks, 10-point pixel QA, and recursive learning into library/learned/ via motion plan, motion audit, and motion learn.
license: MIT
---

# Motion Director (Adaptive `-Ndetik` Orchestration & Recursive Loop)

Master workflow skill that orchestrates `motion-craft`, `motion-kine`, `motion-remotion`, and `motion-3d-explainer` across a disciplined **4-stage recursive loop**.

## 4-Stage Workflow

1. **Plan (`motion plan`)**
   - Split total duration into half-open disjoint `-Ndetik` blocks (default `3.0s`, e.g. `-1detik`, `-2detik`, `-3detik`) at full `30 fps` (or `60 fps`).
   - Run: `motion plan --dur 12 --block 3 --style editorial-scrapbook --json`
   - Never lower analysis FPS (never 10 fps or 5 fps) and never cram 30 frames into 1 contact sheet (strict hard cap: **10 frames per PNG**).
   - Pick the engine first: `motion-kine` (CPU-SIMD `.kine`/Python/TS), `motion-remotion` (React/TS video), or `motion-3d-explainer` (Three.js Studio3D / hybrid cutaway).

2. **Build (1 Block per Iteration)**
   - Work strictly **one `-Ndetik` block at a time** following the 6 Golden Laws of Human-Eye Kinematics (full protocol in [references/chunked-protocol.md](./references/chunked-protocol.md)).
   - Never skip blocks, never write `"same as previous block"`, and never check multiple blocks `[x]` in bulk before pixel inspection.
   - Maintain carry-over camera state (`pos`, `zoom`, `rot`, active `overhang=`) cleanly into block `k + 1`.

3. **Audit (10-Point Pixel Verification)**
   - Preview each block with `--pre-roll 0.5s` (`kine preview-render` or Remotion Studio) and visually inspect 100% of 10-frame strips before advancing:
     1. Natural curve duration (`#cam >= 0.8s–1.7s`, Smooth Flow default).
     2. Multi-Null Overlap (`35%–85%`, zero dead-gaps).
     3. Horizon Lock (`rot = 0°` on readable text/UI/logo holds).
     4. Trail-to-Camera Coupling (trail leads center by `10%–20%`).
     5. Modular native UI + Triad 3D (perspective + volume + shadow; no static PNG pop-ups).
     6. Native `tracking` / `Text Transform` typography (zero hardcoded per-letter `pos.x`, never `opacity`-only headlines).
     7. Clean Space First 5-Layer Optics (no flat unblurred circle auras).
     8. Zero accidental blank white/black frames.
     9. Exact frame-count & audio parity (`ffprobe`, tolerance `<= 1 frame`; never silent `ffmpeg -shortest`).
     10. Real pixel inspection completed.

4. **Learn (`motion learn`)**
   - After an edit or when dissecting an Alight Motion XML / reference video, distill reusable curves, null rigs, or style patterns into the quality-gated vault (`library/learned/`):
     - `motion learn am-xml project.xml --source "..." --license MIT`
     - `motion learn list --stage candidate`
     - `motion learn promote <entry_id>` (`candidate` → `learned` → `promoted`; never overwrites core `library/`).

## Reference

- Full `-Ndetik` Zero-Laziness & `NOTE.TXT` template: [references/chunked-protocol.md](./references/chunked-protocol.md)
- Universal preset catalog: `library/INDEX.json` (`motion library --json`)
```

## Skill: `motion-craft`

```markdown
---
name: motion-craft
description: Unified camera choreography, kinetic typography, planar 3D match-move, Alight Motion XML forensics, and 7 visual style packs (replaces motion-camera-craft, style-whatsapp, and style-editorial-scrapbook). Covers 3D PoV cam3d tracking, computeMinSafeZoom zero-black overscan, variable-tempo pendulum sway, curved J-arc transitions, iOS 26 Liquid Glass clocks, macOS 4.xml decks, WhatsApp Neo-Pop, and $0 procedural sound design.
license: MIT
---

# Motion Craft (Camera Rigging, 7 Style Packs, Typography & Optical FX)

Cross-engine visual design & camera choreography skill backed by `library/` (105 universal presets), `motion_studio` Python tools, and `@motion-skill/sdk` (TypeScript/ESM).

## 1. Camera Rigging & Zero-Black-Canvas Overscan

- **Smooth Flow Default:** Use `smooth_bell`, `balanced_flow`, `silky_out`, `soft_entry`, `soft_exit`, `cont_drift` for editorial edits; reserve `am_main`/`am_entry`/`am_exit` for punchy velocity cuts. **NEVER put `elastic`/`am_elastic` on cameras.**
- **Zero Hard-Stops:** Chain trailing `cont_drift` through holds so camera velocity never drops dead mid-scene.
- **Exact Overscan (`compute_min_safe_zoom` / `computeMinSafeZoom`):** Inverse-project all 4 viewport corners through `Ry·Rx·Rz` + `(tx, ty)` + `dofBlurPx` guard so zero black canvas edges ever leak. CLI: `motion overscan --width 1080 --height 1920 --roll 4 --yaw 5 --blur 3 --json`.
- **Dynamic PoV Pendulum:** Use analytically integrated piecewise-linear speed (`integrate_piecewise_linear` + `sway_out`/`sway_return`) for C1-continuous variable tempo.
- **Planar 3D Match-Move (`motion_studio.tracker3d`):** Valid strictly for **planar scenes** (desks, screens, posters, pure rotation). OpenCV ORB+RANSAC or pure-NumPy DLT with `<= 1.5 px` RMS gate and optional Blender `bpy` script export.

## 2. 7 Pre-Seeded Style Packs (`library/styles/*.json`)

| Style Pack | Look & Core Grammar |
| :--- | :--- |
| **`whatsapp-neopop`** | `#FCF4EC` cream / `#2CD464` green, `3px` black strokes, `0`-blur hard-offset shadows, dual-buffer transitions (v1 Flat-Pop & v2 2.5D) |
| **`editorial-scrapbook`** | Crumpled graph paper `#FCF7F4`, Polaroids, Figma `#1A78E9` box, **zero-shadow** 5-pass iOS 26 Liquid Glass clock, 4.xml macOS Sequoia stack, 8 IG filters |
| **`velocity-am-beat`** | Dark `#090A0F` canvas, beat-synced `fx.tiles`, `fx.chromaticzoomblur`, `fx.exposure_flash`, `am_pre_cut_whip` + `overhang=` |
| **`saas-product-launch`** | Clean `#0B0F19` / `#6366F1` dark UI, `apple_settle`, modular native expanding pills, Triad 3D device frames |
| **`vox-documentary`** | Archival `#F5F2EB` paper, `#FACC15` yellow highlighter underlines, sourced charts/maps, `editorial` camera curve |
| **`viral-creator-captions`** | 9:16 retention white captions (`Arimo`, 69% height, <=26 chars, 2 lines max) + 3-frame motion-blur cut whips |
| **`brutalist-y2k-poster`** | `#ECEAE4` zine grid, `#CCFF00` acid lime, oversized hollow outlined marquees, halftone grain |

## 3. Alight Motion XML Interop & $0 Sound/FX Tools

- **Safe AM XML Harvesting:** `motion learn am-xml <file.xml> --license <id>` extracts curves, effects, palettes, and null rigs safely (`defusedxml`, 5 MB cap). Note: hollowbox quaternion & `<nullobj>`/`<embedScene>` export are marked **experimental** (round-trip tested).
- **FX & Sound Generators:** `motion_studio.fx_assets` (bokeh, Liquid Glass clock, 8 IG filters, 16 `.cube` LUTs in `assets/luts/`), `motion sound bed|whoosh -o out.wav`, `motion_studio.preview` (mobile 60fps HTML preview).

## References

- Camera & AM forensics: [references/camera-and-am-forensics.md](./references/camera-and-am-forensics.md)
- Editorial Scrapbook & Liquid Glass: [references/style-editorial-scrapbook.md](./references/style-editorial-scrapbook.md)
- WhatsApp Neo-Pop (v1 & v2): [references/style-whatsapp.md](./references/style-whatsapp.md)
```
