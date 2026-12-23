# KINE Engine v10.3.0 — Smooth Flow Kinematics, 3D Z-Depth Auditor & Optical Flow Audit + Multi-Language Frontends

KINE **v10.0.0** achieves full mathematical and visual feature parity with **AbsentMotion v5.6.5** on **100% deterministic CPU (NumPy + C99/OpenMP SIMD, Zero GPU / Zero OpenCV / Zero PyTorch)** while preserving every v9.1.0 precision fix (`kine preview-render`, `-deactive verify, hunter`, `mask_only=true`, `fill=none`, and native 3D `circle` flip).

## What's New in v10.3.0 — Smooth Flow Kinematics, 3D `cam3d` Z-Depth & Optical Flow Audit
1. **Fixed `am_glide` & 6 Optical-Flow-Calibrated Smooth Flow Bezier Presets (`kine/curves.py`, `py_sdk.py`, `ts_sdk/kine_sdk.ts`)**:
   - Fixed the `am_glide` duplicate bug (previously identical to sharp `am_main` 4.38× peak; now true continuous drift `bezier(0.35, 0.05, 0.35, 0.95)`, Peak `2.00×`, ActiveWidth `76.6%`).
   - Added 6 Smooth Flow presets across `.kine` DSL, Python SDK, and TypeScript/JS SDK: `smooth_bell` `(0.42,0,0.22,1)`, `balanced_flow` `(0.45,0,0.30,1)`, `silky_out` `(0.22,0,0.12,1)`, `soft_entry` `(0.12,0.45,0.18,1)`, `soft_exit` `(0.68,0,0.42,1)`, and `cont_drift` `(0.35,0.05,0.35,0.95)`, plus `curve_velocity_metrics()`.
2. **Ergonomic `make_cam3d` / `makeCam3D` & Z-Depth Auditor (`audit_z_depth` / `auditZDepth`)**:
   - Added `dolly_z`, `add_roll`, `set_dof`, and `make_cam3d`/`makeCam3D` helpers with compile-time Z-depth auditing (`WARN_CAM2D_FLAT_WORLD`, `WARN_FLAT_Z0_SCENE`, `WARN_ZERO_Z_SPAN`) to prevent accidental flat `Z = 0` renders.
   - Fixed `rrect` primitive aliasing (`dsl.py`, `py_sdk.py`, `ts_sdk/kine_sdk.ts`) and automatic `!scene main` wrapping on single-scene SDK scripts.
3. **Optical Flow Velocity Profile Auditor (`kine/flow_audit.py` & CLI `kine flow-audit`)**:
   - Extracts per-10-frame `p90 px/frame` flow, `spike_ratio`, `dead_frames (<1 px/f)`, and `recommended_curve` from any reference video, and compares candidate renders against references to flag `WARN_SHARP_GRAPH` and `WARN_EXCESS_DEAD_FRAMES`.
   - Verified with **81/81 passing unit tests** (`test_v103_smooth_3d_flow.py` through `test_v52_upgrades_brutal.py`).

```bash
# Audit reference motion velocity profile per 10 frames (Fase 1)
python3 -m kine flow-audit ref.mp4 --block-size 10 -o ref_flow.json

# Compare candidate render vs reference for sharp graphs or dead frames
python3 -m kine flow-audit ref.mp4 render.mp4 --block-size 10 -o flow_diff.json

# Run full v10.3.0 verification suite (81 tests)
python3 -m unittest tests/test_v103_smooth_3d_flow.py tests/test_v102_multilang_modes.py tests/test_v101_typescript_mode.py tests/test_v100_complete_port.py tests/test_v90_am_port.py tests/test_v80_mograph_upgrades.py tests/test_v57_precision_anchors_and_grid.py tests/test_v53_universal_kinesthetics_and_simd.py tests/test_v52_upgrades_brutal.py
```

- **Full `cam3d` 3D Projection for `pos_z == 0` & `grid` (`kine/rasterizer.py`):** Fixed a critical rasterizer bug where `pos_z == 0` entities and `grid` layers froze in 2D screen space whenever `cam3d` had `yaw=0, pitch=0`. All non-`fixed` world layers (including `pos_z=0` heroes, unboxed `text`, `ellipse`, and `grid`) now pan, dolly in `Z`, and roll cleanly under `cam3d`, while `fixed=true` HUD layers stay pinned.
- **Workflow v10.3.0 Precision Guardrails (`CHUNKED_3S_WORKFLOW.md`):** Added native 3D framing math (`scale = focal / (cam_z - obj_z)` — never port 2D `cam2d` `dx/dy`), **100% Zero-Skipped-Strip `view_file` Inspection Law**, and **Typography FX Restraint** (no aggressive `fx.wavewarp` or excessive blur on clean editorial serif fonts).

## What's New in v10.2.0 — Multi-Language Frontends (`-python`, `-javascript`, `-typescript`)
1. **Native Python Mode SDK & In-Process Bridge (`kine/py_sdk.py`, `kine/py_bridge.py`) — Flag `-python`**:
   - Zero-subprocess-overhead (`~3.25 ms` compile) native Python scene builder with **151/151 `fx.*` parity**, exact Newton-Raphson + bisection cubic-Bezier & velocity solvers (`< 1e-6` parity vs TS SDK), Multi-Null camera audit + Horizon Lock, `create_expanding_pill`, `couple_trail_to_camera`, and `apply_triad_3d`.
2. **First-Class JavaScript Mode (`kine/ts_bridge.py` + `ts_sdk/kine_sdk.ts`) — Flag `-javascript`**:
   - Supports `.js`, `.mjs`, and `.cjs` scenes using either CommonJS (`require("./kine_sdk")`) or ESM (`import ... from "./kine_sdk"`) with zero `npm install`.
3. **Strict User-Authorized Flag Protocol & Unified CLI (`kine compile`, `kine render`, `kine preview-render`, `kine verify`)**:
   - Default remains native `.kine` DSL; `-typescript`, `-javascript`, and `-python` activate **only** when explicitly typed by the user in the prompt.
   - Unified `python3 -m kine compile <scene.{ts,js,py}> -o out.kine` plus end-to-end multi-language runner (`run_multilang_pipeline.py`) and benchmark (`benchmark/bench_multilang.py`).

```bash
# Run end-to-end Multi-Language Pipeline (.ts, .js, .py -> .kine -> MP4 + ffprobe audit)
python3 run_multilang_pipeline.py

# Run Multi-Language unit tests & statistical benchmark
python3 -m unittest tests/test_v102_multilang_modes.py tests/test_v101_typescript_mode.py -v
python3 benchmark/bench_multilang.py
```

## What's New in v10.1.0 — TypeScript Mode (`-typescript`)
1. **Zero-Dependency KINE TypeScript SDK (`ts_sdk/kine_sdk.ts`)**:
   - Write KINE scenes in pure TypeScript with typed factories for all **151/151 `fx.*` effects**, **29 blend modes**, **41 curves**, and **19+ shapes**.
   - Built-in pure-math kinematic solvers (`evalCubicBezier`, `cubicBezierVelocity`, `computeOverlapRatio`, `auditCameraTracks`) with `< 1e-6` precision vs reference, strict `NaN`/`Infinity` rejection, and compile-time Multi-Null overlap + Horizon Lock verification.
   - Production helpers: `createExpandingPill(...)` (native modular UI morph), `coupleTrailToCamera(...)` (Master-Slave trail coupling), and `applyTriad3D(...)` (`fx.flip3` + `fx.rasterextrude` + `fx.longshadow`).
2. **Zero-Dependency Node.js Transpiler Bridge (`kine/ts_bridge.py`)**:
   - Lexer-aware TypeScript type stripper + ESM-to-CommonJS runner compatible with **Node.js 16/18/20/22+** without `npm install`, `tsc`, or `tsx`.
   - Seamlessly integrated into `kine/cli.py` and `kine/preview_render.py`: `kine render scene.ts`, `kine preview-render scene.ts`, `kine verify scene.ts`, and `kine ts-compile scene.ts -o scene.kine`.
3. **End-to-End TypeScript Pipeline & Benchmark (`examples/demo_ts_mode.ts`, `run_ts_pipeline.py`, `benchmark/bench_ts_mode.py`, `tests/test_v101_typescript_mode.py`)**:
   - Verified 90/90 exact frame render (`frame_delta = 0`), `~138 ms` TS transpilation latency, and `apply_fx_fourcolor` RGBA-slice fix.

```bash
# Run end-to-end TypeScript Mode pipeline (.ts -> .kine -> MP4 + ffprobe audit)
python3 run_ts_pipeline.py examples/demo_ts_mode.ts -o ts_out/

# Run TypeScript Mode unit tests & statistical benchmark
python3 -m unittest tests/test_v101_typescript_mode.py -v
python3 benchmark/bench_ts_mode.py
```

## What's New in v10.0.0
1. **All 21 AbsentMotion 3D Effects on CPU-SIMD (`kine/c_accel/kine_simd.c` + `kine/am_3d_full.py`)**:
   - **16 C99/OpenMP Ray-Marched SDF Solids (`kine_fx_raymarch_3d_f32`)**: `fx.box3d`, `fx.cube3d`, `fx.hollowbox3d`, `fx.cylinder3d`, `fx.ellipsoid3d`, `fx.spherize3d`, `fx.torus3d`, `fx.pyramid3d`, `fx.octahedron3d`, `fx.heart3d`, `fx.hexprism3d`, `fx.starprism3d`, `fx.starpolyhedron3d`, `fx.cross3d`, `fx.ring3d`, `fx.tunnel3d` — 48-step sphere tracing, central-difference normals, spherical/cylindrical/triplanar UV mapping, and Blinn-Phong lighting (**mean `5.715 ms/frame` at 256×256 on pure CPU**).
   - **Procedural 3D Shards & Warps**: `fx.fracture3d`, `fx.scatter3d`, `fx.pagecurl`, `fx.rasterextrude`, `fx.flip3`.
2. **Complete 29-Mode Compositor + Masking & Keying Engine (`kine/rasterizer.py`, `kine/am_masking.py`)**:
   - All 29 AbsentMotion blend modes including `darker_color`, `linear_burn`, `lighter_color`, `linear_dodge`, `soft_overlay`, `vivid_light`, `linear_light`, `pin_light`, `subtract`, `divide`, exact W3C non-separable HSL (`hue`, `saturation`, `color`, `luminosity`), `clipping_mask` (`kSrcATop`), `mask`/`mask_inv`, `luma_mask`/`luma_mask_inv`, and `exclude_mask`.
   - Full keying & matte stack: `fx.chromakey`, `fx.lumakey`, `fx.differencematte`, `fx.mattechoker`, `fx.mattefringe`, `fx.solidmatte`, `fx.crop`.
3. **Border & Shadow Pro Engine (`kine/am_extra_fx.py::apply_border_and_shadow_pro`)**:
   - Multi-border stack (`outer`/`center`/`inner`), linear gradient strokes (`grad_to_lin`), drop shadow spread/choke (`shadow_spread`), `fx.innershadow`, and `fx.innerglow`.
4. **Full AbsentMotion `Text Transform` & `Timecode` (`kine/typography.py`)**:
   - `AMTextTransformSpec` + `eval_am_text_transform` supporting `letter`/`word`/`line`, `anchor=letter|layer`, `start`/`end`/`phase`/`overlap`/`shape`/`ease_in`/`ease_out`/`random_order`, per-unit offset/angle/scale/alpha/fill/stroke + `format_timecode` (`smpte`, `ms`, `hms`, `sec`, countdown).
5. **All 19 AM Shapes + `Convert to Vector` Editable Bezier Engine (`kine/vector_engine.py`)**:
   - Added `multifoil`, `stamp`, `wideline`, `triangle`, `penta`, `quad`, `cross`.
   - `EditableVectorPath` + `BezierNode` + `convert_shape_to_vector` supporting vertex translation, smooth/symmetric/corner handle editing, **exact de Casteljau subdivision (`max_err = 5.73e-14`)**, node deletion, SVG `d` export, and morph interpolation.
6. **Complete Remaining FX Categories (`kine/am_color_fx.py`, `kine/am_distort_fx.py`, `kine/am_extra_fx.py`)**:
   - **20 Color & Light FX** (`levels`, `hsl`, `colorbalance`, `colortemp`, `duotone`, `gradientmap`, `gradientoverlay`, `highlightsshadows`, `channelmixer`, `invert`, `colorize`, `hotcolor`, `posterize`, `solarize`, `threshold`, `brightnesscontrast`, `bumpmap`, `darkglow`, `lightglow`, `channelremap`).
   - **17 Distortion & Warp FX** (`fractalwarp`, `kaleidoscope`, `polarcoords`, `ripple`, `circularripple`, `bend`, `swirl`, `curl`, `mirror`, `pixelate`, `pixelsort`, `glitch`, `brokenglass`, `hextile`, `viewer360`, `polardisplace`, `innerpinch`).
   - **Blur (8) + Drawing/Edge (10) + Procedural (10) + Opacity (6) + Repeat Extras (3)**: `boxblur`, `lensblur`, `directionalblur`, `sharpen`, `unsharpmask`, `mosaic`, `vortexblur`, `linearstreaks`, `innerglow`, `innershadow`, `outline`, `findedges`, `emboss`, `electricedges`, `roughenedges`, `cartoon`, `contourlines`, `ascii`, `clouds`, `voronoi`, `lightning`, `lensflare`, `radialrays`, `starfield`, `scanlines`, `stripes`, `checker`, `iridescence`, `blockdissolve`, `dissolve`, `feather`, `flicker`, `pulseopacity`, `fadeinout`, `compute_repeat_along_path`, `compute_scatter_repeat`, `fx.videofeedback`.

## Quick Start & Verification (v10.0.0)
```bash
# 1. Install & compile C99/OpenMP SIMD accelerator (libkine_simd.so)
bash install.sh

# 2. Run end-to-end v10.0 showcase & verification pipeline
python3 run_pipeline.py

# 3. Run complete v10.0 + regression unit tests (54 tests)
python3 -m unittest tests/test_v100_complete_port.py tests/test_v90_am_port.py tests/test_v80_mograph_upgrades.py tests/test_v57_precision_anchors_and_grid.py tests/test_v52_upgrades_brutal.py -v

# 4. Run v10.0 anti-bias statistical audit & 3D CPU-SIMD benchmark
python3 benchmark/benchmark_v100_complete.py
```

---

# KINE Engine v9.1.0 — Preview Render 30fps & Mograph Precision Edition (`kine-engine-v9.1-mograph`)

KINE **v9.1.0** builds on the full 6-Pillar AbsentMotion v9.0.0 port (`49` visual `fx.*` effects + `10` procedural move modifiers + C99/OpenMP SIMD) by adding **Windowed 30fps `preview render` (`kine/preview_render.py`)** and hardening core rasterizer & DSL precision.

## What's New in v9.1.0
1. **Windowed 30fps `preview render` & Complex-Moment Auto-Detector (`kine/preview_render.py`, `kine preview-render`)**:
   - Renders short, surgical **30 fps** slices (e.g., `--range 1.4s..2.3s --pre-roll 0.4s` → renders `1.0s..2.3s`, 40 frames) into an annotated full-30fps frame grid (`preview_30fps_grid.png`), a crisp 30fps H.264 clip (`preview_30fps.mp4`), and per-frame 8×4 Patch-MAD telemetry (`preview_meta.json`).
   - **Dual-Mode Policy**:
     - **When `-deactive verify, hunter` is active:** `kine preview-render` stays **ACTIVE** and becomes **MANDATORY (WAJIB)** for AI agents on every complex moment (ordered priority: 1. Transitions/cuts → 2. High-velocity/multi-axis/path motion → 3. 3D Flip/Warp → 4. Copy Background/scoped masks).
     - **When `verify` & `hunter` are active:** Available **on-demand** for focused 30 fps inspection without attention dilution across full-duration videos.
   - Supports `--auto` mode (`detect_complex_windows`) to automatically rank and render the highest-complexity timeline windows in chronological order.
2. **Core Rasterizer & DSL Precision Hardening**:
   - Fixed `fx.blur` linear-light `energy_aware_blur_radius` call (`l_max=` kwarg, preserving exact `sigma`).
   - Fixed native `circle` 3D perspective flip in `_render_entity_3d_card` (exact diameter bbox + `r`/`radius`/`stroke_w` local canvas scaling — zero collapse on `rot.y`/`rot.x`).
   - Fixed `fill=none` / `fill=transparent` to produce true zero-alpha fill across `dag.py` and `rasterizer.py`.
   - Added native `mask_only=true` for clean Copy Background shapes without z-order hiding tricks.
   - Added bit-exact shorthand alias parity (`shake_mag`/`shake_freq`/`shake_z` ↔ `autoshake_mag`/`autoshake_freq`/`autoshake_z`) in `kine/motion_modifiers.py`.

## Quick Start & Verification (v9.1.0)
```bash
# 1. Install package & compile deterministic C99/OpenMP SIMD accelerator
bash install.sh

# 2. Run end-to-end v9.1 pipeline (showcase render + mandatory 30fps preview-render + AM XML round-trip)
python3 run_pipeline.py

# 3. Run strict anti-bias benchmarks (500-trial OOS numerical stability + complex detector recall)
python3 benchmark/benchmark_v91_preview_render.py
python3 benchmark/benchmark_v90_am_port.py

# 4. Run windowed 30fps preview render manually or automatically
kine preview-render scene.kine --range 1.4s..2.3s --pre-roll 0.4s -o preview_out/
kine preview-render scene.kine --auto --max-windows 3 -o preview_out/
```

---

# KINE Engine v9.0.0 — AbsentMotion Full Mograph Port Edition (`kine-engine-v9.0-mograph`)

KINE v9.0.0 completes the full 6-Pillar mathematical and architectural port of **AbsentMotion v5.6.5** (Apache 2.0) into KINE's deterministic **Linear-Light Premultiplied RGBA32F CPU + C99/OpenMP SIMD** engine — with **zero OpenCV/SciPy/GPU dependencies** and **zero simplifications**.

## What's New in v9.0.0 (6-Pillar AbsentMotion Mograph Port)
1. **Pilar 1 — Move/Transform Procedural Stack (`kine/motion_modifiers.py`, `kine/dag.py`)**:
   - **Composite Simpson's Rule Phase-Continuous Integrator** (`simpson_phase_integral`): integrates animated frequency/speed tracks $\Phi(t) = \int_0^t f(	au)\,d	au$ so ramping frequency never causes backwards-time phase jumps (`0.0 Hz` instantaneous frequency error vs `6.0 Hz` drift in naive $\sin(2\pi f(t)t)$).
   - **3D Simplex Noise** (`simplex_noise_3d`) + full procedural stack: `oscillate` (angle / Z-depth / circular orbit), `swing`, `autoshake` (+ `zshake`), `randomdisplace`, `randomjitter` (+ `zjitter`), `pulsesize`, `spin`, `scaleassist` (`x`/`y`/`both`/`xy_inv`), `timequant` (posterize time), and `eval_beat_envelope`.
   - Wired directly into `evaluate_entity_at` in `kine/dag.py` with automatic finite-difference velocity propagation into downstream motion blur.
2. **Pilar 2 — Move Along Path + Hybrid True Shutter Motion Blur (`kine/dag.py`, `kine/rasterizer.py`)**:
   - Upgraded `pin=#path` (`_apply_path_pinning`) with AbsentMotion `FollowPath` perpendicular normal offset (`pin_inset` along $\{t_y, -t_x\}$), tangent orientation offset (`pin_angle`), and smooth curvature-based angular velocity (`_rot_vel`).
   - **Hybrid True Shutter Motion Blur & Echo Trails** (`render_frame_linear_shutter`): linear-light premultiplied sub-frame integration with raised-cosine shutter weights across `[t + phase*dt, t + (phase+1)*dt]` (`dt = (shutter_angle_deg / 360) / fps`), conserving linear-light energy within `< 0.01%` while capturing curved arcs, rotational smears, and deformable path/puppet motion.
3. **Pilar 3 — Alight Motion Vector Engine (`kine/vector_engine.py`, `kine/rasterizer.py`)**:
   - Exact port of AbsentMotion `drawing.cpp::Band()` external-tangent variable-width capsule envelope (`band_tapered_stroke_poly`, `make_tapered_stroke`), 6 parametric mograph shapes (`callout`, `arrow`, `pie`, `plus`, `moon`, `teardrop`), stroke alignment (`stroke_align=inside|centered|outside` via `offset_polygon_align`), and vertex-count-agnostic `eval_keyed_points` morphing.
4. **Pilar 4 — 34 AbsentMotion Mograph FX + 6 C99/OpenMP SIMD Kernels (`kine/am_fx.py`, `kine/c_accel/kine_simd.c`)**:
   - **C99/OpenMP SIMD (`libkine_simd.so`)**: `kine_fx_tiles_f32` (8.3x), `kine_fx_lightsweep_f32` (4.1x), `kine_fx_chromatic_zoom_blur_f32` (19.6x), `kine_fx_wavewarp_f32` (6.9x), `kine_fx_turbulent_displace_f32` (6.0x, `0.0` RMSE bit-exact parity), `kine_fx_deepglow_combine_f32` (`0.0` RMSE).
   - **Wave 1 (18 FX)**: `fx.tiles`, `fx.tileshift`, `fx.lightsweep`, `fx.rastertransform`, `fx.stretchaxis`, `fx.offset`, `fx.radialblur`, `fx.chromaticzoomblur`, `fx.spinblur`, `fx.zoomstreaks`, `fx.wavewarp`, `fx.bulge`, `fx.wipe`, `fx.radialwipe`, `fx.fourcolor`, `fx.filmgrain`, `fx.halftone`, `fx.rgbsplit`.
   - **Wave 2 (7 Multi-Pass FX)**: `fx.deepglow` (3-pass exponential falloff + filmic shoulder), `fx.turbulentdisplace`, `fx.liquidglass` (refractive glass + chromatic dispersion + rim), `fx.displacementmap`, `fx.smoothbevel`, `fx.longshadow`, `fx.edgeglow`.
   - **Wave 3 (9 Beat-Reactive FX)**: `fx.beatshake`, `fx.beatflash`, `fx.beatpulse`, `fx.beatglow`, `fx.beatzoom`, `fx.beatchroma`, `fx.beatrgb`, `fx.beatblur`, `fx.beatspin`.
5. **Pilar 5 — 3D/Warp Suite & Repeaters (`kine/am_3d_warp.py`, `kine/rasterizer.py`)**:
   - **32-Pin Puppet Bend** (`PuppetPin`, `solve_puppet_bend`, `apply_fx_puppet_warp` / `fx.puppetwarp`), **3D Raster Extrude** (`fx.rasterextrude`), **Cylindrical Page Curl** (`fx.pagecurl`), and procedural **Linear / Radial / Grid Repeaters** (`compute_linear_repeat`, `compute_radial_repeat`, `compute_grid_repeat`).
6. **Pilar 6 — Bidirectional Alight Motion / AbsentMotion XML Interop (`kine/am_interop.py`, `kine/cli.py`)**:
   - `python3 -m kine import-am project.xml -o out.kine` and `python3 -m kine export-am scene.kine -o out.xml`.

## Quick Start & Verification (v9.0)
```bash
# Install core dependencies & compile C99/OpenMP libkine_simd.so
bash install.sh

# Run full end-to-end v9.0 pipeline (showcase render + AM XML round-trip + v8 QA)
python3 run_pipeline.py

# Run strict anti-bias benchmark (C99 SIMD parity, Simpson phase audit, 500-trial OOS stability)
python3 benchmark/benchmark_v90_am_port.py

# Run complete unit test suite (321+ tests)
python3 -m unittest discover -s tests -p "test_*.py"

# Bidirectional Alight Motion / AbsentMotion XML CLI
python3 -m kine import-am project.xml -o imported.kine
python3 -m kine export-am imported.kine -o exported.xml
```

---

# KINE Engine v8.0.0 — Mograph Precision & Zero-Blindspot Edition (`kine-engine-v8.0-mograph`)

KINE v8.0.0 unifies a **Two-Layer Semantic Curve Engine** (Alight-Motion-calibrated motion-intent presets + additive Multi-Null camera chains), a **Zero-Blindspot Visual Bug Hunter** (closing 5 critical production blind spots including sliding-window floaty-drift detection and OBB frustum void-leak checks), **Native Mograph FX & Interactive UI Primitives**, and **Stage-5 Joint AM Curve Inversion** — all in pure NumPy/Pillow with zero OpenCV/SciPy dependency.

## What's New in v8.0.0
- **Two-Layer Semantic Curve Engine (`kine/curves.py`, `kine/dsl.py`)**:
  - AM-calibrated presets: `~am_main` / `~silk_in` `(0.42,0,0,1)`, `~am_entry` / `~cut_burst` `(0,0,0,1)`, `~am_exit` / `~whip_out_am` `(0.89,0,0.32,1)`, `~am_ui` `(0.34,0,0,1)`, `~am_ui_fast` `(0.29,0,0,1)`, `~step_beat`, and analytical `~elastic` / `elastic(amp, decay, freq)` (blocked on camera via `ERR_ELASTIC_ON_CAMERA`).
  - `eval_multinull_camera_chain`: overlapping additive/log-scale Multi-Null camera rig evaluator with per-axis onset stagger, pre-roll, overhang, and exact analytical `(p, v, a)` jets.
  - `detect_glide_brickwall_stops`: scale-invariant detector catching velocity brick-wall stops when `settle=glide` / `~longtail` ends into a dead gap.
- **Zero-Blindspot Visual Bug Hunter (`kine/visual_hunter.py`, `kine/scene_inspector.py`, `kine/temporal/kinematics_tracker.py`)**:
  - `SUSPECT_OVER_SMOOTHED_WINDOW` (`compare_windowed_impulse_sharpness`): 3s sliding-window impulse, `mean_accel`, `p95_accel`, and mid-mush audit — sparse whip-pans can no longer mask floaty `~drift` stretches (100% recall vs 0% in v7.0 global check).
  - `ERR_GLIDE_BRICKWALL_STOP`, `WARN_CAM_DEAD_CHANNEL`, `ERR_MIRROR_EDGE_ARTIFACT`, `WARN_CAM_FRUSTUM_VOID` (2D OBB corner projection), `WARN_STATIC_BAKED_WORLD`, `ERR_ELASTIC_ON_CAMERA`, `WARN_HARSH_FRAME1_ONSET`, `WARN_SHORT_SEQ_CHOP`, `WARN_ASCII_ICON_HACK`.
- **Native Mograph FX & UI Primitives (`kine/fx_vm.py`, `kine/rasterizer.py`, `kine/typography.py`)**:
  - `fx.exposure` (linear EV flash bridge), `fx.softglow` (beat-stepped tinted bloom), `fx.motionblur` (directional shutter blur with animatable `tune`), `fx.flip3` (exact 3D planar homography card tilt), `fx.skew`, infinite seamless `fx.dots`/`fx.grid`, `blend=exclude|mask`.
  - `eval_text_scramble` (`textrand`), `eval_blink_opacity` (`blink2`), `detect_ascii_icon_hacks`, and `get_vector_icon_paths` (built-in crisp vector UI icons).
- **Stage-5 AM Curve Inversion (`kine/temporal/kinematics_tracker.py`)**:
  - `classify_am_curve_preset` (100% out-of-sample accuracy across held-out durations & noise) and `compute_channel_rhythm_stats`.

## Quick Start & Verification (v8.0)
```bash
# Install core dependencies (NumPy, Pillow, FFmpeg)
bash install.sh

# Run full end-to-end v8.0 pipeline
python3 run_pipeline.py

# Run strict anti-bias & numerical stability benchmark
python3 benchmark/benchmark_v80_mograph.py

# Run complete unit test suite (308 tests)
python3 -m unittest discover -s tests -p "test_*.py"
```

---

# KINE Engine v7.0.0 — 5-Stage Kinematic Object & Speed-Graph Tracker (`kine-engine-v7.0-kinematics`)

KINE v7.0.0 upgrades KINE Engine with a **pure-NumPy 5-Stage Kinematic Object & Speed-Graph Tracker** (`kine/temporal/kinematics_tracker.py`) alongside the Dual-Lens Visual Bug Hunter (v6.0), enabling frame-accurate multi-object 5-DoF tracking (`px, py, scale, rot, opacity`), multi-keyframe change-point splitting, exact speed-graph curve inversion, and Tier-1 impulse sharpness auditing — with **zero OpenCV/SciPy dependency**.

## What's New in v7.0.0
- **`kine/temporal/kinematics_tracker.py` (Pure-NumPy 5-Stage Pipeline)**:
  1. **Stage 1 — 4-DoF Camera Stabilization & Per-Shot Background Isolation**: Log-Polar FFT magnitude phase correlation for `(rot_deg, zoom_scale, log_zoom)` + inverse-warped parabolic sub-pixel phase correlation for `(dx_px, dy_px)` (`estimate_camera_4dof_logpolar`), wired directly into `pulse_model.py`'s pure-NumPy fallback, plus per-shot sliding median background `B_k` (`estimate_per_shot_backgrounds`).
  2. **Stage 2 — Multi-Object Identity Locking**: 6-state Constant-Velocity Kalman Filter (`[px, py, vx, vy, log_s, rot_deg]`, Joseph-form covariance update) + exact pure-NumPy Hungarian algorithm (`hungarian_min_cost`) fusing Mahalanobis/Euclidean distance + `(1 - IoU)` + `(1 - cosine_appearance)` via `extract_appearance_descriptor`, with occlusion grace buffer (`max_age=5`).
  3. **Stage 3 — Sub-Pixel 5-DoF State Extraction**: Weighted sub-pixel camera-compensated centroid `(px, py)` in KINE Y-up coords, second-moment inertia tensor eigenvalues `(scale_x, scale_y, scale)` & principal CCW orientation `rot_deg` with continuous `np.unwrap`, and normalized ROI-vs-background contrast `opacity`.
  4. **Stage 4 — Savitzky-Golay Denoising & 4-Rule Keyframe Change-Point Splitting**: Exact Vandermonde least-squares Savitzky-Golay smoother + analytic 1st/2nd derivatives (`savitzky_golay_1d`), splitting atomic motion segments at Motion Onset, Hold/Plateau Entry, Sign Reversal (`v[i-1]*v[i] < 0`), and Impulse Kick (`segment_keyframes_1d`).
  5. **Stage 5 — Exact Speed-Graph & 4-Axis Curve Inversion + Tier-1 Impulse Audit**: Direct inversion of `peak_at`, `gamma = max|u'|/mean|u'|`, `sharpness`, `onset` (`snap`/`weighted`/`steady`), and `settle` (`overshoot`/`glide`/`stop`) per atomic keyframe segment (`invert_speed_graph_segment`, `extract_multikeyframe_channel`), plus Tier-1 `SUSPECT_OVER_SMOOTHED_IMPULSE` (`compare_impulse_sharpness`) wired into `visual_hunter.py`.
- **`kine track-kinematics` CLI (`kine/cli.py`)**: Extract full 4-DoF camera + multi-object 5-DoF multi-keyframe speed graphs directly to JSON from any video (`--max-frames 0` for full duration).
- **`cam.py` Track Emission (`kine/temporal/video_analyzer.py`)**: `analyze_video_frames_to_tp` now emits vertical camera pan (`cam.py`) alongside `cam.px`.
- **Unbiased Statistical Benchmark & Pipeline**: `benchmark/benchmark_v70_kinematics.py`, `tests/test_v70_kinematics.py`, and updated `run_pipeline.py`.

## Quick Start (v7.0 CLI)
```bash
# 5-Stage Kinematic Object & Speed-Graph Extraction (full duration)
python3 -m kine track-kinematics input.mp4 -o kinematics.json --max-frames 0 --max-width 240

# Run end-to-end v7.0 pipeline & unbiased statistical benchmark
python3 run_pipeline.py
python3 benchmark/benchmark_v70_kinematics.py
```

---

# KINE Engine v6.0.0 — Dual-Lens Visual Bug Hunter (`kine-engine-v6.0-hunter`)

KINE v6.0.0 transforms KINE from a rigid blocking linter into a **Dual-Lens Visual Bug Hunter** for both **zero-shot video creation (from scratch, no `--ref`)** and **reference-guided reconstruction (`--ref input.mp4`)**.

## What's New in v6.0.0
- **`kine/visual_hunter.py` (Dual-Lens Visual Bug Hunter)**:
  - **Lens A — Self-Consistency & Physics (Always ON, Zero-Shot)**: detects `ERR_FX_ONSCREEN_SPAWN`, `COLD_ENTRY_MOMENTUM`, `RIG_AXIS_CONFLICT`, `LOCAL_POP_IMPULSE` (8×4 Patch-MAD self-delta), `HARD_CUT_SHOCK`, `BLANK_FLASH`, plus full `kine.scene_inspector.inspect_time_range`. Supports `--micro-render` to render only `5` frames (`t-2f..t+2f`) around each suspect before full rendering.
  - **Lens B — Differential Ground-Truth (Active Only With `--ref`)**: pure-NumPy FFT phase-correlation flow + radial divergence estimator detecting `ERR_UNMOTIVATED_SCENE_SPLIT`, `DIRECTION_INVERTED`, plus pre-coding transition radar (`kine hunt-ref`).
- **3-Tier Anti-Goodhart Triage**:
  - **Tier 0 (`BLOCKED_TIER0`)**: objective physics invariants (`ERR_FX_ONSCREEN_SPAWN`, `ERR_Z_OCCLUDED_CONTENT`, `ERR_LINGERING_ENTITY`, syntax/missing assets) — cannot be waived with `!ack`.
  - **Tier 1 (`NEEDS_TRIAGE`)**: causal-clustered Root-Cause Tickets capped to Top-K (`--top-k 7`), each paired with a **Minimal Visual Repro (MVR)** 2-row PNG strip (`OUT|DELTA` or `REF|OUT`), `.kine` source line trace, targeted falsification question, and anti-shortcut guardrail.
  - **Tier 2 (Soft Hints)**: genre-weighted telemetry (`WARN_MICRO_SLOP`, `WARN_FRUSTUM_CLIP`, `MISSING_BLUR`, `WARN_VISUAL_STAGNATION`, `WARN_IMAGE_CROP_LOSS`).
- **Content-Hash `!ack` Directive (`kine/dsl.py`)**: `!ack <t_or_range> <CODE[:#id]> sig=<sha8> reason="..."` — automatically expires (`ACK_EXPIRED`) whenever the referenced `.kine` lines are edited.
- **Fixed `kine inspect` CLI Crash (`kine/scene_inspector.py:1059`)**: fixed `cam2 -> _c2` `NameError` inside frustum-clip transit filtering, covered by real subprocess CLI tests.

## Quick Start (v6.0 CLI)
```bash
# Pre-coding reference radar (when reconstructing a reference video)
python3 -m kine hunt-ref input.mp4 --out-dir ref_radar --top-k 12

# Zero-shot Visual Hunter (no reference video needed!)
python3 -m kine hunt --script draft.kine --micro-render --out-dir hunt_report

# Differential Visual Hunter (with rendered video + reference)
python3 -m kine hunt --script video.kine --video out.mp4 --ref input.mp4 --category mograph_cam --out-dir hunt_report --strict

# Run end-to-end v6.0 pipeline & benchmarks
python3 run_pipeline.py
python3 benchmark/benchmark_v60_hunter.py
python3 -W default -m unittest discover -s tests -p "test_*.py" -q
```

---
# KINE-SSA v5.9 + KINE-TP v1.0 + KINE-PULSE v1.1 — Pro Motion Graphics, Continuity & Genre-Neutral Vision Engine

Deterministic, AI-native, CPU linear-light RGBA32F motion graphics engine with **KINE v5.9 Continuity & Category-Aware Inspection (`kine/temporal/diff_gate.py`, `kine/scene_inspector.py`)**, **KINE v5.8 Full-Duration Integrity, Native SIMD `img` & 2.5D Flip**, **KINE v5.7 Precision 9-Anchors & Asset Ruler Grid**, **KINE v5.6 Spatial-Temporal Vision & Lifespan Engine**, **Universal 4-Axis Kinesthetic Curve Engine**, **C99/OpenMP SIMD kernels**, **KINE-TP v1.0**, and **KINE-PULSE v1.1** (`146.6 KB` INT8 CPU perception model).

## What's New in v5.9 (Differential 8×4 Patch-MAD, Birth/Death Pop-In Continuity & Category-Aware `kine inspect`)
- **Differential `8×4` Local Patch-MAD (`ERR_LOCAL_POP_IMPULSE`) & Strict `FAKE_HARD_CUT` (`diff_gate.py`)**:
  - Removed the `trans_whip` exemption on `FAKE_HARD_CUT`: candidate hard cuts during continuous reference whip-pans are now caught reliably, alongside matching-background (white-on-white) cuts (`tile_MAD >= 0.30` + `inlier_ratio < 0.30`).
  - Vectorized `8×4` tile MAD (`compute_max_patch_mad`) detects localized 1-frame object pop-ins (5–15% of frame) via differential delta $\Delta_{\text{tile}} = \text{cand\_max\_tile\_MAD} - \text{ref\_max\_tile\_MAD} \ge 0.22$. If the reference also performs an intentional beat-snap, $\Delta_{\text{tile}} \approx 0$ and passes cleanly (**20 randomized trials: `F1 = 1.000`, `FP = 0`**).
- **Analytical Birth/Death Continuity (`WARN_ABRUPT_POP_IN` / `WARN_ABRUPT_POP_OUT`, `scene_inspector.py`)**:
  - Audits every mid-scene element entrance and disappearance against 5 physical continuity criteria (edge slide-in, opacity fade, scale/reveal/trim ramp, wipe occlusion `>= 80%`, or explicit `snap=true` / `!allow`) (**20 randomized trials: `F1 = 1.000`, `FP = 0`**).
- **Category-Aware Genre-Neutral `kine inspect --category ...`**:
  - `kine inspect` now resolves the same 5 `VERIFY_CATEGORIES` (`mograph_cam`, `typography_explainer`, `data_viz`, `editorial_cinematic`, `character_vector`) as `kine verify`, allowing slow cross-dissolves (`overlap >= 0.40s`) in `editorial_cinematic` and disabling `WARN_VISUAL_STAGNATION` in `editorial_cinematic` / `data_viz` (zero mograph overfitting!).

## Quick Start (v5.9 Pipeline, Benchmarks & Full 274-Test Audit)
```bash
# Run end-to-end v5.9 pipeline (pop-in + ghosting + crop-loss -> simulate-patch -> PASS + editorial_cinematic check)
python3 run_pipeline.py

# Run all 4 unbiased quantitative benchmarks (v5.9 continuity, v5.8 integrity, v5.7 anchors, v5.6 vision)
python3 benchmark/benchmark_v59_continuity.py
python3 benchmark/benchmark_v58_integrity.py
python3 benchmark/benchmark_v57_precision.py
python3 benchmark/benchmark_spatial_vision.py

# Run full 274-test verification suite (zero errors, zero warnings)
python3 -W default -m unittest discover -s tests -p "test_*.py" -q
```

## What's New in v5.8 (Full-Duration Integrity, Anti-Ghosting, Native SIMD `img` & 2.5D Flip)
- **Unbounded Full-Duration Decoding & Fail-Closed Gate (`video_analyzer.py`, `diff_gate.py`, `cli.py`)**:
  - Removed the `360`-frame (`12s`) truncation cap across `kine gate`, `kine tp-analyze`, `kine audit-diff`, and `kine tp-transfer-cam` (`--max-frames 0` = full video duration) with frame-accurate `-ss`/`-t` seek support, and raised `scene_inspector.py` full-FPS swept scan ceiling to `3600` frames.
  - **Fail-Closed Empty Range Guard (`ERR_EMPTY_COMPARISON_RANGE`)**: Out-of-bounds `--ref-range` now fails with exit code `2` instead of silently returning `PASS`.
  - **Waiver Budget Cap (`--max-waivers 6`, `ERR_WAIVER_BUDGET_EXCEEDED`)**: Prevents masking structural scene/camera defects with excessive `!allow` directives.
- **2D Optical Flow Direction, Blank-Frame Gap & Timing-Lag Metrics (`diff_gate.py`)**:
  - **`DIRECTION_INVERTED`**: Checks 2D velocity unit cosine $\cos\theta = \frac{\vec{v}_{\text{ref}} \cdot \vec{v}_{\text{cand}}}{\max(\epsilon, \|\vec{v}_{\text{ref}}\|\|\vec{v}_{\text{cand}}\|)} < -0.35$ for $\ge 3$ frames (**20 randomized angle trials: `F1 = 1.000`, `FP = 0`**).
  - **`BLANK_FRAME_GAP`**: Catches accidental solid white/black blank screens ($\sigma_{\text{cand}} < 0.008$ while $\sigma_{\text{ref}} > 0.04$).
  - **Cross-Correlation Timing Lag**: Reports `timing_lag_frames` and `timing_lag_ms` in gate metrics.
- **Dual-Scene Overlap Ghosting & Image Crop-Loss Audits (`scene_inspector.py`)**:
  - **`ERR_OVERLAP_GHOSTING`**: Evaluates outgoing + incoming foreground union across `!scene ... overlap=` seams to catch double-exposure crossfade ghosting.
  - **`WARN_IMAGE_CROP_LOSS`**: Computes exact aspect-ratio crop loss $1 - \min(r_{\text{src}}/r_{\text{box}},\, r_{\text{box}}/r_{\text{src}})$ on native `img` and HTML `cover` templates (>22% triggers warning).
  - **Smart `WARN_FRUSTUM_CLIP` Transit Filter**: Suppresses false-positive edge warnings on fast pan/slide transit while keeping static/reading edge clip checks strict.
- **Native `#id img` SIMD Primitive & 2.5D Perspective Card Flip under `cam2d` (`rasterizer.py`)**:
  - `#id img src="art.png" box=(W,H) fit=contain|cover|fill r=16 stroke=#F5B324 stroke_w=4` blits directly via C99 SIMD (`~20.1 ms/frame`, zero WeasyPrint overhead).
  - `rot.x` / `rot.y` true 3D projective homography (`so3_exp`, 1:1 plane at `perspective=1200`) now works directly inside `cam2d` scenes (`~16.5 ms/frame`).

## What's New in v5.7 (Precision Anchors, Connector Geometry & Visual Grounding)
- **Canonical 9-Anchor Placement (`kine/precision_anchors.py`)**:
  - Declarative `at=#ref.nw|n|ne|w|c|e|sw|s|se` (plus `canvas.*` and `safe.*`) paired with `piv=nw..se` and `dx=` `dy=` offsets.
  - Exact Y-up ANC-1000 rotation- & scale-aware world solver:
    $$\mathbf{A}_R(k) = \mathbf{p}_{R,\text{eff}} + R(\theta_R)(u_k h_{w,R},\, v_k h_{h,R}), \qquad \mathbf{p}_E = \mathbf{A}_R(k) + (\Delta x, \Delta y) - R(\theta_E)(u_q h_{w,E},\, v_q h_{h,E})$$
  - Cycle-safe topological evaluation for multi-hop chains (`#a -> #b at=#a.ne -> #c at=#b.e`), automatic target velocity inheritance, tuple `scale=(sx, sy)` support, and zero double-pivot shift in the rasterizer (**100 randomized rotated+scaled trials: `max_error = 1.21e-10 ANC`**).
- **Endpoint-to-Endpoint Connector Geometry (`from=#a.e to=#b.w [pad_start=] [pad_end=] [sag=]`)**:
  - Works natively on `line`, `rect`, `capsule`, and `path` primitives with exact chord length $L = \max(\epsilon, \|\mathbf{P}_1 - \mathbf{P}_0\|)$, orientation $\theta = \operatorname{atan2}(P_{1,y}-P_{0,y}, P_{1,x}-P_{0,x})$, non-inverting pad clamping, quadratic Bezier perpendicular sag deflection $\mathbf{c}_{\text{local}} = (-\hat{u}_y \cdot \text{sag},\, \hat{u}_x \cdot \text{sag})$, and $\epsilon = 10^{-6}$ zero-length guard (**50 randomized + degenerate stress trials: `max_len_err = 2e-12 ANC`, `max_ang_err = 0.0°`, `0` NaN/Inf**).
- **Zero-Syntax-Tax Asset Ruler Grid (`kine grid`, `kine/asset_grid.py`)**:
  - `kine grid sprite.png -o grid.png [--step 100] [--sub-step 25] [--roi x0,y0,x1,y1]` computes the exact alpha-channel opaque bounding box, alpha center of mass, and all 9 canonical pivot coordinates (px, `%`, and Y-up ANC-1000 center offsets) and renders a dark-checkerboard labeled ruler PNG (`~71.5 ms` for `1024×1024` RGBA).
- **Auto-Crop 1:1 Error Close-Ups (`kine inspect --crop-errors err.png`)**:
  - Automatically crops zoomed 1:1 regions centered on top spatial collisions, overlaps, or contract violations with Set-of-Mark entity boxes for crisp VLM pixel inspection (`~379 ms`).
- **Compact Zero-Shot System Prompt Cheat-Sheet (`CHEATSHEET.md`)**:
  - Complete KINE v5.7 syntax, anchors, physics curves, contracts, and CLI workflow packed under `480` estimated tokens for low-cost zero-shot LLM prompting.

## What's New in v5.6 (Spatial-Temporal Vision & Lifespan Engine)
- **Zero-Pixel Analytical Time-Range Vision (`kine inspect scene.kine --range 5s..9s`)**:
  - **Lifecycle Ledger**: Tracks every entity across `[0, t_end]` with exact enter/exit timestamps, exit reason (`EXPLICIT_SPAN_OUT`, `SCENE_CUT`, `OPACITY_ZERO`, `OFF_SCREEN`, `SCALE_ZERO`), peak visible frame coverage (`%`), and swept motion bounds.
  - **5-State Kinematic Lifecycle Machine**: Classifies `ENTERING`, `ACTIVE`, `ACTIVE_READING` (220 WPM reading-time shield), `WAITING_REUSE` (future track lookahead), `EXITING` (velocity-to-edge projection & $\dot{lpha}, \dot{s} < 0$), `DORMANT`, and 4-condition `SUSPECT_LINGERING` (`F1 = 1.000`, `FP = 0` on benchmark).
  - **True Z-Stack Exact OBB Occlusion**: Deterministic `160×90` half-space rotated-OBB coverage solver (`MAE = 1.33%` vs analytical ground truth) reporting `raw_area_pct`, `in_viewport_area_pct`, `visible_area_pct`, `occluded_pct`, and `occluded_by`.
  - **5×3 Spatial Occupancy Grid & Visual Balance**: Quantizes foreground density into `FREE / PARTIAL / CROWDED / FULL` zones with `best_free_zone` placement recommendation and visual center-of-mass skew.
  - **Full-FPS Swept-Path Collision Detection**: Catches mid-flight collisions (`recall = 1.000` vs `0.000` for sparse 1s sampling) even at coarse snapshot steps (`173 ms` per 4-second scan on CPU).
  - **Transition Continuity Audit, Causality/Beat Timeline, Effective Readability Window, & Computed Fix Hints**.
- **Explicit Entity Lifespans & Relational Layout (`kine/dsl.py`, `kine/dag.py`)**:
  - `span=t0..t1`, `in=t0`, `out=t1`, `role=bg|hud|anchor|content|fx`, `persist=true`, `allow_overlap=true` with DAG parent-child & `clip=true` propagation and hard culling.
  - Deterministic Y-up ANC-1000 `slot=top_left|center|...`, `below=#id`, `above=#id`, `right_of=#id`, `left_of=#id`, `gap=`, `align=`, and auto-reflow `layout=row|col|grid fit=safe`.
- **Scoped Auditable Overrides & Intent Contracts**:
  - `!allow 5s..9s KEEP:#id reason="..."` and `!allow 5s..9s OVERLAP:#a,#b reason="..."` with mandatory non-empty `reason` and per-scene override budget (`--max-overrides 3`).
  - `?at 6.0s only_active(#bg, #title)`, `?during 5s..9s no_overlap(#title, *)`, `?during 5s..9s on_screen(#cta)` enforced in both `kine inspect` and `kine verify`.
- **Counterfactual Dry-Run Patch Simulator & Set-of-Mark Overlay**:
  - `kine simulate-patch scene.kine fix.patch --range 5s..9s` tests a `!patch` in memory and outputs the exact error/issue delta (`safe_to_apply`).
  - `kine inspect scene.kine --range 5s..9s --strip-out overlay.png` renders a Set-of-Mark annotated keyframe strip (auto-including `cut±1f`) with `#id`, `z`, and visible `%` drawn onto the frames.

## Key Capabilities (v5.5 + KINE-TP v1.0 + KINE-PULSE v1.1)
- **KINE v5.5 Universal Opt-In Compositor Primitives (Zero-Overfitting, Neutral Defaults)**:
  - `!canvas ... edge=none|mirror|repeat|clamp` (default `none`): prevents black/empty whip-pan border gaps during fast `cam2d` motion without altering default behavior.
  - `!canvas ... shutter=0..360` (default `180.0`): scales velocity-coupled `cam2d` directional motion blur (`0` = razor-crisp 0-blur for UI/pixel art, `180` = standard cinematic, `270–360` = heavy whip smear).
  - `#id text ... split=glyphs|words`: exact PIL font-metric advance-width kerning split from frame 0, turning `#id` into a parent `null` group and spawning `#id_g0..#id_gN` or `#id_w0..#id_wN` with zero kerning jump.
  - `!scene <sid> dur=Xs [overlap=<sec>]` (default `0.0`): opt-in cross-scene overlap window while preserving standard hard-cut `!scene` behavior by default.
- **Fail-Closed Channel-Selective Reference Gate & Explicit Waiver Engine (`kine/temporal/diff_gate.py`)**:
  - Strictly **differential** comparison (`candidate` vs `reference`) across opt-in dynamics channels (`--lock rhythm,camera,blur`) — never raw pixel/color matching, so changing characters, text, or color grading passes cleanly with 0 false failures.
  - Detects `FAKE_HARD_CUT`, `MISSING_HARD_CUT`, `C1_CAMERA_STALL`, `MISSING_BLUR`, and `DEAD_FREEZE`, exiting with **code 2** in `--mode strict` (`--mode adapt` returns advisory exit code `0`).
  - Explicit user-approved waivers via `!allow <t0>..<t1> <CODE|ALL> reason="..."` in `.kine` scripts, `--ref-range t0..t1` (e.g., exempting custom outros), or `--waive-all "reason"`, with a mandatory `ACTIVE WAIVERS` audit trail in output JSON.
  - Auto-cropped Top-K 30fps side-by-side **Reference / Luminance-Diff Heatmap / Candidate** inspection strips (`kine audit-diff` or `kine gate --strip-out`).
  - Direct 8-DoF camera trajectory extraction from reference video into ready-to-use `.kine` `#cam` tracks (`kine tp-transfer-cam`).
- **KINE-PULSE v1.1 CPU-Trained INT8 Perception Engine (`kine/temporal/pulse_model.py`, `146.6 KB`)**:
  - **4-Layer 1D-LRU SSM** (`d_model=96`, `d_state=64`, `139,626` params, pure NumPy INT8 inference): curve family val acc `96.35%`, curve RMSE `0.0221`, peak whip velocity relative error `5.4%`, overshoot-vs-jitter `F1=0.976` (`FP=0`).
  - **8-DoF Camera Homography Tracker**: `0.11 px` pan MAE, `0.0010×` zoom MAE, `0.06°` rotation MAE at `682.1 FPS` (`240×135`).
  - **Temporal Boundary Classifier**: `whip_pan` `F1=0.989`, `trans_whip` `F1=0.970`, `hard_cut` `F1=0.842`, `micro_flash` `F1=1.000`.
  - **Hard-Negative Re-ID & PSF Blur Estimator**: `91.50%` Re-ID accuracy (`F1=0.919`, 15–40f occlusion gaps) and directional motion-blur anisotropy estimation.
- **Universal 4-Axis Kinesthetic Curve Engine**: `curve(onset=, peak_at=, sharpness=, settle=)` (alias `motion(...)`) with **zero-onset-pollution `glide_bezier`** ($p(t) = (1-\eta)B(t) + \eta t^2$), fluid-head `cinema_dolly`, calibrated `am_catch` & `am_launch` (~5.1×), bit-exact `am_glide` (`0.42,0,0,1`) & `am_heavy`, `pre_roll=` / `overhang=` temporal bleed, and relational phase chaining (`[overlap=]`, `[after=]`, `[sync=peak]`).
- **KINE-TP v1.0 Temporal-Perceptual DSL (`kine/temporal/`)**: Asymmetric Canonical Core (`!tb 10k`, `0.1ms` precision, sidecar-invariant SHA-256) + Ephemeral Perceptual Sidecars (`;v:`, `o:M<S>`, `P<r>#occ`, `O#occ`, `T#occ@t`), $O(1)$ `SubFrameRuntime`, causal validator, surgical `#e.p:op@t0` patching, external video analyzer, and bidirectional JSON/keyframe exchange.
- **C99/OpenMP SIMD & Multi-Process Acceleration**: `kine_blit_sprite_affine_f32` + 2-tier linear mipmaps (`11.8×` faster), `kine_fx_grade_oklch_f32` L1-LUT OkLCh grading (`4–10×` faster, `mean_diff < 1e-6`), `kine_fx_grade_vignette_f32`, and fork-safe `spawn` multi-process GOP rendering (`--workers 0`).
- **Pro Compositing Hierarchy, Vector Craft & Categorized QA**: `null`, recursive `parent=#id`, `clip=true`, `!global`, `!comp` + `time_remap`, true world-space `cam2d` + 2.5D `parallax=`, Catmull-Rom `waypoints=`, geometric `pin=#path@u`, `cam3d` LookAt + DOF + BSP, HTML/CSS static elements, and `kine verify --category ...`.

## Architecture Overview
```text
kine-engine-v5.9-continuity/
├── grammar/
│   ├── kine_ssa_v4.gbnf           # KINE-SSA v4 GBNF grammar
│   ├── kine_ssa_v5.gbnf           # KINE-SSA v5 GBNF grammar
│   └── kine_tp_v1.gbnf            # KINE-TP v1.0 formal GBNF grammar
├── kine/
│   ├── dsl.py, curves.py, dag.py  # Core KINE-SSA v5.5 parser (!allow, edge, shutter, split), jets & DAG
│   ├── rasterizer.py, qa_engine.py# Linear-light RGBA32F rasterizer (edge fill, shutter, overlap) & QA
│   ├── c_accel/kine_simd.c        # Optional C99/OpenMP SIMD kernels (blitter, OkLCh, vignette, blur)
│   ├── cli.py                     # Unified CLI (KINE-SSA v5.5 + KINE-TP v1.0 + Gate/Diff/Transfer)
│   └── temporal/                  # KINE-TP v1.0 + KINE-PULSE v1.1 + Reference Gate
│       ├── dsl.py                 # Parser, canonicalizer, sidecar stripper, surgical patcher
│       ├── runtime.py             # O(1) sub-frame evaluator, validator, swept-OBB & blur sidecars
│       ├── compiler.py            # Bidirectional KINE-TP <-> KINE-SSA v5.5 & JSON/keyframe converter
│       ├── video_analyzer.py      # External video frame-by-frame analyzer, curve fitter & ;DIFF verifier
│       ├── pulse_model.py         # KINE-PULSE v1.1 1D-LRU SSM, 8-DoF homography, boundary & Re-ID engine
│       ├── diff_gate.py           # Fail-closed channel-selective gate, !allow waivers, audit-diff & cam transfer
│       └── weights/
│           └── kine_pulse_v1_int8.npz  # Pretrained CPU-only INT8 weights (146.6 KB)
├── examples/
│   ├── 05_v53_universal_kinesthetics.kine
│   └── 06_kine_tp_v1_showcase.ktp
├── tests/                         # Full 260-test regression, KINE-TP, KINE-PULSE & v5.5 gate suite
├── SKILL.md                       # Complete AI Agent Playbook (v5.5 + KINE-TP v1.0 + KINE-PULSE v1.1)
└── README.md
```

## Installation & Dependencies

KINE keeps its **core dependencies strictly minimal** (`numpy` + `Pillow` only — zero PyTorch/CUDA required), while supporting optional system tools and Python extras for the complete production ecosystem:

| Tier | Packages / Tools | Purpose |
| :--- | :--- | :--- |
| **Core (Required)** | `Python >= 3.10`, `numpy >= 1.24`, `Pillow >= 10.0` | Full KINE-SSA v5.5 DSL, rasterizer, KINE-TP v1.0, KINE-PULSE v1.1 INT8 inference, `diff_gate` API |
| **Video I/O (Recommended)** | `ffmpeg` (system binary) | MP4/ProRes/VP9 rendering (`kine render`) & video decoding (`tp-analyze`, `gate`, `audit-diff`, `tp-transfer-cam`) |
| **SIMD Speedup (Recommended)** | `gcc` with OpenMP (`bash install.sh`) | Compiles `kine_simd.c` for 4–12× faster affine blitting, OkLCh color grading, vignette & motion blur |
| **Static HTML/CSS Elements** | `weasyprint`, `pypdfium2` (`pip install -e ".[html]"`) | High-DPI transparent linear-light rendering of `!html_css` / `!html` / `#id html` UI overlays |
| **OpenCV / ML Acceleration** | `opencv-python-headless`, `onnxruntime` (`pip install -e ".[tp-ml]"`) | Accelerated optical flow / homography tracking and optional ONNX runtime hooks |
| **Model Retraining** | `opencv-python-headless`, `scipy`, `scikit-learn` (`pip install -e ".[tp-train]"`) | Retraining or calibrating KINE-PULSE INT8 weights on CPU |

```bash
# Core install + auto-compile C99/OpenMP SIMD kernel (when gcc is available)
bash install.sh

# Optional: install all Python extras (HTML/CSS + OpenCV/ML acceleration)
pip install -e ".[full]"
```

## Quick Start

### KINE-SSA v5.5 Workflow
```bash
kine verify examples/05_v53_universal_kinesthetics.kine --category mograph_cam+typography_explainer
kine contact-sheet examples/05_v53_universal_kinesthetics.kine -o preview.png
kine render examples/05_v53_universal_kinesthetics.kine -o out.mp4 --workers 0
```

### KINE v5.5 Fail-Closed Reference Gate, Diff Audit & Camera Transfer
```bash
# 1. Extract 8-DoF camera trajectory from a reference video into ready-to-use #cam tracks
kine tp-transfer-cam ref.mp4 -o cam_rig.kine --canvas-w 1920 --canvas-h 1080

# 2. Run fail-closed differential gate (exits 2 on unwaived rhythm/camera/blur bugs; re-skinning passes!)
kine gate cand.mp4 --ref ref.mp4 --script scene.kine --lock rhythm,camera,blur --strip-out diff_strip.png

# 3. Lock only part of the reference (e.g., exempting a custom outro after 22s)
kine gate cand.mp4 --ref ref.mp4 --script scene.kine --ref-range 0s..22s --mode strict

# 4. Advisory mode for heavy creative rewrites (always exits 0)
kine gate cand.mp4 --ref ref.mp4 --mode adapt --strip-out advisory_strip.png

# 5. Standalone Top-K 30fps Reference / Heatmap / Candidate diff strip
kine audit-diff ref.mp4 cand.mp4 -o diff_strip.png
```

### KINE-TP v1.0 Workflow
```bash
kine tp-validate examples/06_kine_tp_v1_showcase.ktp --with-sidecar
kine tp-compile examples/06_kine_tp_v1_showcase.ktp -o showcase.kine
kine tp-decompile examples/05_v53_universal_kinesthetics.kine -o scene.ktp
kine tp-patch scene.ktp fix.patch.ktp -o scene_patched.ktp
kine tp-export-json examples/06_kine_tp_v1_showcase.ktp -o timeline.json --sample-fps 60
kine tp-import-json timeline.json -o roundtrip.ktp
kine tp-analyze input.mp4 -o reconstructed.ktp --reference target.ktp
```

### Running the Full Test Suite (260 Tests)
```bash
python3 -W default -m unittest discover -s tests -p "test_*.py" -v
```

## What's New in v5.5 (Built on v5.4 + KINE-TP v1.0)
- **Fail-Closed Channel-Selective Reference Gate & `!allow` Waivers (`diff_gate.py`)**: Prevents LLMs from silently ignoring `FAKE_HARD_CUT`, `MISSING_HARD_CUT`, `C1_CAMERA_STALL`, `MISSING_BLUR`, or `DEAD_FREEZE` bugs while never blocking intentional user modifications (supported via `!allow`, `--ref-range`, `--mode adapt`, or `--waive-all` with transparent `ACTIVE WAIVERS` reporting).
- **KINE-PULSE v1.1 INT8 Weights (`146.6 KB`)**: Pure-NumPy CPU temporal perception engine (4-Layer 1D-LRU SSM, 8-DoF camera homography, boundary classifier, hard-negative Re-ID, PSF motion blur estimator) integrated directly into `kine/temporal/`.
- **Universal Opt-In Compositor Primitives**: `!canvas edge=none|mirror|repeat|clamp`, `!canvas shutter=0..360`, `#id text ... split=glyphs|words` (exact kerning + parent null group), and `!scene ... overlap=<sec>`.
- **Workflow Automation CLI**: Added `kine gate`, `kine audit-diff`, and `kine tp-transfer-cam`.
