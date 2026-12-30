# AGENTS.md — Motion Studio v3.3 (Universal Agent Entrypoint)

Layered monorepo for motion graphics, reference teardown, and opt-in 3D (`skills/`, `packages/kine-engine/`, `packages/motion-studio/`, `packages/motion-sdk/`, `library/`, `assets/`).

## Mandatory Operating Rules

1. **Lock `creative_mode` first** (`music-amv` | `editorial-story` | `product-explainer` | `clipper-captions` [opt-in ONLY] — `skills/motion-craft/SKILL.md` §0). Never inject SaaS/clipper rules (`rot=0°`, WCAG pills, `<OversizedCursor />`, Foley clicks, caption boxes) into `music-amv`.
2. **Engine Triad:** `motion-director` + `motion-craft` + **`motion-kine`** primary (`cam3d`, `151 fx.*`, `shutter=180`, Multi-Null, `!html`). **`motion-remotion`** helper for heavy iOS/Liquid Glass UI (requires **`@motion-studio/sdk`** kinematics; ban vanilla `easeOutCubic` HTML). **`motion-3d`** opt-in only.
3. **Default = FAST PATH** (`skills/motion-director/SKILL.md` §0): normal/AMV/`<20s` edits read `motion-director` + 1 mode ref + engine skill, ask <=1 fatal question, skip `doctor`/`plan`/`audit-*`/`learn`, build first, verify with 1 compact contact sheet (`<=12` frames incl. `t_cut ± 0.15s`) + `ffprobe`.
4. **3-Tier Assets:** (1) User → (2) **Nano Banana 3** (`image-generator`) → (3) Relevant web photos/clips in `assets/`. **HARD BAN** on cropping raw reference frames or crude PIL shapes.
5. **Delivery Mode:**
   - **`local_interactive` (Desktop/IDE):** build + Look-Frame → auto-launch `motion studio` localhost preview → **STOP; no full MP4 until asked** (top-bar **Export MP4** = 0-token export).
   - **`headless_vm` (Gemini Web/Canvas):** never start localhost; on `>12s` edits deliver interactive offline HTML Canvas preview first (`timeline.json`), export MP4 on request (direct MP4 for short/explicit requests).
6. **STRICT PATH & Pre-Flight:** `<5s` Chromium pre-flight before Remotion/CDP (fail-fast to KINE `cam3d` + RGBA UI Sprites or PyCairo if D-Bus hangs). Long remakes (`>12s`): pass 1 Pilot Gate (`Blok 1` or 6-pair `REF | MADE` + 3-Point Human-Eye Check) — never flat 2D PIL bypass or 10+ 3s block stall.
7. **Hard Guards:** **Edit-in-Place** (never rebuild existing projects); **Honesty Gate** (no unverified QA claims); **Audio Parity** (`ffprobe <= 1f`, `-c:a copy` for reference AAC/MP4, never `-shortest`); env-var API keys only; never overwrite core `library/`.
