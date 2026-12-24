# After Effects → KINE & Remotion Translation + Replication QA

> Adapted from [RajaskaJanuardani/motion-craft](https://github.com/RajaskaJanuardani/motion-craft) (MIT License).

## 1. After Effects Mental Model → Engine Equivalents

| After Effects Concept | Remotion (`@motion-studio/sdk`) | KINE Engine (`.kine` DSL) |
| :--- | :--- | :--- |
| **Easy Ease / Speed Graph** | `curves.ease_out_expo`, `curves.swiss_cut`, `speedGraphToCubicBezier(outInf, inInf)` | `~ease_out_expo`, `~swiss_cut`, `~smooth_bell`, `~bz(x1,y1,x2,y2)` |
| **Null Object Camera Rig** | `splineAt(frame, keyframes)` (C1 zero-overshoot flat holds!) | `!scene ... cam3d` + `cam pos=... zoom=... rot=...` or `parent=null_id` |
| **Shutter / Motion Blur** | `splineVelocityAt(frame, kfs).blurPx` (0 below `18 px/f`, cap `3.8px`) | `shutter=180` / `fx.motion_blur` |
| **Wiggle / Breathing Hold** | `microBob(frame, index, ampPx, speed)` | `cont_drift` + subtle `pos.y` / `scale` keyframes |
| **Track Matte / Clipping** | `overflow: "hidden"` + `borderRadius` / CSS `clipPath` | `clip=true` on container `rect` |
| **Auto-Contrast Text** | `readableInk(surfaceHex, preferredHex)` (WCAG 4.5:1) | `motion_studio.rigging.readable_ink()` + `kine verify` |
| **Pre-Comp / Overlapping Cuts** | `<TransitionSeries>` / `<Sequence>` | `!scene s02 at=... overhang=0.35s` |

---

## 2. C1 Zero-Overshoot Spline Camera Law

Standard Catmull-Rom splines overshoot and wobble on flat holds (`[20, 1.5, -240, -120]` → `[50, 1.5, -240, -120]`).
Always use **`splineAt(frame, keyframes)`** (JS `@motion-studio/sdk` or Python `motion_studio.rigging.spline_at`):
- Whenever two adjacent waypoints share a channel value, tangents automatically clamp to `0`, locking reading holds completely steady.
- Pair with **`splineVelocityAt(frame, keyframes)`** so motion blur activates **only** during fast camera whips (`>= 18 px/f`, capped at `3.8 px`) and drops to `0 px` while reading text.

---

## 3. Replication & Screen-Space Geometry QA Gates

When replicating a reference video or auditing dense UI scenes:

1. **Screen-Space Geometry QA (`motion audit-geo` / `inspectGeometry`):**
   - Measure screen-space bounding boxes of hero cards/UI after camera transforms.
   - Verify **zero** `OUT_OF_VIEWPORT` clipping and **zero** `OVERLAPS_SUBTITLE` collisions against `subtitleRect`.
   ```bash
   motion audit-geo geometry.json --require-complete --json
   ```
2. **Min-Frame SSIM / PSNR Gate (`motion eval-video`):**
   - Never rely on average SSIM alone (one broken transition hides behind a 0.92 average!).
   - Gate on the **minimum frame** score (`ssim_min >= 0.80`, `psnr_min >= 22.0 dB`):
   ```bash
   motion eval-video render.mp4 --reference ref.mp4 --min-ssim 0.80 --min-psnr 22.0 --json
   ```
