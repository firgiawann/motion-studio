# Reference Teardown Protocol (`motion-analyze`)

> Adapted from [kunchenguid/reav](https://github.com/kunchenguid/reav) (MIT License) — including evidence tiers, the 6-Lens teardown, Motion Graphics State-Change unit & traps (`forms/motion.md`), the Slide-Deck Test, and the Look-Frame Gate — unified with Motion Studio's `-Ndetik` and comparative finish tooling.

---

## 1. Evidence Discipline & Precision Table

Never mix raw measurements with guesses. Every note in `NOTE.TXT` or `recipe.json` belongs to one of four explicit evidence tiers:

| Tier | Source | What You May Claim | What You Must NOT Claim | Example Notation |
| :--- | :--- | :--- | :--- | :--- |
| **Measured** | `ffprobe`, `motion window`, `kine flow-audit`, `motion eval-video --finish`, audio beat analyzer | Exact FPS, resolution, timestamps, `diff_prev`, `motion_at_beats`, `p90 px/f`, `tones_bits`, `shaded_share`, `flat_share`, `colourfulness`, 5-band audio energy, `stereo_width`, SSIM/PSNR | Unmeasured easing handles or camera FOV | `[Measured] 30fps, 1080×1920; F042–F046 diff_prev=38.4; motion_at_beats=1.92` |
| **Seen** | Visual inspection via `view_file` on extracted frames, 10-frame strips, `window_sheet.jpg`, or Slow-Mo (`0.5× / 0.25×`) | Visible colors, layout hierarchy, cut types, motion direction, 1-frame flashes, UI states, Z-layer occlusion, typography wording | Internal project node names, exact bezier control points, off-screen layers | `[Seen] F044 white card scales up with corner page-curl reveal; rot=0° on hold` |
| **Inferred** | Craft/kinematics deduction from **Measured** + **Seen** evidence | Likely curve family (`~am_main`, `~silky_out`, `~app_switch`), approximate spring damping, 3-point lighting setup, `cam3d` focal estimate, modular UI rig | Presenting inferences as ground-truth measurements | `[Inferred] ~app_switch (0.32,0.72,0,1) over ~0.65s; overhang ~0.30s into cut` |
| **Unknown** | Occluded, cropped, motion-blurred, or unrecoverable details | Explicitly naming what cannot be verified (exact licensed font file, off-screen origin, unmixed dry vocal stem) | Fabricating exact numbers or silently skipping the gap | `[Unknown] Exact serif typeface; closest local OFL match is Playfair Display` |

---

## 2. Full 6-Lens Teardown Checklist

Work through all 6 lenses before finalizing `NOTE.TXT` or `recipe.json`:

### Lens 1 — Edit Rhythm
- Exact duration, FPS, and total frame count (`ffprobe`).
- Cut & state-change timestamps (both hard cuts and continuous morph transitions).
- Beat-sync ratio via `motion window ... --beats beats.json` (`motion_at_beats > 1.2` confirms beat-locked accents).
- Momentum across boundaries: pre-roll entering cuts, overhang exiting cuts, and seamless loop seam (`t_end -> 0.00s`).

### Lens 2 — Camera & Staging
- Shot scale progression (macro UI detail → mid card → wide 3D room / pullback).
- Spatial dimensionality: flat `cam2d` vs true `cam3d` Z-depth parallax (`Z < 0` backdrop, `Z = 0` hero, `Z > 0` foreground).
- Multi-null overlap (is velocity continuous or broken by dead stops?) and **Horizon Lock** (`rot = 0°` on readable holds).
- Living Hold micro-motion during reads (`microBob`, subtle push `1.00 -> 1.03`, active UI caret/equalizer).

### Lens 3 — Colour & Light
- Background, surface, ink, and accent palette hex values + WCAG contrast (`>= 4.5:1` on text).
- Lighting model (flat graphic, directional soft shadow, glass specular/rim, or 3-point PBR studio).
- Surface finish baseline (`motion eval-video --finish`): `tones_bits`, `shaded_share`, `flat_share`, `colourfulness`.
- Global finishing: color grade, subtle grain, vignette, bloom/glow restraint (zero "flat-aura" solid circles).

### Lens 4 — Sound & Music
- Audio driver: music beat grid, vocal phrase endpoints (Stage 0), or `$0` procedural bed (`keynote | documentary | saas | lofi | cinematic`).
- 5-band spectral balance (`sub` 0–60Hz, `bass` 60–250Hz, `mid` 250–2000Hz, `presence` 2000–6000Hz, `air` 6000Hz+) and `stereo_width`.
- Event-driven Foley timing: exact frame of `click`, `pop`, `paper_feed`, `ink_stamp`, `glass_contact`, or `whoosh` — plus BGM ducking (`-9 dB`) under voice.

### Lens 5 — Type & Graphics
- Font roles (display, body, mono/UI), weight, tracking, case, and scale (`%` of frame height).
- Reading pace check: **`words / duration_sec <= 3.0 words/sec`** (flag crowded cards immediately).
- Graphic construction: downloaded photographic/brand assets vs native modular animated UI (`rrect` + `clip` / CSS `overflow: hidden`).
- Single-Platform Lock (never mix iMessage & WhatsApp) and iOS safe-area clearance (`110–135 px` top).

### Lens 6 — Writing & Structure
- Narrative arc: Hook → Escalation / Proof → Visual Turn → Payoff / CTA / Loop.
- Visual-verbal economy: does motion *demonstrate* the claim instead of merely printing a transcript?
- Unique scenes vs repeated/looping modules (tag reusable sections up front).

---

## 3. Motion Graphics State-Change Unit & Common Traps

> Adapted from `kunchenguid/reav` `forms/motion.md` for kinetic typography, UI showcases, and 2.5D/3D mograph.

### The Atomic Unit: State-Change (Not Just Hard Cuts)
Live-action film breaks cleanly at hard cuts; motion graphics often run **5–15 seconds without a single hard cut** while shifting through 6 distinct beats. Always segment motion graphics by **State-Change Units**:
- **Trigger:** Audio transient, vocal stress, cursor click, swipe gesture, or spatial camera arrival.
- **State A → State B:** Exact transformation (e.g., *2×2 Bento Grid morphs into horizontal Coverflow*; *pill expands `240px -> 760px` revealing search input*).
- **Lead & Follow-Through:** Which element initiates, stagger offset (`0.03s–0.10s`), settle duration (`0.65s–1.40s`), and Living Hold motion after arrival.

### 6 Motion Graphics Teardown Traps to Avoid
1. **Static-Cut Blindness:** Logging only hard cuts and missing continuous layout morphs, camera pans, or masked reveals inside a single scene.
2. **Short-Curve Illusion:** Mistaking a long-tail deceleration curve (`~am_main` / `~silky_out` over `1.1s`) for a `0.3s` snap because only peak motion caught your eye. Always check `diff_prev` decay tail via `motion window` or Slow-Mo (`0.5× / 0.25×`).
3. **Fade-Only Reduction:** Writing *"text fades in"* when the reference actually uses kinetic push, mask wipe, tracking expansion, or blur-focus snap.
4. **Absolute-Finish Bias:** Treating low `shaded_share` / high `flat_share` as a defect on flat vector styles (`whatsapp-neopop`, `swiss-international`, `terminal-cli`). Finish metrics are **strictly comparative against the reference**.
5. **Giant Window Dumping:** Extracting 200+ native frames in one sheet where micro-details vanish. Keep `motion window` strictly `<= 3.0s` per surgical slice.
6. **Over-Packed Copy:** Ignoring reading speed (`> 3 words/sec`), causing viewers to miss either the copy or the animation.

---

## 4. The Slide-Deck Test

Run this quick diagnostic on both references and your planned recipe before writing scene code:
1. **Mute the audio** and step through the key hold frames (or contact sheet).
2. **Ask 3 questions:**
   - *Visual Autonomy:* Can a viewer follow the story/product flow without reading dense paragraphs?
   - *Kinetic Continuity:* Does each beat transform spatially from the previous beat (morph, dolly, card-switch, wipe) rather than hard-fading unrelated flat slides?
   - *Living Surface:* Do holds stay alive (`>= 2` subtle micro-motions, `dead_frame_pct < 25%`) while maintaining `rot = 0°` readability?
3. **Verdict:** If a planned build fails the Slide-Deck Test (feels like exported PowerPoint), revise the storyboard's State-Change choreography in `NOTE.TXT` before moving to `motion-director` build.

---

## 5. Look-Frame Gate & Comparative Finish Workflow

### A. Look-Frame Gate (Fail Fast on Style Before Full Animation)
1. Select **1 hero frame** from the reference containing the primary subject, hero typography, background surface, and signature lighting/glass/grain.
2. Render **only that single frame** in the chosen primary engine (`motion-kine`, `motion-remotion`, or `motion-3d`).
3. Inspect the rendered frame beside the reference frame via `view_file`.
4. Verify palette accuracy, font weight/scale ratio, safe-area margins, contrast (`>= 4.5:1`), and surface texture. Iterate on that 1 frame until it matches — **never render a full 30-second animation on an unverified look**.

### B. Comparative Finish & Visual Pairs Audit (Post-Render)
```bash
motion eval-video render.mp4 --reference ref.mp4 --finish --pairs-out compare-pairs.jpg --min-ssim 0.80 --json
```
- **What `--finish` measures (comparatively against `--reference`):**
  - *Picture (grain-suppressed 5×5 median + 3×3 mean):* `tones_bits`, `shaded_share`, `flat_share`, `colourfulness` (Hasler–Süsstrunk).
  - *Audio (if present):* 5-band normalized energy (`sub`, `bass`, `mid`, `presence`, `air`) + `stereo_width`.
  - *Neutral `gaps` list:* Surfaces concrete relative drifts (e.g., render is flatter or more saturated than reference, or lacks sub-bass/stereo width) without imposing an arbitrary absolute threshold on flat graphic styles.
- **What `--pairs-out compare-pairs.jpg` produces:** A crisp side-by-side contact sheet (`REF` left | `MADE` right) with timestamp headers — inspect visually via `view_file`.

---

## 6. Compact `-Ndetik` 10-Frame Summary, Window Inspector & Optional Animatic

- **Deep `0.5×` Slow-Mo Contact Sheets + Auto Spike Catcher (First Pass on Any Reference):**
  ```bash
  motion slowmo-sheet ref.mp4 -o out/teardown/ --speed 0.5 --sample-fps 4 --json
  ```
  Extracts dense `0.25s`-interval paginated `4×5` sheets (`slowmo_sheet_01.jpg`, ...) plus `spikes_sheet.jpg` (`15fps` full-timeline scan flagging every `>= 12.0` flash/cut/impact spike). Add `--keep-slowmo` to also export `slowmo_0.5x.mp4`.
- **Surgical Micro-Windows (`<= 3.0s`):**
  ```bash
  motion window ref.mp4 4.20 6.80 -o out/win_cut1/ --beats beats.json
  ```
  Produces native-rate `window_sheet.jpg` (`F<idx> m:ss.mmm | d=<diff>`) + `window.json` (`diff_prev`, `motion_at_beats`). Rejects windows `<= 0` or `> 3.0s`.
- **Strict `-Ndetik` 10-Frame Dissection (`-1detik` / `-2detik` / `-3detik`):**
  - Always analyze at **full 30 fps** (never drop to 10 fps).
  - **Hard cap 10 frames per PNG** (`5×2` labeled `Fxxx`, e.g., `B1_I1_F000-F009.png`).
  - Inspect strictly **1 block per step** sequentially; enforce the **Zero-Laziness Law** (no skipping blocks, no *"same as above"*). See full strict protocol in [../../motion-director/references/chunked-protocol.md](../../motion-director/references/chunked-protocol.md).
- **Optional Animatic (`motion animatic` — Opt-In for Long / 3D / Paid Builds):**
  ```bash
  motion animatic recipe.json -o animatic.mp4 --json
  ```
  Builds a fast flat-color timing MP4 (`-video_track_timescale 90000`) with text cards, beat clicks, and `<stem>.edl.csv`, flagging `reading_pace_warnings` (`> 3.0 words/sec`) and `contrast_warnings` (`abs(luma_a - luma_b) < 12`).

---

## 7. Handoff Artifact Contract (`NOTE.TXT` / `recipe.json` → `motion-director`)

Hand off a clean package so `motion-director` can immediately route to `motion-kine`, `motion-remotion`, or `motion-3d` without re-watching the reference:
1. **Measured Metadata Header:** resolution, FPS, total frames, duration, audio BPM/phrases, reference `--finish` baseline.
2. **6-Lens Summary + Slide-Deck Verdict:** palette hexes, typography roles, camera dimensionality (`cam2d`/`cam3d`), style pack match, engine recommendation.
3. **Timecoded State-Change / Block Table:** `[start..end]`, trigger, State A → B, curve inference, Z-depth map, Foley cues, and evidence tags (`[Measured]` / `[Seen]` / `[Inferred]` / `[Unknown]`).
4. **Look-Frame Target:** exact timestamp `t_hero` selected for the Look-Frame Gate.
