# Knowledge 03: KINE Engine v10.3.2

## Skill: `motion-kine`

```markdown
---
name: motion-kine
description: Self-contained KINE Engine v10.3.2 motion graphics skill (replaces kine) with inline canonical .kine DSL mini-cheatsheet, 6 critical field-tested gotchas (cam3d Z-depth occlusion, 90-degree roll box=(3600,3600) overscan, UTF-8/ASCII safety, version-safe curve fallbacks, clip=true UI masking, APCA verify & 35mm indie-film FFmpeg finishing pass), 151 fx.*, Python/TS/JS SDK modes, optical flow audit, preview-render, and -deactive protocol.
license: MIT
---

# Motion KINE (Primary Engine — KINE v10.3.2 DSL, Power Primitives & Gotchas)

Primary CPU-only C99/OpenMP SIMD + NumPy motion graphics renderer (`python3 -m kine` / `kine`). Default to **`.kine` DSL**; switch to `-python`/`-typescript`/`-javascript` only when requested. Co-load `motion-craft` + `motion-director`; run `motion-analyze` first on reference teardowns; deflect to `motion-remotion` only for heavy multi-app iOS/Liquid Glass UI.

## 1. Canonical `.kine` DSL Mini-Cheatsheet (Inline — Zero Guesswork)
```kine
; Comments use `;` ONLY (NEVER `//`, NEVER `@scene { }`). Coords: ANC-1000 ((0,0) center, +Y UP).
!canvas 1080x1920@30 dur=6.0s bg=#0B0F19 shutter=180
!html_css
.pill{background:#111827cc;color:#fff;font:700 32px sans-serif;border-radius:99px;display:flex;align-items:center;justify-content:center;}
!endhtml_css
!html pill_tpl
<div class="pill">{{txt}}</div>
!endhtml
!scene s01 dur=6.0s at=0.0s
~app_switch bezier(0.32, 0.72, 0.0, 1.0)
#s01_cam  cam3d pos=(0,0,1200) fov=45
#s01_bg   rect pos=(0,0,-400) box=(3600,3600) fill=#0B0F19
#s01_card rect pos=(0,0,0) box=(640,860) r=44 fill=#FFFFFF stroke=#0A0A0A stroke_w=3 clip=true
#s01_img  img  src="assets/hero.jpg" pos=(0,0) box=(900,500) fit=cover parent=#s01_card
#s01_ui   html template=#pill_tpl txt="LIVE CARD" pos=(0,340) box=(340,84)
#s01_lbl  text txt="HELLO KINE" size=48 font="sans-bold" pos=(0,-320) fill=#141414 opacity=1.0
; Tracks use GLOBAL timeline seconds; +[...] additive / *[...] multiplicative overlap (35-85% Multi-Null carry)
> #s01_cam  pos.z [0.0s..1.4s] 620 -> 1200 ~silky_out
> #s01_cam  pos.x +[0.9s..2.2s] 0 -> 180 ~am_main
> #s01_card scale *[0.0s..0.7s] 0.01 -> 1.0 ~app_switch
```
*Rules:* Use `fov=` (not `focal=`), `txt=`, `stroke_w=`, `opacity=`, `scale=0.01` (never `text=`, `sw=`, `alpha=`, `scale=0.0`).

## 2. KINE v10.3 Power Primitives (Use Before Falling Back to HTML)
- **Shutter & Multi-Null Camera:** `shutter=180` on `!canvas` for real motion blur; chain overlapping additive `+[t0..t1]` / multiplicative `*[t0..t1]` tracks (35%–85% overlap) across `#cam` + null rigs with `~am_main`, `~am_pre_cut_whip`, `~am_entry`, `~silky_out`.
- **Move Modifiers:** `osc_mag/freq/angle`, `swing_a1/a2/freq`, `autoshake_mag/freq/z`, `jitter_mag/freq`, `pulse_freq`, `spin_rpm`, `scale_assist=xy_inv`, `time_quant_fps` (posterize time).
- **Move Along Path:** `pin=#path pin_orient=true` + `> #obj pin_u [t0..t1] 0 -> 1`.
- **21 CPU-SIMD 3D FX (Zero GPU):** `fx.flip3`, `fx.pagecurl`, `fx.hollowbox3d`, `fx.box3d`, `fx.cube3d`, `fx.cylinder3d`, `fx.torus3d`, `fx.tunnel3d`, `fx.fracture3d`, `fx.scatter3d`, `fx.rasterextrude` (+ 10 more in `references/effect.md`).
- **Signature AMV FX (151 `fx.*`):** `fx.chromaticzoomblur`, `fx.motionblur`, `fx.tiles`, `fx.glitch`, `fx.lensflare`, `fx.lightning`, `fx.clouds`, `fx.starfield`, `fx.beatshake`, `fx.exposure_flash`, `fx.liquidglass`, `fx.filmgrain` (check `references/effect.md`; never invent names).
- **29 Blend Modes & Masking:** `normal`, `add`, `multiply`, `screen`, `overlay`, `hard_light`, `soft_light`, `color_dodge`, `difference`, `exclusion`, `hue`, `luminosity`, `mask`/`mask_inv`/`luma_mask`/`exclude_mask`, `clipping_mask`; pair `clip=true` or `mask=#id` + `mask_only=true`.
- **Native `!html` / `!html_css` UI Cards:** Render crisp HTML/CSS cards directly inside a `.kine` `cam3d` world (`#card html template=#tpl ...`).

## 3. Six Critical Field-Tested Gotchas (MUST Follow)
1. **`cam3d` Z-Depth Occlusion:** Non-fixed background `rect` without `Z` defaults to `Z=0` and hides `Z<0` objects. Place 3D backgrounds at `pos=(0,0,-400)` or use `fixed=true z=-100` (`z>=0` = front HUD in v10.3.2+).
2. **90° Roll Overscan:** Size world backgrounds to **`box=(3600,3600)`** (and/or use `fx.tiles` mirror) for zero black corners during 90° camera rolls.
3. **ASCII Safety:** UTF-8 mojibake is fixed in v10.3.2, but default to clean ASCII and native vector shapes (`heart`, `circle`, `arrow`, `star`) for cross-font safety.
4. **Version-Safe Curves:** Check `python3 -m kine --version`; on v10.3.0, declare `~am_bounce` / `~app_switch` inline.
5. **UI Clipping (`clip=true`):** Set `clip=true` on parent rounded cards with `parent=#card`, or `mask=#m` + `mask_only=true`. For shrinking Recent Apps strips, delay side-strip fade-in until `scale >= 0.96`.
6. **APCA Verify, Native `audio.src` & Post-Pass:** Parented bubble text contrast is fixed in v10.3.2. Declaring `#bgm audio.src src="track.wav"` (or `src="synthetic:120bpm" bpm=120 dur=4.0`) auto-muxes AAC audio (`<=0.5f` delta). If silent (no `audio.src`), mux with `ffmpeg` and check `ffprobe` (**never `-shortest`**):
   ```bash
   ffmpeg -y -i out_silent.mp4 -i audio.m4a -c:v copy -c:a aac -b:a 192k -movflags +faststart final.mp4
   # Optional 35mm post-pass (skip in clean-frame mode; <st> = dur - 1.2):
   ffmpeg -y -i out_in.mp4 -vf "eq=contrast=1.05:saturation=0.92:brightness=-0.01,noise=alls=6:allf=t+u,vignette=PI/4.8" -af "afade=t=out:st=<st>:d=1.2" -c:v libx264 -crf 17 -pix_fmt yuv420p -video_track_timescale 90000 -c:a aac -b:a 192k -movflags +faststart final_cinema.mp4
   ```

## 4. Core Commands & Guardrails
```bash
python3 -m kine --version
python3 -m kine audio-analyze audio.wav -o beats.json
python3 -m kine preview-render scene.kine --range 0.0s..3.0s --pre-roll 0.5s -o prev_b01/
python3 -m kine verify scene.kine
python3 -m kine render scene.kine -o out.mp4 --workers 0
```
- **SSA IDs:** Every `#entity_id` must be globally unique across `!scene` blocks (prefix `{scene_id}_`).
- **`-deactive`:** NEVER insert `!deactive` unless the user explicitly writes `-deactive <targets>`.
- **Catalog (ships with this skill):** READ `references/effect.md` (151 `fx.*`, modifiers, blend modes, shapes) before writing any `fx.*`; `references/CHEATSHEET.md` for syntax. Never invent names.
```


## Catalog (inlined from `skills/motion-kine/references/effect.md`)

> **AI Rule:** Selalu baca file ini sebelum menulis skrip `.kine` agar hanya memakai nama efek, modifier, blend mode, dan shape yang valid & native di KINE Engine v10.3.2. Semua efek visual dipanggil dengan prefiks `fx.<nama>` (mis. `#e1 fx.torus3d`).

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
