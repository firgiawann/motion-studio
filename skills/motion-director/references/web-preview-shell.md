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

## 4. Live Localhost Studio Workbench (`motion studio` / `npx ... studio`)

When running in a **`local_interactive`** environment (Antigravity Desktop, Claude Code, Cursor, local terminal — detected automatically by `motion doctor` and `npx ... doctor`), prefer launching the **Live Localhost Studio Workbench** before committing to full MP4 renders:

```bash
# 1. Scaffold a Remotion-style separated project (project.json, assets/, audio/, out/, preview.html)
npx github:firgiawann/motion-studio init ./my-edit --aspect 9:16 --mode music-amv

# 2. Launch responsive localhost Workbench (desktop & mobile friendly, Zero Badge inside stage)
npx github:firgiawann/motion-studio studio ./my-edit --port 4310
# or via Python CLI:
motion studio ./my-edit --port 4310
```

- **Separated Folder Architecture:** `assets/` (replaceable `image` & `video` slots), `audio/` (replaceable `audio` slots), `out/` (local exported MP4s), `project.json` (typed `slots[]`, `scenes[]`, `creative_mode`), and `preview.html`.
- **Live `postMessage` Contract:** The Workbench sends `{ type: "play" | "pause" | "seek" | "rate" | "loop" | "slots-updated" }` to `preview.html` and receives `{ type: "timeupdate", timeSec, durationSec, playing }` back.
- **Local Export MP4 Modal:** Users can swap placeholder photos/videos/audio/text directly in the sidebar and click **Export MP4** (`Draft 540p` / `HD 1080p` / `Master CRF 16`, `24` / `30` / `60 fps`, `Clean Frame` vs `35mm Indie Finish`) to render locally without re-prompting the AI agent.
- **Headless VM Rule (`headless_vm`):** On Gemini Web or remote sandboxes without local browser access, skip `motion studio` and use `motion preview` offline HTML or direct MP4 rendering.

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
