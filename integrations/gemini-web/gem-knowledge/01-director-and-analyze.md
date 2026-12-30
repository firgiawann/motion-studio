# Knowledge 01: Motion Director & Reference Teardown (`motion-analyze`)

## Skill: `motion-director`

```markdown
---
name: motion-director
description: Master motion graphics director and adaptive orchestration workflow (replaces chunked-3s). Auto-delegates reference teardowns to motion-analyze, runs structured Brief Intake (with post-process handoff & outro mode) and 11-Domain Storyboard Index, Engine Decision Matrix (KINE vs Remotion vs motion-3d), Stage 0 audio beat and vocal-onset mapping, Dual-Mode QA (Fast Polish 16-frame + Transition-Peak QA vs Strict -Ndetik 10-frame @ 30fps with comparative --finish), Screen-Space Geometry & SSIM/PSNR QA, Zero Badge audit, and optional recursive learning.
license: MIT
---

# Motion Director (Brief Intake, Engine Routing, Stage 0 Audio & Dual-Mode QA)

Master workflow skill that delegates reference teardowns to `motion-analyze`, clarifies missing brief decisions cleanly, routes projects to the right engine first, locks timing to audio/vocals before slicing blocks, and enforces visual & geometry QA without stalling rapid chat iterations.

## 0. Reference Teardown Auto-Delegation, Creative Mode Gate, Brief Intake & Engine Decision Matrix
- **Reference Teardown Auto-Delegation (`motion-analyze`):** Whenever the user supplies a reference video or asks to *"bedah"*, *"analisis"*, *"remake"*, or uses `-Ndetik`, **automatically invoke `motion-analyze` first** (strictly honoring its Zero-Code Teardown Law when the user says *"bedah/analisis dulu"*), then take over `NOTE.TXT` / `recipe.json` for build & delivery.
- **Creative Mode Gate (Lock Genre First — Never Mix Clipper/SaaS into AMV/PMV):**
  - `music-amv` (AMV / PMV / Velocity / Alight Motion) — beat shake, speed-ramps, alternating whips, `12–25 px` whip-blur, 3D lyrics; **BANS** clipper subtitle boxes, WCAG pills, `<OversizedCursor />`, Foley `click` over music.
  - `editorial-story` (Scrapbook / Polaroid 3D / iOS Story) — Living Hold, optical blur, single-platform lock, clean-frame handoff.
  - `product-explainer` (SaaS / Keynote / Documentary / 3D Science) — C1 zero-overshoot, Horizon Lock `rot=0°`, 1-way Current, `<OversizedCursor />`, WCAG pills, Foley + `-9 dB` ducking.
  - `clipper-captions` *(Opt-in ONLY)* — word-by-word captions (`viral-creator-captions`) ONLY when the user explicitly requests podcast/talking-head clips.
- **Brief Intake (when prompt is under-specified):** Ask ONLY missing decisions (max 1–3 questions/turn, always include Agent Recommendation + custom write-in; respect explicit delegation like *"sisanya bebas"*). Include **Post-Process Handoff** (`clean-frame` for CapCut/AE/Resolve vs `fully-finished` 35mm pass) and **Outro Mode** (`personal` subtle `@handle` vs `showcase` credit pill) when relevant. See [references/brief-intake.md](./references/brief-intake.md) for `resolved-brief.json` & the **11-Domain Storyboard Index**.

| Project Profile | Pick This Skill | Why |
| :--- | :--- | :--- |
| **Reference video teardown, *"bedah/analisis/remake"*, `-Ndetik`, or Look-Frame / comparative finish audit** | **`motion-analyze`** | Zero-Code Teardown Law, 6 Lenses + Slide-Deck Test, `motion window` (`<=3.0s`), Look-Frame Gate, comparative `--finish`. |
| **Heavy iOS/macOS UI mockups, real Liquid Glass (`backdrop-filter`), complex card clipping (`overflow: hidden` Recent Apps), emoji/Unicode, multi-font, or maps** | **`motion-remotion`** | Native CSS glass, exact clipping, full Unicode/emoji & web fonts — zero DSL workarounds. |
| **Fast 2D/2.5D motion graphics, AMV/PMV velocity edits, Polaroid 3D camera tracking, CPU-only beat-sync FX, or `.kine` / Alight Motion XML remake** | **`motion-kine`** | Deterministic CPU-SIMD rendering (`151 fx.*`, `cam3d`, `flow-audit`, zero GPU needed). |
| **3D cutaway explainers, Zack D Films reels, OR opt-in 3D objects/mockups/stages in any edit** | **`motion-3d`** | Contributes RGBA 3D props (Mode C) or `@remotion/three` stages (Mode D) when mentioned or confirmed by the user. |
| **Live Localhost Preview + Replaceable Asset/Audio Slots + 0-Token Local MP4 Export (`local_interactive` IDE/Desktop)** | **`motion studio`** | Instant browser preview with swappable `assets/`/`audio/`/`video` slots & user-triggered Export MP4 (saves AI tokens; zero badge inside canvas). Use `motion preview` offline HTML when on `headless_vm` (e.g., Gemini Web). |

- **Always Co-Load `motion-craft`:** Pair your chosen primary renderer (`motion-kine` or `motion-remotion`) with **`motion-craft`** (respecting the locked `creative_mode`).

## Stage 0 — Audio Beat & Vocal-Onset Mapping (MANDATORY When Audio Exists)
- **Never cut blind on fixed `3.0s` boundaries** when music or vocals drive the edit (cuts will slice mid-phrase).
- Extract transients & map vocal phrase ends first (`kine audio-analyze audio.wav -o beats.json` or `ffmpeg`/`scipy` onset inspection), then align block boundaries to real musical/vocal phrases.
- For `$0` procedural soundtracks & event-driven Foley SFX (`product-explainer` / voiceover edits): `motion sound bed --mood keynote|documentary|saas|lofi|cinematic` and `motion sound sfx --sfx-type paper_feed|ink_stamp|click|glass_contact`.

## Stage 1 — Plan & Build (Adaptive `-Ndetik` or Phrase-Aligned Blocks)
- **Edit-in-Place Law:** When the user supplies an existing project (`.zip`, Remotion repo, or Python script), **edit directly on top of the original project** — NEVER rebuild from scratch (preserves original fonts, 3D PoV feel, and prevents unsolicited extra UI like Dynamic Islands).
- **Slow-Mo Dissection (`0.5× / 0.25×`):** For fast-tempo references, inspect key transitions at `0.5×` or `0.25×` slow motion so micro-choreography (*corner page curl*, PiP match-cuts, per-card `rotateX/rotateY` axes) is captured accurately.
- **Asset Cache & Resumable Render Law:** Persist generated PNG/RGBA cutout assets in a dedicated project `assets/` folder (and audio in `audio/`) before encoding final MP4 so interrupted long renders can resume without regenerating assets from scratch and users can swap slots in `motion studio`.
- Use `-1detik` / `-2detik` / `-3detik` when the user specifies strict chunked dissection, OR align blocks to mapped Stage 0 musical phrases and a chosen domain from the 11-Domain Storyboard Index.
- Optional monorepo accelerator: `motion plan --dur 12 --block 3 --style editorial-scrapbook --json` (if `motion` CLI is not installed, write a plain `NOTE.TXT` block plan directly — no monorepo required).
- Carry camera state (`pos`, `zoom`, `rot`, active `overhang=`) continuously across block boundaries; prefer zero-overshoot C1 `splineAt` in `product-explainer` / `editorial-story` and dynamic beat-impact rigs in `music-amv`.

## Stage 2 — Dual-Mode Visual, Geometry & Replication QA

### Mode 1: Fast Polish Mode (Rapid Chat Iterations)
1. Render **1 labeled contact sheet (16 frames)** covering every scene **PLUS mandatory Transition-Peak QA** frames at **`t_cut - 0.15s`**, **`t_cut`**, and **`t_cut + 0.15s`** (catches card-clipping overflow, blank 3D frames, and mid-cut pops immediately).
2. Inspect the sheet visually via `view_file` before delivering to the user.

### Mode 2: Strict Production / Reference Remake Mode (`-Ndetik`)
1. Extract & inspect **10-frame strips @ full 30fps** (never drop to 10fps, never cram 30 frames into 1 PNG) with `--pre-roll 0.5s` on block 2+.
2. Enforce Zero-Laziness Law (full protocol in [references/chunked-protocol.md](./references/chunked-protocol.md)) and run comparative finish + SSIM/PSNR + visual pairs check (`motion eval-video render.mp4 --reference ref.mp4 --finish --pairs-out compare-pairs.jpg --min-ssim 0.80 --json`).

## Core Visual QA Gate (Must Pass Before Delivery)
- [ ] **Creative Mode & Anti-Clipper Purity:** For `music-amv` / `editorial-story`, zero unrequested clipper subtitle boxes, SaaS pills, `<OversizedCursor />`, or Foley clicks fighting the music.
- [ ] **Transition-Peak QA:** Inspected `t_cut ± 0.15s` — zero clipping leaks, blank frames, or frozen cuts.
- [ ] **Screen-Space Geometry & Subtitle Clearance:** Zero viewport clipping; subtitle clearance checked whenever subtitles/captions are present (`motion audit-geo geometry.json --require-complete --json` or `inspectGeometry()`).
- [ ] **Living Hold / Beat Flow:** No dead static holds (`flow-audit`: `dead_frame_pct < 25%`, `>= 2` micro-motions active).
- [ ] **Mode-Appropriate Camera & Overscan:** Zero black border leaks (`box=(3600,3600)` on KINE 90° rolls / `fx.tiles` mirror in `music-amv`); enforce `rot = 0°` Horizon Lock & `readableInk() >= 4.5:1` on `product-explainer` / UI holds.
- [ ] **Single-Platform & UI Safe-Area (when UI is used):** No mixed chat/notification platforms; iOS `< Back` clears Dynamic Island.
- [ ] **Zero Badge / Clean Frame:** Zero preview HUDs, debug overlays, or placeholder labels inside exported MP4 (respect `clean-frame` vs `fully-finished` post-process handoff).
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

## 3. Window Inspector (`<= 3.0s` Native-Rate Micro-Dissection)
Isolate fast whips, page curls, match-cuts, or beat drops at native FPS without dumping giant sheets:
```bash
motion window <video.mp4> <start> <end> -o out/ [--beats beats.json]
```
- Hard window cap `<= 3.0s`. Emits labeled `window_sheet.jpg` (`F<idx> m:ss.mmm | d=<diff>`) and `window.json` with per-frame `diff_prev` (0–255) and beat-lock ratio `motion_at_beats` (`mean diff_prev on beats / overall`).

## 4. Look-Frame Gate & Comparative Finish
- **Look-Frame Gate (Before Full Render):** Render **1 representative hero frame** beside the matching reference frame and inspect via `view_file` to lock palette, typography, contrast, and surface finish first.
- **Comparative Finish & Pairs Audit:** Compare the finished render against the reference:
  ```bash
  motion eval-video render.mp4 --reference ref.mp4 --finish --pairs-out compare-pairs.jpg
  ```
- **Strictly Comparative Rule:** Picture (`tones_bits`, `shaded_share`, `flat_share`, `colourfulness`) and 5-band audio + `stereo_width` metrics are measured **relative to the reference only** — NEVER penalize intentionally flat styles (`whatsapp-neopop`, `swiss-international`, `terminal-cli`).

## 5. Optional Animatic (`motion animatic`) & Director Handoff
- **Opt-In Timing Pre-Viz (Long / 3D / Paid Builds):** Run `motion animatic recipe.json -o animatic.mp4` to verify shot rhythm, readability (`<= 3 words/sec`), and cut luma contrast (`>= 12`) with `.edl.csv` output before expensive renders.
- **Handoff:** Deliver the structured `NOTE.TXT` / `recipe.json` (plus `window.json` / Look-Frame verdict) to **`motion-director`** for engine routing, Stage 0 audio lock, build, and final delivery.
- Full protocol, Evidence table, Motion State-Change traps & compact `-Ndetik` rules: [references/teardown-protocol.md](./references/teardown-protocol.md).
```
