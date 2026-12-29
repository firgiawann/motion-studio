# GEMINI.md — Motion Studio v3.0 (Gemini CLI & Antigravity)

See [`AGENTS.md`](./AGENTS.md) for full architecture, [`skills/motion-director/references/field-lessons.md`](./skills/motion-director/references/field-lessons.md) for permanent production gotchas, and [`integrations/gemini-web/INSTALL_VIA_PROMPT.md`](./integrations/gemini-web/INSTALL_VIA_PROMPT.md) for Gemini Web prompt installation.

## Gemini Operating Rules
- Load the relevant skill from `skills/motion-{director,analyze,craft,kine,remotion,3d}/SKILL.md` before dissecting references or coding any scene/3D stage.
- Use `motion-analyze` (`motion window`, Look-Frame Gate, `motion eval-video --finish --pairs-out`, optional `motion animatic`) for reference video teardowns before building.
- Read existing engine files (`packages/kine-engine/effect.md`, `library/INDEX.json`) before writing DSL or SDK code; never invent FX names.
- All `motion` CLI commands (`doctor`, `plan`, `window`, `animatic`, `eval-video`, `audit-geo`, `preview`, `sound`, `render3d`, `learn`, `export`) support `--json` and `--dry-run`.
- Verify changes with `scripts/build_index.py --dry-run` and the unit test suites before committing.
