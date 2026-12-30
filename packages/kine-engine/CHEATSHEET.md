# KINE v10.3 Zero-Shot Cheatsheet (<480 Tokens)

**Fast-Mode (`-deactive`) & Preview Render**: On `-deactive verify, hunter`, insert `!deactive verify, hunter reason="User prompt"` below `!canvas`, then **MANDATORILY run `kine preview-render`** on every complex moment (cuts, fast/path motion, 3D/Warp, masks) and inspect ALL 30fps frames before final render.
**Coords**: ANC-1000 (`(0,0)` center, `+Y` UP, height=1000). **6 Sigils**: `!` directive, `~` curve, `@` cue, `#` entity, `>` track, `?` contract.

## 1. Directives, Blending (29 Modes) & Masking
- `!canvas WxH@FPS dur=Xs bg=#HEX [shutter=180]` | `!scene <id> dur=Xs at=0.0s` | `!global` | `!comp <id>` | `!audio @bgm src="a.wav"`
- **29 Blend Modes**: `normal`, `add`, `multiply`, `screen`, `overlay`, `darken`, `darker_color`, `linear_burn`, `color_burn`, `lighten`, `lighter_color`, `linear_dodge`, `color_dodge`, `hard_light`, `soft_light`, `soft_overlay`, `vivid_light`, `linear_light`, `pin_light`, `difference`, `exclusion`, `subtract`, `divide`, `hue`, `saturation`, `color`, `luminosity`, `mask`/`mask_inv`/`luma_mask`/`exclude_mask`, `clipping_mask`.
- **Copy Background & Keying**: `mask_only=true` hides mask shape; `fx.chromakey`, `fx.lumakey`, `fx.mattechoker`, `fx.mattefringe`, `fx.solidmatte`, `fx.crop`.

## 2. AM Curves, Move Modifiers & Path
- Camera: `~am_main` `(0.42,0,0,1)` for 1.0–1.7s overlapped (`+`) moves + `cam.rot` (±2°..±6°); `~am_entry`, `~am_exit`. Objects: `~am_ui`, `~step_beat`, `~elastic`.
- **Move Modifiers**: `osc_mag/freq/angle/dir`, `swing_a1/a2/freq`, `autoshake_mag/freq/z`, `jitter_mag/freq`, `pulse_freq/shrink/grow`, `spin_rpm`, `scale_assist=xy_inv`, `time_quant_fps`.
- **Move Along Path**: `pin=#path pin_orient=true pin_inset=20` + `> #obj pin_u [0s..2s] 0 -> 1`.

## 3. v10.0 Complete 3D CPU-SIMD (21), Shapes (19) & 120+ FX
- **21 CPU-SIMD 3D FX (Zero GPU)**: `fx.box3d`, `cube3d`, `hollowbox3d`, `cylinder3d`, `ellipsoid3d`, `spherize3d`, `torus3d`, `pyramid3d`, `octahedron3d`, `heart3d`, `hexprism3d`, `starprism3d`, `starpolyhedron3d`, `cross3d`, `ring3d`, `tunnel3d`, `fracture3d`, `scatter3d`, `flip3`, `pagecurl`, `rasterextrude`.
- **19 Shapes + Convert to Vector**: `rect`, `circle`, `ellipse`, `poly`/`triangle`/`penta`/`quad`, `star`, `arrow`, `callout`, `plus`/`cross`, `pie`, `ring`, `arc`, `moon`, `teardrop`, `capsule`, `multifoil`, `stamp`, `wideline` (+ `EditableVectorPath`).
- **Color (20) / Distort (17) / Blur / Edge / Procedural / Text**: `levels`, `hsl`, `duotone`, `gradientmap`, `bumpmap`, `lightglow`, `fractalwarp`, `kaleidoscope`, `ripple`, `swirl`, `glitch`, `brokenglass`, `hextile`, `viewer360`, `innerglow`, `innershadow`, `outline`, `cartoon`, `clouds`, `voronoi`, `lightning`, `lensflare`, `starfield`, `videofeedback`, `AMTextTransformSpec`.

## 4. Critical Syntax & CLI Quick Commands
- **No `> #id fx.*` tracks:** Declare `fx.*` inline on entities (NEVER as a `>` motion track). Under extreme `cam3d.pos.z` macro push-in, drop `clip=true` on child `rect` (use layer/opacity swap or pre-baked High-DPI RGBA PNG UI sprites instead).
- `kine preview-render a.kine --auto -o prev/` | `kine render a.kine -o out.mp4 --workers 0` | `kine import-am in.xml -o out.kine`
