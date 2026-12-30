# Knowledge 04: Remotion v4 Best Practices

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

## 2. Vertical Setup (`3:4` & `9:16`), Pre-Flight Check & Clean-Frame Export
- **5-Second Headless Chromium Pre-Flight Check:** In cloud/sandbox containers (`headless_vm`), test 1 still frame (`timeout 5`) before building a full Remotion pipeline. If Chromium hangs on `/run/dbus/system_bus_socket`, **fail fast** to KINE `cam3d` + Pre-baked RGBA UI Sprites or PyCairo CPU renderer — never loop browser debugging.
- **Live Local Preview:** Use native **`npx remotion studio --props=project.json`** (do not wrap Remotion inside a fake HTML preview).
- **Direct Export:** Render natively with `npx remotion render <CompId> out.mp4 --props=project.json --codec=h264 --crf=16 --gl=swiftshader` (use `--scale=1.5` for `720×960 -> 1080×1440` or native `1080×1920`). Never rewrite finished `.tsx` into `.kine`.
- **Add Packages Safely:** Always use `npx remotion add <pkg>` to keep Remotion package versions locked together.
- **`isExportMode` Clean-Frame Rule:** Gate interactive controls behind `!isExportMode` (default `isExportMode = true`) so zero HUD/badges ever appear in exported MP4s.
- **SDK & Zero-Python TS Path:** Import `{ curves, splineAt, splineVelocityAt, microBob, buildTypingCameraSpline, readableInk, inspectGeometry, computeMinSafeZoom, STYLE_PACKS } from "@motion-studio/sdk"` and `{ synthesizeSfx, encodeWavMono } from "@motion-studio/sdk/audio"`. Standalone fallback: [references/standalone-sdk-fallback.md](./references/standalone-sdk-fallback.md).
- **Ready Components:** `<SeamlessSceneShell />`, `<OversizedCursor />` (`product-explainer` only), `<Stage3DProp />`, `<Coverflow3D />`, `<BentoGridReveal />`, `<PolaroidDropTable />` in `packages/motion-sdk/src/components/`.

## 3. 7 Field Gotchas (HTML, Canvas 2D, SVG & Remotion)
1. **No `filter: blur` / `backdrop-filter` inside rotating `preserve-3d`:** Triggers browser Z-fighting and flicker — move glass/blur onto a sibling flat layer or bake static blur.
2. **Full Canvas 2D Shadow Reset:** Always reset `ctx.shadowColor = "transparent"; ctx.shadowOffsetX = 0; ctx.shadowOffsetY = 0;` alongside `ctx.shadowBlur = 0`.
3. **SVG `<clipPath>` Direct Child:** Put `<polygon>` directly inside `<clipPath>` (no intermediate `<g>` wrapper).
4. **Pure Vector SVG Icons:** Use inline SVG paths for iOS/macOS UI icons instead of Unicode symbols that break across fonts.
5. **Karaoke / Typing Follow Width:** Measure active text via `scrollWidth` with `align-items: flex-start`.
6. **Dark-Studio Glass & Optical Blur:** Keep obsidian ambient low and refraction subtle so foreground UI stays crisp (`motion-craft/references/ui-blueprints.md`).
7. **Stage Ground White-Flash Guard:** Paint `#root` and `<SeamlessSceneShell />` with an explicit opaque background (never `"transparent"`).

## 4. Upstream Remotion Docs Pointer (No Stale Local Copies)
Duplicate copies of Remotion documentation were removed in v3.2 so docs never go stale:
- **Standalone SDK fallback:** [references/standalone-sdk-fallback.md](./references/standalone-sdk-fallback.md)
- **Installed Remotion Skills (if present):** Use the upstream `remotion-*` skills (`remotion-create`, `remotion-markup`, `remotion-captions`, `remotion-maps`, `remotion-render`, `remotion-studio`, `remotion-multimedia`, etc.).
- **Live Up-to-Date API Docs:** Query **Context7 MCP** (`resolve-library-id` → `query-docs` on `/remotion-dev/remotion`) or https://www.remotion.dev/docs.
```
