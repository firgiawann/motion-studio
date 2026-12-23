---
name: style-whatsapp
description: Neo-pop WhatsApp Style motion graphics design system (v1 Flat-Pop & v2 2.5D Card Storytelling) distilled from 5 reference edits (591834, 591831, 591833, 591832, 591830). Use with kine and chunked-3s whenever the user asks for "WhatsApp Style", playful flat-pop chat/lyric motion graphics, neo-brutalist UI bubble edits, WA Story/notification transitions, hard-shadow rounded badges, or vibrant green/cream kinetic typography.
---
# WhatsApp Style (Neo-Pop Chat & UI Motion System)

Modular style skill designed to work directly on top of **`kine`** (engine, 151 `fx.*` effects, Smooth Flow curves) and **`chunked-3s`** (per-block 10-frame build and pixel audit workflow). Do not modify `kine` or `chunked-3s`; apply this skill's rules inside every block.

## Compositional Modes

Pick one primary mode per edit (or chapter) to keep motion coherent:

- **Classic Flat-Pop (v1):** High-energy kinetic lyrics, beat-synced color flips, iris/wave wipes, and crisp hard-offset neo-pop cuts.
- **Cinematic 2.5D Card Storytelling (v2):** Calmer, reader-friendly story and chat edits using soft optical dissolves, aspect-preserving expansions, 2.5D card flips, and breathing room for reading without dizziness.

## Visual DNA & Measured Palette

Every frame favors high-contrast, crisp neo-brutalist flat-pop clarity over soft photorealistic blur or muddy gradients:

- **Canvas Bases:** Warm Cream `#FCF4EC` (primary default), Pure White `#FCFCFC` (UI list/modal screens), Soft Mint `#E4FCDC` / `#D4FCA4` (outgoing chat bubble or gallery backdrop).
- **Primary Brand Accent:** WhatsApp Green `#2CD464` / `#2CCC5C` (full-canvas flip scenes, primary badges, outgoing bubbles, active buttons, icon highlights).
- **Editorial Pop Rotation (multi-scene lyric/story videos):** Pastel Pink `#E4A4B4`, Warm Marigold `#ECBC5C`, Coral Peach `#E48464`, Sky Blue `#63B3ED`, Berry Red `#E04A4A`, Lavender accent text.
- **Ink & Outlines:** Deep Charcoal `#1A1A1A` / `#262626` for body/hero text and crisp `2.5px-4px` solid black strokes (`#0A0A0A`) outlining shapes, bubbles, badges, photo cards, and floating doodles.
- **Hard-Offset Drop Shadow (Signature Tactile Look):** Solid black `#000000` with `0` blur, offset `(+6px, +8px)` to `(+10px, +12px)` on rounded badges, typing bars, chat bubbles, UI modals, and accented hero words. Avoid soft smeared gray shadows on flat cream/green backgrounds.
- **Subtle Print Warmth:** Light corner halftone dot pattern (`fx.dots2`, low opacity `0.06-0.12`) optional on full-color editorial backgrounds.

## Core Component Grammar

Build UI elements as modular native vectors (`rrect`, `rect`, `circle`, `path`, `text`) rather than static flattened PNG pop-ups:

1. **Tilted Square Badge Tile:** Rounded square (`r=18-24`), WhatsApp Green fill, black stroke, hard-offset shadow, tilted `rot = -12deg` to `+12deg`. Holds a single hero glyph (number, monogram, lock, double-tick, music note, heart, or 3-dot indicator).
2. **Chat Bubbles & Live Typing Bar:**
   - Modern generous corners (`r=20-26`) with crisp dark strokes and clean hierarchy.
   - Incoming bubble (left tail): `#FCFCFC` fill + dark stroke + crisp text.
   - Outgoing bubble (right tail): `#E4FCDC` (soft mint) or `#2CD464` (green) fill + dark stroke.
   - Typing input pill: rounded white pill with hard-offset shadow, live typewriter reveal (`reveal=0..1 cursor="|"` or `"_"`), optional scramble burst (`fx.textrand`) before resolving.
   - Natural timestamps: vary clocks realistically across scenes (e.g., `07:18` → `08:14` → `13:47` → `19:24` → `21:05`), never repeating identical or mechanical `+1 min` times.
   - Photo chat card: rounded photo container (`img` with strict `fit=cover`) + black stroke + circular emoji reaction badge anchored on bottom-left corner (`at=#card.sw`). Never stretch or squash photos in cards, story frames, or expanding transitions.
3. **WhatsApp Native UI Screens (for UI storytelling):**
   - Chat list (`Ask Meta AI or search` pill + filter chips) and incoming notification banners.
   - Overflow context menu (highlighted active row in `#2CD464`).
   - Meta AI dark rounded card (`#1F2428` with blue-cyan ring accent).
   - 3-column vertical rounded photo gallery framed in front of giant hollow/outlined kinetic typography.
   - Call / Schedule Call modal with clean rows and green action button.
4. **Perimeter Confetti / Doodle Layer:** Small black-outlined 4-point rounded stars, circles, triangles, and tiny music notes distributed around the safe outer margins (`15%-20%` perimeter). Keep the central hero reading zone completely clear.

## Typography & Motion Rhythm (Measured Across 5 References)

- **Font Pairing:** Clean geometric bold sans-serif (`Inter` / `Poppins` / `Plus Jakarta Sans` style). Mix accent colors inside a single phrase (e.g., green or lavender key words paired with charcoal `#262626` or white `#FFFFFF` on green canvases).
- **Kinetic Entrance (Never Fade-Only):** Words enter with snappy slide + crisp hold, live typewriter caret, tracking settle, or word-by-word push. Keep `rot=0deg` on reading text (*Horizon Lock*).
- **Pacing & SFX:** Give story captions and chat bubbles calm breathing room; avoid rushed transitions. Pair visual taps and incoming/outgoing messages with matching subtle SFX.
- **Measured Shot Cadence & Velocity Profile:**
  - Lyric / story edits: longer holds (`5s-10s` per color world, `35%-67%` calm reading frames, `spike_ratio` ~`2.7x-5.2x`).
  - UI storytelling edits: brisker cadence (`~2.1s-2.2s` median shot duration, `~18%-30%` dead frames, higher continuous motion).
- **KINE Curve Mapping:**
  - Bubbles, UI modals, and hero word reveals: `~am_ui` (`bezier(0.34, 0, 0, 1)`) or `~soft_entry` (`bezier(0.12, 0.45, 0.18, 1.0)`).
  - Small badge tiles, stickers, and emoji reactions: `~elastic` or gentle `spring(...)` (**objects/badges only, never on camera**).
  - Continuous doodle/badge drift: procedural modifiers (`osc_mag`, `osc_freq`, `spin_rpm`) or `~cont_drift`.
  - Color-world switches & whips: `~soft_exit` + `overhang=` or crisp 1-frame beat-sync cut (`~step_beat`).

## Signature Transitions (Anti-PPT System)

Always render **Scene A and Scene B into isolated dual buffers** during transitions so incoming cards never leak early onto Scene A. Avoid raw full-width edge-to-edge slide pushes or sharp cover-ups that feel like PowerPoint.

### Calm Transitions (Use generously to prevent viewer dizziness)
- **Optical Drift Dissolve:** Blend subtle directional camera travel (left/right/up/down, shorter organic distance `15%-25%`) with smooth cross-dissolve and bell-shaped optical/directional blur (peaking mid-transition, zero blur at rest).
- **Rack-Focus Blur Dissolve:** Gentle crossfade through a light defocus peak for quiet reading handoffs.

### Expressive Motifs (Pick one per beat, don't stack heavy blurs)
- **Notification-Tap → WA Story Expand (v2):** Notification drops in → calm reading hold → gentle press + touch ripple + tap SFX → notification card expands smoothly (aspect-preserving, never squashed) into full-screen WA Story while the background softly defocuses.
- **Element-to-Scene Expand (v2):** A rounded hero card or UI element grows seamlessly into the next full scene.
- **2.5D Tactile Card Flip (v2):** Full scene lifts as a crisp 2D card in 3D space, spins cleanly showing a minimalist text-only credit back face (e.g., `@handle`) with subtle sheen and mid-spin blur, then lands on the next scene.
- **1-Frame Color-Flip Cut (v1):** Instant canvas background swap (e.g., Cream `#FCF4EC` to Green `#2CD464`) on a strong beat while keeping floating doodles alive for continuity.
- **Concentric Circle Iris Wipe (v1):** Expanding concentric circles (thick black ring + green core + mint center) blooming from center to reveal the next UI screen.
- **Liquid Wave Wipe (v1):** Horizontal wavy mask sweeping vertically between pastel chapters (`fx.wavewarp` on the boundary only, never distorting body text).
- **Shape/Dot Outro Morph (v1):** Scattered green circles/pills converge into a concentric typing bubble or clean WhatsApp emblem.

## 5-Layer Optical Recipe (`effect.md`, Clean Space First)

- **L1 Atmosphere:** Flat solid warm cream/pastel/green canvas + optional low-opacity corner `fx.dots2` halftone (`0.06-0.12`) + drifting perimeter doodles.
- **L2 Velocity:** Subtle bell-shaped directional/optical blur only during mid-transition travel, spins, or fast whips (`fx.motionblur`). Zero blur at rest so reading text stays razor sharp.
- **L3 Tactile Presence:** Crisp outlines + hard-offset `0`-blur drop shadows. Reserve soft glow/lens blur strictly for dark Meta AI cards, iris highlights, or defocused story backdrops.
- **L4 Optical Cut Glue:** Dual-buffer optical drift dissolve, notification/element expand, 2.5D card flip, 1-frame color-flip, concentric iris, or wavy wipe boundary.
- **L5 Finishing:** Minimal clean finish (tiny `fx.sharpen` or ultra-light `fx.filmgrain` `0.008-0.012`). Avoid heavy dark vignettes or muddy color grading that dulls the bright cream and green.

## Guardrails & Self-Audit Checklist

- **No PPT Slide Pushes or Early Card Leaks:** Keep travel short (`15%-25%`) with cross-dissolve + optical blur, and always isolate Scene A/B in dual buffers.
- **No Blurry/Flat Muddy Shadows:** Keep shadows on cards, bubbles, and badges crisp and hard-offset.
- **No Stretched Media or Mechanical Clocks:** Enforce `fit=cover` on every photo/clip (including expanding transitions) and vary chat timestamps naturally across scenes.
- **No Unstroked Floating Doodles or Cluttered Center:** Outline all decorative shapes in dark ink and keep them outside the primary reading zone.
- **No `~elastic` on Camera:** Use `cam2d` with clean snaps, subtle pans, or smooth zooms; save bounce strictly for small badges/stickers.
- **No Blurred Thin Serif or Muddy Text:** Keep body/lyric typography bold, high-contrast (APCA >= 60), calm to read, and razor sharp at rest.

## Orchestration with `kine` & `chunked-3s`

1. Load `kine` and `chunked-3s` alongside `style-whatsapp`.
2. Build in `chunked-3s` blocks (default `-3detik` or `-1detik` for fast UI cuts), logging mode (`v1`/`v2`), palette chapter, timestamp, badge/UI state, transition motif, and SFX cue per block in `NOTE.TXT`.
3. Preview every block with `kine preview-render` (10-frame strips at 30 fps) and audit shadow crispness, outline consistency, aspect ratios, dual-buffer transition cleanliness, text legibility, and reading rhythm before checking `[x]`.
