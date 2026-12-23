# Knowledge 03: Remotion v4 Best Practices

## Skill: `motion-remotion`

```markdown
---
name: motion-remotion
description: Unified Remotion v4 React/TypeScript video router (replaces remotion-best-practices) paired with @motion-skill/sdk calibrated curves, zero-black overscan, and 7 style packs. Routes to Remotion project creation, markup, Studio interactivity, timeline markers, captions, 2D/3D maps (MapLibre/Mapbox/Cesium), multimedia, rendering, OpenTimelineIO, and SaaS/Lambda deployment.
license: MIT
---

# Motion Remotion (Remotion v4 Router + `@motion-skill/sdk`)

Router for building React/TypeScript videos with Remotion v4 while reusing the universal curves, overscan solver (`computeMinSafeZoom`), and style packs from `packages/motion-sdk` (`@motion-skill/sdk`).

## Guardrails

- **Never Rewrite Completed Remotion `.tsx` into `.kine`:** Render existing Remotion projects natively (`npx remotion render --scale=1.5 --codec=h264 --crf=16 --gl=swiftshader`).
- **Always Add Packages via `npx remotion add`** so Remotion sub-package versions stay synchronized.
- **Preserve User Changes:** Never overwrite edits made outside the conversation without confirming.

## Topic Router (Load the Matching Reference)

- **New video / project setup:** [references/remotion-create/REFERENCE.md](./references/remotion-create/REFERENCE.md)
- **React markup, 3D, audio, transitions, fonts, motion blur, sequencing:** [references/remotion-markup/REFERENCE.md](./references/remotion-markup/REFERENCE.md)
- **Reusable Elements libraries:** [references/remotion-elements/REFERENCE.md](./references/remotion-elements/REFERENCE.md)
- **2D / 3D Maps (MapLibre, Mapbox, MapTiler, Cesium):** [references/remotion-maps/REFERENCE.md](./references/remotion-maps/REFERENCE.md)
- **Browser multimedia (trim, crop, metadata):** [references/remotion-multimedia/REFERENCE.md](./references/remotion-multimedia/REFERENCE.md)
- **Studio interactivity & editable timelines:** [references/remotion-interactivity/REFERENCE.md](./references/remotion-interactivity/REFERENCE.md)
- **Studio CLI & Timeline markers:** [references/remotion-studio/REFERENCE.md](./references/remotion-studio/REFERENCE.md) and [markers.md](./references/remotion-studio/markers.md)
- **Captions & transcription:** [references/remotion-captions/REFERENCE.md](./references/remotion-captions/REFERENCE.md)
- **Rendering, transparent video & OpenTimelineIO:** [references/remotion-render/REFERENCE.md](./references/remotion-render/REFERENCE.md)
- **SaaS, `<Player>`, Lambda / Cloud rendering:** [references/remotion-saas/REFERENCE.md](./references/remotion-saas/REFERENCE.md)
- **Docs, Upgrade & Licensing:** [remotion-docs](./references/remotion-docs/REFERENCE.md), [remotion-upgrade](./references/remotion-upgrade/REFERENCE.md), [remotion-license](./references/remotion-license/REFERENCE.md)

## Quick SDK Pairing

Import calibrated Smooth Flow curves and zero-black overscan directly from `@motion-skill/sdk` (`packages/motion-sdk/src/index.mjs`):

```ts
import { curves, computeMinSafeZoom, STYLE_PACKS } from "@motion-skill/sdk";
const zoom = computeMinSafeZoom({ width: 1080, height: 1920, rollDeg: 3.5, yawDeg: 4.0 });
```
```
