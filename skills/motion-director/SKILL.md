---
name: motion-director
description: Unified motion graphics orchestration and adaptive chunked workflow (replaces chunked-3s). Plans and directs -Ndetik blocks (-1detik, -2detik, -3detik, default 3s) with 10-frame micro-iterations at 30fps, Zero-Laziness Law, optical flow audits, cam3d Z-depth checks, 10-point pixel QA, and recursive learning into library/learned/ via motion plan, motion audit, and motion learn.
license: MIT
---

# Motion Director (Adaptive `-Ndetik` Orchestration & Recursive Loop)

Master workflow skill that orchestrates `motion-craft`, `motion-kine`, `motion-remotion`, and `motion-3d-explainer` across a disciplined **4-stage recursive loop**.

## 4-Stage Workflow

1. **Plan (`motion plan`)**
   - Split total duration into half-open disjoint `-Ndetik` blocks (default `3.0s`, e.g. `-1detik`, `-2detik`, `-3detik`) at full `30 fps` (or `60 fps`).
   - Run: `motion plan --dur 12 --block 3 --style editorial-scrapbook --json`
   - Never lower analysis FPS (never 10 fps or 5 fps) and never cram 30 frames into 1 contact sheet (strict hard cap: **10 frames per PNG**).
   - Pick the engine first: `motion-kine` (CPU-SIMD `.kine`/Python/TS), `motion-remotion` (React/TS video), or `motion-3d-explainer` (Three.js Studio3D / hybrid cutaway).

2. **Build (1 Block per Iteration)**
   - Work strictly **one `-Ndetik` block at a time** following the 6 Golden Laws of Human-Eye Kinematics (full protocol in [references/chunked-protocol.md](./references/chunked-protocol.md)).
   - Never skip blocks, never write `"same as previous block"`, and never check multiple blocks `[x]` in bulk before pixel inspection.
   - Maintain carry-over camera state (`pos`, `zoom`, `rot`, active `overhang=`) cleanly into block `k + 1`.

3. **Audit (10-Point Pixel Verification)**
   - Preview each block with `--pre-roll 0.5s` (`kine preview-render` or Remotion Studio) and visually inspect 100% of 10-frame strips before advancing:
     1. Natural curve duration (`#cam >= 0.8s–1.7s`, Smooth Flow default).
     2. Multi-Null Overlap (`35%–85%`, zero dead-gaps).
     3. Horizon Lock (`rot = 0°` on readable text/UI/logo holds).
     4. Trail-to-Camera Coupling (trail leads center by `10%–20%`).
     5. Modular native UI + Triad 3D (perspective + volume + shadow; no static PNG pop-ups).
     6. Native `tracking` / `Text Transform` typography (zero hardcoded per-letter `pos.x`, never `opacity`-only headlines).
     7. Clean Space First 5-Layer Optics (no flat unblurred circle auras).
     8. Zero accidental blank white/black frames.
     9. Exact frame-count & audio parity (`ffprobe`, tolerance `<= 1 frame`; never silent `ffmpeg -shortest`).
     10. Real pixel inspection completed.

4. **Learn (`motion learn`)**
   - After an edit or when dissecting an Alight Motion XML / reference video, distill reusable curves, null rigs, or style patterns into the quality-gated vault (`library/learned/`):
     - `motion learn am-xml project.xml --source "..." --license MIT`
     - `motion learn list --stage candidate`
     - `motion learn promote <entry_id>` (`candidate` → `learned` → `promoted`; never overwrites core `library/`).

## Reference

- Full `-Ndetik` Zero-Laziness & `NOTE.TXT` template: [references/chunked-protocol.md](./references/chunked-protocol.md)
- Universal preset catalog: `library/INDEX.json` (`motion library --json`)
