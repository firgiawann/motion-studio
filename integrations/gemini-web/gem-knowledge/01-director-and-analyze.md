# Knowledge 01: Motion Director & Reference Teardown (`motion-analyze`)

## Skill: `motion-director`

```markdown
---
name: motion-director
description: Master motion graphics director and adaptive orchestration workflow (replaces chunked-3s). Selects FAST PATH (default) vs STRICT PATH, locks Creative Mode via motion-craft, routes via Engine Decision Matrix (KINE vs Remotion vs motion-3d), auto-delegates reference teardowns to motion-analyze, runs Stage 0 audio beat/vocal mapping, Transition-Peak QA, Zero Badge audit, and mode-aware delivery.
license: MIT
---

# Motion Director (Path Selector, Engine Routing, Stage 0 Audio & Mode-Aware QA)

Lean orchestration skill. Lock `creative_mode` first (`motion-craft` §0), pick **FAST PATH** by default, route via the **Engine Triad** (`motion-director` + `motion-craft` + `motion-kine` primary), align to audio, build directly, and verify without token-burning bureaucracy.

## 0. Path Selector & Delivery Mode (Default = FAST PATH)

| Aspect | **FAST PATH (Default)** | **STRICT PATH (Opt-In / Reference)** |
| :--- | :--- | :--- |
| **Trigger** | Normal prompts, AMV/PMV, `<20s` edits, quick promos | Reference video supplied, *"bedah/analisis/remake"*, `-Ndetik`, or paid 3D build |
| **Files to Read** | This skill + **1 mode ref** (e.g. `amv-pmv-velocity.md`) + chosen engine skill | Also load `motion-analyze`, `brief-intake.md`, `chunked-protocol.md` as needed |
| **Questions** | **Max 1 question** ONLY if fatal info is missing; otherwise build immediately | Structured Brief Intake (`brief-intake.md`, max 1–3 questions/turn) |
| **Skip by Default** | `motion doctor`, `motion plan`, `audit-geo`, `audit-seams`, `flow-audit`, `motion learn` *(run only on error or request)* | Full teardown (`motion window`, Look-Frame Gate, `eval-video --finish --pairs-out`, optional `motion animatic`) |
| **QA Gate** | Quick Look-Frame / **1 compact contact sheet (`<=12` frames incl. `t_cut ± 0.15s`)** + `ffprobe` on export | 10-frame strips @ 30fps (`--pre-roll 0.5s`) + `eval-video --reference --finish --pairs-out` |

- **Delivery Mode (No-Premature-Render + Canvas-First):**
  - **`local_interactive` (Desktop/IDE):** Build + Look-Frame → auto-launch localhost (`motion studio <dir> --port 4310` or `npx remotion studio --props=project.json`) → **STOP; no full MP4 until asked** (top-bar **Export MP4** = 0-token export).
  - **`headless_vm` (Gemini Web/Canvas):** Never localhost. For `>12s` edits, build **interactive offline HTML Canvas preview FIRST** (shared `timeline.json`, synced audio, `0.5×`, `-1f/+1f`, scene pills) → export MP4 on *"export mp4"* (direct MP4 only for short/explicit requests).
- **5s Chromium Pre-Flight & Pilot Gate:** Test 1 Chromium frame (`<5s`) before Remotion/CDP; if D-Bus hangs, **fail-fast** to KINE `cam3d` (+ Pre-baked RGBA UI Sprites) or PyCairo. On `>12s` remakes, **NEVER** bypass to flat 2D PIL or stall on 10+ 3s blocks: pass **1 Pilot Gate (`Blok 1` or 6-pair `REF | MADE`)** to lock `cam3d`/bezel/depth-mask, then drive Preview & Exporter from one `timeline.json`.

## 1. Creative Mode & Engine Decision Matrix
- **Lock `creative_mode` first** using **`motion-craft` §0** (`music-amv`, `editorial-story`, `product-explainer`, opt-in `clipper-captions`). Never mix SaaS/clipper rules into `music-amv`.
- **Reference Teardown Auto-Delegation:** Whenever a reference video is provided or the user asks *"bedah/analisis/remake"* or `-Ndetik`, invoke **`motion-analyze`** first (Zero-Code Teardown Law) before building.

| Project Profile | Pick This Skill | Why |
| :--- | :--- | :--- |
| **Primary Motion Graphics: AMV/PMV velocity, `cam3d`, Polaroid 3D, beat-sync FX, kinetic typography, `.kine` / AM XML** | **`motion-kine`** *(Primary)* | CPU-SIMD engine (`cam3d`, `151 fx.*`, `shutter=180`, Multi-Null overlap, native `!html` UI cards, `audio.src`, `motion studio` WYSIWYG). |
| **Helper: Heavy iOS/macOS UI mockups, real CSS Liquid Glass, `overflow: hidden` card clipping, emoji/Unicode, maps** | **`motion-remotion`** *(Helper)* | Native CSS glass, exact clipping, full Unicode/emoji. **Must use `@motion-studio/sdk` kinematics** — ban vanilla `easeOutCubic` hard-cut HTML. |
| **Reference video teardown, *"bedah/remake"*, `-Ndetik`, Look-Frame / comparative finish** | **`motion-analyze`** | Zero-Code Teardown Law, 6 Lenses, `motion window`, Look-Frame Gate, `eval-video --finish`. |
| **3D cutaway explainers, Zack D Films reels, or opt-in 3D props/stages** | **`motion-3d`** *(Opt-In)* | RGBA 3D props (Mode C), `@remotion/three` (Mode D), or 3D cutaways (Modes A/B) — opt-in only. |

- **Co-Load Rule:** Pair `motion-kine` (primary) or `motion-remotion` (helper) with **`motion-craft`** (read only the reference matching your active `creative_mode`).

## 2. Stage 0 Audio & 3-Tier Asset Sourcing Law
- **Stage 0 Audio:** Never cut blind on fixed `3.0s` when audio drives the edit — run `kine audio-analyze audio.wav -o beats.json` and snap cuts to beats/phrases (`motion sound bed/sfx` for `$0` audio).
- **Edit-in-Place:** Modify existing user projects directly — never rebuild from scratch.
- **3-Tier Assets:** Cache in `assets/` (`audio/`): (1) User assets → (2) **Nano Banana 3** (`image-generator`) → (3) Relevant web photos/clips. **HARD BAN** on cropping raw reference frames or crude PIL shapes.

## 3. Mode-Aware Visual QA Gate (Honesty Gate — Never Claim Pass Without Tool Output)

| Check | `music-amv` | `editorial-story` | `product-explainer` | `clipper-captions` |
| :--- | :---: | :---: | :---: | :---: |
| **Anti-Clipper Purity** (zero unrequested caption boxes, WCAG pills, cursor, Foley clicks) | **Required** | **Required** | N/A | N/A |
| **Transition-Peak QA** (inspect `t_cut ± 0.15s` via `view_file` — zero blank/clipping pops) | **Required** | **Required** | **Required** | **Required** |
| **Zero Badge / Clean Frame** (no HUD/debug overlays inside exported MP4; respect `clean-frame` vs `35mm`) | **Required** | **Required** | **Required** | **Required** |
| **Exact A/V Parity (`ffprobe`)** (`<= 1 frame` delta; use `-c:a copy` for reference AAC/MP4, never `-shortest`) | **Required** | **Required** | **Required** | **Required** |
| **Overscan / Zero Black Corners** (`box=(3600,3600)` on 90° roll / `fx.tiles` mirror) | **Required** | **Required** | **Required** | Optional |
| **Horizon Lock (`rot=0°`), WCAG `readableInk >= 4.5:1`, 1-way Current** | **Exempt** | Holds only | **Required** | Holds only |
| **Subtitle Clearance & Single-Platform UI Lock** | Only if lyrics/UI | If UI used | **Required** | **Required** |

- **Strict Production / Remake Mode (`-Ndetik`):** Follow [references/chunked-protocol.md](./references/chunked-protocol.md) (`motion eval-video render.mp4 --reference ref.mp4 --finish --pairs-out compare-pairs.jpg --min-ssim 0.80 --json`).
- **Optional Recursive Learn (only on explicit request):** Distill verified AM XML via `motion learn am-xml` into `library/learned/` (never overwrite core `library/`), or log permanent gotchas in [references/field-lessons.md](./references/field-lessons.md).

## References (Load On-Demand Only)
- Brief Intake & 11-Domain Storyboard (STRICT PATH): [references/brief-intake.md](./references/brief-intake.md)
- Strict `-Ndetik` Chunked Protocol (STRICT PATH): [references/chunked-protocol.md](./references/chunked-protocol.md)
- Web Preview Shell & KINE Workbench: [references/web-preview-shell.md](./references/web-preview-shell.md)
- Permanent Field Lessons: [references/field-lessons.md](./references/field-lessons.md)
```

## Skill: `motion-analyze`

```markdown
---
name: motion-analyze
description: Video reverse engineering and reference teardown specialist (adapted from kunchenguid/reav, MIT). Enforces the Zero-Code Teardown Law, Measured/Seen/Inferred/Unknown evidence discipline, 6 Lenses + Slide-Deck Test, motion window (<=3.0s diff_prev & motion_at_beats), Look-Frame Gate, comparative eval-video --finish --pairs-out, and optional motion animatic pacing checks before handing off NOTE.TXT/recipe.json to motion-director.
license: MIT
---

# Motion Analyze (Video Reverse Engineering & Reference Teardown)

> Adapted from [kunchenguid/reav](https://github.com/kunchenguid/reav) (MIT License) for Motion Studio.

Dedicated teardown specialist invoked automatically by `motion-director` whenever the user supplies a reference video or asks to *"bedah"*, *"analisis"*, *"remake"*, or uses `-Ndetik`.

## 1. Zero-Code Teardown Law & Evidence Discipline
- **Zero-Code Teardown Law:** If the user says *"bedah dulu"*, *"analisis dulu"*, or *"jangan bikin/render dulu"*, **NEVER** write scene code (`.kine`, `.tsx`, `.py`) or render video — output ONLY the timecoded teardown (`NOTE.TXT` / `recipe.json`) and wait for approval.
- **Evidence Discipline:** Tag every finding strictly into 4 tiers — never invent unseen precision:
  1. **Measured:** Direct tool output (`ffprobe`, `motion window`, `kine flow-audit`, `eval-video --finish`).
  2. **Seen:** Visually verified via `view_file` on extracted frames or Slow-Mo (`0.5× / 0.25×`).
  3. **Inferred:** Deduced physics/craft (easing curve, focal length, rig hierarchy, layer blend).
  4. **Unknown:** Unverifiable off-screen or occluded details — state explicitly instead of guessing.

## 2. The 6 Lenses + Slide-Deck Test
Inspect every reference across **6 Lenses** (full checklist & Motion Graphics State-Change traps in [references/teardown-protocol.md](./references/teardown-protocol.md)):
1. **Edit Rhythm** — cut/state-change cadence, beat alignment (`motion_at_beats`), pre-roll/overhang, loop seam.
2. **Camera & Staging** — shot scale, `cam2d` vs `cam3d` Z-depth parallax, multi-null overlap, horizon lock.
3. **Colour & Light** — palette hex, key/fill/rim light, surface texture vs intentionally flat graphic look, grade.
4. **Sound & Music** — BPM/transients, vocal phrases, 5-band spectrum (`sub/bass/mid/presence/air`), stereo width, Foley.
5. **Type & Graphics** — font family/weight/scale, reading pace (`<= 3 words/sec`), modular UI, safe-area lock.
6. **Writing & Structure** — hook → turn → payoff arc, visual-verbal pairing, callout density.
- **Slide-Deck Test:** Scrub muted keyframes — if beats read as static slides instead of living kinetic state-changes, flag and fix the staging before coding.

## 3. Slow-Mo `0.5×` Dense Contact Sheet & Window Inspector (`<= 3.0s`)
- **Full-Video Deep Pass (`0.5×` Slow-Mo Sheet + Auto Spike Detector):** Never rely on a sparse `1 fps` contact sheet for reference teardowns — it misses sub-100ms flashes, inverted impacts, and fast lyric cues. Always start deep teardowns with:
  ```bash
  motion slowmo-sheet <video.mp4> -o out/teardown/ --speed 0.5 --sample-fps 4 --json
  ```
  *(Pass `--keep-slowmo` if you also want a playable `slowmo_0.5x.mp4`.)* Emits clean paginated `4×5` contact sheets (`slowmo_sheet_01.jpg`, ...) at `0.25s` density **plus** an automatic `15fps` micro-spike scan (`spikes_sheet.jpg` + `slowmo_sheet.json`) that catches every flash, cut, and lightning hit.
- **Surgical Micro-Window (`<= 3.0s` Native-Rate Dissection):** Zoom into flagged spikes, whips, page curls, or beat drops at native FPS:
  ```bash
  motion window <video.mp4> <start> <end> -o out/ [--beats beats.json]
  ```
  Hard window cap `<= 3.0s`. Emits labeled `window_sheet.jpg` (`F<idx> m:ss.mmm | d=<diff>`) and `window.json` with per-frame `diff_prev` (0–255) and beat-lock ratio `motion_at_beats` (`mean diff_prev on beats / overall`).

## 4. Look-Frame Gate & Comparative Finish
- **Look-Frame Gate (Before Full Render):** Render **1 representative hero frame** beside the matching reference frame and inspect via `view_file` to lock palette, typography, contrast, and surface finish first.
- **Comparative Finish & Pairs Audit:** Compare the finished render against the reference:
  ```bash
  motion eval-video render.mp4 --reference ref.mp4 --finish --pairs-out compare-pairs.jpg
  ```
- **Strictly Comparative Rule:** Picture (`tones_bits`, `shaded_share`, `flat_share`, `colourfulness`) and 5-band audio + `stereo_width` metrics are measured **relative to the reference only** — NEVER penalize intentionally flat styles (`whatsapp-neopop`, `swiss-international`, `terminal-cli`).
- **3-Point Human-Eye Material/Optics Check (`gaps: []` is a Floor, Not Finish):** Passing JSON metrics alone never proves visual fidelity. Every time you inspect `compare-pairs.jpg` (`REF | MADE`), explicitly verify: (1) **DOF/blur separation** between background & foreground lyrics/props, (2) **UI material & physical-world continuity** (bezel, frosted glass, depth-mask overlap — UI stays inside the phone/world instead of turning into flat fullscreen slides), and (3) **color/exposure mood** match.

## 5. Optional Animatic (`motion animatic`) & Director Handoff
- **Opt-In Timing Pre-Viz (Long / 3D / Paid Builds):** Run `motion animatic recipe.json -o animatic.mp4` to verify shot rhythm, readability (`<= 3 words/sec`), and cut luma contrast (`>= 12`) with `.edl.csv` output before expensive renders.
- **Handoff:** Deliver the structured `NOTE.TXT` / `recipe.json` (plus `window.json` / Look-Frame verdict) to **`motion-director`** for engine routing, Stage 0 audio lock, build, and final delivery.
- Full protocol, Evidence table, Motion State-Change traps & compact `-Ndetik` rules: [references/teardown-protocol.md](./references/teardown-protocol.md).
```
