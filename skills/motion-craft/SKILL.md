---
name: motion-craft
description: Self-contained camera choreography, Living Hold micro-motion targets, modern transition recipe book (iOS Recent Apps switcher, 35mm film roll, 3D spotlight pullback, swipe-up lock screen), UI consistency blueprints, Alight Motion XML forensics, planar 3D tracking, and 7 visual style packs (replaces motion-camera-craft, style-whatsapp, and style-editorial-scrapbook). Works standalone without monorepo dependencies.
license: MIT
---

# Motion Craft (Living Hold, Transition Recipes, UI Consistency & 7 Style Packs)

Cross-engine choreography and visual design skill usable in **KINE**, **Remotion**, or **Three.js** — with inline tokens and formulas bundled in `references/` so it works standalone without any monorepo CLI.

## 1. Measurable Living Hold Rule (Anti-Dead-Frame Standard)
Never leave a readable hold completely frozen (`0.0 px/f`):
- Keep **`>= 2` subtle micro-motions active** during every text/UI hold:
  - Breathing zoom (`scale: 1.00 -> 1.03–1.04`) or slow Z-drift (`+12..35` units on `~cont_drift`)
  - Soft vertical float (`pos.y ±12–18 px`) or gentle tilt (`rot ±1.5°–3°`, returning to `0°` on hero headlines)
  - Live UI life: gliding gallery carousel, pulsing Apple Music equalizer bars, blinking typewriter caret, or drifting perimeter doodles.
- **Target `flow-audit` Telemetry (Editorial / Smooth Edits):** `mean_px_f: 6–12`, `spike_ratio: 15–35`, `dead_frame_pct < 25%`.
- **Smooth Flow Default:** Use `smooth_bell`, `balanced_flow`, `silky_out`, `soft_entry`, `soft_exit`, `cont_drift`, `app_switch`. **NEVER put `elastic`/`am_elastic` on cameras.**

## 2. Modern Transition Recipe Book (Stop Repeating Whip-Pans!)
Rotate purposeful, story-motivated transitions (exact timing, curves & anti-overflow clipping in [references/transition-recipes.md](./references/transition-recipes.md)):
1. **iOS Recent Apps Card-Switcher:** Shrink (`1.0 -> 0.78`, `r: 0 -> 44`, `~app_switch`), glide left, expand incoming app (`clip=true` or `overflow: hidden`).
2. **Whip-Pullback to 3D Room:** `~soft_exit` (`overhang=0.35s`) into pre-placed `cam3d` room (`pos.z: 520 -> 1200`, `~silky_out`).
3. **3D Spotlight-to-Elastic-Pullback:** Tight hero Polaroid (`rot.y = -18deg`) → wide pullback (`~balanced_flow`) + `~am_card_fan` scatter (`~am_elastic` on cards only).
4. **35mm Film Strip Roll:** Perforated `#111111` strip sliding across frame bar with brief `0.18` exposure flash.
5. **Swipe-Up Lock Screen:** Liquid Glass clock + matching notification lifts up (`~app_switch`) while wallpaper sharpens into app.
6. **Beat-Sync Scale Morph:** `~am_pre_cut_whip` (`0.22s`) → beat cut → `~fast_settle` (`0.28s`) + brief chromatic zoom decay.

## 3. UI Consistency, iOS Safe-Area & Organic Scatter
Full blueprints in [references/ui-blueprints.md](./references/ui-blueprints.md):
- **Single-Platform Lock:** Keep ONE platform per story (iMessage chat ↔ iMessage lockscreen banner; WhatsApp ↔ WhatsApp — never mix unless scripted).
- **iOS Safe-Area Top Reserve:** Keep top `110–135px` (`7%–9%` height) for status bar / Dynamic Island so `< Back` and headers start cleanly below (`y >= 150px`).
- **Messy Organic Polaroid Scatter:** Rotate surrounding Polaroids `±8°–20°` across varied depths (`Z = -220..+40`) while keeping the central reading safe-zone clear.

## 4. 7 Visual Style Packs & Standalone Fallbacks
Full inline hex palettes, shadows, fonts, curves, and standalone Python `compute_min_safe_zoom()` live in [references/style-tokens-inline.md](./references/style-tokens-inline.md):
- `whatsapp-neopop` · `editorial-scrapbook` · `velocity-am-beat` · `saas-product-launch` · `vox-documentary` · `viral-creator-captions` · `brutalist-y2k-poster`.
- **Optional Monorepo Accelerators:** When inside `motion-studio`, you may also run `motion overscan --json`, `motion sound bed|whoosh -o out.wav`, `motion learn am-xml <file.xml>`, and `motion_studio.tracker3d` (**planar scenes only**, `<= 1.5 px` RMS). If unavailable, use the inline formulas in `references/` or `ffmpeg` directly.

## References
- Transition Recipe Book: [references/transition-recipes.md](./references/transition-recipes.md)
- UI & Safe-Area Blueprints: [references/ui-blueprints.md](./references/ui-blueprints.md)
- Inline Style Tokens & Overscan Formula: [references/style-tokens-inline.md](./references/style-tokens-inline.md)
- Deep Forensics & Style Notes: [camera-and-am-forensics.md](./references/camera-and-am-forensics.md), [style-editorial-scrapbook.md](./references/style-editorial-scrapbook.md), [style-whatsapp.md](./references/style-whatsapp.md)
