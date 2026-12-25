# AGENTS.md — Motion Studio (Universal Agent Entrypoint)

This repository is the unified **Motion Studio** (*Motion Graphics & 3D Explainer Skill Suite*) built as a layered monorepo:

- `skills/` — 5 lean, self-contained Agent Skills (`motion-director`, `motion-craft`, `motion-kine`, `motion-remotion`, `motion-3d-explainer`).
- `packages/kine-engine/` — KINE Engine v10.3.2 (CPU-SIMD C99/OpenMP + NumPy fallback, `.kine` DSL, Python/TS/JS SDK, 151 `fx.*`).
- `packages/motion-studio/` — Unified `motion` CLI (`doctor`, `plan`, `library`, `learn`, `overscan`, `sound`, `audit-geo`, `eval-video`, `preview`, `render3d`, `export`).
- `packages/motion-sdk/` — Zero-dependency `@motion-studio/sdk` v1.2.0 (TypeScript/ESM + pure-JS `./audio` + 5 Remotion `.tsx` components).
- `bin/motion-studio.mjs` — Zero-dependency `npx github:firgiawann/motion-studio` interactive installer & doctor.
- `library/` — 120 universal cross-engine JSON presets (12 style packs) + quality-gated recursive `library/learned/` vault.
- `assets/` — Offline core assets (<10 MB): static OFL/Apache fonts, Three.js 0.188.0, `studio3d/`, 16 `.cube` LUTs.
- `integrations/gemini-web/` — Prompt-based Gemini Web installer + optional 5-file Gem knowledge pack.

## Mandatory Operating Rules

1. Run `motion doctor --json` (or `node bin/motion-studio.mjs doctor --json`) before rendering to verify local tools (`ffmpeg`, `chrome`, `libkine_simd.so`, `kine v10.3.2`).
2. Follow `motion-director`: Brief Intake → Engine Decision Matrix (co-load `motion-craft`) → **Stage 0 Audio/Vocal Map** → Build (Edit-in-Place for existing projects) → **Dual-Mode QA** (Fast Polish 16-frame + Transition-Peak `t_cut ± 0.15s` OR Strict `-Ndetik` 10-frame) & **7-item Core Visual QA Gate** → optional `motion learn`.
3. Never overwrite core `library/<category>/` files when learning; ingest via `motion learn` into `library/learned/` or log standalone production gotchas in `skills/motion-director/references/field-lessons.md`.
4. Keep API keys (`VIDLAB_API_KEY`, `ELEVENLABS_API_KEY`) strictly in environment variables.
5. Never run destructive pushes or skip failing tests.
