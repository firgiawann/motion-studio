# Knowledge 01: Motion Director & Camera Craft

## Skill: `motion-director`

```markdown
---
name: motion-director
description: Master motion graphics director and adaptive orchestration workflow (replaces chunked-3s). Provides an Engine Decision Matrix (KINE vs Remotion vs 3D Explainer vs Web Preview), Stage 0 audio beat and vocal-onset mapping, Dual-Mode QA (Fast Polish 16-frame + Transition-Peak QA vs Strict -Ndetik 10-frame micro-iterations @ 30fps), Zero Badge clean-frame audit, and optional recursive learning.
license: MIT
---

# Motion Director (Engine Routing, Stage 0 Audio Map & Dual-Mode QA)

Master workflow skill that routes projects to the right engine first, locks timing to audio/vocals before slicing blocks, and enforces visual QA without stalling rapid chat iterations.

## 0. Engine Decision Matrix (Pick ONE Primary Engine First)

| Project Profile | Pick This Skill | Why |
| :--- | :--- | :--- |
| **Heavy iOS/macOS UI mockups, real Liquid Glass (`backdrop-filter`), complex card clipping (`overflow: hidden` Recent Apps), emoji/Unicode, multi-font, or maps** | **`motion-remotion`** | Native CSS glass, exact clipping, full Unicode/emoji & web fonts — zero DSL workarounds. |
| **Fast 2D/2.5D motion graphics, Polaroid 3D camera tracking, CPU-only beat-sync FX, or `.kine` / Alight Motion XML remake** | **`motion-kine`** | Deterministic CPU-SIMD rendering (`151 fx.*`, `cam3d`, `flow-audit`, zero GPU needed). |
| **3D cutaway science explainers, Zack D Films style reels, or transparent 3D hero prop generation** | **`motion-3d-explainer`** | Dedicated Three.js/Blender 3D cutaway & hybrid reel pipeline. |
| **Interactive browser preview (ONLY when user explicitly asks)** | HTML Preview | **Strict Rule:** Zero debug badges, HUD controls, or watermarks inside the video canvas. |

## Stage 0 — Audio Beat & Vocal-Onset Mapping (MANDATORY When Audio Exists)
- **Never cut blind on fixed `3.0s` boundaries** when music or vocals drive the edit (cuts will slice mid-phrase).
- Extract transients & map vocal phrase ends first (`kine audio-analyze audio.wav -o beats.json` or `ffmpeg`/`scipy` onset inspection), then align block boundaries to real musical/vocal phrases.

## Stage 1 — Plan & Build (Adaptive `-Ndetik` or Phrase-Aligned Blocks)
- Use `-1detik` / `-2detik` / `-3detik` when the user specifies strict chunked dissection, OR align blocks to mapped Stage 0 musical phrases.
- Optional monorepo accelerator: `motion plan --dur 12 --block 3 --style editorial-scrapbook --json` (if `motion` CLI is not installed, write a plain `NOTE.TXT` block plan directly — no monorepo required).
- Carry camera state (`pos`, `zoom`, `rot`, active `overhang=`) continuously across block boundaries.

## Stage 2 — Dual-Mode Visual QA (Choose Mode by Task)

### Mode 1: Fast Polish Mode (Rapid Chat Iterations)
1. Render **1 labeled contact sheet (16 frames)** covering every scene **PLUS mandatory Transition-Peak QA** frames at **`t_cut - 0.15s`**, **`t_cut`**, and **`t_cut + 0.15s`** (catches card-clipping overflow, blank 3D frames, and mid-cut pops immediately).
2. Inspect the sheet visually via `view_file` before delivering to the user.

### Mode 2: Strict Production Mode (Reference Remake / `-Ndetik`)
1. Extract & inspect **10-frame strips @ full 30fps** (never drop to 10fps, never cram 30 frames into 1 PNG) with `--pre-roll 0.5s` on block 2+.
2. Enforce Zero-Laziness Law (full protocol in [references/chunked-protocol.md](./references/chunked-protocol.md)).

## Core Visual QA Gate (Must Pass Before Delivery)
- [ ] **Transition-Peak QA:** Inspected `t_cut ± 0.15s` — zero clipping leaks, blank frames, or frozen cuts.
- [ ] **Living Hold:** No dead static holds (`flow-audit`: `dead_frame_pct < 25%`, `>= 2` micro-motions active).
- [ ] **Horizon Lock & Overscan:** `rot = 0°` on readable text/UI holds; zero black canvas border leaks.
- [ ] **Single-Platform & UI Safe-Area:** No mixed chat/notification platforms; iOS `< Back` clears Dynamic Island.
- [ ] **Zero Badge / Clean Frame:** Zero preview HUDs, debug overlays, or placeholder labels inside exported MP4.
- [ ] **Exact Frame/Audio Parity:** Verify via `ffprobe` (`<= 1 frame` delta); never silently truncate with `ffmpeg -shortest`.

## Stage 3 — Optional Recursive Learn
- When running inside the `motion-studio` monorepo, distill newly verified curves/rigs via `motion learn am-xml ...` → `motion learn promote <id>` into `library/learned/` (never overwrite core `library/`).
```

## Skill: `motion-craft`

```markdown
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
```
