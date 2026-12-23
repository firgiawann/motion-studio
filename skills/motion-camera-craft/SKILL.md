---
name: motion-camera-craft
description: Reusable KINE and Remotion motion graphics choreography skill covering 3D PoV camera tracking, dynamic variable-tempo pendulum sway, exact zero-black-canvas overscan (computeMinSafeZoom), fast-vs-slow curved J-arc transitions, damped beat-synced camera shake, 180-degree linear-light shutter motion blur, Alight Motion XML forensic grammars, Remotion vs KINE 1080p60 rendering guardrails, and bundled Python/TypeScript helper scripts (camera_curves.py, curves_remotion.ts, mobile_preview_builder.py). Use alongside kine, chunked-3s, or any visual style skill whenever animating camera movement, kinetic typography, transitions, audio outro fades, or mobile HTML previews.
---
# Motion & Camera Craft (3D PoV Tracking, Dynamic Pendulum Sway, Motion Blur & Optical Transitions)

Reusable motion-grammar library and bundled script toolkit distilled from high-craft editorial edits, Alight Motion XML forensic rigs, and Remotion/KINE 1080p60 production pipelines. Pair this skill with `kine`, `chunked-3s`, and any visual style skill (`style-editorial-scrapbook`, `style-whatsapp`, or custom art direction) so camera movement, pacing, shakes, motion blur, and transitions feel tactile and cinema-grade rather than stiff or mechanical.

## When to Use

- Designing or polishing camera movement (`cam3d` dolly, pan, whip, roll, yaw/pitch) in KINE, Remotion, or interactive Canvas previews.
- Adding dynamic variable-tempo PoV pendulum sway, mathematically safe zero-black-border overscan (`computeMinSafeZoom`), or damped beat-synced camera shakes.
- Upgrading abrupt cuts into seamless optical transitions (fast vs. slow curved J-arc camera whips, 180-degree linear-light shutter motion blur, rack-focus blur dissolves, 7-step ink/torn-paper matte wipes, block-displacement glitches, diagonal page-curls, and muffled low-pass audio outro fades).
- Translating Alight Motion XML presets (curves, null rigs, 3D `flip3`/`hollowbox` turns, 4.xml macOS stacks, global `cc` stacks, and 2-cycle loop templates) into Remotion or KINE pipelines.
- Exporting a self-contained mobile-first 60fps HTML preview (`< 4 MB`) for any rendered MP4.

## 1. Core 3D PoV Camera & Background Principles

- **Stationary Tactile Background (Default for Scrapbook & Editorial):** Keep base craft textures (paper, flannel, denim) **completely still** (`fixed=true pos=(0,0,0)` on `#bg*` nodes in KINE `cam3d`) when foreground/midground Polaroids and UI cards move in front of it. Only unlock backgrounds to world-space (`Z=-4`, oversized `3600x2600`) when explicitly building a moving physical desk plane.
- **Pre-Placed Organic Dolly Reveals:** Place surrounding collage items in the 3D scene from frame 0 and start the 3D PoV camera zoomed tight (`pos.z ~ 500-600`, matching initial `roll` on node and track to avoid 1-frame pops). As the camera pulls back (`~silky_out`), surrounding items naturally glide in from the edges.
- **Zero Camera Hard-Stops (Chain Trailing `~cont_drift`):** Never let a camera pan or dolly stop dead `0.3s-1.5s` before a scene ends. Chain a gentle trailing `~cont_drift` (`+12..35` units in `pos.z` or `pos.x`) through the end of the hold.
- **Velocity-Coupled 3D Tilt & Breathing Drift:** During horizontal pans, apply subtle opposite `rotateY` (`-2.5deg` to `-3.8deg` peaking at mid-pan via `sin(u * pi)`). During vertical whips, apply subtle `rotateX` (`+2.8deg` to `+3.6deg`).

## 2. Dynamic Variable-Tempo PoV Pendulum Sway & Zero-Black-Canvas Overscan

Distilled from frame-by-frame forensic analysis of high-craft OS collage edits (`dlls` / `remotion-studio/src/lib/curves.ts`):

- **Never Use High-Frequency Buzz or Uniform Ping-Pong:** Avoid `sin(t * 35+)` jitter or robotic linear ping-pong. Use asymmetric non-linear pendulum curves:
  - Outbound Left -> Right: `swayOutCurve = cubic-bezier(0.56, 0.0, 0.20, 1.0)`
  - Return Right -> Left: `swayReturnCurve = cubic-bezier(0.44, 0.0, 0.16, 1.0)`
  - Dynamic speed morphing: blend toward `swayFastCurve (0.68, 0.0, 0.14, 1.0)` when `speed > 1.0` and toward `swaySlowCurve (0.36, 0.0, 0.28, 1.0)` when `speed < 1.0`.
- **Analytically Integrated Variable Tempo (100% C1-Continuous):** Define piecewise-linear `SWAY_SPEED_KFS` (`0.30x` dreamy slow holds to `2.15x` energetic chorus swings) and **analytically integrate** speed into pendulum phase so tempo shifts smoothly between fast and slow with zero phase jumps.
- **Scene-Aware Sway Presence (`SWAY_PRESENCE_KFS`):** Calm sway during readable, macro, or poetic text beats (`0.05..0.34`), open full expressive sway on visual/chorus beats (`0.80..0.98`), and damp cleanly to `0.0` before the Outro.
- **Alternating Fast vs. Slow Curved J-Arc Transitions:** Rotate camera transition types (`dolly_push`, `orbit_left`, `orbit_right`, `crane_up`, `crane_down`, `z_pullout`) and deliberately alternate pace:
  - **Fast snaps:** `halfDur: 0.18–0.21s`, exit `softExit (0.68, 0.0, 0.42, 1.0)`, landing `fastSettle (0.16, 0.97, 0.18, 1.0)`.
  - **Slow floating glides:** `halfDur: 0.34–0.42s`, exit `slowExit (0.54, 0.0, 0.32, 1.0)`, landing 18-frame exponential `longTailSettle (0.14, 0.92, 0.18, 1.0)`.
- **Exact Analytical Zero-Black-Canvas Overscan (`computeMinSafeZoom`):** Never guess static zoom overscan. Inverse-project all 4 viewport corners `(±W/2, ±H/2)` through `Ry(yaw)·Rx(pitch)·Rz(roll)` + `(tx, ty)` inside perspective `P`, then add `+2.6%` sub-pixel buffer PLUS `(4.5 * dofBlurPx) / min(W, H)` Gaussian edge-feather guard so zero black canvas borders can ever leak on any frame. Both Python (`scripts/camera_curves.py`) and TypeScript (`scripts/curves_remotion.ts`) implementations are bundled below.

## 3. Damped Beat-Synced Camera Shake & Diagonal Lyric Sweeps

- **Punch-In Left-to-Right Sweep:** Start zoomed in close on the first word on the left (`scale ~ 1.5x-2.0x` or `cam3d pos.x ~ -230, pos.z ~ 680`), tilted diagonally (`roll ~ -2.4deg` to `-3.2deg`). Sweep smoothly left-to-right across consecutive words, then pull smoothly back (`>= 0.50s`, avoiding rapid `< 0.25s` snap-back reversals).
- **Critically Damped Beat Impulse:** On each vocal/snare beat `t_beat`, apply a short damped half-sine impulse (`dur ~ 0.30-0.36s`, envelope `sin(dt/dur * pi) * exp(-dt * 5.0)`), alternating diagonal `roll` nudges (`-2.4deg -> +1.8deg -> -1.6deg -> +1.4deg -> -1.1deg -> 0deg`) with gentle `+5..8 px` vertical nudge.

## 4. 180-Degree Linear-Light Shutter Blur, Rack-Focus & Muffled Audio Outro

- **Selective 180-Degree Linear-Light Shutter Blur (KINE):** Invoke KINE's native `render_frame_linear_shutter(graph, t, shutter_angle_deg=180.0, samples=3..5)` during high-velocity camera windows (`|v| > 450 u/s` or `|omega| > 2 deg/s`), retiring to sRGB8 via `_C_LIB.kine_retire_srgb8_dither`, and use single-pass `render_frame_rgb8` on holds.
- **Foreground Z-Depth Lens-Blur Parallax:** Place 1 secondary prop closer to the lens (`Z=+140..+200`) with optical defocus (`blur 4-8px`) moving faster than hero `Z=0` elements.
- **Rack-Focus Blur Snaps & Dissolves:** Keep opacity fades `>= 0.20s` (never `< 0.16s` pops) paired with `~silky_out` scale settle (`0.95 -> 1.0`). On transitions, peak DoF blur at `1.6px–3.4px` across the cut midpoint.
- **Muffled Low-Pass Audio & Dark Credit Fade-Out:** Crossfade the final `2.0s–3.0s` of audio through `lowpass=f=680:poles=2` + `afade=t=out:curve=qsin` (ready-to-call in `scripts/camera_curves.py`).

## 5. Alight Motion XML Forensics & High-Energy OS Collage Grammar

- **3D Card Fan-Out:** `cubicBezier(0.93, 0.0, 0.05, 1.0)` (`~850ms`) on `location`, `opacity`, and `flip3:angle` (`-45deg -> 0deg`), paired with `cubicBezier(0.98, 0.0, 0.0, 1.0)` on `cornerRadius` (`85px -> 51px`).
- **4.xml macOS Tab Stack Shift:** `stackExit (0.56, 0.0, 0.18, 1.0)`, `stackUp1 (0.42, -0.04, 0.20, 1.06)`, `stackUp2 (0.44, 0.0, 0.22, 1.07)` for curved wrist-flick dismiss and elastic card promotion.
- **3D `hollowbox` / Window Turns:** `cubicBezier(0.73..0.88, 0.0, 0.14..0.22, 1.0)` (`760-870ms`) for Y-axis `rotate` (`0deg -> ±60deg`).
- **Exit Warp & Page-Curl:** `cubicBezier(0.57, 0.0, 0.0, 1.0)` (`~1.22s`) on `pagecurl` (`progress 0 -> 2.0`).
- **Pre-Cut Whip / Glitch Ramp:** `cubicBezier(1.0, 0.0, 1.0, 0.0)` (`230-300ms`) into cut; **Post-Cut Flash/Streak Decay:** `cubicBezier(0.0, 0.0, 0.58, 1.0)` (`250ms`).
- **Signature Multi-Stage Transitions (@ 30fps):**
  1. **7-Step Ink / Torn-Paper Matte Wipe (`6-9f`):** `2f` dark ink bleed -> `1f` B/W halftone -> `1f` `#000000` -> `1-3f` torn-paper matte -> `1f` `#808080` -> `1f` `#FFFFFF` -> `1-2f` speedline `streaks` reveal.
  2. **Block-Displacement Datamosh Glitch (`8-9f`):** `4f` escalating UV-shifted slices -> `1f` `#000`/`#FFF` flash -> `4f` reverse settle.
  3. **Curved Diagonal Page-Curl (`6-7f`):** Parabolic bottom-right to top-left `pagecurl` (`radius 0.42-0.90`).
- **2-Cycle Loop + Global 4-Layer `cc` Stack:** Structure `~13s` cycles (`32 beats @ ~147.7 BPM`) with Cycle 2 repeating Scenes 1-8 with higher energy contrast, extending the IG Story filter finale, and cutting cleanly to a serene outro.

## 6. Production Rendering Guardrails (Remotion 4.x vs. KINE v10.3.0)

- **Remotion Native Render Rule (Never Rewrite Completed `.tsx` into `.kine`):** When the user supplies a finished Remotion project and wants an exact 1080p60 render, render directly with Remotion CLI using `--scale=1.5` (scales `720×960` -> `1080×1440` with zero layout shift), `--codec=h264 --crf=16 --gl=swiftshader`.
- **Linux Sandbox Chrome/Node Fix for Remotion 4.x:** If system Node is `< 20.19` or system Chrome/Chromium fails with `net::ERR_BLOCKED_BY_ADMINISTRATOR` on `localhost`, install portable Node 22 under `$HOME/node22` and run `npx remotion browser ensure` so Remotion uses its clean `chrome-headless-shell`.
- **KINE Engine v10.3.0 Verified DSL Gotchas:**
  1. Transparency property is **`opacity=`** (NOT `alpha=`, which is silently ignored).
  2. Track intervals `[t0..t1]` inside `!scene` are **GLOBAL timeline seconds** (`scene.at + local_t`), NOT scene-local.
  3. Every `#entity_id` must be **globally unique (SSA)** across all `!scene` blocks (prefix with `{scene_id}_`).
  4. Avoid raw non-ASCII punctuation (`·`, `›`, `×`, `—`) in KINE text strings if font lacks glyphs; use clean ASCII or verified fonts.
  5. Mux audio cleanly post-render via `ffmpeg -c:v copy -c:a aac -b:a 192k -movflags +faststart`.

## 7. Bundled Reusable Scripts & Tools

Fetch any of these bundled files via `get_skill_resources(name="motion-camera-craft", filenames=[...])` instead of rewriting boilerplate from scratch:

- **`scripts/camera_curves.py`** — Pure Python 3 module & CLI containing:
  - All Smooth Flow, Dynamic Pendulum Sway, Fast/Slow Settle, and 4.xml `stackExit`/`stackUp1`/`stackUp2` cubic-bezier solvers.
  - `eval_dynamic_pendulum(...)` with analytical piecewise-linear speed integration (`integrate_piecewise_linear`).
  - `compute_min_safe_zoom(...)` exact 4-corner inverse-ray overscan guarantee.
  - `make_muffled_outro_audio(src, dst, fade_sec=2.5, cutoff_hz=680)` (CLI: `python3 camera_curves.py muffled-outro in.m4a out.m4a --fade 2.5`).
- **`scripts/curves_remotion.ts`** — Drop-in TypeScript module for Remotion 4.x projects (`computeGlobalCamera`, `computeMinSafeZoom`, `evalDynamicPendulum`, `TRANSITION_CUES`, and all calibrated `Easing.bezier` presets).
- **`scripts/mobile_preview_builder.py`** — CLI tool that converts any rendered MP4 into a self-contained mobile-first 60fps HTML preview (`< 4 MB`, embedded base64 `540×720 @ 60fps` MP4, touch scrubber, `-2s/+2s`, audio/speed controls, and optional JSON scene-chapter jump pills):
  - `python3 mobile_preview_builder.py input.mp4 preview.html --title "My Edit" --subtitle "1080p60 Preview" --scenes scenes.json`
