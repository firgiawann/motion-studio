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

## 0. Creative Mode Routing (Pick Mode Before Applying Rules)
Never apply corporate/SaaS/clipper rules blindly to AMV/PMV or music edits. Scope every rule below to the active `creative_mode`:

| `creative_mode` | Best For | Active Motion Grammar | Explicitly Banned |
| :--- | :--- | :--- | :--- |
| **`music-amv`** | AMV, PMV, Velocity, Alight Motion, beat-sync music edits | Beat-impact shake, scale punch, whip-blur (`12–25 px`), dutch tilt/sway, alternating whips (ping-pong allowed), exposure/chromatic flash, 3D spatial lyrics ([amv-pmv-velocity.md](./references/amv-pmv-velocity.md)) | Clipper subtitle boxes, WCAG SaaS pills, `<OversizedCursor />`, Foley `click` over music, rigid `rot=0°` Horizon Lock |
| **`editorial-story`** | Scrapbook, Polaroid 3D, iOS Story / Lyric UI | Living Hold, optical blur, single-platform lock, halftone/craft cohesion, clean-frame handoff | Generic clipper subtitle bars, mixed chat/notification platforms |
| **`product-explainer`** | SaaS, Keynote, Corporate, Infographics, 3D Science | C1 zero-overshoot `splineAt`, `blur <= 3.8 px`, Horizon Lock (`rot=0°`), 1-way **Current**, `<OversizedCursor />`, WCAG pills, Bento/Grid/3D patterns, Foley + `-9 dB` ducking | Uncontrolled camera jitter/shake that hurts UI legibility |
| **`clipper-captions`** *(Opt-in ONLY)* | Podcast / talking-head clips, creator hooks | Word-by-word captions (`viral-creator-captions`), highlight pill, subtitle safe-zone | **NEVER default** for AMV, PMV, or music edits |

## 1. Measurable Living Hold & Camera Laws (Mode-Aware)
Never leave a readable hold completely frozen (`0.0 px/f`):
- **Living Hold (`>= 2` active micro-motions):** Breathing zoom (`1.00 -> 1.03–1.04`), phase-shifted `microBob(frame, idx)` float (`±12–18 px` or `±1.5°–3°`), or live UI motion (carousel, equalizer, caret).
- **For `product-explainer` / `editorial-story`:** Use **C1 Zero-Overshoot Spline (`splineAt` + `splineVelocityAt`)** clamping tangents to `0` on flat holds, `rot = 0°` on hero headlines, velocity blur only on fast whips (`>= 18 px/f`, capped `<= 3.8 px`), and **NEVER put `elastic`/`am_elastic` on cameras**. Target `flow-audit`: `mean_px_f: 6–12`, `spike_ratio: 15–35`, `dead_frame_pct < 25%`.
- **For `music-amv`:** Follow [references/amv-pmv-velocity.md](./references/amv-pmv-velocity.md) & [references/camera-and-am-forensics.md](./references/camera-and-am-forensics.md) — damped beat shake, dutch tilts, `12–25 px` whip-blur, and `~am_main` / `~am_entry` / `~am_exit` / `~am_pre_cut_whip` speed ramps are encouraged.

## 2. Modern Transitions & 19 Card / Grid / 3D Patterns
Rotate purposeful, story-motivated transitions ([references/transition-recipes.md](./references/transition-recipes.md)) and pick spatial choreography from [references/card-grid-3d-patterns.md](./references/card-grid-3d-patterns.md) (*2.5D/CSS 3D card grids & carousels stay here; real Three.js/Blender meshes, cutaways, or `@remotion/three` stages route to `motion-3d`*):
- **7 Modern Transitions:** iOS Recent Apps Card-Switcher (`~app_switch`), Whip-Pullback to 3D Room, 3D Spotlight-to-Elastic-Pullback, 35mm Film Strip Roll, Swipe-Up Lock Screen, Beat-Sync Scale Morph, Seamless TikTok/Reels Loop.
- **7 3D Card Layouts (`product-explainer` / `editorial-story`):** Coverflow 3D, Ferris Wheel, Cube Roll, Cylinder, Helix, Sphere, Z-Depth Tunnel.
- **5 Grid Animations (`product-explainer` / `editorial-story`):** Bento Grid Wave Reveal, Explode to Grid, Layout Morph (Grid → Carousel), Masonry Zoom Detail, Grid Recap Zoom-Out.
- **7 Tactile Interactions:** Card Stack Swipe, Fan Spread, Polaroid Drop Table, Card Flip 3D, Page Curl, Page Turn Book, Accordion Fold.
- **Seam Doctrine & Oversized Cursor ([references/seam-doctrine.md](./references/seam-doctrine.md)):** Always preserve **Axis Continuity** & anti-mirror **Z Scale-Sign** across cuts (`motion audit-seams ledger.json --json`). Enforce ONE dominant **Current** & `<OversizedCursor />` (`7cqw` / `4.6–5.5cqw`, tip pivot `21% 14%`, 1:2 click tap; adapted from `heygen-com/hyperframes`, Apache-2.0) in **`product-explainer`**; in **`music-amv`**, pass `--mode music-amv` to allow beat-synced alternating whips and omit the cursor.

## 3. UI Consistency, Optical Blur, Glass Calibration, Foley & Safe-Area
- **Single-Platform Lock & iOS Safe-Area (`editorial-story` / `product-explainer`):** Keep ONE platform per story (never mix iMessage & WhatsApp); reserve top `110–135 px` (`7–9%`) for Dynamic Island / status bar ([references/ui-blueprints.md](./references/ui-blueprints.md)).
- **Layered Optical Blur & Dark-Studio Glass Calibration:** Pair balanced obsidian dark-studio lighting with thin frosted Liquid Glass refraction and crisp diagonal bevels; layer stepped DoF, transition rack-focus, directional/radial zoom blur, and text blur-in/out ([references/ui-blueprints.md](./references/ui-blueprints.md)).
- **WCAG `readableInk(surface, preferred)`:** Enforce `>= 4.5:1` contrast automatically on tinted cards and pills (`product-explainer` / UI).
- **Event-Driven Foley & Auto-Ducking (`product-explainer` / voiceover edits ONLY):** Pair visual impacts with matched material Foley (`paper_feed`, `ink_stamp`, `hinge_latch`, `flap_train`, `glass_contact`, `click`, `pop`, `whoosh`); duck BGM `-9 dB` under voiceover. Never fire random clicks over a `music-amv` track.

## 4. 12 Visual Style Packs & Standalone Fallbacks
Full inline hex palettes, shadows, fonts, curves, and standalone Python `compute_min_safe_zoom()` live in [references/style-tokens-inline.md](./references/style-tokens-inline.md):
- Core 7: `whatsapp-neopop` · `editorial-scrapbook` (anti-AI halftone silhouettes, selective craft-desk, album-cover stamps/clippings, & text-only fast font cycling) · `velocity-am-beat` *(default for `music-amv`)* · `saas-product-launch` · `vox-documentary` · `viral-creator-captions` *(opt-in ONLY for `clipper-captions`)* · `brutalist-y2k-poster`.
- Editorial & Tech 5: `apple-keynote-cinema` · `swiss-international` · `terminal-cli` · `risograph-zine` · `blueprint-technical`.
- **Optional Monorepo Accelerators:** `motion overscan --json`, `motion sound bed --mood keynote`, `motion sound sfx --sfx-type ink_stamp`, `motion audit-geo`, `motion audit-seams`, `motion learn am-xml`, and `motion_studio.tracker3d` (**planar scenes only**, `<= 1.5 px` RMS).

## References
- AMV / PMV / Velocity Beat-Sync Guide (`music-amv`): [references/amv-pmv-velocity.md](./references/amv-pmv-velocity.md)
- Seam Doctrine (Vector Law, Z Scale-Sign, Current, Oversized Cursor): [references/seam-doctrine.md](./references/seam-doctrine.md)
- 19 Card, Grid & 3D Patterns + Foley Map: [references/card-grid-3d-patterns.md](./references/card-grid-3d-patterns.md)
- After Effects → KINE/Remotion & QA Map: [references/ae-to-engine-map.md](./references/ae-to-engine-map.md)
- Transition Recipe Book: [references/transition-recipes.md](./references/transition-recipes.md)
- UI, Optical Blur & Glass Calibration Blueprints: [references/ui-blueprints.md](./references/ui-blueprints.md)
- Inline 12 Style Tokens & Overscan Formula: [references/style-tokens-inline.md](./references/style-tokens-inline.md)
- Deep Forensics & Style Notes: [camera-and-am-forensics.md](./references/camera-and-am-forensics.md), [style-editorial-scrapbook.md](./references/style-editorial-scrapbook.md), [style-whatsapp.md](./references/style-whatsapp.md)
```
