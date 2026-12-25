# GEMINI.md — Motion Studio (Gemini CLI & Antigravity)

See [`AGENTS.md`](./AGENTS.md) for full architecture, [`skills/motion-director/references/field-lessons.md`](./skills/motion-director/references/field-lessons.md) for permanent production gotchas, and [`integrations/gemini-web/INSTALL_VIA_PROMPT.md`](./integrations/gemini-web/INSTALL_VIA_PROMPT.md) for Gemini Web prompt installation.

## Gemini Operating Rules
- Load the relevant skill from `skills/motion-*/SKILL.md` before coding any scene or 3D explainer.
- Read existing engine files (`packages/kine-engine/effect.md`, `library/INDEX.json`) before writing DSL or SDK code; never invent FX names.
- All `motion` CLI commands support `--json` and `--dry-run`.
- Verify changes with `scripts/build_index.py --dry-run` and the unit test suites before committing.
