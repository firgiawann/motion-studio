# Motion Studio Plugin Rules (v3.2)

- Follow [`AGENTS.md`](../AGENTS.md): lock `creative_mode` first (`motion-craft` §0) and use **FAST PATH** (`motion-director` §0) by default; reserve `motion-analyze` and heavy QA for reference videos / *"bedah/remake/-Ndetik"*.
- **Engine Triad:** `motion-director` + `motion-craft` + **`motion-kine`** primary (`cam3d`, `151 fx.*`, `shutter=180`, Multi-Null overlap, `!html`); **`motion-remotion`** helper for heavy iOS/Liquid Glass UI (`@motion-studio/sdk` kinematics mandatory — ban vanilla `easeOutCubic` hard-cut HTML); **`motion-3d`** opt-in only; `motion-analyze` for reference teardowns.
- **3-Tier Asset Sourcing & No-Premature-Render:** User assets → Nano Banana 3 (`image-generator`) → relevant public/web photos & clips in `assets/` (ban reference-frame cropping & crude PIL shapes). On `local_interactive`, auto-launch `motion studio` live preview and STOP without rendering full MP4 until asked; on `headless_vm`, render MP4 directly.
- Never overwrite core `library/<category>/` JSON files; never claim QA pass without concrete tool output.
