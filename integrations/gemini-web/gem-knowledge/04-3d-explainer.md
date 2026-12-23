# Knowledge 04: Dual-Mode 3D Explainer

## Skill: `motion-3d-explainer`

```markdown
---
name: motion-3d-explainer
description: Unified dual-mode 9:16 3D explainer pipeline (replaces 3d-science-shorts and explainer3d-reel). Supports Mode A ($0 local offline Three.js Studio3D in assets/studio3d + OpenCV Living Stills + Kokoro TTS) and Mode B (Zack D Films style hybrid cloud VidLab gpt-image-2 / Seedance + ElevenLabs word timings + local FFmpeg whip-cuts, captions & $0 procedural sound mix with upfront cost quote).
license: MIT
---

# Motion 3D Explainer (Dual-Mode $0 Local Studio3D & Hybrid Viral 3D Reel)

Build 1080×1920 vertical 3D cutaway science shorts and "what happens if..." viral story reels.

## Choose a Mode First

### Mode A — `$0` Local Offline Pipeline (`assets/studio3d/` + `motion render3d`)
- **Procedural 3D Cutaways:** Author a `story.json` (`subject: "model"` with `parts[]` + `camera[]` keyframes, or `subject: "blocks"`) and render offline via bundled Three.js 0.188.0 + headless Chrome SwiftShader:
  ```bash
  motion render3d story.json -o out_frames/ --times 0.0,1.5,3.0 --width 1080 --height 1920
  ```
- **Living Stills + Local Voice:** Pair illustrated 9:16 PNG stills with local OpenCV masked motion and Kokoro TTS / Whisper word timing (zero paid APIs required).
- **Fact Discipline:** Record two reliable sources per factual claim in `sources.md`; label schematic views and compressed time honestly.

### Mode B — Hybrid Viral 3D Cutaway Reel (Zack D Films Format, ~$2.60/min)
- **Beat Structure (180–220 words, 55–65s):** Hook ("If you...") → Do it → Skeptical foil → Visual "But..." setback → Everyday "You see..." cutaway analogy → Fix → Verified "That's why..." fact → Last-line twist.
- **Strict Cost & Security Guardrails:**
  - **Always print a cost quote and get user approval BEFORE any paid API call.**
  - Read `VIDLAB_API_KEY` and `ELEVENLABS_API_KEY` **strictly from environment variables** — never write keys into project files, logs, or chat.
  - Crop individual cast references from `cast.png` — **never pass the full cast sheet as a shot reference**.
  - End every image prompt with `no text, no letters, no numbers, no logos`.
- **Local Finishing ($0):** 3-frame motion-blur camera whips on cuts, word-timed white captions (`assets/fonts/Arimo-Regular.ttf`, 69% height, `<= 26 chars`, 2 lines max, zero weak trailing words), and $0 procedural music bed + cut whooshes (`motion sound bed|whoosh`).

## References

- Local 3D & Living Stills guides: [references/science-shorts/reference/story_format.md](./references/science-shorts/reference/story_format.md) and [procedural.md](./references/science-shorts/reference/procedural.md)
- Viral 3D story beats & ideas: [references/explainer-reel/prompts/story.md](./references/explainer-reel/prompts/story.md) and [ideas.md](./references/explainer-reel/prompts/ideas.md)
- 3D cutaway presets: `library/3d/catalog.json` (`motion library --category 3d --json`)
```
