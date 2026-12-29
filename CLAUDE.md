# CLAUDE.md — Motion Studio v3.0

See [`AGENTS.md`](./AGENTS.md) for the complete architecture.

## Claude Code Quick Reference
- **Skills (6):** Discoverable under `skills/motion-{director,analyze,craft,kine,remotion,3d}/SKILL.md` (registered in `.claude-plugin/plugin.json`).
- **Setup:** Run `./install.sh` once, then `.venv/bin/motion doctor --json`.
- **CLIs:** `.venv/bin/motion` (`doctor`, `plan`, `window`, `animatic`, `eval-video --finish --pairs-out`, `audit-geo`, `preview`, `sound`, `render3d`, `learn`, `export`) and `.venv/bin/kine` (KINE Engine v10.3.2 alias).
- **Tests:**
  - `.venv/bin/python -W default -m unittest discover -s tests -p "test_*.py"`
  - `.venv/bin/python -W default -m unittest discover -s packages/kine-engine/tests -p "test_*.py"`
  - `npm --prefix packages/motion-sdk test && npm run test:cli`
