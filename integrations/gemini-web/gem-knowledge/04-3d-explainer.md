# Knowledge 04: Dual-Mode 3D Explainer

## Skill: `motion-3d-explainer`

```markdown
---
name: motion-3d-explainer
description: Specialized 3D cutaway explainer and 3D prop asset pipeline (replaces 3d-science-shorts and explainer3d-reel). Activate ONLY for 3D science explainers, "what happens if" Zack D Films style 3D cutaway stories, or generating transparent RGBA 3D props (camera, phone, room) for KINE/Remotion — do NOT activate for ordinary 2D lyric or UI motion graphics. Supports 9:16 and 3:4, $0 local Three.js/Blender fallback, and hybrid cloud VidLab/ElevenLabs.
license: MIT
---

# Motion 3D Explainer (3D Cutaway Stories & Transparent 3D Prop Pipeline)

> **Scope Guard:** Use this skill **only** for 3D cutaway explainers, science/engineering shorts, Zack D Films style stories, or rendering standalone transparent 3D props for `motion-kine`/`motion-remotion`. Do not load it for ordinary 2D lyric/UI edits.

## Choose a Mode First (`9:16` 1080×1920 or `3:4` 1080×1440)

### Mode A — `$0` Local Offline 3D Explainer
- **With `motion-studio` monorepo:** Author `story.json` (`subject: "model"` with `parts[]` + `camera[]`, or `subject: "blocks"`) and render offline via bundled Three.js 0.188.0 + Chrome SwiftShader:
  ```bash
  motion render3d story.json -o out_frames/ --times 0.0,1.5,3.0 --width 1080 --height 1920
  ```
- **Standalone Fallback (No `assets/studio3d/` or `motion` CLI):** Follow [references/standalone-3d-fallback.md](./references/standalone-3d-fallback.md) using a minimal local Three.js HTML page + `python3 -m http.server` + Chrome headless (`--use-angle=swiftshader`) OR Blender `bpy` background render.
- **Living Stills + Fact Discipline:** Pair illustrated stills with local OpenCV masked motion + Kokoro TTS/Whisper timing; verify every factual claim with two reliable sources in `sources.md`.

### Mode B — Hybrid Viral 3D Cutaway Reel (Zack D Films Format, ~$2.60/min)
- **8-Beat Structure (180–220 words, 55–65s):** Hook ("If you...") → Do it → Skeptical foil → Visual "But..." setback → Everyday "You see..." cutaway analogy → Fix → Verified "That's why..." fact → Last-line twist.
- **Strict Cost & Security Guardrails:**
  - Always print a cost quote and get user approval **before** any paid API call.
  - Keep `VIDLAB_API_KEY` and `ELEVENLABS_API_KEY` strictly in environment variables (never write keys to files or chat).
  - Crop individual cast references from `cast.png` — **never send the whole cast sheet as a shot reference**.
  - End every image prompt with `no text, no letters, no numbers, no logos`.
- **Local Finishing (`$0`):** 3-frame motion-blur whips on cuts, white captions (`Arimo`, 69% height, `<=26 chars`, 2 lines max, no trailing weak words), and `$0` procedural music bed + cut whooshes.

### Mode C — Transparent 3D Prop Cutout Generator (Cross-Engine Asset Mode)
- Render isolated 3D objects (vintage camera, tilted phone frame, 3D cutaway box/room) as clean **RGBA transparent PNGs** (`alpha: true` in Three.js or `film_transparent = True` in Blender) for compositing directly inside `motion-kine` or `motion-remotion`. See [references/standalone-3d-fallback.md](./references/standalone-3d-fallback.md).
- **CPU Fast-Path Fallback:** If headless Three.js prop rendering times out on a CPU-only machine, **fail fast** instead of looping retries — switch to pre-generated transparent RGBA sticker cutouts (e.g., painterly/3D mosaic PNGs) mounted on a 3D parallax rig (`rotateX/rotateY/rotateZ` + subtle shadow shift).

## References
- Standalone 3D & Transparent Prop Mode: [references/standalone-3d-fallback.md](./references/standalone-3d-fallback.md)
- Local 3D & Living Stills specs: [story_format.md](./references/science-shorts/reference/story_format.md), [procedural.md](./references/science-shorts/reference/procedural.md)
- Viral 3D story beats & ideas: [story.md](./references/explainer-reel/prompts/story.md), [ideas.md](./references/explainer-reel/prompts/ideas.md)
```
