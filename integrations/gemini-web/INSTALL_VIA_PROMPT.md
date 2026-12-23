# Install Motion Skill Suite on Gemini Web (Via Prompt)

Gemini Web mendukung instalasi skill langsung melalui prompt (tanpa harus mengunggah zip) atau lewat fitur **Import Code** dari GitHub (`firgiawann/motion-skill`).

> **Catatan Kejujuran Platform:** Kemampuan menyimpan skill lintas-chat bergantung pada fitur Gems / Saved Info / Import Code di akun Gemini Web kamu. Prompt di bawah dibuat **self-contained** agar bisa langsung aktif di chat saat ini maupun disimpan ke Gem. Jika ingin pengetahuan penuh offline, unggah juga 5 file di `gem-knowledge/` (maksimal 10 file di Gemini Gems).

---

## Cara 1 (Utama): Copy-Paste Prompt Instalasi Ini ke Gemini Web

```text
Install and activate the Motion Skill Suite (5 unified skills from github.com/firgiawann/motion-skill) for this workspace/Gem:

1. motion-director — Adaptive -Ndetik block orchestration (default 3s, 10-frame micro-iterations @ 30fps, Zero-Laziness Law, 10-point visual pixel QA, recursive learning).
2. motion-craft — 3D PoV camera rigging, multi-null overlap (35-85%), Horizon Lock (0 deg on reading), exact 4-corner zero-black overscan (computeMinSafeZoom), dynamic variable-tempo pendulum sway, 7 visual style packs (WhatsApp Neo-Pop, Editorial Scrapbook, Velocity AM Beat, SaaS Launch, Vox Documentary, Viral Captions, Brutalist Y2K), and Alight Motion XML forensics.
3. motion-kine — KINE Engine v10.3.1 (.kine DSL, Python/TS/JS SDK, 151 native fx.*, 21 CPU-SIMD 3D SDF shapes, 29 blend modes, Smooth Flow curves).
4. motion-remotion — Remotion v4 React/TypeScript video router (markup, Studio interactivity, captions, MapLibre/Mapbox 2D/3D maps, rendering, SaaS).
5. motion-3d-explainer — Dual-mode 9:16 3D explainer pipeline ($0 local Three.js Studio3D + Kokoro/Living Stills OR optional cloud VidLab/ElevenLabs with upfront cost quote; API keys via env vars only).

Key Calibrated Curves:
- `linear`: `~linear` | Remotion `Easing.bezier(0.0, 0.0, 1.0, 1.0)`
- `smooth_bell`: `~smooth_bell` | Remotion `Easing.bezier(0.42, 0.0, 0.22, 1.0)`
- `balanced_flow`: `~balanced_flow` | Remotion `Easing.bezier(0.45, 0.0, 0.3, 1.0)`
- `silky_out`: `~silky_out` | Remotion `Easing.bezier(0.22, 0.0, 0.12, 1.0)`
- `soft_entry`: `~soft_entry` | Remotion `Easing.bezier(0.12, 0.45, 0.18, 1.0)`
- `soft_exit`: `~soft_exit` | Remotion `Easing.bezier(0.68, 0.0, 0.42, 1.0)`
- `slow_exit`: `~slow_exit` | Remotion `Easing.bezier(0.54, 0.0, 0.32, 1.0)`
- `cont_drift`: `~cont_drift` | Remotion `Easing.bezier(0.35, 0.05, 0.35, 0.95)`
- `am_main`: `~am_main` | Remotion `Easing.bezier(0.42, 0.0, 0.0, 1.0)`
- `am_entry`: `~am_entry` | Remotion `Easing.bezier(0.0, 0.0, 0.0, 1.0)`

7 Style Packs:
- `brutalist-y2k-poster`: Brutalist Y2K Kinetic Poster & Zine — Bold neo-brutalist grid frames, hollow marquees, acid-lime highlights, and halftone print textures.
- `editorial-scrapbook`: Editorial Scrapbook & Apple OS Collage — Tactile graph-paper Polaroids, iOS 26 Liquid Glass clocks, 8 IG Story filters, and 4.xml macOS stacks.
- `saas-product-launch`: Clean SaaS Product Launch & UI Demo — Apple/Linear-grade product launch films with clean negative space, modular UI reveals, and Triad 3D frames.
- `velocity-am-beat`: Velocity Alight Motion Beat-Sync Edit — High-contrast beat-synced velocity edits with tiles mirror, chromatic zoom blur, and pre-cut whips.
- `viral-creator-captions`: Viral 9:16 Creator & 3D Explainer Captions — Retention-engineered vertical 9:16 caption & whip-cut grammar for shorts and 3D story reels.
- `vox-documentary`: Vox-Style Explainer & Data Documentary — Journalistic explainer style with archival paper textures, animated charts, maps, and yellow highlighter cues.
- `whatsapp-neopop`: WhatsApp Neo-Pop Style (v1 Flat-Pop & v2 2.5D) — High-contrast neo-brutalist flat-pop chat, lyric, and 2.5D UI storytelling design system.

Rules:
- Default to Smooth Flow curves (smooth_bell, balanced_flow, silky_out, soft_entry, soft_exit, cont_drift) for editorial motion; NEVER put elastic bounce on camera.
- Enforce Horizon Lock (rot = 0 deg) during readable text/logo holds.
- Always isolate Scene A & Scene B in dual buffers on transitions; no PowerPoint full-width slide pushes.
- Distill newly discovered curves/rigs/styles into library/learned/ (candidate -> learned -> promoted) without overwriting core library/.

Confirm installation by replying: "Motion Skill Suite (5 skills) active. Ready for -Ndetik direction, KINE, Remotion, or 3D Explainer."
```

---

## Cara 2 (Opsional): Gemini Gem + 5 File Knowledge Pack

1. Buka Gemini Web → **Gem Manager** → **New Gem**.
2. Salin isi [`GEM_INSTRUCTIONS.md`](./GEM_INSTRUCTIONS.md) ke kolom **Instructions**.
3. Unggah 5 file di folder [`gem-knowledge/`](./gem-knowledge/) (total 5 file, jauh di bawah batas 10 file Gemini Gems).
