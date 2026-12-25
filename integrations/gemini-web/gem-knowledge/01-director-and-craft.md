# Knowledge 01: Motion Director & Camera Craft

## Skill: `motion-director`

```markdown
---
name: motion-director
description: Master motion graphics director and adaptive orchestration workflow (replaces chunked-3s). Includes structured Brief Intake and 11-Domain Storyboard Index, Engine Decision Matrix (KINE vs Remotion vs 3D Explainer), Stage 0 audio beat and vocal-onset mapping, Dual-Mode QA (Fast Polish 16-frame + Transition-Peak QA vs Strict -Ndetik 10-frame @ 30fps), Screen-Space Geometry & Min-Frame SSIM/PSNR QA, Zero Badge audit, and optional recursive learning.
license: MIT
---

# Motion Director (Brief Intake, Engine Routing, Stage 0 Audio & Dual-Mode QA)

Master workflow skill that clarifies missing brief decisions cleanly, routes projects to the right engine first, locks timing to audio/vocals before slicing blocks, and enforces visual & geometry QA without stalling rapid chat iterations.

## 0. Brief Intake & Engine Decision Matrix (Pick ONE Primary Engine First)
- **Brief Intake (when prompt is under-specified):** Ask ONLY missing decisions (max 1–3 questions/turn, always include Agent Recommendation + custom write-in; respect explicit delegation like *"sisanya bebas"*). See [references/brief-intake.md](./references/brief-intake.md) for `resolved-brief.json` & the **11-Domain Storyboard Index**.

| Project Profile | Pick This Skill | Why |
| :--- | :--- | :--- |
| **Heavy iOS/macOS UI mockups, real Liquid Glass (`backdrop-filter`), complex card clipping (`overflow: hidden` Recent Apps), emoji/Unicode, multi-font, or maps** | **`motion-remotion`** | Native CSS glass, exact clipping, full Unicode/emoji & web fonts — zero DSL workarounds. |
| **Fast 2D/2.5D motion graphics, Polaroid 3D camera tracking, CPU-only beat-sync FX, or `.kine` / Alight Motion XML remake** | **`motion-kine`** | Deterministic CPU-SIMD rendering (`151 fx.*`, `cam3d`, `flow-audit`, zero GPU needed). |
| **3D cutaway explainers, Zack D Films reels, OR opt-in 3D objects/mockups/stages in any edit** | **`motion-3d-explainer`** | Contributes RGBA 3D props (Mode C) or `@remotion/three` stages (Mode D) when mentioned or confirmed by the user. |
| **Interactive browser preview (ONLY when user explicitly asks)** | **`motion preview`** | Standardized Dark Studio Glass shell ([web-preview-shell.md](./references/web-preview-shell.md)) — **Zero Badge** inside video canvas. |

- **Always Co-Load `motion-craft`:** Pair your chosen primary renderer (`motion-kine` or `motion-remotion`) with **`motion-craft`** for Living Hold `microBob`, C1 `splineAt`, 19 card/grid/3D patterns, 7 transitions, WCAG `readableInk`, and 12 style packs.

## Stage 0 — Audio Beat & Vocal-Onset Mapping (MANDATORY When Audio Exists)
- **Never cut blind on fixed `3.0s` boundaries** when music or vocals drive the edit (cuts will slice mid-phrase).
- Extract transients & map vocal phrase ends first (`kine audio-analyze audio.wav -o beats.json` or `ffmpeg`/`scipy` onset inspection), then align block boundaries to real musical/vocal phrases.
- For `$0` procedural soundtracks & event-driven Foley SFX: `motion sound bed --mood keynote|documentary|saas|lofi|cinematic` and `motion sound sfx --sfx-type paper_feed|ink_stamp|click|glass_contact`.

## Stage 1 — Plan & Build (Adaptive `-Ndetik` or Phrase-Aligned Blocks)
- **Edit-in-Place Law:** When the user supplies an existing project (`.zip`, Remotion repo, or Python script), **edit directly on top of the original project** — NEVER rebuild from scratch (preserves original fonts, 3D PoV feel, and prevents unsolicited extra UI like Dynamic Islands).
- **Slow-Mo Dissection (`0.5× / 0.25×`):** For fast-tempo references, inspect key transitions at `0.5×` or `0.25×` slow motion so micro-choreography (*corner page curl*, PiP match-cuts, per-card `rotateX/rotateY` axes) is captured accurately.
- Use `-1detik` / `-2detik` / `-3detik` when the user specifies strict chunked dissection, OR align blocks to mapped Stage 0 musical phrases and a chosen domain from the 11-Domain Storyboard Index.
- Optional monorepo accelerator: `motion plan --dur 12 --block 3 --style editorial-scrapbook --json` (if `motion` CLI is not installed, write a plain `NOTE.TXT` block plan directly — no monorepo required).
- Carry camera state (`pos`, `zoom`, `rot`, active `overhang=`) continuously across block boundaries; prefer zero-overshoot C1 `splineAt` for waypoint camera glides.

## Stage 2 — Dual-Mode Visual, Geometry & Replication QA

### Mode 1: Fast Polish Mode (Rapid Chat Iterations)
1. Render **1 labeled contact sheet (16 frames)** covering every scene **PLUS mandatory Transition-Peak QA** frames at **`t_cut - 0.15s`**, **`t_cut`**, and **`t_cut + 0.15s`** (catches card-clipping overflow, blank 3D frames, and mid-cut pops immediately).
2. Inspect the sheet visually via `view_file` before delivering to the user.

### Mode 2: Strict Production / Reference Remake Mode (`-Ndetik`)
1. Extract & inspect **10-frame strips @ full 30fps** (never drop to 10fps, never cram 30 frames into 1 PNG) with `--pre-roll 0.5s` on block 2+.
2. Enforce Zero-Laziness Law (full protocol in [references/chunked-protocol.md](./references/chunked-protocol.md)) and optional min-frame SSIM/PSNR check (`motion eval-video render.mp4 --reference ref.mp4 --min-ssim 0.80 --json`).

## Core Visual QA Gate (Must Pass Before Delivery)
- [ ] **Transition-Peak QA:** Inspected `t_cut ± 0.15s` — zero clipping leaks, blank frames, or frozen cuts.
- [ ] **Screen-Space Geometry & Subtitle Clearance:** Zero viewport clipping or subtitle collision (`motion audit-geo geometry.json --require-complete --json` or `inspectGeometry()`).
- [ ] **Living Hold:** No dead static holds (`flow-audit`: `dead_frame_pct < 25%`, `>= 2` micro-motions active).
- [ ] **Horizon Lock, WCAG Contrast & Overscan:** `rot = 0°` on readable holds; `readableInk()` contrast `>= 4.5:1`; zero black border leaks.
- [ ] **Single-Platform & UI Safe-Area:** No mixed chat/notification platforms; iOS `< Back` clears Dynamic Island.
- [ ] **Zero Badge / Clean Frame:** Zero preview HUDs, debug overlays, or placeholder labels inside exported MP4.
- [ ] **Exact Frame/Audio Parity:** Verify via `ffprobe` (`<= 1 frame` delta); never silently truncate with `ffmpeg -shortest`.

## Stage 3 — Optional Recursive Learn
- When running inside the `motion-studio` monorepo, distill newly verified curves/rigs via `motion learn am-xml ...` → `motion learn promote <id>` into `library/learned/` (never overwrite core `library/`).
- When running standalone without `motion learn`, append verified production gotchas to [references/field-lessons.md](./references/field-lessons.md).

## References
- Standardized Web Preview Shell: [references/web-preview-shell.md](./references/web-preview-shell.md)
- Field Lessons Log (Permanent Production Gotchas): [references/field-lessons.md](./references/field-lessons.md)
- Brief Intake & 11-Domain Storyboard Index: [references/brief-intake.md](./references/brief-intake.md)
- Strict `-Ndetik` Chunked Protocol: [references/chunked-protocol.md](./references/chunked-protocol.md)
```

## Skill: `motion-craft`

```markdown
---
name: motion-craft
description: Self-contained camera choreography (C1 zero-overshoot splineAt, velocity blur, Living Hold microBob), modern transition recipes, 19 3D card/grid/interaction patterns, event-driven material Foley SFX, UI blueprints, WCAG readableInk, AE-to-KINE/Remotion mapping, AM XML forensics, and 12 style packs (replaces motion-camera-craft, style-whatsapp, and style-editorial-scrapbook). Works standalone without monorepo dependencies.
license: MIT
---

# Motion Craft (Living Hold, 19 Card/3D Patterns, Transitions & 12 Style Packs)

Cross-engine choreography and visual design companion layer (**not a standalone renderer** — co-load alongside `motion-director` + `motion-kine` or `motion-remotion`), with inline tokens and formulas bundled in `references/` so it works standalone without any monorepo CLI.

## 1. Measurable Living Hold & C1 Zero-Overshoot Camera Laws
Never leave a readable hold completely frozen (`0.0 px/f`), and never let waypoint cameras overshoot flat holds:
- **Living Hold (`>= 2` active micro-motions):** Breathing zoom (`1.00 -> 1.03–1.04`), phase-shifted `microBob(frame, idx)` float (`±12–18 px` or `±1.5°–3°`, returning to `0°` on hero headlines), or live UI motion (carousel, equalizer, caret).
- **C1 Zero-Overshoot Spline (`splineAt` + `splineVelocityAt`):** Clamps tangents to `0` on flat holds; activates motion blur only during fast whips (`>= 18 px/f`, capped `<= 3.8 px`) so reading text stays crisp.
- **Target `flow-audit` Telemetry (Editorial / Smooth Edits):** `mean_px_f: 6–12`, `spike_ratio: 15–35`, `dead_frame_pct < 25%`.
- **Smooth Flow & AE Curves:** `smooth_bell`, `balanced_flow`, `silky_out`, `soft_entry`, `soft_exit`, `cont_drift`, `app_switch`, `ease_out_expo`, `swiss_cut`, `heavy_out`, `heavy_in`. **NEVER put `elastic`/`am_elastic` on cameras.**

## 2. Modern Transitions & 19 Card / Grid / 3D Patterns
Rotate purposeful, story-motivated transitions ([references/transition-recipes.md](./references/transition-recipes.md)) and pick spatial choreography from [references/card-grid-3d-patterns.md](./references/card-grid-3d-patterns.md) (*2.5D/CSS 3D card grids & carousels stay here; real Three.js/Blender meshes, cutaways, or `@remotion/three` stages route to `motion-3d-explainer`*):
- **7 Modern Transitions:** iOS Recent Apps Card-Switcher (`~app_switch`), Whip-Pullback to 3D Room, 3D Spotlight-to-Elastic-Pullback, 35mm Film Strip Roll, Swipe-Up Lock Screen, Beat-Sync Scale Morph, Seamless TikTok/Reels Loop.
- **7 3D Card Layouts:** Coverflow 3D, Ferris Wheel, Cube Roll, Cylinder, Helix, Sphere, Z-Depth Tunnel.
- **5 Grid Animations:** Bento Grid Wave Reveal, Explode to Grid, Layout Morph (Grid → Carousel), Masonry Zoom Detail, Grid Recap Zoom-Out.
- **7 Tactile Interactions:** Card Stack Swipe, Fan Spread, Polaroid Drop Table, Card Flip 3D, Page Curl, Page Turn Book, Accordion Fold.

## 3. UI Consistency, WCAG Contrast, Event-Driven Foley & Safe-Area
- **Single-Platform Lock & iOS Safe-Area:** Keep ONE platform per story (never mix iMessage & WhatsApp); reserve top `110–135 px` (`7–9%`) for Dynamic Island / status bar ([references/ui-blueprints.md](./references/ui-blueprints.md)).
- **WCAG `readableInk(surface, preferred)`:** Enforce `>= 4.5:1` contrast automatically on tinted cards and pills.
- **Event-Driven Foley & Auto-Ducking:** Pair visual impacts with matched material Foley (`paper_feed`, `ink_stamp`, `hinge_latch`, `flap_train`, `glass_contact`, `click`, `pop`, `whoosh`); duck BGM `-9 dB` under voiceover. Never fire SFX on random timers.

## 4. 12 Visual Style Packs & Standalone Fallbacks
Full inline hex palettes, shadows, fonts, curves, and standalone Python `compute_min_safe_zoom()` live in [references/style-tokens-inline.md](./references/style-tokens-inline.md):
- Core 7: `whatsapp-neopop` · `editorial-scrapbook` · `velocity-am-beat` · `saas-product-launch` · `vox-documentary` · `viral-creator-captions` · `brutalist-y2k-poster`.
- Editorial & Tech 5: `apple-keynote-cinema` · `swiss-international` · `terminal-cli` · `risograph-zine` · `blueprint-technical`.
- **Optional Monorepo Accelerators:** `motion overscan --json`, `motion sound bed --mood keynote`, `motion sound sfx --sfx-type ink_stamp`, `motion audit-geo`, `motion learn am-xml`, and `motion_studio.tracker3d` (**planar scenes only**, `<= 1.5 px` RMS).

## References
- 19 Card, Grid & 3D Patterns + Foley Map: [references/card-grid-3d-patterns.md](./references/card-grid-3d-patterns.md)
- After Effects → KINE/Remotion & QA Map: [references/ae-to-engine-map.md](./references/ae-to-engine-map.md)
- Transition Recipe Book: [references/transition-recipes.md](./references/transition-recipes.md)
- UI & Safe-Area Blueprints: [references/ui-blueprints.md](./references/ui-blueprints.md)
- Inline 12 Style Tokens & Overscan Formula: [references/style-tokens-inline.md](./references/style-tokens-inline.md)
- Deep Forensics & Style Notes: [camera-and-am-forensics.md](./references/camera-and-am-forensics.md), [style-editorial-scrapbook.md](./references/style-editorial-scrapbook.md), [style-whatsapp.md](./references/style-whatsapp.md)
```
