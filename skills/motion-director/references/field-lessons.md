# Field Lessons Log (`motion-studio` Production Gotchas)

Permanent, git-tracked log of battle-tested production rules discovered during real editing sessions. Use this whenever running in standalone chat environments without the `motion learn` CLI so every lesson travels automatically with the repository.

---

## 1. Workflow & Reference Dissection
- **Edit-in-Place Law:** When the user supplies an existing project (`.zip`, Remotion repo, or Python script), modify directly inside the original codebase — never rebuild from scratch (preserves original fonts, 3D PoV feel, and prevents unsolicited extra UI chrome such as Dynamic Islands).
- **Slow-Mo Dissection (`0.5× / 0.25×`):** Inspect fast-tempo references in slow motion to catch micro-transitions missed at 1× speed (corner page curls, PiP match-cuts, per-card `rotateX/rotateY` axes, macro Share Sheet zooms, folder lip tab-stack cascades).
- **Seamless TikTok/Reels Loop:** Route the final scene back into the opening card via Recent Apps → POV blur-zoom with a `~0.35s` audio/visual fade breath before wrapping to `0.00s`.
- **Single-Platform Narrative Lock:** Never mix messaging/notification platforms within one story (e.g. WhatsApp banner opening an iMessage thread).
- **Look-Frame Gate (adapted from [kunchenguid/reav](https://github.com/kunchenguid/reav), MIT License):** Before rendering a full multi-scene animation, render **1 representative hero frame** beside the matching reference frame and inspect via `view_file` to lock colour, typography scale, contrast, and surface finish first — eliminates costly full-render visual rewrites.
- **Clean Lock Screen & 3×3 Gallery Composition:** Do not float face cutouts in front of the Lock Screen glass clock (keep portrait backdrop, glass clock, and PiP card clean). For 3×3 grids, use in-place staggered scale-in followed by top-row horizontal + right-column vertical slide.

## 2. HTML, Canvas 2D, SVG & Remotion Gotchas
- **No Blur Inside Rotating `preserve-3d`:** Avoid CSS `filter: blur` or `backdrop-filter` directly on rotating `preserve-3d` containers (causes Z-fighting/flicker). Keep blur on flat sibling layers.
- **Full Canvas 2D Shadow Reset:** Reset all three properties after drawing shadowed shapes: `ctx.shadowColor = "transparent"; ctx.shadowOffsetX = 0; ctx.shadowOffsetY = 0; ctx.shadowBlur = 0;`.
- **SVG `<clipPath>` Direct Child:** Place `<polygon>` directly inside `<clipPath>` without an intervening `<g>` wrapper so map/radar masks clip properly.
- **Pure Vector SVG Icons:** Never rely on Unicode symbols for iOS/macOS UI icons across devices; render inline SVG paths.
- **Karaoke / Typing Camera Width:** Measure active lyric width via `scrollWidth` with `align-items: flex-start` so zoom-follow cameras keep pace with stretched words.

## 3. KINE Engine Version Parity (`10.3.0` vs `10.3.2`) & FFmpeg Safety
- This monorepo ships **`kine-engine v10.3.2`** in `packages/kine-engine/` (UTF-8 mojibake fix, parented-bubble APCA fix, `cam3d` `fixed=true z<0` background fix, native `~am_bounce`, `~am_cyclic`, `~app_switch`).
- If an external/older workspace still has **`10.3.0`** installed (`python3 -c "import kine; print(kine.__version__)"`), either upgrade via `pip install -e packages/kine-engine` or keep v10.3.0 fallbacks (strict ASCII text, inline `bezier(...)` curves, explicit `pos=(0,0,-400)` background depth).
- **Video Outro / Clip Layers:** When `.kine` does not support a native embedded video layer, handle video outros via a high-res poster with slow zoom-in, or composite the clip via FFmpeg overlay / `motion-remotion`.
- **FFmpeg Concat Safety (`-video_track_timescale 90000`, adapted from [kunchenguid/reav](https://github.com/kunchenguid/reav), MIT License):** When encoding individual chunks/shots destined for `ffmpeg -f concat -c copy`, always pass **`-video_track_timescale 90000`** (plus uniform pixel format/SAR/fps) on every chunk so MP4 timebase mismatches never cause frozen frames, stuttered cuts, or audio drift on concat.
- Always mux final audio via FFmpeg **without `-shortest`** to avoid slicing song endings.

## 4. CPU-Only 3D Prop Fallback (Mode C)
- On CPU-only environments where headless Three.js prop rendering times out, fail fast into transparent RGBA sticker cutouts mounted on a 3D parallax rig (`rotateX/rotateY/rotateZ`).
