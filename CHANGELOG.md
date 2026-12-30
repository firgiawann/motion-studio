# Changelog — Motion Studio

All notable changes to `motion-studio` are documented in this file.

## [3.3.0] — 2026-12-30

### Synthesis from Real-World 36s Paparazzi A/B Battle (`v2.6` vs `v3.2.1`)
- **Canvas-First Delivery on Gemini Web (`motion-director`, `web-preview-shell.md`, `exporters.py`):**
  - On `headless_vm` with interactive Canvas (multi-act / `>12s` edits), deliver an **interactive offline HTML Canvas preview FIRST** (`0.5×`/`0.25×`, `-1f/+1f`, scene pills, synced audio) driven by a shared **`timeline.json`** (Single Source of Truth with the CPU MP4 exporter) — export MP4 when requested (or directly for short/explicit-MP4 prompts).
  - Added Offline HTML runtime guards: skip `<audio preload>` in headless/export mode, declare state + `let isBooted = false` before base64 `img.onload` loops (eliminating JS TDZ crashes), and require JS `renderAt(t)` dry-run across Act timestamps before delivery.
- **5-Second Chromium Headless Pre-Flight Check (`motion-director`, `motion-remotion`, `motion-3d`):**
  - Mandates a `<5s` 1-frame Chromium smoke test before Remotion/CDP; if sandbox D-Bus hangs (`/run/dbus/system_bus_socket`), **fail-fast** immediately to KINE `cam3d` (+ Pre-baked High-DPI RGBA UI Sprites) or PyCairo CPU renderer.
- **Pilot Gate Law — Anti-Bypass & Anti-12-Block-Stall (`motion-director`):**
  - On long reference remakes (`>12s`), bans bypassing into flat 2D PIL/OpenCV scripts AND bans stalling across 10+ separate 3s block iterations: pass **1 Pilot Gate (`Blok 1` or 6-pair `REF | MADE`)** to lock `cam3d`, phone bezel continuity, and depth-masks, then build full timeline from shared `timeline.json`.
- **Exact Audio Parity (`-c:a copy`) (`motion-director`, `motion-kine`):**
  - Requires `-c:a copy` when muxing reference AAC/MP4 audio (prevents `~0.15s` AAC re-encode priming drift caught in `ffprobe` A/B check).
- **3 New KINE v10.3.2 Field Gotchas & Hybrid Sprite Pattern (`motion-kine`, `CHEATSHEET.md`):**
  - Documented `cam3d` macro-zoom `clip=true` mask-scaling caveat (drop `clip=true` on child `rect` under extreme `cam3d.pos.z` push-in; use layer/opacity swap or pre-masked RGBA sprite).
  - Explicitly banned `> #id fx.*` as a motion track (declare `fx.*` inline on entities).
  - Added **Pre-baked High-DPI RGBA UI Sprites + KINE `cam3d`** hybrid pattern (Remotion-grade frosted glass/bezel/depth-masks at CPU KINE speed).
- **3-Point Human-Eye Material/Optics Check (`motion-analyze`):**
  - Clarified that `eval-video` JSON `gaps: []` is a **floor, not finish**: visually verify DOF/blur separation, UI material & physical-world continuity (bezel/glass/depth-mask), and color/exposure mood on `compare-pairs.jpg`.
- **Upgraded CPU-Only 3D Plate Fallback (`motion-3d`):**
  - When headless WebGL/Chromium hangs, combine photorealistic Nano Banana 3 plates with mathematical 3D projection / NumPy UV-sphere PNG RGBA sequences inside KINE `cam3d` — banning flat cartoon vector boxes and static 2D photo zooms.

## [3.2.1] - 2026-12-30

### Fixed
- `motion-kine` skill now ships its own catalog (`references/effect.md` + `references/CHEATSHEET.md`). Previously `SKILL.md` pointed to `packages/kine-engine/effect.md`, which does not exist for skills installed via `npx` or Gemini Web, so the 'never invent fx names' rule could not be followed. The Gemini Web Gem knowledge file now inlines the catalog.
- Stale version labels in `effect.md` (v10.0.0) and `CHEATSHEET.md` (v10.0) corrected to v10.3.x.

## [3.2.0] — 2026-12-30

### Highlights
- **61%–63% Token Reduction via FAST PATH + Restored v2.5 / KINE v10.3 DNA:**
  - `AGENTS.md` trimmed to 19 lines (`718` tok); removed 13 duplicate upstream `remotion-*` reference folders (`-280 KB`) in favor of upstream Remotion skills & Context7 MCP.
  - Re-anchored the **`motion-director` + `motion-craft` + `motion-kine`** triad (`shutter=180`, Multi-Null overlapping camera tracks `+[...]`/`*[...]`, Move Modifiers `autoshake`/`swing`/`osc`/`time_quant_fps`, Move Along Path `pin=#path`, 21 CPU-SIMD 3D FX, 151 `fx.*`, 29 blend modes, native `!html`/`!html_css` UI cards), with `motion-remotion` as helper for heavy CSS Liquid Glass / iOS UI (mandating `@motion-studio/sdk` kinematics, banning vanilla `easeOutCubic` hard-cut HTML) and `motion-3d` opt-in only.
  - Codified **3-Tier Real Asset Sourcing Law** (User assets → Nano Banana 3 `image-generator` → relevant public/web photos & clips; hard ban on cropping reference video frames or shipping crude PIL geometric shapes) and **No-Premature-Render Law** (`local_interactive` auto-launches `motion studio` Workbench without premature MP4 render; `headless_vm` / Gemini Web renders MP4 directly when preview is not requested).
- **Real WYSIWYG Localhost Studio Workbench (`bin/studio-server.mjs`):**
  - Replaced fake `preview.html` with true KINE WYSIWYG single-source-of-truth (`scene.kine.tmpl` → `scene.resolved.kine` → live `/kine/frame` proxy) **plus** new **`engine: "html"`** 1:1 Chrome Headless CDP capture (`motion_studio.html_capture`, 60fps iframe preview with `1x/0.5x/0.25x` slow-mo & `--posterize-fps` dedup).
  - Added **Muffled `680Hz` Dream Fade Audio Outro** (`standard` vs `muffled-680hz`) across KINE, HTML, and Remotion exports.
  - Added **Folder-Grouped Slots Sidebar** (collapsed folder cards in `All` view + direct category filter tabs for `Clips`, `Assets`, `Audio`, `Text`, `Colors` + `video` upload support + custom dark scrollbar) and **Auto-Port Fallback** (`4310 → 4311+`, eliminating `EADDRINUSE` crashes).
  - Security & Windows hardening: CSRF same-origin `403`, traversal/hex/quote escaping, streaming uploads, HTTP `Range` (`206`), export mutex (`409`), Windows `fileURLToPath` direct-run fix, and Microsoft Store `WindowsApps\python3.exe` stub skipping.
- **Deep `0.5×` Slow-Mo Teardown (`motion slowmo-sheet`) & CLI Bug Fixes:**
  - Added `motion slowmo-sheet <ref.mp4> -o out/ --speed 0.5 --sample-fps 4 --max-spikes 24` with paginated `4×5` dense contact sheets, `15fps` micro-spike catcher (`spikes_sheet.jpg`), and local-maxima peak deduplication (`min_gap_sec=0.15`).
  - Fixed `kine audio-analyze` to accept `-o/--output` and emit full `beats_sec` (removed `[:16]` truncation).
  - Fixed **Windows/non-SIMD KINE `cam3d` silent blank frames** (`packages/kine-engine/kine/rasterizer.py` vectorized NumPy homography warp fallback).
  - Fixed `qa_geometry.evaluate_video` silent false-positive `PASS` on `ffmpeg` errors, unified cross-platform `find_chrome()` across Linux/macOS/Windows, and added numeric `compareSemver()`.
- **Safe Installer Upgrade (`update`, `--on-existing`, `--on-learned`):**
  - `npx github:firgiawann/motion-studio update` archives existing & legacy skills (`chunked-3s`, `kine-engine-v10.3-mograph`, `motion-3d-explainer`, `rea-video`, etc.) into `_archived_motion_skills/<timestamp>/` with `SKILL.md` renamed to `SKILL.md.archived` (non-active, zero silent clobber).
  - Automatically detects existing `learned/` files & custom `field-lessons.md` and prompts (interactive) or applies `--on-learned <merge|keep|overwrite>` (safe default `merge`).
- **22 Harvested Production Presets in `library/learned/`** + permanent browser/engine lessons in `skills/motion-director/references/field-lessons.md`.
- **Verification:** **93/93 automated tests PASS, 0 FAIL, 0 SKIP** (`MS_REQUIRE_E2E=1`) including real KINE + Chrome CDP HTML MP4 exports verified via `ffprobe`.

## [3.1.0] — 2026-12-29
- Added 4 Creative Modes (`music-amv`, `editorial-story`, `product-explainer`, opt-in `clipper-captions`) & Anti-Clipper guardrails.
- Introduced initial Localhost Studio Workbench (`bin/studio-server.mjs`) and `local_interactive` vs `headless_vm` detection.

## [3.0.0] — 2026-12-28
- Upgraded to 6-Pillar architecture adding `motion-analyze` (adapted from `kunchenguid/reav`, MIT) and Seam Doctrine (adapted from `heygen-com/hyperframes`, Apache-2.0).

## [2.5.0] — 2026-12-26
- Unified 5-skill monorepo (`motion-director`, `motion-craft`, `motion-kine`, `motion-remotion`, `motion-3d-explainer`), 120 universal presets, `@motion-studio/sdk` v1.2.0, and offline Three.js Studio3D.
