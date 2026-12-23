# CLAUDE.md — Motion Skill Suite

See [`AGENTS.md`](./AGENTS.md) for the complete architecture.

## Claude Code Quick Reference
- **Skills:** Discoverable under `skills/motion-{director,craft,kine,remotion,3d-explainer}/SKILL.md` (registered in `.claude-plugin/plugin.json`).
- **Setup:** Run `./install.sh` once, then `.venv/bin/motion doctor --json`.
- **CLIs:** `.venv/bin/motion` (unified suite) and `.venv/bin/kine` (KINE Engine v10.3.1 alias).
- **Tests:**
  - `.venv/bin/python -W default -m unittest discover -s tests -p "test_*.py"`
  - `.venv/bin/python -W default -m unittest discover -s packages/kine-engine/tests -p "test_*.py"`
  - `npm --prefix packages/motion-sdk test`
