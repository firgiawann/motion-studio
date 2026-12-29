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
- **Z Scale-Sign Anti-Mirror Law (adapted from [heygen-com/hyperframes](https://github.com/heygen-com/hyperframes), Apache-2.0 License):** Preserve scale direction across every Z-axis seam — pair a growing exit (`1.0 -> 1.2`) with a growing entry (`0.75 -> 1.0`, zoom-through) or a shrinking exit (`1.0 -> 0.8`) with a shrinking entry (`1.25 -> 1.0`, inverse zoom-through). Never mirror a receding exit into a grow-from-small entry; verify ledgers statically with `motion audit-seams ledger.json --json`.

## 2. HTML, Canvas 2D, SVG & Remotion Gotchas
- **No Blur Inside Rotating `preserve-3d`:** Avoid CSS `filter: blur` or `backdrop-filter` directly on rotating `preserve-3d` containers (causes Z-fighting/flicker). Keep blur on flat sibling layers.
- **Full Canvas 2D Shadow Reset:** Reset all three properties after drawing shadowed shapes: `ctx.shadowColor = "transparent"; ctx.shadowOffsetX = 0; ctx.shadowOffsetY = 0; ctx.shadowBlur = 0;`.
- **SVG `<clipPath>` Direct Child:** Place `<polygon>` directly inside `<clipPath>` without an intervening `<g>` wrapper so map/radar masks clip properly.
- **Pure Vector SVG Icons:** Never rely on Unicode symbols for iOS/macOS UI icons across devices; render inline SVG paths.
- **Karaoke / Typing Camera Width:** Measure active lyric width via `scrollWidth` with `align-items: flex-start` so zoom-follow cameras keep pace with stretched words.
- **Stage Ground White-Flash Guard (adapted from [heygen-com/hyperframes](https://github.com/heygen-com/hyperframes), Apache-2.0 License):** Always paint `#root` and outer scene shells (`<SeamlessSceneShell />`) with an explicit opaque canvas background (`#000` or `var(--canvas)`, never `"transparent"`) so crossfade or zoom-through opacity dips never flash white.

## 3. KINE Engine Version Parity (`10.3.0` vs `10.3.2`) & FFmpeg Safety
- This monorepo ships **`kine-engine v10.3.2`** in `packages/kine-engine/` (UTF-8 mojibake fix, parented-bubble APCA fix, `cam3d` `fixed=true z<0` background fix, native `~am_bounce`, `~am_cyclic`, `~app_switch`).
- If an external/older workspace still has **`10.3.0`** installed (`python3 -c "import kine; print(kine.__version__)"`), either upgrade via `pip install -e packages/kine-engine` or keep v10.3.0 fallbacks (strict ASCII text, inline `bezier(...)` curves, explicit `pos=(0,0,-400)` background depth).
- **Video Outro / Clip Layers:** When `.kine` does not support a native embedded video layer, handle video outros via a high-res poster with slow zoom-in, or composite the clip via FFmpeg overlay / `motion-remotion`.
- **FFmpeg Concat Safety (`-video_track_timescale 90000`, adapted from [kunchenguid/reav](https://github.com/kunchenguid/reav), MIT License):** When encoding individual chunks/shots destined for `ffmpeg -f concat -c copy`, always pass **`-video_track_timescale 90000`** (plus uniform pixel format/SAR/fps) on every chunk so MP4 timebase mismatches never cause frozen frames, stuttered cuts, or audio drift on concat.
- Always mux final audio via FFmpeg **without `-shortest`** to avoid slicing song endings.

## 4. CPU-Only 3D Prop Fallback (Mode C)
- On CPU-only environments where headless Three.js prop rendering times out, fail fast into transparent RGBA sticker cutouts mounted on a 3D parallax rig (`rotateX/rotateY/rotateZ`).

## 5. Visual Cohesion, Optical Calibration & Resumable Renders
- **Anti-"AI Look" Scrapbook Silhouettes & Motion Layers:** Avoid glossy or cartoonish AI character faces in editorial/scrapbook lyric videos. Unify human subjects into **vintage torn-newspaper halftone ink silhouettes**, and separate animated silhouette layers when the lyric depicts movement (e.g., a girl silhouette physically walking away and shrinking in 3D Z-depth from a stationary boy silhouette).
- **Selective Craft-Table Surfaces:** Keep clean cream graph paper and deep midnight indigo as primary breathing canvases; use warm sunlit wooden study desk + angled green self-healing cutting mat (with minimal stationery) **only on chosen highlight scenes**, never forced onto every scene.
- **Tactile Album-Cover Ephemera:** Incorporate track cover art not only in the spinning-vinyl player card, but also as **serrated vintage postage stamps** (with postmark ink) and **hand-torn halftone newspaper clippings** positioned clear of lyrics.
- **Fast-Tempo Text-Only Font Cycling:** When cycling 4 torn-paper / slab-serif / italic kraft / ransom-note lyric fonts briskly (`~0.28–0.32s` per beat), keep the hero visual steady and free of extra swapping ornaments so rapid text swaps stay punchy and readable.
- **Layered Optical Blur & Dark-Studio Liquid Glass Calibration:** Pair balanced dark-studio ambient lighting (never overexposed) with subtle frosted refraction so UI text stays crisp; apply intentional optical blur layers (stepped DoF, transition rack-focus, radial zoom blur, text blur-in/out) and subtle beat-synced exposure flashes instead of harsh strobe flickers.
- **KINE 90° Roll Overscan & 35mm Post-Pass:** Use `box=(3600,3600)` on world-space 3D backgrounds whenever `cam3d` executes 90° rolls; for `fully-finished` scrapbook renders, apply a subtle 35mm indie-film FFmpeg pass (`eq`, fine grain `noise=alls=6:allf=t+u`, `vignette=PI/4.8`, gentle `afade`).
- **Asset Cache & Resumable Render Law:** Persist generated PNG/RGBA cutout assets in a dedicated `assets/` directory before final encoding so interrupted multi-iteration renders can resume directly from encoding without regenerating assets.
