# Knowledge 02: Motion Craft, Choreography & Style Packs

## Skill: `motion-craft`

```markdown
---
name: motion-craft
description: Self-contained camera choreography (C1 zero-overshoot splineAt, velocity blur, Living Hold microBob), modern transition recipes, 19 3D card/grid/interaction patterns, layered optical blur & dark-studio Liquid Glass calibration, anti-AI scrapbook cohesion, event-driven material Foley SFX, UI blueprints, WCAG readableInk, AE-to-KINE/Remotion mapping, AM XML forensics, and 12 style packs (replaces motion-camera-craft, style-whatsapp, and style-editorial-scrapbook). Works standalone without monorepo dependencies.
license: MIT
---

# Motion Craft (Living Hold, 19 Card/3D Patterns, Optical Blur, Transitions & 12 Style Packs)

Cross-engine choreography and visual design companion layer (**not a standalone renderer** — co-load alongside `motion-director` + `motion-kine` or `motion-remotion`), with inline tokens and formulas bundled in `references/` so it works standalone without any monorepo CLI.

## 1. Measurable Living Hold & C1 Zero-Overshoot Camera Laws
Never leave a readable hold completely frozen (`0.0 px/f`), and never let waypoint cameras overshoot flat holds:
- **Living Hold (`>= 2` active micro-motions):** Breathing zoom (`1.00 -> 1.03–1.04`), phase-shifted `microBob(frame, idx)` float (`±12–18 px` or `±1.5°–3°`, returning to `0°` on hero headlines), or live UI motion (carousel, equalizer, caret).
- **C1 Zero-Overshoot Spline (`splineAt` + `splineVelocityAt`):** Clamps tangents to `0` on flat holds; activates motion blur only during fast whips (`>= 18 px/f`, capped `<= 3.8 px`) so reading text stays crisp.
- **Target `flow-audit` Telemetry (Editorial / Smooth Edits):** `mean_px_f: 6–12`, `spike_ratio: 15–35`, `dead_frame_pct < 25%`.
- **Smooth Flow & AE Curves:** `smooth_bell`, `balanced_flow`, `silky_out`, `soft_entry`, `soft_exit`, `cont_drift`, `app_switch`, `ease_out_expo`, `swiss_cut`, `heavy_out`, `heavy_in`. **NEVER put `elastic`/`am_elastic` on cameras.**

## 2. Modern Transitions & 19 Card / Grid / 3D Patterns
Rotate purposeful, story-motivated transitions ([references/transition-recipes.md](./references/transition-recipes.md)) and pick spatial choreography from [references/card-grid-3d-patterns.md](./references/card-grid-3d-patterns.md) (*2.5D/CSS 3D card grids & carousels stay here; real Three.js/Blender meshes, cutaways, or `@remotion/three` stages route to `motion-3d`*):
- **7 Modern Transitions:** iOS Recent Apps Card-Switcher (`~app_switch`), Whip-Pullback to 3D Room, 3D Spotlight-to-Elastic-Pullback, 35mm Film Strip Roll, Swipe-Up Lock Screen, Beat-Sync Scale Morph, Seamless TikTok/Reels Loop.
- **7 3D Card Layouts:** Coverflow 3D, Ferris Wheel, Cube Roll, Cylinder, Helix, Sphere, Z-Depth Tunnel.
- **5 Grid Animations:** Bento Grid Wave Reveal, Explode to Grid, Layout Morph (Grid → Carousel), Masonry Zoom Detail, Grid Recap Zoom-Out.
- **7 Tactile Interactions:** Card Stack Swipe, Fan Spread, Polaroid Drop Table, Card Flip 3D, Page Curl, Page Turn Book, Accordion Fold.
- **Seam Doctrine & Oversized Cursor ([references/seam-doctrine.md](./references/seam-doctrine.md)):** Enforce the 4-rule **Vector Law** across cuts (axis lock, anti-mirror **Z Scale-Sign**, mirrored eases, mid-motion phase), maintain ONE dominant **Current** verified via `motion audit-seams ledger.json --json`, scale peak blur (`10px` text vs `18–20px` full-frame wrapper), and drive beats with a physical off-screen **Oversized Cursor** (`7cqw` / `4.6–5.5cqw`, tip pivot `21% 14%`, 1:2 click tap; adapted from `heygen-com/hyperframes`, Apache-2.0).

## 3. UI Consistency, Optical Blur, Glass Calibration, Foley & Safe-Area
- **Single-Platform Lock & iOS Safe-Area:** Keep ONE platform per story (never mix iMessage & WhatsApp); reserve top `110–135 px` (`7–9%`) for Dynamic Island / status bar ([references/ui-blueprints.md](./references/ui-blueprints.md)).
- **Layered Optical Blur & Dark-Studio Glass Calibration:** Pair balanced obsidian dark-studio lighting with thin frosted Liquid Glass refraction and crisp diagonal bevels; layer stepped DoF, transition rack-focus, directional/radial zoom blur, and text blur-in/out ([references/ui-blueprints.md](./references/ui-blueprints.md)).
- **WCAG `readableInk(surface, preferred)`:** Enforce `>= 4.5:1` contrast automatically on tinted cards and pills.
- **Event-Driven Foley & Auto-Ducking:** Pair visual impacts with matched material Foley (`paper_feed`, `ink_stamp`, `hinge_latch`, `flap_train`, `glass_contact`, `click`, `pop`, `whoosh`); duck BGM `-9 dB` under voiceover. Never fire SFX on random timers.

## 4. 12 Visual Style Packs & Standalone Fallbacks
Full inline hex palettes, shadows, fonts, curves, and standalone Python `compute_min_safe_zoom()` live in [references/style-tokens-inline.md](./references/style-tokens-inline.md):
- Core 7: `whatsapp-neopop` · `editorial-scrapbook` (anti-AI halftone silhouettes, selective craft-desk, album-cover stamps/clippings, & text-only fast font cycling) · `velocity-am-beat` · `saas-product-launch` · `vox-documentary` · `viral-creator-captions` · `brutalist-y2k-poster`.
- Editorial & Tech 5: `apple-keynote-cinema` · `swiss-international` · `terminal-cli` · `risograph-zine` · `blueprint-technical`.
- **Optional Monorepo Accelerators:** `motion overscan --json`, `motion sound bed --mood keynote`, `motion sound sfx --sfx-type ink_stamp`, `motion audit-geo`, `motion audit-seams`, `motion learn am-xml`, and `motion_studio.tracker3d` (**planar scenes only**, `<= 1.5 px` RMS).

## References
- Seam Doctrine (Vector Law, Z Scale-Sign, Current, Oversized Cursor): [references/seam-doctrine.md](./references/seam-doctrine.md)
- 19 Card, Grid & 3D Patterns + Foley Map: [references/card-grid-3d-patterns.md](./references/card-grid-3d-patterns.md)
- After Effects → KINE/Remotion & QA Map: [references/ae-to-engine-map.md](./references/ae-to-engine-map.md)
- Transition Recipe Book: [references/transition-recipes.md](./references/transition-recipes.md)
- UI, Optical Blur & Glass Calibration Blueprints: [references/ui-blueprints.md](./references/ui-blueprints.md)
- Inline 12 Style Tokens & Overscan Formula: [references/style-tokens-inline.md](./references/style-tokens-inline.md)
- Deep Forensics & Style Notes: [camera-and-am-forensics.md](./references/camera-and-am-forensics.md), [style-editorial-scrapbook.md](./references/style-editorial-scrapbook.md), [style-whatsapp.md](./references/style-whatsapp.md)
```
