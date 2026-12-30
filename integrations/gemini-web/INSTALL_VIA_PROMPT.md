# Install Motion Studio Suite v3.3 on Gemini Web (Via Prompt)

Gemini Web mendukung instalasi skill langsung melalui prompt (tanpa harus mengunggah zip) atau lewat fitur **Import Code** dari GitHub (`firgiawann/motion-studio`).

> **Catatan Kejujuran Platform:** Kemampuan menyimpan skill lintas-chat bergantung pada fitur Gems / Saved Info / Import Code di akun Gemini Web kamu. Ringkasan di prompt dihasilkan langsung dari `skills/*/SKILL.md` agar tidak melenceng dari versi repo, dan prompt memerintahkan Gemini memuat folder skill penuh (`SKILL.md` + `references/`) dari GitHub. Jika ingin pengetahuan penuh offline, unggah juga 6 file di `gem-knowledge/` (maksimal 10 file di Gemini Gems).

---

## Cara 1 (Utama): Copy-Paste Prompt Instalasi Ini ke Gemini Web

```text
Install and activate the Motion Studio Suite v3.3 (6 skills from github.com/firgiawann/motion-studio) for this workspace/Gem:

1. motion-director — Master motion graphics director and adaptive orchestration workflow (replaces chunked-3s). Selects FAST PATH (default) vs STRICT PATH, locks Creative Mode via motion-craft, routes via Engine Decision Matrix (KINE vs Remotion vs motion-3d), auto-delegates reference teardowns to motion-analyze, runs Stage 0 audio beat/vocal mapping, Transition-Peak QA, Zero Badge audit, and mode-aware delivery.
2. motion-analyze — Video reverse engineering and reference teardown specialist (adapted from kunchenguid/reav, MIT). Enforces the Zero-Code Teardown Law, Measured/Seen/Inferred/Unknown evidence discipline, 6 Lenses + Slide-Deck Test, motion window (<=3.0s diff_prev & motion_at_beats), Look-Frame Gate, comparative eval-video --finish --pairs-out, and optional motion animatic pacing checks before handing off NOTE.TXT/recipe.json to motion-director.
3. motion-craft — Self-contained Creative Mode grammar (music-amv, editorial-story, product-explainer, opt-in clipper-captions), Living Hold microBob, C1 zero-overshoot splineAt, 19 3D card/grid/interaction patterns, 7 modern transitions, layered optical blur & dark-studio Liquid Glass, anti-AI scrapbook cohesion, Foley SFX, UI blueprints, WCAG readableInk, AM XML forensics, and 12 style packs (replaces motion-camera-craft, style-whatsapp, and style-editorial-scrapbook).
4. motion-kine — Self-contained KINE Engine v10.3.2 motion graphics skill (replaces kine) with inline canonical .kine DSL mini-cheatsheet, 6 critical field-tested gotchas (cam3d Z-depth occlusion, 90-degree roll box=(3600,3600) overscan, UTF-8/ASCII safety, version-safe curve fallbacks, clip=true UI masking, APCA verify & 35mm indie-film FFmpeg finishing pass), 151 fx.*, Python/TS/JS SDK modes, optical flow audit, preview-render, and -deactive protocol.
5. motion-remotion — Remotion v4 React/TypeScript video router (replaces remotion-best-practices) paired with @motion-studio/sdk and standalone inline fallbacks. Preferred engine over KINE for heavy iOS/macOS UI mockups, real CSS backdrop-filter Liquid Glass, pixel-perfect overflow:hidden card clipping (Recent Apps switchers), full Unicode/emoji and multi-font typography, 2D/3D maps, captions, and SaaS rendering.
6. motion-3d — Collaborative 3D video editing, 3D cutaway explainer, and 3D prop/stage pipeline (replaces motion-3d-explainer, 3d-science-shorts, and explainer3d-reel). Contributes 3D objects (devices, cameras, products, rooms, icons), React Three Fiber / @remotion/three stages, transparent RGBA 3D props for KINE/Remotion, or full 3D science/Zack D Films explainers. Activate when explicitly mentioned, when 3D objects are requested, or after asking the user via opt-in confirmation — never force 3D onto simple 2D edits.

Load the FULL skill folders from the repo, not only the summaries above: for each skill read `skills/<name>/SKILL.md` and everything under `skills/<name>/references/` (e.g. `skills/motion-kine/references/effect.md` is the catalog of valid `fx.*` names; never invent effect names).

Key Calibrated Curves:
- `ease_out_expo`: `~ease_out_expo` | Remotion `Easing.bezier(0.16, 1.0, 0.30, 1.0)`
- `swiss_cut`: `~swiss_cut` | Remotion `Easing.bezier(0.77, 0.0, 0.175, 1.0)`
- `heavy_out`: `~heavy_out` | Remotion `Easing.bezier(0.19, 1.0, 0.22, 1.0)`
- `heavy_in`: `~heavy_in` | Remotion `Easing.bezier(0.95, 0.05, 0.795, 0.035)`
- `linear`: `~linear` | Remotion `Easing.bezier(0.0, 0.0, 1.0, 1.0)`
- `smooth_bell`: `~smooth_bell` | Remotion `Easing.bezier(0.42, 0.0, 0.22, 1.0)`
- `balanced_flow`: `~balanced_flow` | Remotion `Easing.bezier(0.45, 0.0, 0.3, 1.0)`
- `silky_out`: `~silky_out` | Remotion `Easing.bezier(0.22, 0.0, 0.12, 1.0)`
- `soft_entry`: `~soft_entry` | Remotion `Easing.bezier(0.12, 0.45, 0.18, 1.0)`
- `soft_exit`: `~soft_exit` | Remotion `Easing.bezier(0.68, 0.0, 0.42, 1.0)`
- `slow_exit`: `~slow_exit` | Remotion `Easing.bezier(0.54, 0.0, 0.32, 1.0)`
- `cont_drift`: `~cont_drift` | Remotion `Easing.bezier(0.35, 0.05, 0.35, 0.95)`

18 Style Packs:
- `apple-keynote-cinema`: Apple Keynote Cinema Style — Pitch-black luxury hardware cinema with deep studio rim light, zero-overshoot C1 spline camera glides, and SF/Inter hairline typography.
- `blueprint-technical`: Architectural Blueprint Technical Style — Precision cyanotype blueprint grid with crisp white vector drafting lines, callout ticks, and technical schematic animations.
- `brutalist-y2k-poster`: Brutalist Y2K Kinetic Poster & Zine — Bold neo-brutalist grid frames, hollow marquees, acid-lime highlights, and halftone print textures.
- `editorial-scrapbook`: Editorial Scrapbook & Apple OS Collage — Tactile graph-paper Polaroids, iOS 26 Liquid Glass clocks, 8 IG Story filters, and 4.xml macOS stacks.
- `risograph-zine`: Risograph Indie Zine Style — Tactile soy-ink zine aesthetic with warm cream paper stock, fluorescent coral + deep indigo overprint, halftone grain, and paper_feed Foley cues.
- `saas-product-launch`: Clean SaaS Product Launch & UI Demo — Apple/Linear-grade product launch films with clean negative space, modular UI reveals, and Triad 3D frames.
- `swiss-international`: Swiss International Grid Style — Strict typographic grid with warm off-white stock, vermilion Swiss red accents, hairline rules, and decisive swiss_cut transitions.
- `terminal-cli`: Developer Terminal & CLI Style — GitHub-dark code & CLI storytelling with crisp monospace typing, zoom-follow camera tracking, and emerald status badges.
- `velocity-am-beat`: Velocity Alight Motion Beat-Sync Edit — High-contrast beat-synced velocity edits with tiles mirror, chromatic zoom blur, and pre-cut whips.
- `viral-creator-captions`: Viral 9:16 Creator & 3D Explainer Captions — Retention-engineered vertical 9:16 caption & whip-cut grammar for shorts and 3D story reels.
- `vox-documentary`: Vox-Style Explainer & Data Documentary — Journalistic explainer style with archival paper textures, animated charts, maps, and yellow highlighter cues.
- `whatsapp-neopop`: WhatsApp Neo-Pop Style (v1 Flat-Pop & v2 2.5D) — High-contrast neo-brutalist flat-pop chat, lyric, and 2.5D UI storytelling design system.
- `archival_scrapbook_charcoal_flip`: Archival Scrapbook & Charcoal Climax Flip (result-2.5) — Tactile crumpled archival rag paper transitioning to deep charcoal/obsidian climax with torn-paper Nano Banana cutouts, ransom-note red/black typography, and out-of-focus foreground DoF corner props.
- `darkroom_venetian_blinds_cinema`: Archival Dark-Room Venetian Blinds & Glass Prism Cinema — Moody obsidian architectural canvas sliced by diagonal Venetian window-blind shadow beams, floating translucent glass/photo frames in 3D parallax, warm amber + cyan spectral accents, and clean serif/grotesk kinetic type.
- `emotional_time_of_day_color_arc`: Emotional Time-of-Day Color Arc + Pre-Climax Silence — Mengalirkan suhu cahaya naratif dari sore ke pagi (golden hour -> cool twilight -> midnight amber/crimson -> warm morning daylight flare) dengan jeda hening 0.5s sebelum klimaks.
- `ios_liquid_glass_figma_lyric`: iOS Liquid Glass, Craft Texture Swap & Figma Selection Lyric (result-2.5) — HTML/CSS/Remotion authentic iOS/macOS collage combining graph paper, denim/gingham swaps, Figma-style blue selection boxes around mixed serif/sans lyrics, Dynamic Island music pill, and backdrop-filter Liquid Glass.
- `lofi_halftone_os_cards`: Lofi Halftone Printed-Paper OS Cards (Notes & IG Profile) — Mengubah kartu UI HP modern (Notes terkunci, Profil Instagram) menjadi artefak cetakan kertas halftone/risograf buram agar menyatu organik di video scrapbook tanpa kesan UI mengilap.
- `scrapbook_35mm_indie_finish`: 35mm Indie-Film Scrapbook Post-Pass & 90-Deg Roll Guard — Finishing analog 35mm tipis untuk render scrapbook (grain, vignette, kontras hangat, audio fade tanpa -shortest) dipasangkan dengan batas aman overscan 3600x3600 untuk rotasi kamera 90 derajat.

Rules (v3.3 — Creative Modes & FAST PATH Default):
- Lock `creative_mode` FIRST (see `motion-craft` §0): `music-amv` | `editorial-story` | `product-explainer` | `clipper-captions` (opt-in ONLY). NEVER force Horizon Lock, WCAG pills, `<OversizedCursor />`, clipper caption boxes, or Foley clicks onto `music-amv` edits.
- Default to FAST PATH for ordinary edits (<20s, AMV/PMV, quick promos): max 1 clarifying question only if fatal info is missing; skip `doctor`/`plan`/`audit-*`/`learn`; verify with 1 compact contact sheet (<=12 frames incl. `t_cut +/- 0.15s`) + `ffprobe`.
- Use STRICT PATH ONLY when a reference video is provided, the user asks to "bedah/remake/-Ndetik", or a paid 3D build is requested (`motion-analyze`, `motion window`, Look-Frame Gate, `eval-video --finish --pairs-out`).
- On Gemini Web (`headless_vm` with Canvas): never start localhost. For multi-act/long edits (`>12s`), build an **interactive offline HTML Canvas preview FIRST** (synced audio, `0.5x`, `-1f/+1f`, scene pills, shared `timeline.json`), then export MP4 on "export mp4" (use `-c:a copy` for reference AAC/MP4 audio). For short/explicit-MP4 requests, render MP4 directly.
- 5-Second Chromium Pre-Flight & Pilot Gate: test 1 Chromium frame (`<5s`) before Remotion/CDP; if D-Bus hangs, fail-fast to KINE `cam3d` (+ Pre-baked RGBA UI Sprites) or PyCairo CPU renderer. On long remakes (`>12s`), pass 1 Pilot Gate (`Blok 1` or 6-pair `REF | MADE` with 3-Point Human-Eye Check) — never bypass into flat 2D PIL and never stall across 10+ separate 3s blocks.
- Edit-in-Place Law: modify existing user projects directly instead of rebuilding from scratch. Never claim QA pass without concrete tool output.

Confirm installation by replying: "Motion Studio Suite v3.3 (6 skills, 4 Creative Modes, FAST PATH default) active. Ready for AMV/PMV, Editorial Story, Product Explainer, Reference Teardown, or 3D Studio."
```

---

## Cara 2 (Opsional): Gemini Gem + 6 File Knowledge Pack

1. Buka Gemini Web → **Gem Manager** → **New Gem**.
2. Salin isi [`GEM_INSTRUCTIONS.md`](./GEM_INSTRUCTIONS.md) ke kolom **Instructions**.
3. Unggah 6 file di folder [`gem-knowledge/`](./gem-knowledge/) (total 6 file, jauh di bawah batas 10 file Gemini Gems).
