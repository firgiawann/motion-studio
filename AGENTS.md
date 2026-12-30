# AGENTS.md — Motion Studio v3.2 (Universal Agent Entrypoint)

Layered monorepo for motion graphics, reference teardown, and opt-in 3D (`skills/`, `packages/kine-engine/`, `packages/motion-studio/`, `packages/motion-sdk/`, `library/`, `assets/`).

## Mandatory Operating Rules

1. **Lock `creative_mode` first** (`music-amv` | `editorial-story` | `product-explainer` | `clipper-captions` [opt-in ONLY] — `skills/motion-craft/SKILL.md` §0). Never inject SaaS/clipper rules (`rot=0°`, WCAG pills, `<OversizedCursor />`, Foley clicks, caption boxes) into `music-amv`.
2. **Engine Triad:** `motion-director` + `motion-craft` + **`motion-kine`** is primary (`cam3d`, `151 fx.*`, `shutter=180`, Multi-Null overlap, `!html` UI cards). Use **`motion-remotion`** as helper for heavy iOS/Liquid Glass UI (**must use `@motion-studio/sdk` kinematics** — ban vanilla `easeOutCubic` hard-cut HTML). **`motion-3d`** is opt-in only.
3. **Default = FAST PATH** (`skills/motion-director/SKILL.md` §0): for normal prompts, AMVs, and `<20s` edits, read only `motion-director` + 1 mode ref + engine skill, ask max 1 question if fatal info is missing, skip `doctor`/`plan`/`audit-*`/`learn`, build first, verify with 1 compact contact sheet (`<=12` frames incl. `t_cut ± 0.15s`) + `ffprobe`.
4. **3-Tier Asset Sourcing Law:** (1) User assets → (2) **Nano Banana 3** (`image-generator`, when available e.g. Gemini/Antigravity) → (3) Relevant public/web photos & clips downloaded into `assets/`. **HARD BAN** on cropping raw reference-video frames as final remake artwork or shipping crude PIL geometric shapes.
5. **No-Premature-Render Law:**
   - **`local_interactive` (Desktop/IDE):** build + quick Look-Frame check → auto-launch `motion studio` live localhost preview → **STOP; do NOT render full MP4 until user asks** (top-bar **Export MP4** gives 0-token local export).
   - **`headless_vm` (Gemini Web / Task):** render MP4 directly unless user asks for preview/teardown first.
6. **STRICT PATH (opt-in / reference only):** run full teardown (`motion-analyze`), `motion window`, Look-Frame Gate, `eval-video --finish --pairs-out`, and paid-3D quotes only for reference videos, *"bedah/remake/-Ndetik"*, or paid 3D.
7. **Hard Guards:**
   - **Edit-in-Place:** modify existing user projects directly; never rebuild from scratch.
   - **Honesty Gate:** never claim "QA passed" without concrete tool output.
   - **Audio Parity:** verify A/V parity via `ffprobe` (`<= 1 frame` delta); never blindly truncate with `ffmpeg -shortest`.
   - **Security & Git:** keep API keys (`VIDLAB_API_KEY`, `ELEVENLABS_API_KEY`) in env vars only; never overwrite core `library/<category>/` files; never run destructive pushes or skip failing tests.
