# Knowledge 05: Opt-In 3D Studio (`motion-3d`)

## Skill: `motion-3d`

```markdown
---
name: motion-3d
description: Collaborative 3D video editing, 3D cutaway explainer, and 3D prop/stage pipeline (replaces motion-3d-explainer, 3d-science-shorts, and explainer3d-reel). Contributes 3D objects (devices, cameras, products, rooms, icons), React Three Fiber / @remotion/three stages, transparent RGBA 3D props for KINE/Remotion, or full 3D science/Zack D Films explainers. Activate when explicitly mentioned, when 3D objects are requested, or after asking the user via opt-in confirmation — never force 3D onto simple 2D edits.
license: MIT
---

# Motion 3D Studio (Opt-In 3D Props, Stages & Cutaway Explainers)

> **Opt-In Collaboration Guard:** Contribute 3D to **any** video edit (UI showcases, lyric reels, promos, product reveals, or science explainers) **when explicitly mentioned or when the user asks for 3D objects/stages**. If a project *could* benefit from 3D (e.g., rotating phone mockup, 3D product hero, 3D room) but the user didn't ask, **ask 1 short confirmation question first** (*"Mau tambahkan elemen 3D nyata atau cukup 2.5D/CSS?"*) — never force 3D uninvited.

## Choose a Mode (`9:16` 1080×1920, `3:4` 1080×1440, or `16:9` 1920×1080)

### Mode A — `$0` Local Offline 3D Explainer / Cutaway
- **With `motion-studio` monorepo:** Author `story.json` (`subject: "model"` with `parts[]` + `camera[]`, or `subject: "blocks"`) and render offline via bundled Three.js 0.188.0 + Chrome SwiftShader:
  ```bash
  motion render3d story.json -o out_frames/ --times 0.0,1.5,3.0 --width 1080 --height 1920
  ```
- **Standalone Fallback (No `assets/studio3d/` or `motion` CLI):** Follow [references/standalone-3d-fallback.md](./references/standalone-3d-fallback.md) using a minimal local Three.js HTML page + Chrome headless (`--use-angle=swiftshader`) OR Blender `bpy` background render.
- **Living Stills + Fact Discipline:** Pair illustrated stills with local OpenCV masked motion + Kokoro TTS/Whisper timing; verify every factual claim with two reliable sources in `sources.md`.

### Mode B — Hybrid Viral 3D Cutaway Reel (Zack D Films Format, ~$2.60/min)
- **8-Beat Structure (180–220 words, 55–65s):** Hook ("If you...") → Do it → Skeptical foil → Visual "But..." setback → Everyday "You see..." cutaway analogy → Fix → Verified "That's why..." fact → Last-line twist.
- **Strict Cost & Security Guardrails:**
  - Always print a cost quote and get user approval **before** any paid API call.
  - Keep `VIDLAB_API_KEY` and `ELEVENLABS_API_KEY` strictly in environment variables (never write keys to files or chat).
  - Crop individual cast references from `cast.png` — **never send the whole cast sheet as a shot reference**.
  - End every image prompt with `no text, no letters, no numbers, no logos`.
- **Local Finishing (`$0`):** 3-frame motion-blur whips on cuts, white captions (`Arimo`, 69% height, `<=26 chars`, 2 lines max), and `$0` procedural music bed + cut whooshes.

### Mode C — Transparent 3D Prop Cutout Generator (For KINE, Remotion & Video Edits)
- Render isolated 3D hero props (tilted iPhone/MacBook, vintage camera, vinyl disc, product box, floating 3D badges, 3D room) as clean **RGBA transparent PNGs or image sequences** (`alpha: true` in Three.js or `film_transparent = True` in Blender) for compositing directly inside `motion-kine` or `motion-remotion`.
- **CPU-Only 3D Plate Fallback (Anti-Hang & Anti-Flat-Vector):** Run a `<5s` headless Chromium/WebGL pre-flight check first. If WebGL/D-Bus hangs on a CPU-only sandbox, **fail fast** — render photorealistic Nano Banana 3 plates (or UV-sphere / mathematical 3D perspective PNG RGBA frame sequences via NumPy/OpenCV/Blender headless) and composite them inside KINE `cam3d` or 3D parallax rigs (`rotateX/Y/Z`). Never settle for flat cartoon vector boxes or static 2D photo zooms on 3D globe/city shots.

### Mode D — Native TypeScript / `@remotion/three` 3D Stage Co-Author (Zero-Python Path)
- When the project runs in **Remotion (`motion-remotion`)**, contribute live 3D directly inside TypeScript using `@remotion/three` (`<ThreeCanvas>`) or `<Stage3DProp />` from `packages/motion-sdk/src/components/Stage3DProp.tsx`:
  - Sync 3D camera orbit, lighting rim, and prop rotation to `useCurrentFrame()` + `splineAt()` / `curves.*` from `@motion-studio/sdk` — zero Python dependency needed.
  - Pair 3D contact/reveal beats with pure-JS procedural Foley SFX from `@motion-studio/sdk/audio`.

## References & QA Handoff
- **Boundary:** Real Three.js/Blender 3D meshes, cutaways, & `@remotion/three` stages belong here (simple 2.5D/CSS card grids stay in `motion-craft`). Hand finished 3D clips/props back to **`motion-director`** for Stage 2 Transition-Peak & Geometry QA.
- Standalone 3D & Transparent Prop Mode: [references/standalone-3d-fallback.md](./references/standalone-3d-fallback.md)
- Local 3D & Living Stills specs: [story_format.md](./references/science-shorts/reference/story_format.md), [procedural.md](./references/science-shorts/reference/procedural.md)
- Viral 3D story beats & ideas: [story.md](./references/explainer-reel/prompts/story.md), [ideas.md](./references/explainer-reel/prompts/ideas.md)
```
