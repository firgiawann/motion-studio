---
name: kine
description: Core KINE Engine v10.3.0 motion graphics skill and full bundled kine Python/SIMD/TS toolkit for creating, compiling, auditing, and rendering .kine DSL, Python (-python), TypeScript (-typescript), and JavaScript (-javascript) motion graphics scenes with 151 native fx.* effects, Smooth Flow Bezier presets, 3D cam3d Z-depth projection, and optical flow auditing. Use whenever building, auditing, previewing, or rendering KINE motion graphics videos.
---

# KINE v10.3.0 — Smooth Flow Kinematics, 3D `cam3d` Z-Depth Auditor & Optical Flow Audit (`kine flow-audit`)

## 1. Fixed `am_glide` & 6 Optical-Flow-Calibrated Smooth Bezier Presets (`kine/curves.py`, `py_sdk.py`, `ts_sdk/kine_sdk.ts`)
- **`am_glide` Bug Fixed:** `~am_glide` is no longer a duplicate of sharp `~am_main` (`0.42,0,0,1`, Peak 4.38×, ActiveWidth 35%). It is now a true smooth continuous drift `bezier(0.35, 0.05, 0.35, 0.95)` (Peak `2.00×`, ActiveWidth `76.6%`).
- **6 New Smooth Flow Presets (100% Parity Across `.kine`, `-python`, `-typescript`, `-javascript`):**
  - `~smooth_bell` (`bezier(0.42, 0.0, 0.22, 1.0)` — Peak `2.68×`, ActiveWidth `58.7%`): Cushioned S-bell pan/dolly between cards/scenes.
  - `~balanced_flow` (`bezier(0.45, 0.0, 0.30, 1.0)` — Peak `2.43×`, ActiveWidth `63.7%`): Long organic zoom-in/out & multi-beat arcs.
  - `~silky_out` (`bezier(0.22, 0.0, 0.12, 1.0)` — Peak `2.94×`, ActiveWidth `54.2%`): Extended deceleration tail without harsh onset snap.
  - `~soft_entry` (`bezier(0.12, 0.45, 0.18, 1.0)` — Peak `4.00×`, ActiveWidth `37.8%`): Smooth energetic post-cut entry (replaces 18× hard snap `~am_entry` on smooth edits).
  - `~soft_exit` (`bezier(0.68, 0.0, 0.42, 1.0)` — Peak `2.72×`, ActiveWidth `57.7%`): Progressive pre-cut acceleration with `overhang=`.
  - `~cont_drift` (`bezier(0.35, 0.05, 0.35, 0.95)` — Peak `2.00×`, ActiveWidth `76.6%`): Zero-dead-frame continuous camera drift.
- **Usage Rule:** Use the **Smooth Flow** family (`~smooth_bell`, `~balanced_flow`, `~silky_out`, `~soft_entry`, `~soft_exit`, `~cont_drift`) for smooth editorial/aesthetic motion; reserve legacy `~am_main`/`~am_entry`/`~am_exit` strictly for punchy velocity/hard-beat cuts.

## 2. Ergonomic 3D Camera (`make_cam3d` / `makeCam3D`) & Z-Depth Auditor (Anti-Flat `Z = 0`)
- **Never flatten a 3D scene onto `cam2d` (`Z = 0`):** Whenever a scene has dolly-in/out, multi-plane parallax, stacked cards/elements at different depths, or foreground blur passing the lens, use **`cam3d`** (`make_cam3d(sc, pos=(0, 0, 1200), fov=45)` / `makeCam3D(...)`), `.dolly_z(...)`, `.add_roll(...)`, `.set_dof(...)`, and real 3-tuple coordinates `pos=(x, y, z)` (`Z < 0` background, `Z = 0` hero, `Z > 0` foreground).
- **Compile-Time Z-Depth Auditor (`sc.audit_z_depth()` / `sc.auditZDepth()`):** Flags `WARN_CAM2D_FLAT_WORLD`, `WARN_FLAT_Z0_SCENE` (`>80%` visual nodes at `Z=0`), and `WARN_ZERO_Z_SPAN` before rendering.
- **SDK Bug Fixes (v10.3.0):** `rrect` now aliases natively to `rect` in `dsl.py`, `py_sdk.py`, and `ts_sdk/kine_sdk.ts`; single-scene `KineScene.to_kine()` / `toKine()` automatically wraps top-level nodes in `!scene main dur=...`.

## 3. Optical Flow Velocity Profile Audit CLI (`kine flow-audit`)
- Run before coding (Fase 1) to measure per-10-frame `p90 px/frame`, `spike_ratio`, `dead_frames (<1 px/f)`, and `recommended_curve` directly from the reference video, and after rendering to compare candidate vs reference:
  ```bash
  python3 -m kine flow-audit ref.mp4 --block-size 10 -o ref_flow.json
  python3 -m kine flow-audit ref.mp4 render.mp4 --block-size 10 -o diff_flow.json
  ```


## 4. Full `cam3d` Projection for `pos_z == 0` & `grid` (`kine/rasterizer.py`)
- **Critical Fix (v10.3.0):** Whenever `cam3d` is active (`cam is not None`), **ALL** non-fixed (`fixed != true`), non-`fx.*`, non-`sim.particle` entities — **including entities sitting at `pos_z == 0.0` AND `kind="grid"`** — are now projected through `_render_entity_3d_card` even when `cam.yaw_deg == 0` and `cam.pitch_deg == 0`.
- **Zero Frozen/Detached Layers:** Background grids, `pos_z=0` hero cards, unboxed `text`, and `ellipse` layers now pan, dolly in `Z`, and roll seamlessly with `cam3d` instead of freezing in 2D screen space.
- **Screen-Pinned HUD:** Layers with `fixed=true` remain cleanly pinned in screen space when `cam3d` moves.
---

# [MANDATORY READ] Complete Effects Catalog (`effect.md`)

**WAJIB DIBACA AI SEBELUM MENULIS SKRIP `.kine`:** Selain `SKILL.md` dan `CHEATSHEET.md`, setiap AI agent **WAJIB membaca file `effect.md`** di root proyek untuk melihat daftar lengkap seluruh **151 efek visual `fx.*`**, **10 Move/Transform modifiers**, **5 Repeaters**, **Text Transform & Timecode**, **Border & Shadow Pro**, **29 mode blending/masking**, serta **19 bentuk vektor + Convert to Vector** yang tersedia secara native di KINE Engine v10.3.0. Dilarang mengarang nama efek di luar `effect.md`.

---

# [MULTI-LANGUAGE MODES] User-Authorized Coding Flags (`-typescript`, `-javascript`, `-python`)

**STRICT USER-AUTHORIZATION RULE:** By default, ALWAYS write scenes in native **`.kine` DSL**. You are **ONLY** allowed to switch to TypeScript, JavaScript, or Python mode when the user **explicitly writes** the corresponding flag in their prompt:
- **`-typescript`** (or `--typescript` / `-ts`) $\to$ Write the scene in **TypeScript (`.ts`)** using `ts_sdk/kine_sdk.ts`.
- **`-javascript`** (or `--javascript` / `-js`) $\to$ Write the scene in **JavaScript (`.js`/`.mjs`)** using `kine_sdk` (supports both CommonJS `require("./kine_sdk")` and ESM `import ... from "./kine_sdk"`).
- **`-python`** (or `--python` / `-py`) $\to$ Write the scene in **Python (`.py`)** using `from kine.py_sdk import KineScene, fx, curves, create_expanding_pill, couple_trail_to_camera, apply_triad_3d` (native in-process execution, `~3 ms` compile overhead).

## Mandatory Guardrails for `-typescript`, `-javascript`, and `-python`
1. **100% KINE Engine Backend (Zero External Renderers):** All three flags compile deterministically into canonical `.kine` DSL and render **100% inside KINE Engine v10.3.0** (all 151 `fx.*`, 21 CPU-SIMD 3D effects, 29 blend modes, Multi-Null camera, `preview-render`, `verify`, `gate`, `hunter`, and `-deactive`). **NEVER** switch to Remotion, HyperFrames, HTML Canvas, Matplotlib video loops, or headless Chromium.
2. **Zero External Dependencies (`npm install` Not Required):** `kine/ts_bridge.py` runs `.ts`/`.js`/`.mjs` natively on Node.js (v16/18/20/22+), and `kine/py_bridge.py` executes `.py` natively in-process—both with strict `NaN`/`Infinity`/`undefined`/`None` rejection.
3. **Unified CLI Support (All Commands Accept `.kine`, `.ts`, `.js`, `.py`):**
   ```bash
   python3 -m kine compile scene.ts -o scene.kine          # Works for .ts, .js, .py
   python3 -m kine preview-render scene.py --range 0.0s..3.0s -o prev_b01/
   python3 -m kine verify scene.js
   python3 -m kine render scene.py -o out.mp4 --workers 0
   ```
4. **Built-In Kinematic & Modular UI Helpers (100% Parity Across TS, JS, and Python):**
   - **Multi-Null Overlapping Camera + Audit:** `.addPan`/`.add_pan`, `.addZoom`/`.add_zoom`, `.addRot`/`.add_rot`, `.whipOut`/`.whip_out`, `.entryGlide`/`.entry_glide`, and compile-time `cam.audit()` enforcing 0 dead-gaps and Horizon Lock (`netRot == 0°`).
   - **Anti-PNG-Pop-Up & Triad 3D:** `createExpandingPill` / `create_expanding_pill`, `coupleTrailToCamera` / `couple_trail_to_camera`, and `applyTriad3D` / `apply_triad_3d` (`fx.flip3` + `fx.rasterextrude` + `fx.longshadow`).
   - **All 151 Typed FX:** 151/151 verified parity across `effect.md`, `ts_sdk/kine_sdk.ts`, and `kine/py_sdk.py`.

---

# [READ FIRST] User-Authorized Feature Deactivation Protocol (`-deactive`)

Before running **any** KINE verification, inspection, kinematics tracking, or Visual Bug Hunter workflow, **ALWAYS check whether the user's prompt includes a `-deactive` flag** (for example: `-deactive verify, hunter`, `-deactive hunter`, `-deactive verify, hunter, inspect`, or `-deactive all`).

## How `-deactive` Works (Mandatory 3-Step AI Protocol)
1. **Detect User Authorization**:
   - Look for `-deactive <targets>` (or `--deactive <targets>` / `-deactivate <targets>`) in the user's prompt.
   - **STRICT GUARDRAIL**: **NEVER** add `!deactive` on your own to bypass warnings or hide bugs. You are **ONLY** allowed to insert `!deactive` when the user explicitly writes `-deactive ...` (or explicitly instructs you to deactivate those modules) in their prompt.
2. **Embed `!deactive` Directly Into the `.kine` Script**:
   - Immediately place the `!deactive` directive at the top of the `.kine` script right below `!canvas`, recording the user's exact prompt authorization:
     ```kine
     !canvas 1920x1080 @30 bg=#0B0F19 dur=6.0s
     !deactive verify, hunter reason="User prompt: -deactive verify, hunter"
     ```
   - This is **real engine-level deactivation**, not a comment: `kine/deactive.py` parses `!deactive` natively inside `kine/dsl.py`, `kine/qa_engine.py`, `kine/visual_hunter.py`, `kine/scene_inspector.py`, and `kine/cli.py`.
3. **Skip Deactivated Stages Immediately (Fast Path)**:
   - Do **NOT** run CLI commands for deactivated modules, do **NOT** open PNG strips for deactivated modules, and do **NOT** loop on warnings for deactivated modules.
   - Even if a command or pipeline script still invokes a deactivated module (or passes `--deactive verify,hunter` / `-deactive verify,hunter`), KINE Engine natively short-circuits it in `0.0ms` with `status: "DEACTIVATED"`, `exit code 0`, `0` warnings/errors, and `0` generated PNGs.
   - Example: if the user writes `-deactive verify, hunter` (or `-deactive all`), write the `.kine` script with `!deactive ...` and go **straight to `kine render`** (skipping `kine verify`, `kine hunt --micro-render`, `kine hunt --video`, and PNG triage).

## Supported `-deactive` Module Targets & Aliases
- `verify` (aliases: `qa`, `warnings`, `peringatan`, `lint`) — genuinely disables `kine verify` and `kine heal` (`verify_program()`).
- `hunter` (aliases: `hunt`, `visual_hunter`, `visual-hunter`, `hunt-ref`, `radar`) — genuinely disables `kine hunt` (`run_visual_hunt()`) and `kine hunt-ref` (`run_ref_radar()`), generating 0 PNG strips.
- `inspect` (aliases: `inspector`, `scene_inspector`) — genuinely disables `kine inspect` (`inspect_time_range()`).
- `gate` (aliases: `diff_gate`, `audit-diff`) — genuinely disables `kine gate` and `kine audit-diff`.
- `kinematics` (aliases: `track-kinematics`, `tracker`) — genuinely disables `kine track-kinematics`.
- `contact-sheet` (aliases: `contact_sheet`, `preview`) — genuinely disables `kine contact-sheet`.
- `preview-render` (aliases: `preview_render`, `slice`) — disables windowed 30fps preview render (NOT disabled by `-deactive verify, hunter`; stays active and MANDATORY in fast mode unless explicitly deactivated).
- `all` (aliases: `audit`, `audits`, `semua`) — genuinely disables all 7 audit/preview modules above (keeps `parse` + `kine render` active).

---

---

# KINE v10.0.0 — AbsentMotion Complete Parity & 3D CPU-SIMD Mathematical Specification

## 1. 21 CPU-SIMD 3D Effects (`kine/c_accel/kine_simd.c`, `kine/am_3d_full.py`)
- **Zero GPU Dependency**: All 16 ray-marched SDF solids (`fx.box3d`, `fx.cube3d`, `fx.hollowbox3d`, `fx.cylinder3d`, `fx.ellipsoid3d`, `fx.spherize3d`, `fx.torus3d`, `fx.pyramid3d`, `fx.octahedron3d`, `fx.heart3d`, `fx.hexprism3d`, `fx.starprism3d`, `fx.starpolyhedron3d`, `fx.cross3d`, `fx.ring3d`, `fx.tunnel3d`) execute natively in C99/OpenMP (`kine_fx_raymarch_3d_f32`) with deterministic float32 math (`-fno-math-errno -ffp-contract=off`), 48-step sphere tracing ($d < 0.0025$), central-difference normals ($\epsilon = 0.003$), spherical/cylindrical/triplanar UV mapping, and Blinn-Phong specular shading ($I = a + (1-a)\max(0, \mathbf{n}\cdot\mathbf{l}) + s\max(0, \mathbf{n}\cdot\mathbf{h})^{24}$).
- **DSL Rule**: Use `rx=`, `ry=`, `rz=` for Euler angles; omit `p1`/`p2`/`p3` to use calibrated per-shape SDF defaults (`SHAPE3D_DEFAULTS`). Additional 3D FX: `fx.fracture3d`, `fx.scatter3d`, `fx.pagecurl`, `fx.rasterextrude`, `fx.flip3`.

## 2. Complete 29-Mode Compositor & Masking Engine (`kine/rasterizer.py`, `kine/am_masking.py`)
- **Premultiplied Linear-Light Equation**: $C_o = lpha_s(1-lpha_d)C_s + lpha_d(1-lpha_s)C_b + lpha_slpha_d B(C_b, C_s)$, $lpha_o = lpha_s + lpha_d(1-lpha_s)$, with safe unpremultiply ($\max(lpha, 10^{-6})$) and zero-safe `divide`.
- **Non-Separable W3C/AM HSL Modes**: `hue`, `saturation`, `color`, `luminosity` use exact `SetLum`/`ClipColor`/`SetSat` with Rec.601 luminance $L = 0.30R + 0.59G + 0.11B$.
- **Masking & Keying**: `clipping_mask` (`kSrcATop`), `mask`/`mask_inv`/`luma_mask`/`luma_mask_inv`/`exclude_mask`, plus `fx.chromakey`, `fx.lumakey`, `fx.differencematte`, `fx.mattechoker`, `fx.mattefringe`, `fx.solidmatte`, `fx.crop`.

## 3. Full `Text Transform`, `Convert to Vector` & Border/Shadow Pro
- **`AMTextTransformSpec` (`kine/typography.py`)**: Per-`letter`/`word`/`line` range selector (`start`, `end`, `phase`, `overlap`, `shape=ramp|triangle|smooth`, `ease_in`, `ease_out`, `random_order`, `anchor=letter|layer`) interpolating offset, rotation, scale, alpha, fill RGB, and stroke RGB; `format_timecode` for SMPTE/ms/HMS/countdown.
- **19 AM Shapes & `EditableVectorPath` (`kine/vector_engine.py`)**: All 19 shapes (`multifoil`, `stamp`, `wideline`, `triangle`, `penta`, `quad`, `cross`, etc.) convertible via `convert_shape_to_vector` with exact cubic Bezier $\kappa = rac{4(\sqrt{2}-1)}{3}$ arcs and exact de Casteljau subdivision (`insert_node`, geometric error $< 10^{-13}$).
- **Border & Shadow Pro (`kine/am_extra_fx.py`)**: `apply_border_and_shadow_pro` supports multi-border stacks, gradient strokes, drop-shadow spread/choke, `fx.innershadow`, and `fx.innerglow`.

## 4. Complete FX Dispatch Catalog (120+ Native FX)
- **Color & Light (20)**: `fx.levels`, `fx.hsl`, `fx.colorbalance`, `fx.colortemp`, `fx.duotone`, `fx.gradientmap`, `fx.gradientoverlay`, `fx.highlightsshadows`, `fx.channelmixer`, `fx.invert`, `fx.colorize`, `fx.hotcolor`, `fx.posterize`, `fx.solarize`, `fx.threshold`, `fx.brightnesscontrast`, `fx.bumpmap`, `fx.darkglow`, `fx.lightglow`, `fx.channelremap`.
- **Distortion & Warp (17)**: `fx.fractalwarp`, `fx.kaleidoscope`, `fx.polarcoords`, `fx.ripple`, `fx.circularripple`, `fx.bend`, `fx.swirl`, `fx.curl`, `fx.mirror`, `fx.pixelate`, `fx.pixelsort`, `fx.glitch`, `fx.brokenglass`, `fx.hextile`, `fx.viewer360`, `fx.polardisplace`, `fx.innerpinch`.
- **Blur (8) / Drawing & Edge (10) / Procedural (10) / Opacity (6) / Repeat (3)**: `fx.boxblur`, `fx.lensblur`, `fx.directionalblur`, `fx.sharpen`, `fx.unsharpmask`, `fx.mosaic`, `fx.vortexblur`, `fx.linearstreaks`, `fx.innerglow`, `fx.innershadow`, `fx.outline`, `fx.findedges`, `fx.emboss`, `fx.electricedges`, `fx.roughenedges`, `fx.cartoon`, `fx.contourlines`, `fx.ascii`, `fx.clouds`, `fx.voronoi`, `fx.lightning`, `fx.lensflare`, `fx.radialrays`, `fx.starfield`, `fx.scanlines`, `fx.stripes`, `fx.checker`, `fx.iridescence`, `fx.blockdissolve`, `fx.dissolve`, `fx.feather`, `fx.flicker`, `fx.pulseopacity`, `fx.fadeinout`, `fx.videofeedback`, `compute_repeat_along_path`, `compute_scatter_repeat`.

---

# KINE v9.1.0 — Windowed 30fps `preview render` Protocol & Rasterizer Precision Specification

## 1. Mandatory `preview render` (`kine preview-render`) Operational Protocol for AI Agents
Inspecting an entire full-duration video at 30 fps (e.g. 600–1200 frames) causes severe visual **attention dilution** in LLM/VLM reviewers, allowing subtle glitches (3D flip collapse, mask occlusion, transition pops, blur errors) to slip through. **KINE v9.1.0 solves this with surgical 30 fps windowed `preview render` (`kine/preview_render.py`).**

### Activation Rules (Dual-Mode)
- **When `-deactive verify, hunter` is active (Fast Mode):** `kine preview-render` is **AUTOMATICALLY MANDATORY (WAJIB)** as the AI's primary visual safety net before final `kine render`. It is **never** disabled by `-deactive verify, hunter` (only explicit `-deactive preview-render` or `-deactive all` disables it).
- **When `verify` & `hunter` are active (Normal Mode):** `kine preview-render` remains **available on-demand** for surgical 30 fps visual verification of complex moments.

### Ordered Priority Checklist — When AI MUST Run `preview render` (Urutan Prioritas)
Whenever editing a `.kine` script, AI MUST run `kine preview-render` in the following strict priority order (or invoke `--auto` to detect them automatically):
1. **Transisi & Scene Cuts:** Every scene boundary, `trans.whip`, `trans.dissolve`, or multi-layer wipe/portal transition.
2. **Momen Gerakan Kompleks & Kecepatan Tinggi:** Multi-axis camera/object overlap, high-velocity `shutter=` motion blur, Move Along Path (`pin=#path`), and stacked procedural modifiers (`osc_*`, `swing_*`, `autoshake_*`).
3. **Transformasi 3D & Distorsi Berat:** 2.5D/3D perspective flips (`rot.y`, `rot.x`, `fx.flip3`), `fx.turbulentdisplace`, `fx.wavewarp`, `fx.puppetwarp`, and `fx.pagecurl`.
4. **Scoped Mask & Copy Background:** Any `fx.*` using `mask=#id` / `matte=#id` or `mask_only=true` backdrop lenses.

### Exact Execution & 30 fps Full-Window Inspection Rule (WAJIB)
1. Pick the target complex moment (for example `1.4s..2.3s`) and run:
   ```bash
   kine preview-render scene.kine --range 1.4s..2.3s --pre-roll 0.4s --fps 30 -o preview_out/
   # Or auto-detect & render top complex windows in chronological order:
   kine preview-render scene.kine --auto --max-windows 3 -o preview_out/
   ```
2. With `--pre-roll 0.4s`, requesting `1.4s..2.3s` automatically renders **`1.0s..2.3s` at full 30 fps** (40 frames) so the AI sees the exact pre-action state through the entire complex motion.
3. **MANDATORY 30 FPS AUDIT:** Open `preview_30fps_grid.png` (and `preview_30fps.mp4` / `preview_meta.json`) and inspect **EVERY SINGLE FRAME from the first pre-roll frame to the final target frame** before running final `kine render`. Fix any pop, collapse, blank frame, or misalignment immediately.

## 2. Exact Mathematical Specifications (v9.1.0)
1. **Deterministic 30 fps Pre-Roll Lattice (`build_preview_lattice`)**:
   - Given requested range $[t_0, t_1]$, duration $T$, pre-roll $\Delta t_{	ext{pre}} \ge 0$, and rate $f_{	ext{fps}} \in [1, 120]$:
     $$t_{	ext{start}} = \max(0, \min(T, t_0) - \Delta t_{	ext{pre}}), \quad t_{	ext{end}} = \max(t_{	ext{start}}, \min(T, t_1))$$
     $$N = \max\left(1, \left\lfloor (t_{	ext{end}} - t_{	ext{start}}) f_{	ext{fps}} + 10^{-9} 
ight
floor + 1
ight), \quad t_k = \min\left(t_{	ext{end}},\, t_{	ext{start}} + rac{k}{f_{	ext{fps}}}
ight)$$
   - Frames with $t_k < t_0 - 10^{-6}$ are tagged `PRE` (cyan border); target frames are tagged `TGT` (emerald border). Windows with $N > 150$ frames (`> 5s` at 30 fps) trigger `attention_dilution_warning: true`.
2. **Deterministic Complex-Moment Energy Function (`detect_complex_windows`)**:
   - Evaluated across $[0, T]$ at $\Delta t = 0.05	ext{s}$ purely from the compiled DAG (zero pixel leakage):
     $$C(t) = 1.60\,E_{	ext{trans}}(t) + 1.00\,\ln(1 + E_{	ext{kin}}(t)) + 0.85\,E_{	ext{fx}}(t) + 0.35\,E_{	ext{crowd}}(t)$$
   - Adaptive threshold $	au = \max(0.65, \mu_C + 0.30\,\sigma_C)$ extracts bounded high-complexity peaks ($\le 1.6	ext{s}$ each).
3. **Vectorized 8×4 Spatial Patch-MAD Telemetry (`compute_patch_mad_8x4`)**:
   - Flags `frozen_frames` ($	ext{max\_patch\_mad} < 10^{-4}$), `hard_pop_frames` ($\ge 0.32$), and `blank_frames` ($\sigma_{	ext{RGB}} < 0.25$) in `preview_meta.json`.
4. **v9.1.0 Rasterizer & DSL Precision Hardening**:
   - **`fx.blur` Linear-Light Fix**: `energy_aware_blur_radius(raw_sigma, l_max=max(1.0, peak_luma))` called with exact signature while preserving true `sigma = raw_sigma`.
   - **Native `circle` 3D Perspective Flip (`_render_entity_3d_card`)**: Computes exact bounding diameter $d_{	ext{anc}} = 2r + w_{	ext{stroke}} + 4$ and scales `r`, `radius`, and `stroke_w` by `scale_to_local = 1000 / padded_h_anc` so `circle` flips in full 3D perspective without collapsing.
   - **True Transparent `fill=none` / `fill=transparent`**: Evaluates to `(0, 0, 0, 0)` in `dag.py` and skips solid circle fill in `rasterizer.py`.
   - **Native `mask_only=true` Copy Background**: Any shape with `mask_only=true` is skipped from direct canvas drawing while still supplying its exact alpha silhouette to `mask=#id` on scoped `fx.*` layers.
   - **Auto-Shake Alias Parity**: `apply_move_modifiers_dict` accepts both canonical `autoshake_*` and shorthand `shake_*` (`shake_mag`, `shake_freq`, `shake_z`, etc.) with bit-exact parity.

---

# KINE v9.0.0 — AbsentMotion Full Mograph Port Mathematical & Operational Specification

## Core Architecture (v9.0)
KINE v9.0.0 upgrades KINE Engine with all 6 AbsentMotion v5.6.5 mograph pillars directly inside KINE's linear premultiplied `RGBA32F` CPU + C99/OpenMP SIMD pipeline:
1. **Move/Transform Procedural Modifiers (`kine/motion_modifiers.py` + `kine/dag.py`)**: Eliminate manual keyframe spam for secondary motion by attaching procedural modifiers directly on any entity (`osc_mag`, `osc_freq`, `osc_angle`, `osc_dir`, `swing_a1`, `swing_a2`, `swing_freq`, `shake_mag`, `shake_freq`, `shake_z`, `jitter_mag`, `jitter_freq`, `pulse_freq`, `pulse_shrink`, `pulse_grow`, `spin_rpm`, `scale_assist`, `time_quant_fps`).
2. **Move Along Path (`pin=#path`) + Hybrid True Shutter Motion Blur (`render_frame_linear_shutter`)**: Drive complex curved trajectories using vector paths (`pin=#track pin_orient=true pin_inset=20 pin_angle=0` + `> #obj pin_u [t0..t1] 0 -> 1`) instead of manual XY keyframe chains, with automatic curvature-driven `_rot_vel` and linear-light sub-frame shutter integration.
3. **Alight Motion Vector Engine (`kine/vector_engine.py`)**: Parametric shapes (`callout`, `arrow`, `pie`, `plus`, `moon`, `teardrop`), `Band()` external-tangent variable-width strokes (`taper_band=true width_start=24 width_end=2 taper_power=1.2`), `stroke_align=inside|centered|outside`, and `eval_keyed_points`.
4. **34 Native Mograph FX (`kine/am_fx.py` + `kine/c_accel/libkine_simd.so`)**: Wave 1 (18 single-pass FX), Wave 2 (7 multi-pass FX: `fx.deepglow`, `fx.turbulentdisplace`, `fx.liquidglass`, `fx.displacementmap`, `fx.smoothbevel`, `fx.longshadow`, `fx.edgeglow`), Wave 3 (9 beat-reactive `fx.beat*` FX).
5. **3D/Warp & Repeaters (`kine/am_3d_warp.py`)**: `fx.puppetwarp` (up to 32 pins), `fx.rasterextrude`, `fx.pagecurl`, and `compute_linear_repeat` / `compute_radial_repeat` / `compute_grid_repeat`.
6. **Bidirectional AM XML Interop (`kine/am_interop.py`, CLI `import-am` / `export-am`)**.

## Exact Mathematical Specifications (v9.0)
1. **Simpson Phase-Continuous Integration (`simpson_phase_integral`)**:
   - For any time-varying rate $f(	au)$ (frequency or RPM), accumulated phase is evaluated via Composite Simpson's Rule:
     $$\Phi(t) = \int_0^t f(	au)\,d	au pprox rac{h}{3}\left[f(t_0) + 4\sum_{k	ext{ odd}} f(t_k) + 2\sum_{k	ext{ even}} f(t_k) + f(t_n)
ight]$$
   - Eliminates backwards-time phase discontinuities when animating `osc_freq`, `swing_freq`, or `spin_rpm`.
2. **FollowPath Normal Inset & Curvature Angular Velocity (`kine/dag.py`)**:
   - Given arc-length parameterized point $\mathbf{p}(u)$ and unit tangent $\mathbf{T}(u) = (t_x, t_y)$, normal offset is $\mathbf{p}_{	ext{out}} = \mathbf{p}(u) + 	ext{inset}\cdot(t_y, -t_x)$ and angular velocity is $\omega(t) = rac{d	heta}{du}\dot{u} + \omega_{	ext{parent}}$.
3. **Hybrid True Shutter Linear-Light Accumulation (`render_frame_linear_shutter`)**:
   - Shutter window $\Delta t = rac{	heta_{	ext{shutter}}}{360^\circ \cdot 	ext{fps}}$, integrated across $N$ sub-frames $t_i = t + (\phi + rac{i+0.5}{N})\Delta t$ with normalized raised-cosine weights $w_i = \max(0.25, rac{1}{2}(1 - \cos(2\pi u_i)))$ directly in linear premultiplied `RGBA32F` space.
4. **Band() External-Tangent Variable-Width Stroke (`band_tapered_stroke_poly`)**:
   - Between circles $(\mathbf{p}_i, r_i)$ and $(\mathbf{p}_{i+1}, r_{i+1})$ separated by $d = \|\mathbf{p}_{i+1}-\mathbf{p}_i\|$, tangent angle offset is $\coslpha = 	ext{clamp}(rac{r_i - r_{i+1}}{d}, -1, 1)$, yielding smooth analytical capsule envelopes with zero bow-tie self-intersections.
5. **Deep Glow 3-Pass Filmic Shoulder (`apply_fx_deepglow`)**:
   - Combines 3 Gaussian scales ($\sigma_1 = 0.35r$, $\sigma_2 = 1.0r$, $\sigma_3 = 2.4r$) weighted by exponential falloff $w_k = 	ext{falloff}^{k-1}$, exposed by $2^{	ext{EV}}$ and compressed via filmic Reinhard-like shoulder $G / (1 + 0.35 G)$ before additive linear compositing.
6. **32-Pin Puppet Bend (`solve_puppet_bend`)**:
   - Inverse-distance weighted rigid-similarity blend $w_k(\mathbf{x}) = (\|\mathbf{x}-\mathbf{p}_k^{	ext{rest}}\|^2 + \epsilon)^{-p/2}$ combining per-pin translation, rotation $R(	heta_k)$, and local scale $s_k$.

## AI Operational Rules (v9.0)
- **Prefer Move Along Path (`pin=#path`) over manual multi-keyframe curves** whenever an object must follow an arc, S-curve, figure-8, or orbital trajectory.
- **Prefer Procedural Move Modifiers (`osc_*`, `swing_*`, `shake_*`, `spin_rpm`)** for ambient floating, handheld camera life, pendulum sway, and continuous rotation instead of hand-coding repetitive keyframes.
- **Use `fx.deepglow` + `fx.lightsweep` + `fx.chromaticzoomblur` + `fx.filmgrain`** for modern high-impact mograph polish; use `fx.beat*` when syncing punchy hits to BPM or `!audio` beat tracks.
- **Use `render_frame_linear_shutter`** whenever curved path motion, fast rotation, or puppet deformation requires true arc motion blur.

---

# KINE v8.0.0 — Mograph Precision, Two-Layer Semantic Curves & Zero-Blindspot Hunter Specification

## Core Architecture (v8.0)
KINE v8.0.0 upgrades the entire engine based on real production motion-graphics forensics (Alight Motion multi-null XMLs & full-duration remake audits):
1. **Two-Layer Semantic Curve Engine (`kine/curves.py`, `kine/dsl.py`)**: AI works 95% in intuitive, Alight-Motion-calibrated **semantic motion-intent presets** (never guessing raw Bezier coordinates), while `bezier(x1,y1,x2,y2)` remains available as a 5% escape hatch for exact `.ktp` inversion or XML import.
2. **Zero-Blindspot Visual Bug Hunter (`kine/visual_hunter.py`, `kine/scene_inspector.py`, `kine/temporal/kinematics_tracker.py`)**: Closes 5 critical production blind spots — sliding-window impulse/floaty-drift audit (immune to sparse whip-pan masking), brick-wall stop detection, dead camera channel detection, `edge=mirror` artifact + 2D OBB camera frustum void-leak detection, and "Tour of Dead Screenshots" static-plate detection.
3. **Native Mograph FX & Interactive UI Primitives (`kine/fx_vm.py`, `kine/rasterizer.py`, `kine/typography.py`)**: Replaces static baked PNG plates and ASCII icon hacks (`[v]`, `>>`, `<3`) with linear-light `fx.exposure`, `fx.softglow`, `fx.motionblur` (animatable `tune`), `fx.flip3`, `fx.skew`, infinite seamless `fx.dots`/`fx.grid`, `blend=exclude|mask`, `eval_text_scramble` (`textrand`), `eval_blink_opacity` (`blink2`), and built-in vector UI icons.

## Exact Mathematical Specifications (v8.0)
1. **AM-Calibrated Semantic Curve Family (`kine/curves.py`)**:
   - `~am_main` / `~silk_in`: $\text{cubicBezier}(0.42, 0.0, 0.0, 1.0)$ — zero-velocity ease-in $v(0)=0$, acceleration peak at $\tau \approx 0.28$, ~70% silky settle tail (66.7%–85.7% of pro AM camera moves).
   - `~am_entry` / `~cut_burst`: $\text{cubicBezier}(0.0, 0.0, 0.0, 1.0)$ — post-cut burst arriving already in motion.
   - `~am_exit` / `~whip_out_am`: $\text{cubicBezier}(0.89, 0.0, 0.32, 1.0)$ — pre-cut whip-out accelerator paired with `overhang=`.
   - `~am_ui` / `~ui_silk`: $\text{cubicBezier}(0.34, 0.0, 0.0, 1.0)$ & `~am_ui_fast`: $(0.29, 0.0, 0.0, 1.0)$ — responsive UI element motion.
   - `~step_beat`: discrete beat-synced switch (`step 1.0 0.0`).
   - `~elastic` / `elastic(amp, decay, freq)`: boundary-normalized analytical damped cosine with exact $p(0)=0, p(1)=1$ and closed-form jets $(p, v, a)$ — **strictly for hero objects; prohibited on camera (`ERR_ELASTIC_ON_CAMERA`)**.
2. **Additive Multi-Null Camera Chain (`eval_multinull_camera_chain`)**:
   - Translation & rotation superpose additively: $X(t) = X_0 + \sum_k \Delta x_k E_k(\tau_k)$ with per-axis onset stagger (`0.02s–0.10s`) generating organic multi-axis arcs.
   - Zoom composes multiplicatively in log-space: $S(t) = S_0 \exp\left(\sum_k \ln(r_k)\,E_k(\tau_k)\right)$ with exact analytical velocity $S' = S\,u'$ and acceleration $S'' = S(u'' + (u')^2)$.
3. **Scale-Invariant Brick-Wall Stop Detector (`detect_glide_brickwall_stops`)**:
   - Flags `ERR_GLIDE_BRICKWALL_STOP` whenever a track has non-zero normalized terminal slope $|E'(1^-)| \ge 0.05$ and combined velocity drops by $>85\%$ (`|v_after| < 0.15 |v_before|`) on the next frame without an overlapping continuation track.
4. **Sliding-Window Impulse & Floaty-Drift Audit (`compare_windowed_impulse_sharpness`)**:
   - Audits every 3.0s sliding window (step 1.0s) independently on local $\gamma_{\text{cand}}/\gamma_{\text{ref}}$, mean acceleration ratio, P95 acceleration ratio, and mid-energy mush band $[0.12, 0.45]\,v_{\text{p95,ref}}$.
   - Sparse whip-pans can **never** mask floaty `~drift` stretches (`SUSPECT_OVER_SMOOTHED_WINDOW`).
5. **2D OBB Camera Frustum Void-Leak Check (`detect_camera_frustum_void_leaks`)**:
   - Projects all 4 rotated viewport corners $(c_x, c_y) + R(\theta)[\pm \frac{W}{2s}, \pm \frac{H}{2s}]^\top$ against world bounds $[-W_{\text{world}}/2, +W_{\text{world}}/2] \times [-H_{\text{world}}/2, +H_{\text{world}}/2]$ and reports exact overflow pixels (`WARN_CAM_FRUSTUM_VOID`).
6. **Stage-5 Joint Displacement + Speed AM Inversion (`classify_am_curve_preset`)**:
   - Classifies every extracted keyframe segment into `~am_main`, `~am_entry`, `~am_exit`, `~am_ui`, `~linear`, or `~elastic` using noise-robust joint $L_2$ matching on smoothed displacement $u_s(\tau)$ and unit-mean speed profile.

## Mandatory Operational Rules for AI Agents (v8.0)
1. **Default Camera Grammar**: Use `~am_main` (segments `1.0s–1.7s`) overlapped by `35%–90%` (`+` additive or `[overlap=]`) with subtle micro-tilt (`±2°..±6°`). Reserve `~am_entry` for post-cut bursts and `~am_exit` + `overhang=` for pre-cut whip-outs. Never put `~elastic` on `#cam`, and never leave `settle=glide` / `~longtail` ending into a dead gap.
2. **Never Use `edge=mirror` on UI/Text Worlds**: Build full-bleed worlds (expanded background + `fx.dots`/`fx.grid`) or real OS transitions (`fx.blur` frosted backdrop, `blend=mask`/`exclude`, `fx.exposure` flash bridge) so text never mirrors upside-down.
3. **Chrome vs. Live Layer Rule (No "Tour of Dead Screenshots")**: Static `img` plates are strictly for passive chrome (phone frame, wallpaper). Every focal UI element the camera targets (typing text, checkmarks, progress rings, toggles, cards, cursors) MUST animate live natively while the camera arrives.
4. **Zero ASCII Icon Hacks**: Never write `[v]`, `[x]`, `>>`, or `<3` in text layers; use built-in vector UI icons (`get_vector_icon_paths`) or verified UTF-8 glyphs.

---

# KINE v7.0.0 — 5-Stage Kinematic Object & Speed-Graph Mathematical Specification

## Core Design Principle (v7.0)
Extract exact **multi-object 5-DoF trajectories**, **atomic multi-keyframe boundaries**, and **speed-graph curve parameters** (`onset`, `peak_at`, `sharpness`, `settle`, `gamma`) directly from video frames in pure NumPy — eliminating monolithic single-curve fits and exposing over-smoothed/floaty candidate motion as a non-blocking Tier-1 suspect (`SUSPECT_OVER_SMOOTHED_IMPULSE`).

## Exact Mathematical Formulas (`kine/temporal/kinematics_tracker.py`)
1. **Stage 1 — Log-Polar FFT 4-DoF Camera Similarity**:
   - High-pass emphasized log-magnitude spectrum $M(u,v) = \ln(1 + |\mathcal{F}\{W \cdot I\}|) \cdot H(u,v)$ mapped to log-polar $(	heta, \ln r)$ with base $b = \exp(\ln(r_{\max}/r_{\min}) / N_r)$.
   - Phase correlation peak $(\Delta	heta, \Delta
ho)$ yields $\Delta	ext{rot} = \Delta	heta \cdot rac{180^\circ}{N_	heta}$ and $s = b^{\Delta
ho}$; inverse-warping $I_b$ by $(-\Delta	ext{rot}, 1/s)$ followed by parabolic sub-pixel phase correlation yields $(\Delta x, \Delta y)$ to sub-pixel precision.
2. **Stage 2 — 6-State Constant-Velocity Kalman Filter (Joseph Form) & Exact Hungarian Assignment**:
   - State $\mathbf{x}_k = [p_x, p_y, v_x, v_y, \ln s, 	heta]^	op$, covariance update $P = (I - K H) P (I - K H)^	op + K R K^	op$ (guaranteed symmetric positive semi-definite).
   - Combined assignment cost $C_{ij} = w_d rac{\|\hat{\mathbf{p}}_i - \mathbf{p}_j\|}{D_{	ext{norm}}} + w_{	ext{iou}}(1 - 	ext{IoU}_{ij}) + w_{	ext{app}}(1 - \cos(\mathbf{f}_i, \mathbf{f}_j))$, solved to exact global minimum via pure-NumPy Hungarian algorithm (`hungarian_min_cost`).
3. **Stage 3 — Weighted Sub-Pixel 5-DoF Inertia Tensor**:
   - Weighted centroid $(c_x, c_y) = rac{\sum w_p \mathbf{r}_p}{\sum w_p}$ converted to KINE Y-up camera-compensated coords.
   - Inertia eigenvalues $\lambda_{1,2} = rac{\mu_{20}+\mu_{02} \pm \sqrt{(\mu_{20}-\mu_{02})^2 + 4\mu_{11}^2}}{2}$, semi-axes $s_x = 2\sqrt{\lambda_1}, s_y = 2\sqrt{\lambda_2}$, principal CCW angle $	heta = rac{1}{2}\operatorname{atan2}(2\mu_{11}, \mu_{20}-\mu_{02})$ unwrapped across frames.
4. **Stage 4 — Vandermonde Savitzky-Golay & 4-Rule Keyframe Splitting**:
   - Exact least-squares polynomial projection $C = (A^	op A)^{-1} A^	op$ yields smoothed position $y_s$, velocity $v_s = y'_s / \Delta t$, and acceleration $a_s = y''_s / \Delta t^2$.
   - Rest threshold $v_{	ext{rest}} = \max(0.06\, v_{	ext{peak}}, 0.25\,\Delta_{\min}/\max(0.25, T_{	ext{total}}))$; splits at Motion Onset, Hold Entry, Sign Reversal ($v_{i-1} v_i < 0$), and Impulse Kick.
5. **Stage 5 — Exact Speed-Graph Inversion & Tier-1 Impulse Sharpness Audit**:
   - Normalized progress $u(t) = rac{y_s(t) - v_0}{v_1 - v_0}$, impulse ratio $\gamma = rac{\max |u'|}{\operatorname{mean}|u'|}$, sharpness $\sigma = \operatorname{clip}\left(rac{\gamma - 1}{3.5}, 0, 1
ight)$.
   - Onset: `steady` if $\gamma < 1.25$; `snap` if $v_0/v_{	ext{peak}} \ge 0.45$; `weighted` if $v_0/v_{	ext{peak}} \le 0.18 \land \sigma \ge 0.20$.
   - Tier-1 `SUSPECT_OVER_SMOOTHED_IMPULSE`: flagged when $\gamma_{	ext{ref}} \ge 1.85$, $\gamma_{	ext{cand}}/\gamma_{	ext{ref}} < 0.58$, and $v_{	ext{peak,cand}}/v_{	ext{peak,ref}} < 0.65$ (never Tier-0; waivable via `!ack`).

## Operational Rules for AI Agents (v7.0)
1. Run `kine track-kinematics input.mp4 -o kinematics.json --max-frames 0` alongside `kine hunt-ref` when analyzing reference motion so every object's multi-keyframe segments and speed-graph parameters (`onset`, `peak_at`, `sharpness`, `settle`) are grounded mathematically.
2. Treat `SUSPECT_OVER_SMOOTHED_IMPULSE` as a Tier-1 diagnostic: sharpen the curve (`ease:snap`/`expo` or `curve(...)`) if unintended floatiness occurred, or `!ack` with reason if intentional smoothing was requested.

---

# KINE v6.0.0 — Visual Bug Hunter Mathematical & Operational Specification

## Core Design Principle
Never ask an LLM to blindly scan 800+ frames for motion bugs. **KINE hunts mathematically at 30 fps and emits Top-K Minimal Visual Repro (MVR) strips; the AI performs targeted semantic triage and surgical `!patch` edits.**

## Exact Mathematical Formulas (`kine/visual_hunter.py`)
1. **Vectorized Spatial `8×4` Patch-MAD**:
   $$P(y,x) = \frac{1}{|\Omega_{y,x}|} \sum_{p \in \Omega_{y,x}} \frac{1}{3} \sum_{c=1}^{3} |I_t(p,c) - I_{t-1}(p,c)|, \quad P_{\max} = \max_{y,x} P(y,x)$$
2. **FX/Wipe Birth-Frame Oriented Bounding Box (`ERR_FX_ONSCREEN_SPAWN`)**:
   $$\text{hw}_{\text{aabb}} = h_w |\cos\theta| + h_h |\sin\theta|, \quad \text{hh}_{\text{aabb}} = h_w |\sin\theta| + h_h |\cos\theta|$$
   Flags if intersection with `[-W_half, +W_half] × [-H_half, +H_half]` covers `>= 12%` of the canvas without opacity/scale ramp (`<= 0.15`), and reports `recommended_pos_x = ±(W_half + hw_aabb + 20)`.
3. **Cold-Entry Momentum Ratio (`COLD_ENTRY_MOMENTUM`)**:
   $$r_v = \operatorname{clip}\left(\frac{|v(t_{\text{in}})|}{\max(|v_{\text{peak}}|, 10^{-6})}, 0, 1\right)$$
   Flags visible mid-scene entries (`opacity >= 0.5, scale >= 0.35`) without opacity ramp when `r_v < 0.15`.
4. **Root-Cause Suspicion Score & Genre Weighting**:
   $$S = \operatorname{clip}\left(\text{severity} \times w_{\text{genre}} \times (1 + 0.35 \ln(1 + n_{\text{symptoms}})), 0, 2.0\right)$$
5. **Phase-Correlation Flow & Radial Divergence (Pure NumPy)**:
   $$C = \mathcal{F}^{-1}\left(\frac{F_b F_a^*}{\max(|F_b F_a^*|, 10^{-7})}\right), \quad \text{div} = \ln\left(\frac{E_{\text{out},t}/E_{\text{in},t}}{E_{\text{out},t-1}/E_{\text{in},t-1}}\right)$$
6. **Content-Hash `!ack` Signature**:
   `sig = sha256(f"{CODE}|{round(t*20)/20:.2f}|{sorted_entities}|{scene_id}|{relevant_kine_lines}")[:8]`
   - Any edit to the referenced `.kine` lines immediately flips `ACKED` → `ACK_EXPIRED`.
   - `TIER_0` invariants reject `!ack` unconditionally (`BLOCKED_TIER0`).

## Mandatory AI Workflow
- **From Scratch (Zero-Shot)**: draft `.kine` → `kine hunt --script draft.kine --micro-render` → open every PNG in `hunt_report/tickets/` → fix via `!patch` (or `!ack sig=...` for intentional Tier-1 choices) → `kine render` → final `kine hunt --video out.mp4 --script draft.kine`.
- **From Reference (`--ref`)**: `kine hunt-ref input.mp4` → inspect every strip in `ref_radar/` (do NOT split continuous camera pans into separate `!scene` blocks) → build `.kine` → `kine hunt --script video.kine --video out.mp4 --ref input.mp4 --strict`.

---
---
name: kine-ssa-v5
description: Deterministic KINE-SSA v5.9 + KINE-TP v1.0 + KINE-PULSE v1.1 (with Precision 9-Anchor Placement, Endpoint-to-Endpoint Connector Geometry, Zero-Syntax-Tax Asset Ruler Grid, Auto-Crop 1:1 Error Close-Ups, and Compact Zero-Shot CHEATSHEET.md) motion graphics and AI-first temporal-perceptual reasoning engine with full After Effects / Alight Motion non-FX editing core (null/parenting, container clip, !comp pre-compositions + time_remap, !global layers, Universal 4-Axis Kinesthetic Curve Engine with zero-onset-pollution glide_bezier, pre_roll/overhang temporal bleed, relational phase chaining, opt-in !canvas edge=mirror|repeat|clamp & shutter=0..360, text split=glyphs|words with exact kerning, !scene overlap=, C99/OpenMP SIMD affine sprite blitter + 2-tier linear mipmaps + L1-LUT OkLCh color grading + fused vignette, fork-safe multi-process GOP frame rendering, full vector craft, text animators, cam2d/cam3d LookAt, categorized Sensory Telemetry QA, KINE-TP v1.0 0.1ms temporal-perceptual DSL, KINE-PULSE v1.1 INT8 CPU perception model, and fail-closed channel-selective reference gate with !allow waivers, audit-diff strips, and 8-DoF camera transfer).
---

# KINE-SSA v5.9 + KINE-TP v1.0 + KINE-PULSE v1.1 — AI Agent Production Playbook

## 1. Strict 6-Sigil Grammar & Directives (v5.6)
Every `.kine` program uses **strictly 6 sigils** (`!` directives, `~` curves, `@` cues, `#` entities, `>` tracks/drivers, `?` witnesses) and `//` line comments:
- `!canvas WxH @FPS bg=#RRGGBB dur=Xs [profile=...] [edge=none|mirror|repeat|clamp] [shutter=0..360]`
  - Accepts glued `WxH@FPS`, spaced `WxH @FPS`, or `fps=FPS`; set `bg=transparent` for alpha export.
  - **`edge=`** (default `none`): opt-in edge tiling (`mirror` = Alight Motion Tiles+Mirror, `repeat`, `clamp`) filling out-of-bounds areas during fast `cam2d` whip pans/rotations so no blank edges leak.
  - **`shutter=`** (default `180.0`): scales velocity-coupled `cam2d` directional motion blur (`0` = crisp 0-blur for UI/stop-motion, `180` = cinematic default, `270..360` = heavy whip smear).
- `!allow <t0>..<t1> <CODE|ALL> [reason="..."]` — explicit, auditable waiver for intentional user-approved divergences from a reference video (evaluated by `kine gate` and logged in `ACTIVE WAIVERS`). Single timestamp `!allow 10.5s FAKE_HARD_CUT reason="..."` is also valid.
- `!global` — persistent HUD/logo/watermark layers rendered across all scenes (skipped inside `!comp`).
- `!comp <name> dur=Xs` — reusable pre-composition instantiated with `#id comp src=#<name> pos=(x,y) scale=1.0 loop=cycle|pingpong` and optional `> #id time_remap [t0..t1] a..b ~curve`.
- `!scene <sid> dur=Xs [at=Ys] [overlap=Zs]` — auto-chains sequentially if `at=` is omitted; automatically defines `@start`, `@end`, `@cut`, `@<sid>.start`, `@<sid>.end`. Opt-in `overlap=<sec>` (default `0.0`) blends the first `Zs` seconds smoothly with the outgoing scene while keeping standard hard-cut `!scene` behavior untouched when omitted.
- `!audio @bgm src="file.wav" ...` — declarative audio stem with automatic beat tracking (`@bgm.beat[N]`) and continuous envelope/band drivers (`audio=@bgm.bass`).


## 1B. Precision 9-Anchor Placement, Connectors & Visual Grounding (v5.7)
For low-token system prompts, load `CHEATSHEET.md` (<480 tokens). Never guess raw coordinates when aligning elements or connecting nodes:

- **Canonical 9-Anchor Placement (`at=#ref.nw..se` + `piv=nw..se` + `dx=` `dy=`)**:
  - Anchors in Y-up ANC-1000: `nw=(-1,+1)`, `n=(0,+1)`, `ne=(+1,+1)`, `w=(-1,0)`, `c=(0,0)`, `e=(+1,0)`, `sw=(-1,-1)`, `s=(0,-1)`, `se=(+1,-1)`.
  - Supports `#entity.<anchor>`, `canvas.<anchor>`, and `safe.<anchor>`, resolved in cycle-safe topological order with exact rotation- and scale-aware transforms:
    - $\mathbf{A}_R(k) = \mathbf{p}_{R,\text{eff}} + R(\theta_R)(u_k h_{w,R},\, v_k h_{h,R})$
    - $\mathbf{p}_E = \mathbf{A}_R(k) + (\Delta x, \Delta y) - R(\theta_E)(u_q h_{w,E},\, v_q h_{h,E})$
  - Example: `#badge rect box=(110,40) at=#card.ne piv=c dx=6 dy=-4 fill=#38BDF8 z=15`
- **Endpoint-to-Endpoint Connectors (`from=#a.e to=#b.w [pad_start=] [pad_end=] [sag=]`)**:
  - Supported on `line`, `rect`, `capsule`, and `path` (quadratic Bezier arc with perpendicular sag deflection $\mathbf{c}_{\text{local}} = (-\hat{u}_y \cdot \text{sag},\, \hat{u}_x \cdot \text{sag})$).
  - Degenerate coincident endpoints and padding exceeding chord length are mathematically clamped via $\epsilon = 10^{-6}$ (zero NaN/Inf).
  - Example: `#wire path from=#node_a.e to=#node_b.w pad_start=12 pad_end=12 sag=48 stroke=#F59E0B width=4 z=11`
- **Zero-Syntax-Tax Asset Ruler Grid (`kine grid`)**:
  - Before placing, cropping, or rigging any raster PNG/JPEG asset, run:
    `kine grid sprite.png -o sprite_grid.png [--step 100] [--sub-step 25] [--roi x0,y0,x1,y1]`
  - Returns JSON with `opaque_bbox_px`, `alpha_center_of_mass_px`, and all 9 `canonical_pivots` (`px`, `norm_pct`, `anc_offset_from_img_center`).
- **Auto-Crop 1:1 Error Close-Ups (`kine inspect --crop-errors`)**:
  - Run `kine inspect scene.kine --range 5s..9s --strip-out som.png --crop-errors err.png` to inspect 1:1 zoomed crops centered on top spatial issues / swept collisions with Set-of-Mark boxes.


## 1C. Full-Duration Integrity, Native `img`, Anti-Ghosting & 2.5D Flip under `cam2d` (v5.8)
- **Native Raster Primitive (`#id img`)**: Prefer `#id img src="assets/art.png" box=(W,H) fit=contain|cover|fill r=16 stroke=#HEX stroke_w=4` over `!html` wrappers for images/sprites — blits via C99 SIMD and is audited automatically for `WARN_IMAGE_CROP_LOSS` ($1 - \min(r_{\text{src}}/r_{\text{box}},\, r_{\text{box}}/r_{\text{src}}) > 0.22$).
- **2.5D Perspective Card Flip under `cam2d`**: Animate `rot.x` or `rot.y` (e.g., `> #card rot.y [t0..t1] 0 -> 180 ~am_whip`) directly under `cam2d` without converting the scene to `cam3d`.
- **Never Abuse `!scene overlap=` or `!allow` Waivers**:
  - `kine inspect` audits dual-scene overlap seams and flags `ERR_OVERLAP_GHOSTING` when foreground elements double-expose across `overlap > 0`. Merge continuous whip-pans into one `!scene` or use `overlap=0.0s` with an opaque wipe.
  - `kine gate` decodes **full video duration** (`--max-frames 0`), fails closed if `--ref-range` matches `<2` frames (`ERR_EMPTY_COMPARISON_RANGE`), enforces `--max-waivers 6` (`ERR_WAIVER_BUDGET_EXCEEDED`), and checks 2D motion vector direction (`DIRECTION_INVERTED`), blank gaps (`BLANK_FRAME_GAP`), and `timing_lag_ms`.


## 1D. Birth/Death Continuity, Differential 8×4 Patch-MAD & Category-Aware Inspection (v5.9)
- **Differential Local Pop-In & Strict Hard-Cut Gate (`diff_gate.py`)**:
  - `FAKE_HARD_CUT` no longer excuses candidate hard cuts during continuous reference `trans_whip` pans and catches matching-background (white-on-white) cuts via `8×4` tile MAD + homography inlier drop.
  - `ERR_LOCAL_POP_IMPULSE` catches localized 1-frame object pop-ins (`cand_max_tile_mad >= 0.28` and `cand - ref >= 0.22`) while staying 100% differential (reference-matched beat snaps pass with 0 false positives).
- **Analytical Birth/Death Continuity (`WARN_ABRUPT_POP_IN` / `WARN_ABRUPT_POP_OUT`)**:
  - Every mid-scene foreground entrance/exit must use an opacity fade, scale/reveal/trim ramp, off-screen slide, wipe occlusion (`>= 80%`), or explicit `snap=true` (for intentional 1-frame beat-sync snaps).
- **Category-Aware `kine inspect --category ...`**:
  - Supports `mograph_cam`, `typography_explainer`, `data_viz`, `editorial_cinematic`, and `character_vector` (auto-read from `!canvas profile=...`), allowing slow dissolves (`overlap >= 0.40s`) in `editorial_cinematic` and calm static frames in `editorial_cinematic`/`data_viz`.

## 2. Universal 4-Axis Kinesthetic Curve Engine & Timeline Physics
KINE v5.6 is **genre-universal** (never overfit to a single editing style). Express motion physics directly with 4 orthogonal, physically interpretable axes instead of guessing raw Bezier numbers:

```kine
~hero curve(onset=weighted, peak_at=0.28, sharpness=0.80, settle=glide)
~dolly curve(onset=steady, peak_at=0.50, sharpness=0.25, settle=glide)
~toon motion(onset=anticipation, peak_at=0.35, sharpness=0.72, settle=overshoot)
~anime curve(onset=impulse, peak_at=0.15, sharpness=0.90, settle=step(12))
```

- **4 Orthogonal Axes** (`curve(...)` or alias `motion(...)`):
  - `onset`: `weighted` (exact `v(0)=0.0` physical mass), `impulse` (`v(0)>0`), `anticipation` (back-pull wind-up `v(0)<0`), `steady` (fluid-head cinema ramp, or exact linear when `sharpness<=0.05`)
  - `peak_at`: `0.05..0.95` (where peak velocity occurs along the interval)
  - `sharpness`: `0.0..1.0` (0.0 = linear, 0.25 = fluid-head cinema dolly, 0.8+ = punchy Alight Motion velocity spike)
  - `settle`: `stop` (`v(1)=0`), `glide` (`glide_bezier`: $p(t)=(1-\eta)B(t)+\eta t^2$ preserving **exact `v(0)=0.0`** on weighted onset while keeping `v(1)=2\eta>0` alive!), `overshoot` / `overshoot(amp)`, `step(N)` (anime on-2s/on-3s)
- **Built-in Unambiguous Presets** (calibrated across all genres):
  - Mograph / Alight Motion: `~am_glide` (`0.42,0,0,1`), `~am_heavy` (`0.58,0,0,1`), `~am_catch` (calibrated `5.1×` catch), `~am_launch` (calibrated `5.1×` launch), plus legacy `~longtail`, `~punch_tail`, `~zoom_tail`, `~silk_whip`, `~snap`, `~editorial`, `~whip`, `~linear`, `~step`, `~hold`
  - Cinema / Documentary: `~cinema_dolly` (fluid-head S-curve `peak_v≈1.37×`, `v(0)=0.0`, `cut_v≈0.33`)
  - UI / Product: `~ui_crisp` | Cartoon / Playful: `~toon_bounce` | Anime Stepped: `~anime_on2s`
- **Temporal Bleed (`pre_roll=` & `overhang=`)**: Extend keyframe evaluation outside the visible scene window so velocity is already flowing at cut-in (`pre_roll=0.35s`) and never hits a dead stop before cut-out (`overhang=1.6x` or `overhang=1.2s`):
  `> #cam2 pos.x [@start..@end] -160 -> 140 ~am_glide overhang=1.6x`
- **Relational Phase Chaining**: `[overlap=0.37 dur=1.8s]`, `[after=0.15s dur=0.8s]`, `[sync=peak dur=0.5s]`.
- **Additive Overlap (`+[...]`) & Log-Space Optical Zoom (`*[...]`)**:
  - `> #rig pos.y +[overlap=0.35 dur=1.4s] 0 -> 18 ~am_glide`
  - `> #cam2 zoom *[@start..@end] 0.94..1.08 ~am_glide overhang=1.4x`
- **Looping, Drivers & Posterize**: `loop=cycle|pingpong|offset|continue`, `follow=#lead.pos.x lag=60ms`, `audio=@bgm.bass mult=0.25 offset=1.0`, `posterize_fps=12`.

## 3. Hierarchy, Parenting, World-Space Camera, Path-Pinning & Clipping
- **Null Objects & Recursive Parenting**: `#rig null pos=(0,0) scale=1.0 rot=0`, `#child rect parent=#rig ...` (inherits 3×3 homogeneous transform, opacity unless `inherit_opacity=false`, and world-space velocity; cycles raise `ERR_PARENT_CYCLE`).
- **True World-Space `cam2d` + 2.5D `parallax=`**: `#cam2 cam2d pos=(0,0) zoom=1.0 rot=0 [edge=mirror] [shutter=240]` transforms all non-`fixed` world layers analytically BEFORE rasterization. Use `parallax=0.25` (sky), `0.6` (midground), `1.0` (foreground).
- **Multi-Waypoint Continuous Paths**: `waypoints="x0,y0; x1,y1; x2,y2"` + animated `waypoints_t` (`0.0 -> 1.0`) for $C^1$ Centripetal Catmull-Rom arc-length journeys (`waypoints_orient=true` optional).
- **Exact Geometric Path-Pinning**: `pin=#wire@0.35 pin_u=0.35 pin_orient=true pin_offset=(0,10)` locks any entity onto a moving `path`, `line`, `arc`, `ring`, `circle`, `ellipse`, `rect`, `poly`, `star`, or `capsule`.
- **Container Clipping & Masks**: `clip=true` on any parent shape, `mask=#shape_id [mask_invert=true] [mask_feather=8]`, `matte=#luma_id`.

## 4. Full Vector Engine, Exact-Kerning Typography & HTML/CSS Static Elements
- **Vector Primitives & Modifiers**: `rect`, `circle` (`r=` or `radius=`), `ellipse`, `arc`/`ring`, `poly`, `star`, `capsule`, `line`, `path`, `morph`, `bool` (`union|subtract|intersect|xor`), `repeater` (`linear|radial|grid`), `round_corners`, `offset_path`, `wiggle_amp`, tapered/dashed strokes, OkLab color animation.
- **Exact-Kerning Text Splitting (`split=glyphs|words`, v5.6)**:
  ```kine
  #title text txt="GOLDFISH MEMORY" size=54 color=#FFFFFF pos=(0,0) split=glyphs
  > #title pos.y [0.0s..1.0s] -40 -> 0 ~am_glide
  > #title_g0 rot [0.5s..1.2s] 0 -> -18 ~am_glide
  ```
  Parent `#title` becomes a `null` group at `pos=(0,0)`, while `#title_g0..#title_gN` (or `#title_w0..#title_wN` for `split=words`) are placed at exact PIL advance-width kerning coordinates from frame 0 — eliminating hard-swap kerning jumps when transitioning from static text to per-letter kinetic arcs or radial bursts.
- **Typography & Data Viz**: `reveal=0..1 cursor="_"` typewriter, `path=#arc_id` text-on-path, `glyph.*`/`word.*`/`line.*` text animators, `counter`, `chart.bar`, `chart.line`, `chart.pie`, `chart.race`.
- **HTML/CSS Static Elements (`!html_css`, `!html <name>`, `#id html`)**: Optional pure-CPU `weasyprint` + `pypdfium2` static visual element rasterizer with transparent linear-light RGBA32F output, 2-tier SHA-256 disk/LRU cache (64 entries), scale-aware oversampling, `{{var}}`/`v_key=` substitution, and C99/OpenMP SIMD affine blitting.

## 5. Cameras, C99/OpenMP SIMD Acceleration & Parallel GOP Render
- **3D Camera**: `#cam cam3d pos=(0,0,1200) target=#hero_id [parent=#rig] fov_y=45.24 focus_dist=1200 aperture=2.8`.
- **C99/OpenMP SIMD Kernels**: `kine_blit_sprite_affine_f32` (11×+ faster rotated sprite blitting), `kine_fx_grade_oklch_f32` (L1-LUT OkLCh grading with HDR fallback, ~4–10× faster), `kine_fx_grade_vignette_f32`, and directional motion blur.
- **Parallel GOP Frame Rendering (`--workers N`)**: `kine render scene.kine -o out.mp4 --workers 0` auto-tunes fork-safe `spawn` worker processes with clean `OMP_NUM_THREADS` partitioning (`--workers 1` for single-process).

## 6. Fail-Closed Reference Gate, KINE-PULSE v1.1 & Waiver Protocol (v5.6)

Whenever reconstructing or adapting a reference video, **never rely solely on sparse contact sheets or passive warnings**. Use the v5.6 differential gate powered by **KINE-PULSE v1.1** (`kine/temporal/pulse_model.py` + `weights/kine_pulse_v1_int8.npz`, 146.6 KB pure-NumPy INT8):

1. **Zero-Overfitting Differential Channels (`--lock rhythm,camera,blur`)**:
   - Compares **dynamics only** (temporal boundary rhythm, 8-DoF camera velocity continuity, and PSF directional blur anisotropy) — never raw pixels/colors. Re-skinning characters, changing text, or re-grading colors passes with `0` violations.
   - Violation codes: `FAKE_HARD_CUT`, `MISSING_HARD_CUT`, `C1_CAMERA_STALL`, `MISSING_BLUR`, `DEAD_FREEZE`.
2. **Fail-Closed Strict Mode vs Explicit User-Approved Waivers**:
   - In `--mode strict` (default), any unwaived violation returns **exit code `2`** (`status: "FAIL"`).
   - **Never silently suppress a real bug.** If a divergence is **intentional** (requested or confirmed by the user — e.g. adding a dramatic freeze, changing a cut point, or replacing the outro), record an explicit waiver:
     - Localized waiver in `.kine`: `!allow 10.2s..10.8s FAKE_HARD_CUT reason="User requested beat cut"`
     - Partial reference locking: `--ref-range 0s..22s` (exempts custom outro)
     - Full remix / heavy rewrite: `--mode adapt` (advisory exit `0`) or `--waive-all "User requested full structural remix"`
   - Every applied waiver is transparently surfaced in `ACTIVE WAIVERS` in the JSON output so the user can audit what was waived and why.
3. **Auto-Windowed 30fps Diff Strip (`kine audit-diff` / `--strip-out`)**:
   - Automatically crops the Top-K highest-severity violation windows (7 frames each at full frame rate) into a 3-row visual inspection strip (**Row 1: Reference**, **Row 2: Luminance-Diff Heatmap**, **Row 3: Candidate**). Always inspect this strip visually before delivering a reference reconstruction.
4. **Direct 8-DoF Camera Transfer (`kine tp-transfer-cam`)**:
   - Extracts pan X/Y, log-zoom, and rotation from a reference video via KINE-PULSE v1.1 (`0.11 px` pan MAE, `682 FPS`) and emits a ready-to-use `.kine` `#cam` rig with `edge=mirror`.

## 7. Categorized `kine verify` & Sensory Telemetry Workflow
1. Write `.kine` script choosing the right profile (`--category` or `!canvas profile=...`).
2. Run `kine verify scene.kine --category <cats>` until `errors == 0` and `warnings == 0` (`status == "PASS"`):
   - **Layer 0 Universal (always on)**: SSA/DAG/NaN, `WARN_BORDER_LEAK`, pixel-aware APCA contrast (`>= 60`), `ERR_HTML_TEMPLATE_MISSING`, exposure clipping.
   - **`mograph_cam`**: `WARN_MID_SCENE_DEAD_STOP`, `WARN_FLAT_PARALLAX`, `WARN_VELOCITY_DEAD_STOP`, `WARN_TELEPORT_JERK`, `WARN_HARD_TURN_HITCH`, `WARN_SHORT_EXTREME_CURVE`.
   - **`typography_explainer`**: `WARN_FAST_READING_SPEED` (>260 WPM), `WARN_SOCIAL_SAFE_ZONE`, `WARN_TEXT_OCCLUSION`, `WARN_MONOTONOUS_TIMING`.
   - **`data_viz`**: `ERR_CHART_SCALE_DISTORTION`, `WARN_NON_TABULAR_COUNTER`, `WARN_DATA_VIZ_UNSETTLED`.
   - **`editorial_cinematic`**: relaxes `mograph_cam` dead-stop/jerk/hitch rules; enforces `WARN_FLASH_WASH_OUT` and `WARN_EXPOSURE_JUMP`.
   - **`character_vector`**: IK snap/NaN, morph bow-tie, `WARN_PART_SEAM_GAP`.
3. Render preview (`kine contact-sheet`), render final MP4 (`kine render ... --workers 0`), and if reconstructing a reference video, pass `kine gate cand.mp4 --ref ref.mp4 --script scene.kine --strip-out diff.png` before delivering.

## 8. KINE-TP v1.0 — AI-First Temporal-Perceptual DSL Specification
**KINE-TP v1.0** (`.ktp`, formal grammar in `grammar/kine_tp_v1.gbnf`) is a lossless 1-to-1 temporal-perceptual frontend compiled onto KINE-SSA v5.6 (`kine/temporal/`):
- **Asymmetric 2-Layer Separation**: Compact Canonical Core (left of `;`, `!tb 10k` integer `0.1ms` deci-milliseconds, strict single-space normalization, sidecar-invariant SHA-256) + auto-generated Ephemeral Perceptual Sidecars (right of `;` and `;@[...]`: sign-aware 10-bin `;v:` profile, `o:M<S>` 180° shutter motion blur, `P<r>#occ`/`O#occ` SAT occlusion, `T#occ@t` swept-OBB sub-frame tunneling).
- **Hard Guardrails (`kine tp-validate`)**: No `[F:idx]` in track intervals, no `~step`/`~step_end` on `+`/`*`/SO(3), acyclic parent & relational DAG, no `sim.rigid` in `.ktp`.
- **Surgical Patching (`kine tp-patch`)**: Sidecar-invariant `!patch base_sha=<sha>` using disambiguated `#entity.prop:op@t0` keys.

## 9. Environment & Ecosystem Dependencies
- **Core (Required)**: `Python >= 3.10`, `numpy >= 1.24`, `Pillow >= 10.0` (includes pure-NumPy KINE-PULSE v1.1 INT8 inference and `diff_gate`).
- **Full Ecosystem (Optional)**:
  - `ffmpeg` — MP4/ProRes/VP9 rendering and video decoding (`tp-analyze`, `gate`, `audit-diff`, `tp-transfer-cam`).
  - `gcc` with OpenMP (`bash install.sh`) — C99 SIMD kernels (`kine_simd.c`).
  - `weasyprint` + `pypdfium2` (`pip install -e ".[html]"`) — static HTML/CSS visual elements.
  - `opencv-python-headless` + `onnxruntime` (`pip install -e ".[tp-ml]"`) — accelerated OpenCV homography/flow & ONNX hooks.
  - `scipy` + `scikit-learn` (`pip install -e ".[tp-train]"`) — KINE-PULSE weight retraining.

## 10. Unified CLI Quick Reference (v5.6)
```bash
# KINE-SSA v5.6 core
kine verify scene.kine --category mograph_cam+typography_explainer
kine contact-sheet scene.kine -o preview.png
kine render scene.kine -o out.mp4 --workers 0

# KINE v5.6 Reference Gate, Diff Strip & 8-DoF Camera Transfer (KINE-PULSE v1.1)
kine tp-transfer-cam ref.mp4 -o cam_rig.kine --canvas-w 1920 --canvas-h 1080
kine gate out.mp4 --ref ref.mp4 --script scene.kine --lock rhythm,camera,blur --strip-out diff.png
kine audit-diff ref.mp4 out.mp4 -o diff.png

# KINE-TP v1.0 temporal-perceptual DSL
kine tp-validate scene.ktp --with-sidecar
kine tp-compile scene.ktp -o scene.kine
kine tp-decompile scene.kine -o scene.ktp
kine tp-patch scene.ktp fix.patch.ktp -o scene_fixed.ktp
kine tp-analyze input.mp4 -o reconstructed.ktp --reference target.ktp
kine tp-export-json scene.ktp -o timeline.json --sample-fps 60
kine tp-import-json timeline.json -o roundtrip.ktp
```
## 11. KINE v5.6 Spatial-Temporal Vision, Lifespan Math & Override Protocol

### A. Explicit Entity Lifespans & DAG Propagation
- Declare `span=t0..t1` (or `in=t0` / `out=t1`), semantic `role=bg|hud|anchor|content|fx`, `persist=true`, or `allow_overlap=true` on any `#id` entity.
- **Hard Culling**: Outside $[t_{\text{in}}, t_{\text{out}}]$, `evaluate_scene_frame()` strictly excludes the entity so zero ghost elements leak.
- **DAG Propagation**: `clip=true` parents clip children to $[\max(t_{\text{in}}^c, t_{\text{in}}^p), \min(t_{\text{out}}^c, t_{\text{out}}^p)]$; `null` rigs extend to cover all active children; entities referenced by `parent=`, `pin=`, `follow=`, `mask=`, `matte=`, or `target=` are `DEPENDENCY_LOCKED`.

### B. Relational Layout & Auto-Reflow (Y-Up ANC-1000)
- `slot=top_left|top_center|top_right|mid_left|center|mid_right|bottom_left|bottom_center|bottom_right [pad=40]`
- `below=#ref|above=#ref|right_of=#ref|left_of=#ref [gap=24] [align=left|center|right|top|bottom]` (in Y-up ANC-1000: `below` places at $y_{\text{ref}} - h_{\text{ref}}/2 - \text{gap} - h/2$).
- Parent container `layout=row|col|grid [gap=24] [cols=2] [fit=safe]` automatically lays out children and scales uniformly by $s = \min(W_{\text{safe}}/W_{\text{tot}}, H_{\text{safe}}/H_{\text{tot}})$ when `fit=safe` is set.

### C. Mathematical Core of `kine inspect --range t0..t1`
1. **Screen-Space Projection**: For `cam2d` with parallax $p$, zoom $z$, rotation $\theta$:
   $$\mathbf{x}_{\text{scr}} = R(-\theta)\,z\,(\mathbf{x}_{\text{world}} - p\,\mathbf{c}_{\text{cam}})$$
2. **True Z-Stack Exact OBB Occlusion**: On a deterministic $160\times 90$ grid, each entity's convex rotated OBB mask $M_i$ is accumulated front-to-back with transmittance $T(x,y) \leftarrow T(x,y)(1 - \alpha_i)$:
   $$\text{visible\_area\_pct}_i = \frac{100}{N_{\text{grid}}}\sum_{(x,y)\in M_i} T_{>i}(x,y), \quad \text{occluded\_pct}_i = 100\left(1 - \frac{\sum_{M_i} T_{>i}}{|M_i|}\right)$$
3. **4-Condition `SUSPECT_LINGERING` Criterion**: Flagged iff (1) track-idle ($t - t_{\text{last}} \ge 0.35\text{s}$, no future tracks, speed $< 5$ anc/s), (2) non-immune role (not `bg/hud/anchor/fx`, not `persist`, not `DEPENDENCY_LOCKED`), (3) not within `ACTIVE_READING` window ($\text{words}/220\text{ WPM}$), and (4) spatially superseded ($\ge 20\%$ overlap by a younger entity).
4. **Scoped Auditable Overrides & Cap**:
   - `!allow 5.0s..9.0s KEEP:#id reason="..."` or `!allow 5.0s..9.0s OVERLAP:#a,#b reason="..."`
   - Mandatory non-empty `reason`; per-scene cap (`--max-overrides 3`) prevents lazy override abuse; all applied overrides appear in `ACTIVE OVERRIDES`.
5. **Declarative Intent Contracts**:
   - `?at 6.0s only_active(#bg, #hud, #card)`
   - `?during 5.0s..9.0s no_overlap(#title, *)`
   - `?during 5.0s..9.0s on_screen(#cta)`

### D. v5.6 Vision & Simulation CLI Commands
```bash
kine inspect scene.kine --range 5s..9s --step 0.5 --format text --strip-out overlay.png
kine simulate-patch scene.kine fix.patch --range 5s..9s
python3 run_pipeline.py
python3 benchmark/benchmark_spatial_vision.py
```
