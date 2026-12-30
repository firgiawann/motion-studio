# Motion Studio Web Preview Shell Contract

Standardized, self-contained **Dark Studio Glass** HTML preview shell for reviewing rendered motion graphics (`MP4`) and interactive browser previews. All agents generating HTML video previews **must** follow this contract (or invoke `motion preview`) so every deliverable shares the same distraction-free studio chrome.

---

## 1. Non-Negotiable Rules

1. **Zero Badge Inside Video Canvas:**
   - The `.video-stage` container must contain **only** `<video>` (or the clean render canvas) with **zero** overlay badges, watermarks, floating HUDs, timecodes, or native browser `controls` drawn inside the video frame.
   - All metadata (resolution, aspect ratio, FPS) and playback controls live strictly **outside** the video stage.
2. **Responsive Aspect-Ratio Lock (Zero Cropping):**
   - Must support `9:16`, `3:4`, `1:1`, and `16:9` without cropping or distortion.
   - Use `aspect-ratio: <W> / <H>`, `max-height: 70vh`, `width: 100%`, `height: auto`, and `object-fit: contain` on `<video>`.
   - Scale `.shell` max-width by orientation:
     - Landscape (`ratio >= 1.2`, e.g. `16:9`): `920px`
     - Square (`0.85 <= ratio < 1.2`, e.g. `1:1`): `600px`
     - Portrait (`0.65 <= ratio < 0.85`, e.g. `3:4`): `520px`
     - Vertical (`ratio < 0.65`, e.g. `9:16`): `440px`
3. **100% Self-Contained Offline Output:**
   - Zero external CDN fonts, scripts, or icon libraries.
   - Pure inline SVG icons (never Unicode glyphs for transport icons).
   - Embedded base64 MP4 (`data:video/mp4;base64,...`) with `+faststart` and `yuv420p` for instant scrubbing on desktop and mobile.

---

## 2. External Studio Toolbar Contract

Placed directly below `.video-stage` inside `.studio-toolbar` (Dark Studio Glass surface: `rgba(17, 21, 31, 0.78)`, `backdrop-filter: blur(18px)`, `1px solid rgba(255, 255, 255, 0.09)`):

| Control | Requirement | Shortcut / Behavior |
|---|---|---|
| **Timeline Scrubber** | Custom `<input type="range" id="scrubber">` with live progress fill (`--pct`) | Smooth `requestAnimationFrame` sync while playing; instant seek on `input` |
| **Play / Pause** | Primary button (`#btn-play`) with inline SVG play/pause toggle | `Space` key or click on `<video>` |
| **Frame Steppers** | `-1f` (`#btn-prev-frame`) and `+1f` (`#btn-next-frame`) | `ArrowLeft` / `ArrowRight`; pauses playback and seeks `±(1 / FPS)` |
| **Live Timecode** | Monospace `tabular-nums` (`#timecode`) formatted `MM:SS.cc / MM:SS.cc` | Example: `00:01.20 / 00:09.00` |
| **Frame Counter** | Monospace `tabular-nums` (`#frame-counter`) using probed `FPS` | Example: `f=36 / 270` |
| **Speed Toggle** | Segmented group (`.speed-btn`) with `0.25x`, `0.5x`, `1x` | Updates `video.playbackRate` and active pill state |
| **Loop Toggle** | Toggle button (`#btn-loop`, `aria-pressed`) | Toggles `video.loop` (default enabled) |
| **Scene-Jump Pills** | Rendered in `#scene-pills` from `scenes` JSON (`[{"label", "t"}]`) | Hidden when empty; clicking jumps to `s.t`; active pill tracks playhead |

---

## 3. CLI & Python API

### CLI (`motion preview`)
```bash
# Basic preview (writes render.preview.html alongside video)
motion preview render.mp4 --json

# Full custom preview with inline scenes JSON
motion preview render.mp4 -o preview.html \
  --title "Product Launch Cut" \
  --subtitle "9:16 30fps · Block 1-3" \
  --scenes '[{"label":"Hook","t":0.0},{"label":"Demo","t":3.0},{"label":"CTA","t":6.0}]' \
  --max-h 720 --crf 27 --json

# Scenes from a JSON file + dry-run validation
motion preview render.mp4 -o preview.html --scenes scenes.json --dry-run --json
```

---

## 4. Live Localhost Studio Workbench (`motion studio` — KINE WYSIWYG & HTML 1:1 Chrome CDP)

**No-Premature-Render Law:** When running in a **`local_interactive`** environment (Desktop/IDE — detected by `motion doctor`), build the composition + quick Look-Frame check → **automatically start the Studio Workbench daemon** (auto-increments port if `4310` is busy) and return the clickable `http://127.0.0.1:<port>` link → **STOP and do NOT render a full MP4 until the user explicitly asks** (the user already has the top-bar **Export MP4** button for 0-token local export).

```bash
# 1a. Scaffold a KINE project (PRIMARY engine — project.json, scene.kine.tmpl, scene.resolved.kine, assets/, audio/, out/)
npx github:firgiawann/motion-studio init ./my-edit --aspect 9:16 --mode music-amv

# 1b. Or scaffold an opt-in HTML/CSS Liquid Glass stage (MUST use @motion-studio/sdk kinematics — ban vanilla easeOutCubic divs)
npx github:firgiawann/motion-studio init ./my-glass-edit --engine html --aspect 9:16 --mode editorial-story

# 2. Launch responsive localhost Workbench (Zero Badge inside stage)
npx github:firgiawann/motion-studio studio ./my-edit --port 4310
# or via Python CLI:
motion studio ./my-edit --port 4310
```

- **KINE Single Source of Truth (`engine: "kine"` — Primary):** The Workbench materializes `scene.resolved.kine` from `scene.kine.tmpl` + `project.json` slots (`image` raster PNG/JPG/WebP/GIF, `audio` WAV/MP3/M4A auto-converted to 48kHz WAV for KINE `audio.src`, `text` escaped safely, `color` `#RRGGBB`), proxies live WYSIWYG JPEG frames from `python -m kine preview` (`/kine/frame`), and exports using the exact same resolved scene.
- **HTML 1:1 Liquid Glass Stage (`engine: "html"` — Helper Only):** Serves `stage.html` inside a scaled, Zero-Badge iframe with native 60fps `Play`/`Pause`, `0.25x`/`0.5x`/`1x` slow-mo, `-1f`/`+1f` stepping, live slot updates, and deterministic 1:1 MP4 capture via `python -m motion_studio.html_capture` (Chrome Headless CDP driving `window.setT(t)` -> FFmpeg). **Mandatory Craft Rule:** `stage.html` MUST use calibrated `@motion-studio/sdk` kinematics (`PRESETS`/`splineAt`), continuous spatial carry, Z-depth parallax, and whip blur — never vanilla `easeOutCubic` hard-cut divs.
- **Real Local Export MP4 + Audio Outro:** Maps Quality (`draft` 0.5x / `hd` 1.0x / `master` 1.0x CRF 16), FPS (`24`/`30`/`60`), Post-Process (`clean-frame` vs `finished-35mm`), and **Audio Outro** (`standard` vs `muffled-680hz` dreamy 680Hz low-pass fade over the final 1.5s), then verifies A/V parity via `ffprobe`.
- **Remotion Projects (`engine: "remotion"` — Helper for Heavy iOS/Liquid Glass UI):** Use native **`npx remotion studio --props=project.json`** for live preview (do not pre-render full MP4 on `local_interactive` until asked) and `npx remotion render <CompId> out.mp4 --props=project.json` when exporting.
- **Headless VM Rule (`headless_vm` — Gemini Web Canvas-First):** Never start a localhost server. On Gemini Web with interactive Canvas (especially multi-act / `>12s` edits), deliver an **interactive offline HTML Canvas preview FIRST** (synced audio, `0.5×`/`0.25×`, `-1f/+1f`, scene pills) driven by a shared **`timeline.json`** (Single Source of Truth so any framing/timing fix stays 100% synced with the CPU MP4 exporter). Export MP4 when the user asks (*"export mp4"*), or render MP4 directly for short/explicit-MP4 requests.
- **Offline Interactive HTML Guards (Zero Runtime Crash):**
  1. Skip `<audio preload="auto">` in export/headless capture mode (`if (!isExport) audio.src = ...`) so headless `load` never hangs.
  2. Declare all render state variables (`currentTime`, `ctx`, `let isBooted = false;`) **before** any base64 `data:` image `onload` loop (base64 `img.onload` can fire synchronously and trigger JS TDZ `ReferenceError`).
  3. Run a fast Node/JS dry-run calling `renderAt(t)` across multiple timestamps in every Act before showing the HTML preview to the user.

### Python API (`motion_studio.preview`)
```python
from motion_studio.preview import build_mobile_preview_html

build_mobile_preview_html(
    "render.mp4",
    "preview.html",
    title="Motion Studio Preview",
    subtitle="60fps Mobile Preview",
    scenes=[{"label": "Intro", "t": 0.0}, {"label": "Reveal", "t": 3.0}],
    max_h=720,
    crf=27,
)
```

---

## 4. Verification Checklist
- `.video-stage` contains only `<video>` (no native `controls`, no overlay badges/HUDs).
- `0.25x`, `0.5x`, `1x` speed buttons present and wired to `playbackRate`.
- `-1f`, `+1f` frame steppers present and wired to `ArrowLeft`/`ArrowRight`.
- `Space` toggles play/pause without scrolling the page.
- Timecode (`00:00.00 / ...`) and frame counter (`f=0 / ...`) use `tabular-nums` and probed FPS.
- Loop toggle (`#btn-loop`) and scene-jump pills (`#scene-pills`) render cleanly.
