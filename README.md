<p align="center">
  <img src="./docs/assets/logo.svg" alt="motion-studio logo" width="220" />
</p>

<p align="center">
  <img src="./docs/assets/hero.svg" alt="motion-studio Suite v3.0" width="100%" />
</p>

<p align="center">
  <a href="./skills"><img src="https://img.shields.io/badge/Agent_Skills-6_Unified-2CD464?style=flat-square" alt="6 Unified Skills"/></a>
  <a href="./library/INDEX.json"><img src="https://img.shields.io/badge/Universal_Presets-120+-38BDF8?style=flat-square" alt="120+ Presets"/></a>
  <a href="./packages/kine-engine"><img src="https://img.shields.io/badge/KINE_Engine-v10.3.2_SIMD-818CF8?style=flat-square" alt="KINE Engine v10.3.2"/></a>
  <a href="./assets/studio3d"><img src="https://img.shields.io/badge/Studio3D-Three.js_0.188_Offline-F59E0B?style=flat-square" alt="Offline Three.js Studio3D"/></a>
  <a href="./integrations/gemini-web/INSTALL_VIA_PROMPT.md"><img src="https://img.shields.io/badge/Gemini_Web-Prompt_Install-A855F7?style=flat-square" alt="Gemini Web Prompt Install"/></a>
  <a href="https://github.com/RajaskaJanuardani/motion-craft"><img src="https://img.shields.io/badge/Inspired_By-RajaskaJanuardani%2Fmotion--craft_(MIT)-EC4899?style=flat-square" alt="Inspired by RajaskaJanuardani/motion-craft (MIT)"/></a>
  <a href="https://github.com/kunchenguid/reav"><img src="https://img.shields.io/badge/Teardown_Inspired_By-kunchenguid%2Freav_(MIT)-10B981?style=flat-square" alt="Video Teardown Inspired by kunchenguid/reav (MIT)"/></a>
  <a href="./CONTRIBUTING.md"><img src="https://img.shields.io/badge/Open_Collaborator-Welcome-38BDF8?style=flat-square" alt="Open Collaborator Welcome"/></a>
  <a href="https://www.tiktok.com/@saptakusuma03"><img src="https://img.shields.io/badge/KINE_%26_chunked--3s-@saptakusuma03-000000?style=flat-square&logo=tiktok" alt="KINE and chunked-3s by @saptakusuma03"/></a>
  <a href="https://github.com/remotion-dev/remotion"><img src="https://img.shields.io/badge/Remotion-@remotion-0B84F3?style=flat-square" alt="Remotion by @remotion"/></a>
  <a href="https://www.tiktok.com/@id.firgiawan"><img src="https://img.shields.io/badge/Pengembang-@id.firgiawan-38BDF8?style=flat-square&logo=tiktok" alt="Pengembang @id.firgiawan"/></a>
  <a href="https://github.com/firgiawann"><img src="https://img.shields.io/badge/GitHub-@firgiawann-181717?style=flat-square&logo=github" alt="GitHub @firgiawann"/></a>
</p>

> **Kredit & Referensi Utama:**
> - Sebagian besar pola koreografi 3D/grid (*19 Card, Grid & 3D Patterns*), struktur *Brief Intake* & *11-Domain Storyboard*, algoritma kamera C1 *zero-overshoot* (`splineAt` + *velocity motion blur*), kontras otomatis WCAG `readableInk`, validasi geometri *screen-space* (`audit-geo` / `inspectGeometry`), *min-frame* SSIM/PSNR, serta resep *Foley SFX* prosedural diadaptasi dan dipelajari dari **[RajaskaJanuardani/motion-craft](https://github.com/RajaskaJanuardani/motion-craft)** (MIT License).
> - Protokol *Video Reverse Engineering & Teardown* di `motion-analyze` (*6 Lenses*, disiplin bukti *Measured/Seen/Inferred*, *Slide-Deck Test*, `motion window`, *Look-Frame Gate*, analisis *comparative finish* `eval-video --finish --pairs-out`, dan opsional `motion animatic`) diadaptasi dari **[kunchenguid/reav](https://github.com/kunchenguid/reav)** (MIT License).
> - Doktrin kontinuitas transisi *clean-room* di `motion-craft` & `@motion-studio/sdk` (*The Vector Law*, aturan anti-mirror *Z Scale-Sign*, *The Current* & validator `motion audit-seams`, *Size-Scaled Peak Blur*, *Oversized Cursor* `<OversizedCursor />`, serta *Stage Ground White-Flash Guard*) diadaptasi dari **[heygen-com/hyperframes](https://github.com/heygen-com/hyperframes)** (Apache-2.0 License).

> **Kredit Engine:** Kode asli KINE Engine dan chunked-3s dibangun oleh TikTok [@saptakusuma03](https://www.tiktok.com/@saptakusuma03). Remotion berasal dari [@remotion](https://github.com/remotion-dev/remotion).

**`motion-studio` v3.0** adalah suite terpadu **6-Pilar Agent Skills** untuk motion graphics, bedah video referensi (*reverse engineering*), dan studio 3D dalam **monorepo modular 4-lapisan** (`packages/`, `library/`, `assets/`, `skills/`) yang **rekursif** — mampu memanen kurva, rig kamera, dan pola visual baru (termasuk dari XML Alight Motion) lalu menyimpannya ke brankas `library/learned/` melalui gerbang kualitas (`candidate` → `learned` → `promoted`).

---

## Arsitektur & Loop Rekursif

<p align="center">
  <img src="./docs/assets/recursive-loop.svg" alt="4-Stage Adaptive Workflow and Recursive Learning Loop" width="100%" />
</p>

```text
motion-studio/
├── skills/                         # 6 Agent Skills ramping (<=150 baris/SKILL.md + references/)
│   ├── motion-director/            # Production Director: Brief Intake, Engine Matrix, Stage 0, Preview & QA (auto-calls motion-analyze)
│   ├── motion-analyze/             # Video Reverse Engineering: 6 Lenses, Measured/Seen/Inferred, motion window, Look-Frame Gate, animatic
│   ├── motion-craft/               # Choreography: C1 splineAt, Living Hold, 19 Card/Grid/3D, 7 transitions, 12 Style Packs & Foley SFX
│   ├── motion-kine/                # KINE Engine v10.3.2 CPU-SIMD (.kine DSL, Python/TS/JS SDK, Alight Motion, Polaroid 3D, 151 fx.*)
│   ├── motion-remotion/            # Remotion v4 React/TS + @motion-studio/sdk (iOS UI, Liquid Glass, clipping, emoji, maps)
│   └── motion-3d/                  # Opt-in 3D Studio: RGBA 3D props, @remotion/three stages & 9:16/3:4 3D cutaway explainers
├── packages/
│   ├── kine-engine/                # KINE Engine v10.3.2 penuh (C99/OpenMP SIMD + NumPy fallback)
│   ├── motion-studio/              # CLI `motion` terpadu (doctor, plan, window, animatic, library, learn, audit-geo, eval-video, preview, sound, render3d, export)
│   └── motion-sdk/                 # @motion-studio/sdk (zero-dep TypeScript/ESM + pure-JS ./audio + 5 Remotion TSX)
├── library/                        # 120+ preset universal lintas-engine (JSON Schema 2020-12)
│   ├── curves/ rigs/ typography/ transitions/ styles/ 3d/
│   └── learned/                    # Brankas belajar rekursif (candidate -> learned -> promoted)
├── assets/                         # Aset inti offline (~5.2 MB < 10 MB budget)
│   ├── fonts/                      # 6 font statis OFL/Apache (Arimo, Inter, Space Grotesk, JetBrains Mono)
│   ├── vendor/three/               # Three.js 0.188.0 offline + GLTFLoader + PROVENANCE.json
│   ├── studio3d/                   # Runtime WebGL headless (kontrak window.STORY / setT / READY)
│   └── luts/                       # 16 file 3D LUT (.cube)
├── integrations/gemini-web/        # Prompt instalasi Gemini Web + paket fallback 6 file Gem
└── scripts/build_index.py          # Validator schema & generator INDEX.json + MANIFEST.json
```

---

## Showcase Nyata (Dirender Langsung dari Engine Repo Ini)

### 1. Kalibrasi Kurva Analitik (`KINE v10.3.2` + `@motion-studio/sdk`)
<p align="center">
  <img src="./docs/assets/showcase_curves.png" alt="Calibrated Curve Telemetry" width="96%" />
</p>

### 2. Visual Style Packs Lintas-Engine (`library/styles/*.json` — 12 Style Packs)
<p align="center">
  <img src="./docs/assets/showcase_styles.png" alt="Cross-Engine Visual Style Packs" width="96%" />
</p>

### 3. Renderer 3D Cutaway Offline (`assets/studio3d/` — Three.js 0.188.0 + Headless Chrome SwiftShader)
<p align="center">
  <img src="./docs/assets/showcase_3d_cutaway.png" alt="Offline Three.js 3D Cutaway Studio" width="90%" />
</p>

### 4. Cinematic Motion Graphics Showcase (`examples/showcase-15s/`)
<p align="center">
  <img src="./examples/showcase-15s/preview.gif" alt="Motion Studio v3.0 Cinematic 16:9 Showcase" width="88%" />
</p>

Dirender murni CPU-only dengan **KINE Engine v10.3.2**:
- **Cinematic 16:9 Preview GIF** ([`examples/showcase-15s/build_cinematic_gif.py`](./examples/showcase-15s/build_cinematic_gif.py)): 4 babak (`Dark-Studio Aura` → `cam3d Polaroid Parallax` → `90° Blueprint Roll` → `Liquid Glass Specular Card`).
- **Full 15s Vertical Reel + `$0` Audio** ([`examples/showcase-15s/build_showcase.py`](./examples/showcase-15s/README.md)): 5 babak (`Oversized Cursor`, `cam3d Polaroid Room`, `Swiss Fast Cycling`, `90° Roll box=(3600,3600)`, `Dark-Studio Glass Finale`, plus `$0` BGM & 20 Foley SFX — `motion audit-seams` PASS 4/4).

---

## 6 Unified Skills (Arsitektur 6-Pilar v3.0)

| Skill (6-Pilar) | Asal / Cakupan | Fokus Utama |
| :--- | :--- | :--- |
| **[`motion-director`](./skills/motion-director/SKILL.md)** | `chunked-3s` | **Production Director** — Brief Intake & 11-Domain Storyboard, Engine Decision Matrix, Stage 0 Audio Map, `motion preview`, Dual-Mode QA (`t_cut ± 0.15s`), & otomatis memanggil `motion-analyze` untuk bedah referensi |
| **[`motion-analyze`](./skills/motion-analyze/SKILL.md)** | **NEW** *(adapted from [`kunchenguid/reav`](https://github.com/kunchenguid/reav), MIT)* | **Video Reverse Engineering & Teardown** — 6 Lenses + *Slide-Deck Test*, disiplin bukti *Measured/Seen/Inferred*, `motion window`, *Look-Frame Gate*, `eval-video --finish --pairs-out`, & opsional `motion animatic` |
| **[`motion-craft`](./skills/motion-craft/SKILL.md)** | `motion-camera-craft`, `style-whatsapp`, `style-editorial-scrapbook` | **Choreography & Aesthetics** — C1 zero-overshoot `splineAt`, `microBob` Living Hold, 19 Card/Grid/3D patterns, 7 transitions, WCAG `readableInk`, 17 Foley SFX + 5 BGM moods, AM XML & **12 Style Packs** |
| **[`motion-kine`](./skills/motion-kine/SKILL.md)** | `kine` | **KINE Engine v10.3.2 CPU-SIMD** — `.kine` DSL / Python / TS / JS SDK, Alight Motion remakes, Polaroid 3D, 151 `fx.*`, 21 SDF 3D SIMD, `cam3d`, `flow-audit`, `-deactive` |
| **[`motion-remotion`](./skills/motion-remotion/SKILL.md)** | `remotion-best-practices` | **Remotion v4 React/TS** — Preferred untuk iOS/macOS UI, Liquid Glass, complex clipping, emoji & peta 2D/3D + `@motion-studio/sdk` + fallback standalone |
| **[`motion-3d`](./skills/motion-3d/SKILL.md)** | `motion-3d-explainer`, `3d-science-shorts`, `explainer3d-reel` | **Opt-in 3D Studio** — RGBA 3D props, `@remotion/three` stages, & 9:16 / 3:4 3D cutaway explainers (`$0` lokal Three.js + Living Stills atau hybrid cloud dengan quote di depan) |

---

## Instalasi per Platform AI

### Instalasi Cepat via `npx` (Langsung dari GitHub — Interaktif & Auto-Check)
Pilih lokasi instalasi (`Claude Code`, `Cursor`, `Antigravity/OpenCode`, `Gemini CLI`, `Gemini Web`, atau folder kustom) + deteksi otomatis environment (`local_interactive` vs `headless_vm`) dan tools lokal (`ffmpeg`, browser, `Python`, `kine-engine v10.3.2`):

```bash
# Mode interaktif (cek environment -> pilih target & skill dengan deskripsi ramah pemula)
npx github:firgiawann/motion-studio

# Cek environment, daftar skill, atau install non-interaktif:
npx github:firgiawann/motion-studio doctor
npx github:firgiawann/motion-studio list
npx github:firgiawann/motion-studio install --target claude --yes
npx github:firgiawann/motion-studio gemini-web

# Live Localhost Studio Workbench (Desktop / IDE lokal — responsif desktop & mobile):
npx github:firgiawann/motion-studio init ./my-edit --aspect 9:16 --mode music-amv
npx github:firgiawann/motion-studio studio ./my-edit --port 4310
```

> **Kenapa pakai `motion studio` di Desktop/IDE Lokal?**
> - **Hemat Token AI:** Setelah agent menyusun komposisi, kamu bisa mengganti placeholder foto, klip video AMV/PMV, audio/BGM, teks, dan warna langsung dari sidebar **Slots & Assets** (`assets/`, `audio/`, `project.json`), mengecek hasilnya secara *real-time*, lalu klik **Export MP4** (`Draft 540p` / `HD 1080p` / `Master CRF 16`, `24`/`30`/`60 fps`, `Clean Frame` vs `35mm Finish`) untuk merender langsung secara lokal di mesin kamu **tanpa menghabiskan token AI untuk re-render berulang-ulang**.
> - **Adaptif per Environment:** Di **Gemini Web** (`headless_vm`), agent otomatis langsung merender MP4; di **Antigravity Desktop / Claude Code / OpenCode / Cursor** (`local_interactive`), agent menanyakan apakah kamu mau preview dulu di Workbench atau langsung export MP4.
> - **4 Creative Modes (`music-amv`, `editorial-story`, `product-explainer`, opt-in `clipper-captions`):** Editan **AMV / PMV / Velocity** otomatis bebas dari aturan kaku SaaS/klipper (tanpa subtitle kotak klipper, pill WCAG, kursor nyasar, atau *Horizon Lock* kaku).

<details>
<summary><strong>Gemini Web (Instalasi Via Prompt) &amp; Gem Knowledge Pack</strong></summary>

1. Buka [`integrations/gemini-web/INSTALL_VIA_PROMPT.md`](./integrations/gemini-web/INSTALL_VIA_PROMPT.md).
2. Salin blok prompt self-contained dan tempel langsung di Gemini Web (atau jalankan `npx github:firgiawann/motion-studio gemini-web`).
3. *(Opsional untuk Gemini Gem)* Tempel [`GEM_INSTRUCTIONS.md`](./integrations/gemini-web/GEM_INSTRUCTIONS.md) dan unggah 6 file di [`integrations/gemini-web/gem-knowledge/`](./integrations/gemini-web/gem-knowledge/).

</details>

<details>
<summary><strong>Clone Monorepo Penuh (Antigravity, Claude Code, Cursor, OpenCode &amp; Gemini CLI)</strong></summary>

Clone repo dan jalankan installer satu perintah:
```bash
git clone https://github.com/firgiawann/motion-studio.git
cd motion-studio
./install.sh
source .venv/bin/activate
```
Adapter sudah tersedia otomatis di root:
- **Antigravity:** [`plugin.json`](./plugin.json), [`rules/AGENTS.md`](./rules/AGENTS.md), `skills/motion-*/SKILL.md`
- **Claude Code:** [`.claude-plugin/plugin.json`](./.claude-plugin/plugin.json), [`CLAUDE.md`](./CLAUDE.md)
- **OpenCode:** [`AGENTS.md`](./AGENTS.md), `skills/motion-*/SKILL.md`
- **Cursor:** [`.cursor/rules/motion-studio.mdc`](./.cursor/rules/motion-studio.mdc)
- **Gemini CLI:** [`gemini-extension.json`](./gemini-extension.json), [`GEMINI.md`](./GEMINI.md)

</details>

---

## Contoh Cepat CLI (`motion` & `kine`)

Semua perintah `motion` mendukung `--json` dan `--dry-run`:

```bash
# Cek kesehatan lingkungan (ffmpeg, Chrome, SIMD, font, budget aset <10 MB)
motion doctor --json

# Buat rencana blok adaptif -2detik dengan sub-iterasi 10 frame
motion plan --dur 10 --block 2 --style whatsapp-neopop --json

# Bedah segmen video referensi (<= 3.0s) frame-per-frame + ukur diff_prev & motion_at_beats
motion window ref.mp4 1.0 3.0 -o win_out/ --beats beats.json --json

# Render timing animatic cepat + EDL CSV & cek batas baca (<= 3 kata/detik)
motion animatic recipe.json -o animatic.mp4 --json

# Jelajahi 120+ preset universal
motion library --category curves --json

# Panen kurva & null rig dari XML Alight Motion ke brankas rekursif
motion learn am-xml project.xml --license MIT --json
motion learn list --stage candidate --json
motion learn promote <entry_id> --json

# Hitung overscan aman anti-pinggiran-hitam
motion overscan --width 1080 --height 1920 --roll 4.0 --yaw 5.0 --blur 3.0 --json

# Sintesis $0 BGM multi-mood & Foley SFX berbasis event (tanpa aset WAV biner!)
motion sound bed --mood keynote --dur 12 -o bgm_keynote.wav --json
motion sound sfx --sfx-type ink_stamp -o drop_thump.wav --json

# Audit geometri screen-space (anti-clipping & tabrakan subtitle), kontinuitas transisi (Vector Law & Z Scale-Sign), + SSIM/PSNR & Comparative Finish
motion audit-geo geometry.json --require-complete --json
motion audit-seams ledger.json --json
motion eval-video render.mp4 --reference ref.mp4 --finish --pairs-out compare-pairs.jpg --min-ssim 0.80 --json

# Buat Web Preview HTML standar (Dark Studio Glass, Zero Badge di kanvas, speed 0.25x/0.5x/1x, step -1f/+1f)
motion preview final.mp4 -o preview.html --title "My Edit"

# Render frame 3D cutaway offline via Three.js 0.188.0 + Chrome SwiftShader
motion render3d story.json -o out_frames/ --times 0.0,1.5,3.0

# Alias KINE Engine v10.3.2 tetap aktif penuh
kine --version
```

- **Baru pertama kali pakai / bukan programmer?** Mulai dari **[`docs/QUICKSTART_AWAM.md`](./docs/QUICKSTART_AWAM.md)** (panduan bahasa santai, kapan mention skill apa, dan 6 contoh chat sehari-hari siap *copy-paste*).
- **Panduan lengkap & CLI:** Lihat **[`docs/USER_PLAYBOOK.md`](./docs/USER_PLAYBOOK.md)** dan referensi teknis agen di [`AI_GUIDE.md`](./AI_GUIDE.md).

---

## Lisensi & Atribusi

Dilisensikan di bawah **MIT License**.
- Pola koreografi 3D/grid, algoritma C1 zero-overshoot `splineAt`, `readableInk`, validasi geometri screen-space, serta resep Foley prosedural diadaptasi dengan penuh penghargaan dari [RajaskaJanuardani/motion-craft](https://github.com/RajaskaJanuardani/motion-craft) (MIT License).
- Metodologi *Video Reverse Engineering & Teardown* (`motion-analyze`: 6 Lenses, disiplin bukti Measured/Seen/Inferred, Slide-Deck Test, Window Inspector, Look-Frame Gate, comparative finish & animatic) diadaptasi dengan penuh penghargaan dari [kunchenguid/reav](https://github.com/kunchenguid/reav) (MIT License).
- Doktrin kontinuitas transisi *clean-room* (*The Vector Law*, aturan anti-mirror *Z Scale-Sign*, *The Current* & validator `motion audit-seams`, *Size-Scaled Peak Blur*, *Oversized Cursor* `<OversizedCursor />`, serta *Stage Ground White-Flash Guard*) diadaptasi dengan penuh penghargaan dari [heygen-com/hyperframes](https://github.com/heygen-com/hyperframes) (Apache-2.0 License).

