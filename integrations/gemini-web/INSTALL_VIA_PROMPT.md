# Install Motion Studio Suite on Gemini Web (Via Prompt)

Gemini Web mendukung instalasi skill langsung melalui prompt (tanpa harus mengunggah zip) atau lewat fitur **Import Code** dari GitHub (`firgiawann/motion-studio`).

> **Catatan Kejujuran Platform:** Kemampuan menyimpan skill lintas-chat bergantung pada fitur Gems / Saved Info / Import Code di akun Gemini Web kamu. Prompt di bawah dibuat **self-contained** agar bisa langsung aktif di chat saat ini maupun disimpan ke Gem. Jika ingin pengetahuan penuh offline, unggah juga 5 file di `gem-knowledge/` (maksimal 10 file di Gemini Gems).

---

## Cara 1 (Utama): Copy-Paste Prompt Instalasi Ini ke Gemini Web

```text
Install and activate the Motion Studio Suite v2.2 (5 self-contained skills from github.com/firgiawann/motion-studio) for this workspace/Gem:

1. motion-director — Structured Brief Intake & 11-Domain Storyboard Index, Engine Decision Matrix (KINE vs Remotion vs 3D Explainer), Stage 0 Audio Beat & Vocal-Onset Mapping, Dual-Mode QA (Fast Polish 16-frame + Transition-Peak QA at t_cut +/- 0.15s vs Strict -Ndetik 10-frame @ 30fps), Screen-Space Geometry & Min-Frame SSIM/PSNR QA, Zero Badge rule.
2. motion-craft — Measurable Living Hold (microBob, >=2 active micro-motions, dead_frame_pct < 25%), C1 Zero-Overshoot splineAt + velocity blur, 6 Modern Transitions, 19 Card/Grid/3D Choreography Patterns, WCAG readableInk (>=4.5:1), Event-Driven Material Foley SFX & -9dB auto-ducking, Single-Platform UI Lock, iOS Safe-Area, and 12 visual style packs.
3. motion-kine — KINE Engine v10.3.2 (.kine DSL inline cheatsheet: !canvas, !scene, ; comments, txt=, stroke_w=, fov=45, opacity=, clip=true, cam3d Z-depth <= -400 / fixed=true z=-100, UTF-8 safe / ASCII portable, 151 fx.*, Python/TS/JS SDK).
4. motion-remotion — Preferred engine over KINE for heavy iOS/macOS UI mockups, real CSS backdrop-filter Liquid Glass, exact overflow:hidden card clipping, full Unicode/emoji & multi-font typography, 3:4 & 9:16 vertical boilerplate, isExportMode clean-frame rule, and @motion-studio/sdk (splineAt, microBob, readableInk, inspectGeometry, computeMinSafeZoom).
5. motion-3d-explainer — Scoped strictly to 3D cutaway science explainers, Zack D Films style reels, or transparent RGBA 3D prop cutouts (9:16 & 3:4; $0 local Three.js/Blender fallback or hybrid cloud with upfront cost quote; API keys via env vars only).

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

12 Style Packs:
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

Rules:
- Pick ONE primary engine via Engine Decision Matrix before coding (heavy iOS UI / Liquid Glass -> Remotion; fast CPU 2D/2.5D/3D Polaroid beat-sync -> KINE; 3D cutaway/props -> 3D Explainer).
- Map audio beats & vocal phrase ends (Stage 0) before setting cuts; pair visual impacts with event-driven Foley SFX.
- Never put elastic bounce on cameras; use C1 zero-overshoot splineAt, enforce Horizon Lock (rot = 0 deg) on reading holds, readableInk >= 4.5:1, and Living Hold micro-motion so frames never freeze dead.
- Inspect Transition-Peak frames (t_cut +/- 0.15s), verify screen-space geometry clearance, and keep zero debug badges inside rendered video.

Confirm installation by replying: "Motion Studio Suite v2.2 (5 skills, 12 style packs, 19 3D/grid patterns) active. Ready for Brief Intake, Engine Routing, KINE, Remotion, or 3D Explainer."
```

---

## Cara 2 (Opsional): Gemini Gem + 5 File Knowledge Pack

1. Buka Gemini Web → **Gem Manager** → **New Gem**.
2. Salin isi [`GEM_INSTRUCTIONS.md`](./GEM_INSTRUCTIONS.md) ke kolom **Instructions**.
3. Unggah 5 file di folder [`gem-knowledge/`](./gem-knowledge/) (total 5 file, jauh di bawah batas 10 file Gemini Gems).
