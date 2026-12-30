# CLAUDE.md — Motion Studio v3.2

See [`AGENTS.md`](./AGENTS.md) for operating rules (Creative Modes, Engine Triad, FAST PATH default, 3-Tier Asset Sourcing Law, No-Premature-Render Law, STRICT PATH for references, Edit-in-Place, and Honesty Gate).

## Claude Code Quick Reference
- **Engine Triad:** `motion-director` + `motion-craft` + `motion-kine` primary (`cam3d`, `151 fx.*`, `shutter=180`, Multi-Null overlap, `!html`); `motion-remotion` helper for heavy iOS/Liquid Glass UI (`@motion-studio/sdk` kinematics mandatory — ban vanilla `easeOutCubic` hard-cut HTML); `motion-3d` opt-in only.
- **Asset & Delivery Laws:** Assets = (1) User → (2) Nano Banana 3 (`image-generator`) → (3) Web photos/clips into `assets/` (ban ref-frame cropping & crude PIL shapes). On `local_interactive`, auto-launch `motion studio` preview and STOP (no premature MP4 render until asked); on `headless_vm`, render MP4 directly.
- **Skills (6):** `skills/motion-{director,analyze,craft,kine,remotion,3d}/SKILL.md` (`.claude-plugin/plugin.json`).
- **CLIs:** `motion` (`packages/motion-studio`), `kine` (KINE v10.3.2, `packages/kine-engine`), and `node bin/motion-studio.mjs` (`init`, `studio`, `doctor`, `install`).
- **Tests:**
  - `PYTHONPATH=packages/kine-engine:packages/motion-studio python -m unittest discover -s tests -p "test_*.py"`
  - `npm run test:sdk && npm run test:cli`
