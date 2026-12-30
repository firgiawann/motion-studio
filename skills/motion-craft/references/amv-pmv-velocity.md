# AMV / PMV / Velocity Beat-Sync Choreography (`creative_mode: "music-amv"`)

Dedicated motion grammar for **AMV (Anime Music Video), PMV (Picture Music Video), Alight Motion velocity edits, and beat-driven music reels**. When `creative_mode == "music-amv"`, this guide overrides rigid corporate/SaaS/clipper rules.

---

## 1. Anti-Clipper & Anti-SaaS Ban List (HARD RULES)
When building an AMV, PMV, or music-driven velocity edit, **NEVER** insert unrequested clipper or SaaS UI habits:
- **NO word-by-word clipper subtitle boxes** (`viral-creator-captions`) or bottom-third highlight pills unless the user explicitly asks for subtitles.
- **NO SaaS / Keynote UI chrome:** No `<OversizedCursor />`, no rounded WCAG telemetry pills, no Bento grid cards, and no fake dashboard frames unless the story specifically calls for a phone/OS scene.
- **NO Foley clicks competing with music:** Never layer `click`, `paper_feed`, or `ink_stamp` SFX on top of a music track, and **never** apply `-9 dB` BGM ducking (the music track owns the mix; only optional sub-bass risers/whooshes on major drops if requested).
- **NO forced Horizon Lock (`rot = 0°`) or `3.8 px` blur cap:** Dynamic dutch tilts, continuous pendulum sway, impact shakes, and high-velocity whip blur (`12–25 px`) are core to the genre.

---

## 2. Beat-Impact & Velocity Toolkit
Always map beat transients and vocal phrases first (**Stage 0**: `kine audio-analyze audio.wav -o beats.json`), then bind kinetic hits directly to real downbeats and snares:

1. **Scale Punch (Downbeat Impact):**
   - Snap `scale 1.00 → 1.14–1.22 → 1.00` over `0.18–0.28s` using `~am_entry` (`cubic-bezier(0.08, 0.90, 0.14, 1.0)`) or `~am_bounce`.
   - Always mirror edges (`fx.tiles` mirror or `computeMinSafeZoom`) so scale/shake never reveals black borders.
2. **Damped / Turbulence Impact Shake:**
   - Fire on heavy kicks/snares (`dur 0.25–0.35s`): exponentially damped `pos.x/y ±10–22 px` + alternating dutch `roll ±2.5°–6°` (`sin(dt/dur * pi) * exp(-dt * 5.0)`).
3. **Directional Whip & High-Velocity Peak Blur:**
   - Exit ramp `~am_pre_cut_whip` (`0.18–0.26s` accelerating into `t_cut`) paired with mirrored landing `~am_entry` (`0.22–0.32s`).
   - Peak directional/radial blur at `t_cut`: **`12–25 px`** (applied to the outer footage/scene wrapper, never separately to child elements).
4. **Alternating Rhythm (Ping-Pong Allowed):**
   - In `music-amv`, consecutive alternating directions (**whip left ↔ whip right**, **zoom-in ↔ punch-out**, **tilt `-4°` ↔ `+4°`**) synced to musical beats are encouraged.
   - Set `"creative_mode": "music-amv"` in `ledger.json` (or `--mode music-amv` in `motion audit-seams`) so `PING_PONG_CURRENT` is relaxed while **Z Scale-Sign** (`Z_SCALE_SIGN_MIRROR`) and **Axis Continuity** still protect against jarring mid-cut glitches.
5. **Optical CC, Flash & Glow Hits:**
   - Pre-cut exposure ramp + post-cut decay (`0.20–0.28s` `cubic-bezier(0.0, 0.0, 0.58, 1.0)`) using `fx.exposure_flash`, `fx.chromaticzoomblur` (RGB split), and subtle `fx.glow` on highlights.
6. **Speed-Ramp / Velocity Graph Curves:**
   - Pair `velocity-am-beat` or `brutalist-y2k-poster` style tokens with `am_main`, `am_entry`, `am_exit`, `am_pre_cut_whip` (see `camera-and-am-forensics.md` for AM XML curve mappings and 7-step ink/datamosh transitions).

---

## 3. 3D-Integrated Lyric Typography (When Lyrics Are Requested)
- Treat lyrics as **cinematic spatial objects**, not flat bottom subtitles: place words in `cam3d` depth (`Z = -80..+120`), match camera parallax/sway, and use clean contrast, blend modes, or subtle optical blur-in/out.
- On fast tempo cycling (`0.28–0.35s` per beat), keep background ornaments calm so the eye tracks the kinetic lyric impact cleanly.
