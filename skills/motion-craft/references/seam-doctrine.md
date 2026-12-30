# Seam Doctrine: Vector Law, The Current, Peak Blur & Oversized Cursor

Cross-engine transition continuity and cursor choreography principles for `motion-kine`, `motion-remotion`, and `motion-3d`.

> **Attribution:** Clean-room motion doctrine adapted from [heygen-com/hyperframes](https://github.com/heygen-com/hyperframes) (Apache-2.0 License). All prose, ledger schemas, and validators in `motion-studio` are original implementations.

> **Scope by `creative_mode`:**
> - **`product-explainer` / `editorial-story` (default):** All 4 Vector Law rules + 1-way **Current** (`PING_PONG_CURRENT` enforced) + **Oversized Cursor** apply in full.
> - **`music-amv` (AMV / PMV / Velocity):** Keep **Axis Continuity**, **Z Scale-Sign**, and **Mid-Motion Phase** so cuts never glitch, but set `"creative_mode": "music-amv"` (or `--mode music-amv`) to allow beat-synced alternating whips (relaxes `PING_PONG_CURRENT`), raise peak whip-blur (`12–25 px`), and **omit `<OversizedCursor />`**.

---

## 1. The Vector Law (4 Rules Across Every Cut)

Every intentional transition seam (anything other than an explicit `match-cut` or hard editorial jump) must obey four kinetic continuity rules across `t_cut`:

1. **Axis Continuity (`X → X`, `Y → Y`, `Z → Z`):**
   - Outgoing exit motion and incoming entry motion must travel along the **same spatial axis**.
   - Do not whip horizontally off-stage on `X` and then drop the next scene vertically on `Y` unless bridged by an explicit `match-cut` visual handoff.
2. **Direction Anti-Mirror & The Z Scale-Sign Rule:**
   - Outgoing and incoming vectors must share the **same directional sign** (`dir: -1 → -1` or `dir: +1 → +1`) so kinetic momentum carries cleanly through the cut instead of slamming into an invisible wall.
   - **Z Scale-Sign Rule (Critical):** Scale direction is a Z-axis velocity vector — **never invert scale sign across a cut**:
     - **Zoom-Through (`axis: "z", dir: +1`):** A growing exit (`scale 1.0 → 1.2`) **MUST** pair with a growing entry (`scale 0.75 → 1.0`).
     - **Inverse Zoom-Through (`axis: "z", dir: -1`):** A shrinking exit (`scale 1.0 → 0.8`) **MUST** pair with a shrinking entry (`scale 1.25 → 1.0`).
     - **Forbidden (`Z_SCALE_SIGN_MIRROR`):** Pairing a receding/shrinking exit (`1.0 → 0.8`) with a growing-from-small entry (`0.75 → 1.0`) reverses camera momentum right at `t_cut` and creates a jarring bounce.
3. **Speed Matching via Mirrored Eases:**
   - Pair an accelerating exit curve (`power4.in` / `heavy_in` / `~am_exit`) with its mirrored decelerating entry curve (`power4.out` / `heavy_out` / `~am_entry`) so velocity peaks symmetrically right at `t_cut`.
4. **Mid-Motion Phase:**
   - Always place `t_cut` while both outgoing and incoming subjects are actively moving through peak velocity — **never** cut from dead rest (`0 px/f`) or into a motionless frame that begins accelerating after the cut.

| Seam Type | Exit Motion | Entry Motion | Vector Sign | Verdict |
| :--- | :--- | :--- | :--- | :--- |
| Left Sweep (Default Current) | `X: 0 → -100%` (`~am_exit`) | `X: +100% → 0` (`~am_entry`) | `x: -1 → -1` | PASS |
| Zoom-Through (Deeper) | `scale: 1.0 → 1.2` (`~am_exit`) | `scale: 0.75 → 1.0` (`~am_entry`) | `z: +1 → +1` | PASS |
| Inverse Zoom-Through (Arrival) | `scale: 1.0 → 0.8` (`~am_exit`) | `scale: 1.25 → 1.0` (`~am_entry`) | `z: -1 → -1` | PASS |
| Receding → Growing (Mirrored) | `scale: 1.0 → 0.8` | `scale: 0.75 → 1.0` | `z: -1 → +1` | **FAIL (`Z_SCALE_SIGN_MIRROR`)** |

---

## 2. The Current & Vector Ledger (`ledger.json`)

Give every edit a single spatial grammar so viewers intuitively read forward progress without visual whiplash:

- **Pick ONE Dominant Film Direction ("The Current"):** Default to **LEFT (`axis: "x", dir: -1`) = next beat**, matching natural reading progression.
- **Reserve Secondary Axes for Semantic Meaning:**
  - **UP (`axis: "y", dir: -1`):** Elevation, escalation, reveal, or payoff.
  - **Z-Forward (`axis: "z", dir: +1`):** Diving deeper into a UI detail, sub-view, or inner world.
  - **Z-Back (`axis: "z", dir: -1`):** Pullback, broader context, or final arrival.
- **No Unmotivated Ping-Pong Cuts:** Ban consecutive opposing seams on the same axis (e.g., LEFT followed immediately by RIGHT) unless driven by an explicit visual or narrative `cause` (such as a physical rewind, swipe-back gesture, or conversation reply).

### Vector Ledger Schema (`ledger.json`)

Record every cut in a lightweight JSON ledger and validate statically before full render:

```json
{
  "fps": 30,
  "current": { "axis": "x", "dir": -1 },
  "seams": [
    {
      "id": "s1-to-s2",
      "cut": 2.5,
      "type": "seam",
      "exit": { "axis": "x", "dir": -1 },
      "entry": { "axis": "x", "dir": -1 }
    },
    {
      "id": "s2-to-s3",
      "cut": 5.0,
      "type": "seam",
      "exit": { "axis": "z", "dir": 1 },
      "entry": { "axis": "z", "dir": 1 }
    },
    {
      "id": "s3-rewind",
      "cut": 7.5,
      "type": "seam",
      "cause": "user swipes back to previous card",
      "exit": { "axis": "x", "dir": 1 },
      "entry": { "axis": "x", "dir": 1 }
    }
  ]
}
```

### Automated Validation (`motion audit-seams` & SDK)

```bash
# Validate seam continuity, Z scale-sign, current ping-pong, and frame-grid alignment
motion audit-seams ledger.json --json

# Promote off-grid cut timestamps (> 0.002s from nearest 1/fps frame) from warning to FAIL
motion audit-seams ledger.json --strict-grid --json

# Preview validation plan without reading/failing externally
motion audit-seams ledger.json --dry-run --json
```

In TypeScript/Remotion projects, call `validateSeamLedger(ledger, { strictGrid })` from `@motion-studio/sdk`. Every non-`match-cut` seam is checked against four diagnostic codes:
- `AXIS_MISMATCH` — `exit.axis !== entry.axis`
- `MIRRORED_VECTOR` / `Z_SCALE_SIGN_MIRROR` — same axis with opposite `dir` (`exit.dir !== entry.dir`)
- `PING_PONG_CURRENT` — consecutive non-`match-cut` seams on the same axis with opposite `dir` and no `cause`
- `OFF_FRAME_GRID` — `cut` deviates from nearest `1/fps` frame by `> 0.002s` (warning by default; error under `--strict-grid`)

---

## 3. Size-Scaled Peak Blur Rule

Match optical transition blur magnitude to the visual footprint of the element crossing the seam:

- **Text-Scale Swaps & Compact UI Badges:** Cap peak transition blur at **`10px`**. Heavier blur obliterates thin letterforms and turns words into muddy smudges before the eye can track them.
- **Full-Frame Surfaces & Hero Cards:** Use **`18–20px`** peak blur at `t_cut` to carry large-area momentum cleanly across the frame.
- **Wrapper-Only Discipline:** Apply transition blur **to the outer scene or card wrapper — NEVER separately to individual child elements**. Blurring children independently produces edge-bleed seams, bright alpha halos, and inconsistent depth flattening. (In Remotion, avoid combining `filter: blur` directly inside a rotating `preserve-3d` element — keep blur on a flat outer/sibling wrapper, and paint `#root` / `<SeamlessSceneShell />` with an opaque canvas ground `#000` or `var(--canvas)` so opacity dips across seams never flash white.)

---

## 4. Oversized Cursor ("The Eye-Carrier")

When a UI interaction drives a cut or beat change, treat the pointer as a choreographed focal actor rather than a tiny 16px OS utility icon:

- **Scale by Stage Context:**
  - **Full-Frame Storytelling / Hero Canvas:** **`7cqw`** (7% of container width) so the pointer reads effortlessly on mobile feeds.
  - **Inside Framed Device / Browser Mockups:** **`4.6–5.5cqw`** so the cursor remains bold without overwhelming mockup chrome.
- **Mandatory Physical Entry (Never Fade-In):** The cursor must travel physically onto the canvas from off-screen (`startX/startY → targetX/targetY` on `ease_out_expo` / `~silky_out`). **Never** fade a cursor into existence at opacity `0 → 1` mid-frame.
- **Tip-Anchored Pivot (`transformOrigin: "21% 14%"`):** Pin scale transforms to the pointer tip (`21% 14%`) so click compression stays locked onto the target button instead of drifting toward the bounding-box center.
- **Asymmetric 1:2 Click Tap (Beat Igniter):**
  - **Press down:** `scale 1.0 → 0.84` in **`0.10s`** (`~3` frames at 30fps) — crisp tactile impact.
  - **Release up:** `scale 0.84 → 1.0` in **`0.22s`** (`~7` frames at 30fps) — natural elastic recovery.
  - Fire the next beat (card expansion, UI state flip, or seam cut) right at the press apex (`0.84`) paired with a matched `click` / `pop` Foley SFX.
- **Optional Brand-Motif Cursor:** Attach a recognizable brand tag or multiplayer nameplate (e.g., Figma-style colored pill via `labelTag` + `tagColor` on `<OversizedCursor />` in `@motion-studio/sdk`) when collaborative or product-native visual branding fits the story.
