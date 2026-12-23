# KINE Engine v10.0.0 — Complete Effects & Capabilities Catalog (`effect.md`)

> **AI Rule:** Selalu baca file ini sebelum menulis skrip `.kine` agar hanya memakai nama efek, modifier, blend mode, dan shape yang valid & native di KINE Engine v10.0.0. Semua efek visual dipanggil dengan prefiks `fx.<nama>` (mis. `#e1 fx.torus3d`).

## Visual FX (`fx.*` — Total 151)

- **3D CPU-SIMD (21):** `box3d`, `cube3d`, `hollowbox3d`, `cylinder3d`, `ellipsoid3d`, `spherize3d`, `torus3d`, `pyramid3d`, `octahedron3d`, `heart3d`, `hexprism3d`, `starprism3d`, `starpolyhedron3d`, `cross3d`, `ring3d`, `tunnel3d`, `fracture3d`, `scatter3d`, `flip3`, `pagecurl`, `rasterextrude`.
- **Color & Light (32):** `levels`, `hsl`, `colorbalance`, `colortemp`, `duotone`, `gradientmap`, `gradientoverlay`, `highlightsshadows`, `channelmixer`, `channelremap`, `invert`, `colorize`, `hotcolor`, `posterize`, `solarize`, `threshold`, `brightnesscontrast`, `bumpmap`, `darkglow`, `lightglow`, `glow`, `softglow`, `deepglow`, `lightsweep`, `exposure`, `exposure_flash`, `grade`, `vignette`, `chroma`, `rgbsplit`, `fourcolor`, `filmgrain`.
- **Distortion & Warp (26):** `fractalwarp`, `kaleidoscope`, `polarcoords`, `ripple`, `circularripple`, `bend`, `swirl`, `curl`, `mirror`, `pixelate`, `pixelsort`, `glitch`, `brokenglass`, `hextile`, `viewer360`, `polardisplace`, `innerpinch`, `wavewarp`, `bulge`, `turbulentdisplace`, `liquidglass`, `puppetwarp`, `tiles`, `tileshift`, `skew`, `stretchaxis`.
- **Blur & Sharpen (15):** `blur`, `boxblur`, `lensblur`, `directionalblur`, `motionblur`, `motion_blur`, `radialblur`, `chromaticzoomblur`, `spinblur`, `vortexblur`, `zoomstreaks`, `linearstreaks`, `sharpen`, `unsharpmask`, `mosaic`.
- **Drawing & Edge (14):** `innerglow`, `innershadow`, `outline`, `edgeglow`, `findedges`, `emboss`, `electricedges`, `roughenedges`, `cartoon`, `contourlines`, `ascii`, `smoothbevel`, `longshadow`, `halftone`.
- **Procedural & Patterns (14):** `clouds`, `voronoi`, `lightning`, `lensflare`, `radialrays`, `starfield`, `scanlines`, `stripes`, `checker`, `iridescence`, `dots`, `dots2`, `grid`, `grid2`.
- **Matte / Mask / Key (7):** `chromakey`, `lumakey`, `differencematte`, `mattechoker`, `mattefringe`, `solidmatte`, `crop`.
- **Opacity, Wipe & Visibility (8):** `blockdissolve`, `dissolve`, `feather`, `flicker`, `pulseopacity`, `fadeinout`, `wipe`, `radialwipe`.
- **Audio / Beat-Reactive (9):** `beatshake`, `beatflash`, `beatpulse`, `beatglow`, `beatzoom`, `beatchroma`, `beatrgb`, `beatblur`, `beatspin`.
- **Transform, Feedback & Custom Shader (5):** `offset`, `rastertransform`, `videofeedback`, `expr`, `custom`.

## Non-`fx.*` Engine Modifiers & Features

- **Move / Transform Modifiers (10):** `oscillate` (`osc_mag`/`osc_freq`/`osc_angle`/`osc_dir`), `swing` (`swing_a1`/`swing_a2`/`swing_freq`), `autoshake` (`autoshake_mag`/`shake_mag`/`autoshake_freq`/`autoshake_z`), `random_displace`, `random_jitter` (`jitter_mag`/`jitter_freq`), `pulse_size` (`pulse_freq`/`pulse_shrink`/`pulse_grow`), `spin` (`spin_rpm`), `scale_assist` (`scale_assist=xy_inv`), `time_quant` (`time_quant_fps`), `move_along_path` (`pin=#path`, `pin_u`, `pin_orient`, `pin_inset`, `pin_angle`).
- **Repeaters (5):** `compute_linear_repeat`, `compute_radial_repeat`, `compute_grid_repeat`, `compute_repeat_along_path`, `compute_scatter_repeat`.
- **Text FX (2):** `AMTextTransformSpec` / `eval_am_text_transform` (`letter`/`word`/`line`, `anchor=letter|layer`, `start`/`end`/`phase`/`overlap`/`ease_in`/`ease_out`/`random_order`, per-unit offset/angle/scale/alpha/fill/stroke), `format_timecode` (`smpte`, `ms`, `hms`, `sec`, countdown).
- **Border & Shadow Pro (1):** `apply_border_and_shadow_pro` (multi-border stack `outer`/`center`/`inner`, linear gradient stroke `grad_to_lin`, drop shadow `shadow_spread`/choke, `inner_shadow`, `inner_glow`).
- **Blending & Masking Modes (29):** `normal`, `add`, `multiply`, `screen`, `overlay`, `darken`, `darker_color`, `linear_burn`, `color_burn`, `lighten`, `lighter_color`, `linear_dodge`, `color_dodge`, `hard_light`, `soft_light`, `soft_overlay`, `vivid_light`, `linear_light`, `pin_light`, `difference`, `exclusion`, `subtract`, `divide`, `hue`, `saturation`, `color`, `luminosity`, `mask` (`mask_inv`, `luma_mask`, `luma_mask_inv`, `exclude_mask`), `clipping_mask` (`src_atop`).
- **Vector Shapes (19 + Convert to Vector):** `rect`, `roundrect`, `ellipse`, `circle`, `poly`/`polygon`, `triangle`, `penta`, `quad`, `star`, `arrow`, `callout`, `plus`/`cross`, `pie`, `ring`, `arc`, `moon`, `teardrop`, `capsule`, `multifoil`, `stamp`, `wideline`, `heart`, `line` — semuanya dapat dikonversi ke kurva Bezier yang bisa diedit via `convert_shape_to_vector` / `EditableVectorPath` (`move_node`, `insert_node` de Casteljau, `delete_node`, `set_handle`, `to_svg_d`, `interpolate`).
