---
name: style-editorial-scrapbook
description: Tactile Editorial Scrapbook and Apple OS Collage motion graphics design system for KINE Engine and Remotion. Covers Polaroid lyric collages, crumpled graph-paper/gingham/denim craft surfaces, Figma/Keynote selection-box typography, iOS text-highlight animations, 5-pass Prismatic Reflective iOS 26 Liquid Glass clocks (Nunito-Bold, zero drop shadow), 4.xml 3D overlapping macOS Sequoia Tab-Window Decks, 8-filter Instagram Story color grades, authentic iPhone-tone photo dumps, anti-AI scrapbook cohesion rules, and Python asset/rigging helpers (motion_studio.fx_assets, motion_studio.rigging). Use with kine, chunked-3s, and motion-camera-craft whenever building editorial scrapbook or Apple OS collage motion graphics.
---
# Editorial Scrapbook Style (Tactile Paper, iOS 26 Liquid Glass & Apple OS Collage Motion System)

Modular style skill and bundled asset toolkit designed to work directly on top of **`kine`**, **`chunked-3s`**, **`motion-camera-craft`**, and **Remotion**.

## When to Use

- Lyric videos, memory recaps, birthday tributes, or nostalgic storytelling edits built around Polaroid photos, tactile paper surfaces, and Apple OS storytelling (iMessage, Instagram Reels/Story, iOS Action Sheet, macOS Sequoia Finder/Safari stacks).
- Editorial aesthetic motion graphics combining real-world craft textures (graph paper, gingham plaid, stitched denim) with native Apple/iOS 26 Liquid Glass UI cards and reflective lockscreen clocks.
- Calm, readable, rhythm-synced kinetic typography pairing clean geometric sans-serif with condensed or italic editorial serif.
- Continuous 3D PoV camera tracking (`cam3d` or Remotion 3D camera rig) with authentic iPhone camera-roll photography.

## Visual DNA & Measured Palette

- **Primary Canvas (Crumpled Graph Paper):** Warm Paper Base `#FCF7F4`, subtle grid lines `#F6F1EC` with soft diagonal paper-crease shadows and gentle warm edge vignette `#ECE5E0`.
- **Secondary Tactile Surfaces:** Warm Gingham Plaid `#E6D4C6` and Stitched Denim `#A3AAB1` (flip headline ink to `#FFFFFF` on denim).
- **Outro Canvas Options:** Minimalist Warm Cream (`#F8F1EC`) for poetic serif + Liquid Glass Music Pill + iOS Dock, or Minimal Dark Creator Credit (`#0A0A0A`) with centered handle + muffled low-pass audio fade-out (`lowpass=f=680:poles=2` + `afade=t=out:curve=qsin`).
- **Typography Ink:** Deep Warm Black `#030000` / `#141414` on light surfaces; `#FFFFFF` on denim/dark; muted warm gray `#7A7571` for secondary italic words.
- **OS & Editorial Accents (Use Sparingly, 1-2 per Beat):** Figma Vector Selection Blue `#1A78E9`, iOS Text Highlight `#C7D8EE`, macOS Folder Yellow `#FABB13`, Apple Maps Pin & Rose `#E1163E` / `#F2355B`, Warm Amber `#EF9D33`.
- **Shadow Philosophy:** Soft diffused shadows (blur `14px-24px`, opacity `0.12-0.22`) under Polaroids, OS cards, folders, and cutouts. Never hard 0-blur comic shadows. **Exception: iOS 26 Liquid Glass Clock numerals MUST have ZERO drop shadow.**

## Strict Asset Policy & Anti-Slop Photography

1. **Authentic Media vs. OS UI PNGs:** Keep authentic user photos strictly inside photo/card/reels/story slots; never invent placeholder faces or swap user photos with AI slop. For crisp OS UI chrome (iMessage, Action Sheet, macOS Sequoia window bars, Safari/Finder icons), use clean vector/HTML/Canvas rendering or transparent PNG cutouts.
2. **Consistent Character & Variety (When Generating Photos):** Pass the hero candid portrait in `image_references` across solo + group + lifestyle shots (`9-11` distinct photos). Avoid HDR orange/teal or plastic skin; apply unified camera-roll post-grade (`Color 0.88x`, `Contrast 0.95x`, subtle shadow lift `0.022`, fine grain `sigma ~ 0.008`).
3. **Tactile Cutout Props:** Generate props on pure `#FFFFFF` and extract transparent RGBA PNGs via border-only flood-fill (preserving interior whites).

## Core Component Grammar

### 1. 5-Pass Prismatic Reflective iOS 26 Liquid Glass Clock (`Nunito-Bold`, ZERO Drop Shadow)
For Lock Screen / Reels clock numerals (e.g., `22 / 03` stepping to `22 / 06` on beats):
1. **Optical Lens Refraction:** Magnify background portrait `~1.08x`, apply subtle radial lens displacement (`scale=18` in SVG `feDisplacementMap` or radial warp in Python) + frosted blur (`stdDeviation=4.6`), clipped strictly inside the glyph mask.
2. **Milky-Pearl Gradient Wash:** Soft vertical translucent white-pearl interior fill (`0.34 -> 0.14` alpha).
3. **Animated Diagonal Specular Reflection Sheen:** Sweeping bright highlight band moving across the numerals.
4. **Prismatic Chromatic Edge Dispersion:** Subtle `±1.2px` offset cool-cyan / warm-pearl rim dispersion.
5. **Crisp Dual-Weight White Fresnel Catchlight Bevel:** Upper-left bright white inner bevel + lower-right cool prism catchlight, with **ZERO drop shadow** behind the glass numerals.
*(Automated via `motion_studio.fx_assets.build_liquid_glass_clock()`.)*

### 2. 4.xml 3D Overlapping macOS Sequoia Tab-Window Deck & Safari 3D Folder Match-Cut
- Render stacked macOS Sequoia windows holding a **continuous pixel-locked portrait** across overlapping frames.
- Dismiss top cards along curved non-linear wrist-flick arcs using 4.xml curves (`stackExit (0.56, 0, 0.18, 1)`, `stackUp1 (0.42, -0.04, 0.20, 1.06)`, `stackUp2 (0.44, 0, 0.22, 1.07)`).
- Transition into Safari 3D by miniaturizing the final window into a macOS yellow folder (`#FABB13`) caught smoothly inside the incoming 3D perspective browser window.

### 3. Authentic 8-Filter Instagram Story Color-Grade System
Lock the subject portrait/mirror frame and cycle beat-synced color grades (`~100-200ms` per hit) with centered thin-sans filter labels:
- **`Paris`** (soft dreamy warm rose lift), **`Los Angeles`** (golden-hour saturation + sepia warmth), **`Oslo`** (cool Nordic desaturated slate-blue), **`Cairo`** (rich amber desert warmth), **`Lagos`** (vibrant sunset peach-magenta), **`Melbourne`** (crisp high-clarity cool-neutral editorial contrast), **`Tokyo`** (high-contrast monochrome B&W), **`Rio de Janeiro`** (bold tropical orange-to-violet duotone wash).
*(All 8 grades are automated via `motion_studio.fx_assets.generate_ig_filters()`.)*

### 4. Scrapbook Polaroids, Selection Wrappers & iOS Cards
- **Polaroid Rings:** Pre-place Polaroids flat on the desk (`Z=0`) from frame 0 so camera pullback reveals them naturally.
- **Design-Tool Typography:** `#1A78E9` Figma vector box with 8 white-filled handles, and live `#C7D8EE` iOS text-selection highlight sweep (placed at `Z=-2` behind `Z=0` text so ink stays razor-sharp).
- **iOS UI Cards:** Liquid Glass Music Player Pill (`rgba(255,255,255,0.52-0.68)`, `backdrop-filter: blur(22px) saturate(190%)`), Liquid Glass iOS Dock, Apple Maps pin + cutout car, Instagram 3x3 profile grid, and enlarged iMessage screen with full 4-row QWERTY keyboard.

### 5. Anti-"AI Look" Editorial Scrapbook Cohesion
- **Unified Vintage Newspaper Halftone Silhouettes:** When depicting human subjects without user-supplied photos, avoid glossy or cartoonish AI character faces. Use unified torn-newspaper halftone ink silhouettes, and separate animated silhouette layers when the lyric describes motion (e.g., a girl silhouette physically walking away and shrinking in 3D Z-depth from a stationary boy silhouette).
- **Selective Craft-Table Surfaces:** Keep clean cream graph paper (`#FCF7F4`) and deep midnight indigo as the primary breathing canvases. Reserve warm sunlit wooden study desk + angled green self-healing cutting mat (paired with minimal stationery: pencil, eraser, binder clip, steel ruler, sunlit corner foliage) **only for chosen highlight scenes**—never force wood/cutting mat onto every scene.
- **Tactile Album-Cover Ephemera:** Place track cover art not only inside spinning-vinyl audio player cards, but also as **serrated vintage postage stamps** (with postmark ink) and **hand-torn halftone newspaper clippings** kept strictly clear of lyrics.
- **Torn-Paper Lyric Cutouts & Fast-Tempo Text-Only Cycling:** Generate lyric lines as rough torn-paper cutouts that shrink and recede in Z when the next line enters. During fast-tempo multi-font cycling (`~0.28–0.32s` per beat across 4 torn-paper / slab-serif / italic kraft / ransom-note styles), cycle **only the lyric text fonts** while keeping the hero visual calm and free of extra swapping ornaments.

## Rendering Guardrails (KINE v10.3.x & Remotion 4.x)

- **Remotion Native Render:** When working with an existing Remotion template, render natively with `--scale=1.5` (`720×960` -> `1080×1440`) rather than rewriting `.tsx` into `.kine` DSL.
- **KINE DSL Guardrails:** Use `opacity=` (never `alpha=`), keep all `[t0..t1]` intervals in **global timeline seconds** (`scene.at + local_t`), enforce globally unique SSA `#entity_id` per scene, use relative `img src="..."` paths, cache decoded linear RGBA32F sprites in RAM, and mux audio via `ffmpeg -c:v copy -c:a aac -b:a 192k -movflags +faststart`.

## Reusable Python Helpers (`motion_studio`)

Import these built-in Python modules from `packages/motion-studio/motion_studio/`:

- **`motion_studio.fx_assets`** — Optical FX & asset generators:
  - Soft bokeh backdrops: `make_bokeh_backdrop(src_path, dst_path, width=1080, height=1440, blur_r=36.0, brightness=0.72)`.
  - Zero-shadow refractive iOS 26 Liquid Glass clock PNGs: `build_liquid_glass_clock(portrait_path, dst_path, top_str="22", bot_str="03", width=540, height=720, font_size=160)`.
  - All 8 authentic Instagram Story filter grades: `generate_ig_filters(src_path, out_dir)` (plus 3D `.cube` LUT export via `write_cube_lut(...)`).
- **`motion_studio.rigging`** — Camera rigging, overscan & muffled outro audio helpers:
  - Low-pass muffled outro audio processing (`lowpass=f=680:poles=2` + `afade=t=out:curve=qsin`): `make_muffled_outro_audio(src, dst, fade_sec=2.5, cutoff_hz=680)`.
  - Zero-black-canvas overscan, dynamic pendulum sway, C1 spline & Living Hold micro-motion: `compute_min_safe_zoom(...)`, `eval_dynamic_pendulum(...)`, `spline_at(...)`, `micro_bob(...)`, `readable_ink(...)`.
