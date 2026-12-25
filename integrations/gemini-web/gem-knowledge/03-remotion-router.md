# Knowledge 03: Remotion v4 Best Practices

## Skill: `motion-remotion`

```markdown
---
name: motion-remotion
description: Remotion v4 React/TypeScript video router (replaces remotion-best-practices) paired with @motion-studio/sdk and standalone inline fallbacks. Preferred engine over KINE for heavy iOS/macOS UI mockups, real CSS backdrop-filter Liquid Glass, pixel-perfect overflow:hidden card clipping (Recent Apps switchers), full Unicode/emoji and multi-font typography, 2D/3D maps, captions, and SaaS rendering.
license: MIT
---

# Motion Remotion (Preferred Engine for Rich UI, Liquid Glass & Typography)

## 1. When to Choose Remotion Over KINE (Route Here First!)
Choose **`motion-remotion`** instead of `motion-kine` whenever the video relies on:
- **Authentic iOS / macOS UI Mockups** (Recent Apps card-switcher, iMessage/WhatsApp threads, Gallery carousels, Share Sheets, Dynamic Island).
- **Real Liquid Glass (`backdrop-filter: blur(22px) saturate(190%)`)** over live moving photos or video.
- **Exact Card Clipping (`overflow: hidden` + `borderRadius`)** with zero bleed on nested carousels.
- **Full Unicode, Emoji & Multi-Font Typography** (zero bitmap mojibake or missing glyph issues).
- **Interactive Maps (MapLibre/Mapbox/Cesium), Tailwind CSS, or React Data Viz.**

## 2. Quick-Start Vertical Setup (`3:4` & `9:16`) & Clean-Frame Export Rule
- **Never Rewrite Finished `.tsx` into `.kine`:** Render natively with `--scale=1.5` (`720×960 -> 1080×1440`) or native `1080×1920`, `--codec=h264 --crf=16 --gl=swiftshader`.
- **Always Add Remotion Packages via `npx remotion add`** to keep versions synchronized.
- **`isExportMode` Clean-Frame Rule:** Gate any interactive web preview controls, scrubber bars, or scene badges behind `!isExportMode` (default `isExportMode = true`) so **zero HUD/badges ever appear in exported MP4s**.
- **SDK & Standalone Fallback:** If `@motion-studio/sdk` is installed, import `{ curves, splineAt, splineVelocityAt, microBob, buildTypingCameraSpline, readableInk, inspectGeometry, computeMinSafeZoom, STYLE_PACKS } from "@motion-studio/sdk"`. If working standalone without the monorepo, copy the zero-dependency fallbacks and `3:4`/`9:16` boilerplate directly from [references/standalone-sdk-fallback.md](./references/standalone-sdk-fallback.md).
- **3D Cards, Grids & AE Mapping:** Drop ready-to-use React components from `packages/motion-sdk/src/components/` (`<Coverflow3D />`, `<BentoGridReveal />`, `<PolaroidDropTable />`) paired with `motion-craft`'s 19 card/grid/3D choreography patterns (`card-grid-3d-patterns.md` & `ae-to-engine-map.md`).

## 3. 5 Field Gotchas (HTML, Canvas 2D, SVG & Remotion)
1. **No `filter: blur` / `backdrop-filter` inside rotating `preserve-3d`:** Triggers browser Z-fighting and frame flicker — move glass/blur onto a sibling flat layer or bake static blur.
2. **Full Canvas 2D Shadow Reset:** Setting only `ctx.shadowBlur = 0` leaks stale shadows onto inner mockups; always reset `ctx.shadowColor = "transparent"; ctx.shadowOffsetX = 0; ctx.shadowOffsetY = 0;`.
3. **SVG `<clipPath>` Direct Child:** Put `<polygon>` directly inside `<clipPath>` (no intermediate `<g>` wrapper), otherwise radar/map masks silently fail to clip.
4. **Pure Vector SVG Icons:** Use inline SVG paths for iOS/macOS UI icons (back arrow, heart, battery, ticks) instead of Unicode symbols that turn into tofu/wrong glyphs across devices.
5. **Karaoke / Typing Follow Width:** Measure active text via `scrollWidth` with `align-items: flex-start` so the follow-camera never lags behind elongated words (e.g. `"aloooooneee"`).

## 4. Topic Router (Load Only the Needed Reference)
- **Standalone SDK & Vertical Boilerplate:** [references/standalone-sdk-fallback.md](./references/standalone-sdk-fallback.md)
- **New video / project setup:** [references/remotion-create/REFERENCE.md](./references/remotion-create/REFERENCE.md)
- **React markup, 3D, audio, transitions, fonts, motion blur, sequencing:** [references/remotion-markup/REFERENCE.md](./references/remotion-markup/REFERENCE.md)
- **Reusable Elements libraries:** [references/remotion-elements/REFERENCE.md](./references/remotion-elements/REFERENCE.md)
- **2D / 3D Maps (MapLibre, Mapbox, MapTiler, Cesium):** [references/remotion-maps/REFERENCE.md](./references/remotion-maps/REFERENCE.md)
- **Browser multimedia (trim, crop, metadata):** [references/remotion-multimedia/REFERENCE.md](./references/remotion-multimedia/REFERENCE.md)
- **Studio interactivity & timeline markers:** [remotion-interactivity](./references/remotion-interactivity/REFERENCE.md), [remotion-studio](./references/remotion-studio/REFERENCE.md)
- **Captions & transcription:** [references/remotion-captions/REFERENCE.md](./references/remotion-captions/REFERENCE.md)
- **Rendering, transparent video & OpenTimelineIO:** [references/remotion-render/REFERENCE.md](./references/remotion-render/REFERENCE.md)
- **SaaS, `<Player>`, Lambda / Cloud rendering:** [references/remotion-saas/REFERENCE.md](./references/remotion-saas/REFERENCE.md)
- **Docs, Upgrade & Licensing:** [remotion-docs](./references/remotion-docs/REFERENCE.md), [remotion-upgrade](./references/remotion-upgrade/REFERENCE.md), [remotion-license](./references/remotion-license/REFERENCE.md)
```
