# Knowledge 02: Motion Craft, Choreography & Style Packs

## Skill: `motion-craft`

```markdown
---
name: motion-craft
description: Self-contained Creative Mode grammar (music-amv, editorial-story, product-explainer, opt-in clipper-captions), Living Hold microBob, C1 zero-overshoot splineAt, 19 3D card/grid/interaction patterns, 7 modern transitions, layered optical blur & dark-studio Liquid Glass, anti-AI scrapbook cohesion, Foley SFX, UI blueprints, WCAG readableInk, AM XML forensics, and 12 style packs (replaces motion-camera-craft, style-whatsapp, and style-editorial-scrapbook).
license: MIT
---

# Motion Craft (Creative Modes, Choreography, Transitions & 12 Style Packs)

Cross-engine visual craft companion (**not a standalone renderer** — co-load with `motion-kine` or `motion-remotion`). Load **only the 1 reference file matching your active `creative_mode`** to save context tokens.

## 0. Creative Mode Table (Single Source of Truth)
Lock one `creative_mode` before applying any motion, camera, caption, or audio rule:

| `creative_mode` | Best For | Active Motion Grammar | Explicitly Banned | Read Only |
| :--- | :--- | :--- | :--- | :--- |
| **`music-amv`** | AMV, PMV, Velocity, Alight Motion, beat-sync music edits | Beat shake, scale punch, whip-blur (`12–25 px`), dutch tilt/sway, alternating whips (ping-pong OK), exposure/chromatic flash, 3D spatial lyrics | Clipper subtitle boxes, WCAG SaaS pills, `<OversizedCursor />`, Foley `click` over music, rigid `rot=0°` Horizon Lock | [amv-pmv-velocity.md](./references/amv-pmv-velocity.md) |
| **`editorial-story`** | Scrapbook, Polaroid 3D, iOS Story / Lyric UI | Living Hold, optical blur, single-platform lock, halftone/craft cohesion, clean-frame handoff | Generic clipper subtitle bars, mixed chat/notification platforms | [style-editorial-scrapbook.md](./references/style-editorial-scrapbook.md) or [ui-blueprints.md](./references/ui-blueprints.md) |
| **`product-explainer`** | SaaS, Keynote, Corporate, Infographics, 3D Science | C1 zero-overshoot `splineAt`, `blur <= 3.8 px`, Horizon Lock (`rot=0°`), 1-way **Current**, `<OversizedCursor />`, WCAG pills, Bento/Grid/3D patterns, Foley + `-9 dB` ducking | Uncontrolled camera jitter/shake that hurts UI legibility | [card-grid-3d-patterns.md](./references/card-grid-3d-patterns.md) / [ui-blueprints.md](./references/ui-blueprints.md) |
| **`clipper-captions`** *(Opt-in ONLY)* | Podcast / talking-head clips, creator hooks | Word-by-word captions (`viral-creator-captions`), highlight pill, subtitle safe-zone | **NEVER default** for AMV, PMV, or music edits | [style-tokens-inline.md](./references/style-tokens-inline.md) |

## 1. Living Hold, Camera Physics & Anti-Vanilla-HTML Law
- **Anti-Vanilla-HTML & Anti-Reference-Crop Law (Hard Ban):** Whether authoring `.kine`, Remotion `.tsx`, or HTML Workbench stages, **NEVER** ship generic vanilla `easeOutCubic` hard-cut HTML/div slideshows. Always drive motion with calibrated curves (`~am_main`, `~am_pre_cut_whip`, `~am_entry`, `~smooth_bell`, `~silky_out`, or `@motion-studio/sdk` `PRESETS`/`splineAt`), continuous spatial camera carry (no flat hard cuts unless beat-motivated), Z-depth parallax, and directional whip blur. Never crop raw frames out of reference videos as final remake artwork or ship crude PIL shapes (follow the 3-Tier Asset Sourcing Law: User → Nano Banana 3 → Relevant web photos/clips into `assets/`).
- **Living Hold (`>= 2` active micro-motions):** Never leave readable holds frozen (`0 px/f`); pair breathing zoom (`1.00 -> 1.03–1.04`), phase-shifted `microBob(frame, idx)` (`±12–18 px` or `±1.5°–3°`), or live UI motion.
- **`product-explainer` / `editorial-story`:** C1 zero-overshoot `splineAt` + `splineVelocityAt`, `rot = 0°` on hero headlines, velocity blur only on fast whips (`>= 18 px/f`, capped `<= 3.8 px`), never `elastic` on cameras.
- **`music-amv`:** Follow [amv-pmv-velocity.md](./references/amv-pmv-velocity.md) — damped beat shake, dutch tilts, `12–25 px` whip-blur, and `~am_main` / `~am_entry` / `~am_exit` / `~am_pre_cut_whip` speed ramps.

## 2. Transitions, 19 Card/Grid/3D Patterns & Seam Continuity
- **7 Modern Transitions** ([transition-recipes.md](./references/transition-recipes.md)): iOS Recent Apps Card-Switcher (`~app_switch`), Whip-Pullback to 3D Room, 3D Spotlight-to-Elastic-Pullback, 35mm Film Strip Roll, Swipe-Up Lock Screen, Beat-Sync Scale Morph, Seamless Loop.
- **19 Spatial Patterns** ([card-grid-3d-patterns.md](./references/card-grid-3d-patterns.md)): 7 3D Card Layouts (Coverflow, Ferris Wheel, Cube Roll, Cylinder, Helix, Sphere, Z-Tunnel), 5 Grid Animations (Bento Wave, Explode, Grid→Carousel Morph, Masonry Zoom, Grid Recap), 7 Tactile Interactions (Card Stack Swipe, Fan Spread, Polaroid Drop Table, Card Flip 3D, Page Curl, Page Turn Book, Accordion Fold). *Real Three.js/Blender meshes route to `motion-3d`.*
- **Seam Continuity** ([seam-doctrine.md](./references/seam-doctrine.md), adapted from `heygen-com/hyperframes`, Apache-2.0): Preserve **Axis Continuity** and anti-mirror **Z Scale-Sign** across cuts. Enforce 1-way **Current** & `<OversizedCursor />` in `product-explainer`; relax ping-pong whips and omit the cursor in `music-amv`.

## 3. UI Lock, Glass Calibration, WCAG & Foley (Non-AMV)
- **Single-Platform Lock & iOS Safe-Area (`editorial-story` / `product-explainer`):** One platform per story (never mix iMessage & WhatsApp); reserve top `110–135 px` (`7–9%`) for Dynamic Island ([ui-blueprints.md](./references/ui-blueprints.md)).
- **Dark-Studio Glass & Optical Blur:** Obsidian low-ambient lighting + subtle frosted Liquid Glass refraction + diagonal bevels; layer stepped DoF, rack-focus, directional whip blur, and text focus-in/out.
- **WCAG `readableInk(surface, preferred)`:** `>= 4.5:1` contrast on tinted cards/pills (`product-explainer` / UI).
- **Event-Driven Foley (`product-explainer` / voiceover ONLY):** Bind `paper_feed`, `ink_stamp`, `hinge_latch`, `flap_train`, `glass_contact`, `click`, `pop`, `whoosh` to impact frames; duck BGM `-9 dB` under voiceover. Never overlay clicks on `music-amv`.

## 4. 12 Visual Style Packs (Tokens in [style-tokens-inline.md](./references/style-tokens-inline.md))
- **Core 7:** `whatsapp-neopop` · `editorial-scrapbook` · `velocity-am-beat` *(default `music-amv`)* · `saas-product-launch` · `vox-documentary` · `viral-creator-captions` *(opt-in `clipper-captions` only)* · `brutalist-y2k-poster`.
- **Editorial & Tech 5:** `apple-keynote-cinema` · `swiss-international` · `terminal-cli` · `risograph-zine` · `blueprint-technical`.

## References (Load Only What Your Mode Needs)
- `music-amv`: [amv-pmv-velocity.md](./references/amv-pmv-velocity.md) · [camera-and-am-forensics.md](./references/camera-and-am-forensics.md)
- `editorial-story`: [style-editorial-scrapbook.md](./references/style-editorial-scrapbook.md) · [style-whatsapp.md](./references/style-whatsapp.md) · [ui-blueprints.md](./references/ui-blueprints.md)
- `product-explainer`: [card-grid-3d-patterns.md](./references/card-grid-3d-patterns.md) · [seam-doctrine.md](./references/seam-doctrine.md) · [ui-blueprints.md](./references/ui-blueprints.md)
- Shared lookups: [transition-recipes.md](./references/transition-recipes.md) · [style-tokens-inline.md](./references/style-tokens-inline.md) · [ae-to-engine-map.md](./references/ae-to-engine-map.md)
```
