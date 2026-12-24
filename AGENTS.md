# AGENTS.md — Motion Skill Suite (Universal Agent Entrypoint)

This repository is a unified **Motion Graphics & 3D Explainer Skill Suite** built as a layered monorepo:

- `skills/` — 5 lean Agent Skills (`motion-director`, `motion-craft`, `motion-kine`, `motion-remotion`, `motion-3d-explainer`).
- `packages/kine-engine/` — KINE Engine v10.3.2 (CPU-SIMD C99/OpenMP + NumPy fallback, `.kine` DSL, Python/TS/JS SDK, 151 `fx.*`).
- `packages/motion-studio/` — Unified `motion` CLI (`doctor`, `plan`, `library`, `learn`, `overscan`, `sound`, `render3d`, `export`).
- `packages/motion-sdk/` — Zero-dependency `@motion-studio/sdk` (TypeScript/ESM) for Remotion & Three.js.
- `library/` — 105+ universal cross-engine JSON presets + quality-gated recursive `library/learned/` vault.
- `assets/` — Offline core assets (<10 MB): static OFL/Apache fonts, Three.js 0.188.0, `studio3d/`, 16 `.cube` LUTs.
- `integrations/gemini-web/` — Prompt-based Gemini Web installer + optional 5-file Gem knowledge pack.

## Mandatory Operating Rules

1. Run `motion doctor --json` before rendering to verify local tools (`ffmpeg`, `chrome`, `libkine_simd.so`).
2. Follow the 4-stage loop: `motion plan` (`-Ndetik` blocks) → Build 1 block at a time → 10-point pixel audit → `motion learn`.
3. Never overwrite core `library/<category>/` files when learning; always ingest via `motion learn` into `library/learned/`.
4. Keep API keys (`VIDLAB_API_KEY`, `ELEVENLABS_API_KEY`) strictly in environment variables.
5. Never run destructive pushes or skip failing tests.
