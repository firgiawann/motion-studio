# Knowledge 02: KINE Engine v10.3.1

## Skill: `motion-kine`

```markdown
---
name: motion-kine
description: Core KINE Engine v10.3.1 motion graphics skill (replaces kine) backed by packages/kine-engine (C99/OpenMP SIMD + NumPy fallback, .kine DSL, Python SDK, TypeScript/JS SDK). Covers 151 native fx.* effects, 21 CPU-SIMD 3D SDF shapes, 29 blend modes, Smooth Flow & AM Bounce/Cyclic curves, cam3d Z-depth auditing, optical flow audit, windowed 30fps preview-render, and user-authorized -deactive protocol.
license: MIT
---

# Motion KINE (KINE Engine v10.3.1 — CPU-SIMD Motion Graphics)

Programmatic CPU-only motion graphics renderer living in `packages/kine-engine/` with CLI alias `kine` (and `python3 -m kine`).

## 1. Multi-Language Authorization Rule

- **Default:** Always write native **`.kine` DSL**.
- **Explicit User Flags Only:** Switch to `-typescript` (`ts_sdk/kine_sdk.ts`), `-javascript`, or `-python` (`kine.py_sdk`) **only** when the user explicitly includes that flag. All modes compile deterministically into canonical `.kine` DSL and render 100% inside KINE Engine.

## 2. Core CLI Commands

```bash
kine flow-audit ref.mp4 --block-size 10 -o ref_flow.json
kine preview-render scene.kine --range 0.0s..3.0s --pre-roll 0.5s -o prev_b01/
kine verify scene.kine
kine render scene.kine -o out.mp4 --workers 0
```

## 3. Verified KINE v10.3.1 Rules & Gotchas

1. **Read `packages/kine-engine/effect.md` before using any `fx.*`** — never invent effect names outside the 151 native catalog.
2. **Use `opacity=`** (NOT `alpha=`, which is silently ignored).
3. **Global Timeline Seconds:** All `[t0..t1]` intervals inside `!scene` are global timeline seconds (`scene.at + local_t`).
4. **Globally Unique SSA IDs:** Prefix every `#entity_id` with its scene (`#s01_hero`).
5. **`cam3d` Z-Depth Parity:** For any dolly/parallax/stacked-card scene, use `cam3d` (`make_cam3d` / `makeCam3D`), real 3D `pos=(x,y,z)`, and pass `audit_z_depth()`. Pin HUD elements with `fixed=true`.
6. **New v10.3.1 Curves & Interop:** `~am_bounce`, `~am_cyclic`, `speed_graph_to_cubic_bezier`, `~smooth_bell`, `~balanced_flow`, `~silky_out`, `~soft_entry`, `~soft_exit`, `~cont_drift`, plus safe `defusedxml` `<nullobj>`/`<embedScene>` import and `extract_am_preset_bundle`.
7. **User-Authorized `-deactive` Protocol:** NEVER insert `!deactive` on your own. Only embed `!deactive <targets> reason="..."` when the user explicitly writes `-deactive ...`. Note: `preview-render`, Frame-Count Check, Zero Blank-Frame Scan, and Ending Frame Lock remain active unless explicitly disabled.

## References

- Full 151 FX catalog: [../../packages/kine-engine/effect.md](../../packages/kine-engine/effect.md)
- DSL Cheatsheet: [../../packages/kine-engine/CHEATSHEET.md](../../packages/kine-engine/CHEATSHEET.md)
- Full engine docs & tests: [../../packages/kine-engine/README.md](../../packages/kine-engine/README.md)
```
