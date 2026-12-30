# GEMINI.md — Motion Studio v3.2 (Gemini CLI & Antigravity)

See [`AGENTS.md`](./AGENTS.md) for operating rules (Creative Modes, Engine Triad, FAST PATH default, 3-Tier Asset Sourcing Law, No-Premature-Render Law, STRICT PATH for references, Edit-in-Place, and Honesty Gate) and [`integrations/gemini-web/INSTALL_VIA_PROMPT.md`](./integrations/gemini-web/INSTALL_VIA_PROMPT.md) for Gemini Web.

## Gemini Quick Reference
- Lock `creative_mode` (`skills/motion-craft/SKILL.md` §0) and default to **FAST PATH** (`skills/motion-director/SKILL.md` §0) before loading extra references.
- **Engine Triad:** Default to `motion-kine` (`cam3d`, `151 fx.*`, `shutter=180`, Multi-Null overlap, `!html`); use `motion-remotion` only as helper for heavy iOS/Liquid Glass UI (**must use `@motion-studio/sdk`** — ban vanilla `easeOutCubic` HTML); `motion-3d` opt-in only.
- **3-Tier Assets & Delivery:** User assets → Nano Banana 3 (`image-generator` when available) → relevant web photos/clips in `assets/` (hard ban on cropping reference video frames or crude PIL shapes). On `local_interactive` (Desktop/IDE), auto-launch `motion studio` preview and **do NOT render full MP4 until asked**; on `headless_vm` (Gemini Web), render MP4 directly.
- Load `motion-analyze` only when a reference video is given or the user asks to *"bedah/remake/-Ndetik"*.
- Check `packages/kine-engine/effect.md` before using exotic KINE `fx.*`; never invent FX names.
- Verify repo changes with `scripts/build_index.py --dry-run` and the unit test suites before committing.
