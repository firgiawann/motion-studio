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
