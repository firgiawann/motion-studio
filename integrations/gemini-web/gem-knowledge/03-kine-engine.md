# Knowledge 03: KINE Engine v10.3.2

## Skill: `motion-kine`

```markdown
---
name: motion-kine
description: Self-contained KINE Engine v10.3.2 motion graphics skill (replaces kine) with inline canonical .kine DSL mini-cheatsheet, 5 critical field-tested gotchas (cam3d Z-depth occlusion, UTF-8/ASCII safety, version-safe curve fallbacks, clip=true UI masking, APCA verify & ffmpeg audio muxing), 151 fx.*, Python/TS/JS SDK modes, optical flow audit, preview-render, and -deactive protocol.
license: MIT
---

# Motion KINE (KINE Engine v10.3.2 — Self-Contained DSL & Gotcha Guide)

CPU-only C99/OpenMP SIMD + NumPy motion graphics renderer (`python3 -m kine` or `kine`). Default to **`.kine` DSL**; switch to `-python`, `-typescript`, or `-javascript` **only** when the user explicitly writes that flag.
- **Routing & Handoffs:** Co-load `motion-craft` for curves/styles and `motion-director` for Stage 0/QA. For new heavy iOS/macOS Liquid Glass, complex `overflow: hidden` UI, or emoji-heavy edits, deflect to **`motion-remotion`** first.
- **Reference Teardowns:** For deep reference dissection (*"bedah/analisis/remake"*, 6 Lenses, `motion window`, Look-Frame Gate, comparative `--finish`), run **`motion-analyze`** first before authoring `.kine` tracks.

## 1. Canonical `.kine` DSL Mini-Cheatsheet (Inline — Zero Guesswork)
```kine
; Comments ALWAYS start with semicolon `;` (NEVER `//`, NEVER `@scene { }`)
!canvas 1080x1440@30 dur=6.0s bg=#0B0F19
!scene s01 dur=6.0s at=0.0s

; Optional inline curve declarations (safe across all v10.3.x versions)
~app_switch bezier(0.32, 0.72, 0.0, 1.0)

; Camera (use `fov=45`, NOT `focal=`)
#s01_cam cam3d pos=(0,0,1200) fov=45

; Shapes & Text (use `txt=`, `stroke_w=`, `opacity=`, `scale=0.01` — NEVER `text=`, `sw=`, `alpha=`, `scale=0.0`)
#s01_bg   rect pos=(0,0,-400) box=(2400,2400) fill=#FCF7F4
#s01_card rect pos=(0,0,0) box=(640,860) r=44 fill=#FFFFFF stroke=#0A0A0A stroke_w=3 clip=true
#s01_img  img  src="photo.jpg" pos=(0,0) box=(900,500) fit=cover parent=#s01_card
#s01_lbl  text txt="HELLO KINE" size=48 font="sans-bold" pos=(0,-320) fill=#141414 opacity=1.0

; Tracks ALWAYS use GLOBAL timeline seconds (`scene.at + local_t`)
> #s01_cam  pos.z [0.0s..1.4s] 620 -> 1200 ~silky_out
> #s01_card scale [0.0s..0.7s] 0.01 -> 1.0 ~app_switch
```

## 2. Five Critical Field-Tested Gotchas (MUST Follow)
1. **`cam3d` Z-Depth Occlusion:** Any non-fixed background `rect` without `Z` defaults to `Z = 0` and **covers all `Z < 0` Polaroids/objects**! Always place 3D world backgrounds far behind (`pos=(0,0,-400)`), OR use `fixed=true z=-100` (v10.3.2+ renders `fixed=true z<0` behind 3D world and `fixed=true z>=0` as front HUD).
2. **Text Encoding / Strict ASCII Portability:** UTF-8 mojibake is fixed in **v10.3.2** (`dsl.py`), but older v10.3.0 installs corrupt UTF-8 symbols (`♥`, `·`, `↑`, `✓`) into Latin-1 and some fonts lack emoji glyphs. Default to **clean ASCII** and draw icons/hearts using native vector shapes (`heart`, `circle`, `arrow`, `star`).
3. **Version-Safe Curves:** Check `python3 -m kine --version` at startup. Built-in `~am_bounce`, `~am_cyclic`, `~app_switch` exist in v10.3.1+/v10.3.2+; if running on v10.3.0, declare them inline (`~am_bounce bezier(0.34, 1.45, 0.64, 1.0)`, `~app_switch bezier(0.32, 0.72, 0.0, 1.0)`).
4. **UI Card Clipping / Masking (`overflow: hidden` Equivalent — for KINE-only / `.kine` remakes; prefer `motion-remotion` for new iOS UI):**
   - Put `clip=true` on the parent card (`#card rect ... r=44 clip=true`) with descendants using `parent=#card`, OR apply `mask=#mask_id` + `mask_only=true` on the mask shape.
   - For wide carousels inside shrinking Recent Apps cards, combine `clip=true` or delay side-strip fade-in until card scale `>= 0.96`.
5. **`kine verify` APCA & Audio Muxing:**
   - Parented white text inside colored bubbles is fixed in **v10.3.2**; on older v10.3.0 builds, ignore false-positive `ERR_LOW_APCA_CONTRAST` on parented bubbles after visual check, while still fixing real safe-area/collision errors.
   - KINE renders silent MP4 video. Mux audio post-render without truncating endings (**never `-shortest`**):
     ```bash
     ffmpeg -y -i out_silent.mp4 -i audio.m4a -c:v copy -c:a aac -b:a 192k -movflags +faststart final.mp4
     ```

## 3. Core Commands & `-deactive` Guardrail
```bash
python3 -m kine --version
python3 -m kine flow-audit ref.mp4 --block-size 10 -o ref_flow.json
python3 -m kine preview-render scene.kine --range 0.0s..3.0s --pre-roll 0.5s -o prev_b01/
python3 -m kine verify scene.kine
python3 -m kine render scene.kine -o out_silent.mp4 --workers 0
```
- **SSA IDs:** Every `#entity_id` must be globally unique across all `!scene` blocks (prefix with `{scene_id}_`).
- **`-deactive`:** NEVER insert `!deactive` on your own — only when the user explicitly writes `-deactive <targets>`.
- **Monorepo Docs (Optional):** If running inside `motion-studio`, inspect `packages/kine-engine/effect.md` (151 `fx.*`) and `CHEATSHEET.md` before using exotic effects; never invent FX names.
```
