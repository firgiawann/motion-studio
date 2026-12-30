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

- **No-Premature-Render Law (Delivery Mode):**
  - **`local_interactive` (Desktop/IDE):** Build + quick Look-Frame check → **auto-launch** localhost preview (`motion studio <dir> --port 4310` w/ auto-port fallback, or `npx remotion studio --props=project.json`) and return `http://127.0.0.1:<port>` → **STOP; do NOT render full MP4 until user asks** (top-bar **Export MP4** = 0-token local export).
  - **`headless_vm` (Gemini Web/Task):** Render MP4 directly (or offline `motion preview`) unless user asks for preview/teardown first. Never start localhost.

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
- **Stage 0 — Audio Beat & Vocal-Onset Mapping (Mandatory When Audio Exists):** Never cut blind on fixed `3.0s` boundaries when music/vocals drive the edit. Run `kine audio-analyze audio.wav -o beats.json` (or onset check) and snap cuts to real beats/phrases. For `$0` explainer audio: `motion sound bed` / `motion sound sfx`.
- **Edit-in-Place Law:** Modify existing user projects (`.zip`, Remotion repo, `.kine`/Python script) directly — never rebuild from scratch.
- **3-Tier Asset Sourcing Law (Zero Quality Compromise):** FAST PATH cuts bureaucracy, **NEVER** visual craft. Source real assets in strict priority and cache locally in `assets/` (audio in `audio/`): (1) **User assets** (Edit-in-Place) → (2) **Nano Banana 3** (`image-generator`, when available e.g. Gemini/Antigravity) for bespoke illustrations, cutouts, textures → (3) **Relevant public/web photos & clips** downloaded into `assets/` for portraits/scenes/B-roll. **HARD BAN** on cropping raw reference-video frames as final remake artwork or shipping crude PIL geometric shapes.

## 3. Mode-Aware Visual QA Gate (Honesty Gate — Never Claim Pass Without Tool Output)

| Check | `music-amv` | `editorial-story` | `product-explainer` | `clipper-captions` |
| :--- | :---: | :---: | :---: | :---: |
| **Anti-Clipper Purity** (zero unrequested caption boxes, WCAG pills, cursor, Foley clicks) | **Required** | **Required** | N/A | N/A |
| **Transition-Peak QA** (inspect `t_cut ± 0.15s` via `view_file` — zero blank/clipping pops) | **Required** | **Required** | **Required** | **Required** |
| **Zero Badge / Clean Frame** (no HUD/debug overlays inside exported MP4; respect `clean-frame` vs `35mm`) | **Required** | **Required** | **Required** | **Required** |
| **Exact A/V Parity (`ffprobe`)** (`<= 1 frame` delta on export; never blind `ffmpeg -shortest`) | **Required** | **Required** | **Required** | **Required** |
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
