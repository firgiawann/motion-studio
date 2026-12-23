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
