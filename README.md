<p align="center">
  <img src="./docs/assets/hero.svg" alt="motion-studio Suite v2.1" width="100%" />
</p>

<p align="center">
  <a href="./skills"><img src="https://img.shields.io/badge/Agent_Skills-5_Unified-2CD464?style=flat-square" alt="5 Unified Skills"/></a>
  <a href="./library/INDEX.json"><img src="https://img.shields.io/badge/Universal_Presets-105+-38BDF8?style=flat-square" alt="105+ Presets"/></a>
  <a href="./packages/kine-engine"><img src="https://img.shields.io/badge/KINE_Engine-v10.3.2_SIMD-818CF8?style=flat-square" alt="KINE Engine v10.3.2"/></a>
  <a href="./assets/studio3d"><img src="https://img.shields.io/badge/Studio3D-Three.js_0.188_Offline-F59E0B?style=flat-square" alt="Offline Three.js Studio3D"/></a>
  <a href="./integrations/gemini-web/INSTALL_VIA_PROMPT.md"><img src="https://img.shields.io/badge/Gemini_Web-Prompt_Install-A855F7?style=flat-square" alt="Gemini Web Prompt Install"/></a>
</p>

**`motion-studio`** adalah reinkarnasi terpadu dari 8 skill motion graphics & 3D explainer menjadi **monorepo modular 4-lapisan** (`packages/`, `library/`, `assets/`, `skills/`) yang **rekursif** — mampu memanen kurva, rig kamera, dan pola visual baru (termasuk dari XML Alight Motion) lalu menyimpannya ke brankas `library/learned/` melalui gerbang kualitas (`candidate` → `learned` → `promoted`).

---

## Arsitektur & Loop Rekursif

<p align="center">
  <img src="./docs/assets/recursive-loop.svg" alt="4-Stage Adaptive Workflow and Recursive Learning Loop" width="100%" />
</p>

```text
motion-studio/
├── skills/                         # 5 Agent Skills ramping (<=150 baris/SKILL.md + references/)
│   ├── motion-director/            # Orkestrasi blok -Ndetik, 10-frame QA & loop motion learn
│   ├── motion-craft/               # Kamera 3D PoV, overscan, 7 style pack, AM XML & planar 3D
│   ├── motion-kine/                # KINE Engine v10.3.2 (DSL, Python/TS/JS SDK, 151 fx.*)
│   ├── motion-remotion/            # Router Remotion v4 + @motion-studio/sdk
│   └── motion-3d-explainer/        # Dual-mode explainer 9:16 ($0 lokal Three.js / hybrid cloud)
├── packages/
│   ├── kine-engine/                # KINE Engine v10.3.2 penuh (C99/OpenMP SIMD + NumPy fallback)
│   ├── motion-studio/              # CLI `motion` terpadu (doctor, plan, library, learn, render3d...)
│   └── motion-sdk/                 # @motion-studio/sdk (zero-dep TypeScript/ESM)
├── library/                        # 105+ preset universal lintas-engine (JSON Schema 2020-12)
│   ├── curves/ rigs/ typography/ transitions/ styles/ 3d/
│   └── learned/                    # Brankas belajar rekursif (candidate -> learned -> promoted)
├── assets/                         # Aset inti offline (~5.2 MB < 10 MB budget)
│   ├── fonts/                      # 6 font statis OFL/Apache (Arimo, Inter, Space Grotesk, JetBrains Mono)
│   ├── vendor/three/               # Three.js 0.188.0 offline + GLTFLoader + PROVENANCE.json
│   ├── studio3d/                   # Runtime WebGL headless (kontrak window.STORY / setT / READY)
│   └── luts/                       # 16 file 3D LUT (.cube)
├── integrations/gemini-web/        # Prompt instalasi Gemini Web + paket fallback 5 file Gem
└── scripts/build_index.py          # Validator schema & generator INDEX.json + MANIFEST.json
```

---

## Showcase Nyata (Dirender Langsung dari Engine Repo Ini)

### 1. Kalibrasi Kurva Analitik (`KINE v10.3.2` + `@motion-studio/sdk`)
<p align="center">
  <img src="./docs/assets/showcase_curves.png" alt="Calibrated Curve Telemetry" width="96%" />
</p>

### 2. 7 Visual Style Packs Lintas-Engine (`library/styles/*.json`)
<p align="center">
  <img src="./docs/assets/showcase_styles.png" alt="7 Pre-Seeded Cross-Engine Style Packs" width="96%" />
</p>

### 3. Renderer 3D Cutaway Offline (`assets/studio3d/` — Three.js 0.188.0 + Headless Chrome SwiftShader)
<p align="center">
  <img src="./docs/assets/showcase_3d_cutaway.png" alt="Offline Three.js 3D Cutaway Studio" width="90%" />
</p>

---

## 5 Unified Skills (Pengganti 8 Skill Lama)

| Skill Baru | Menggantikan | Fokus Utama |
| :--- | :--- | :--- |
| **[`motion-director`](./skills/motion-director/SKILL.md)** | `chunked-3s` | Perencanaan blok `-Ndetik` (default 3s), sub-iterasi 10 frame @ 30fps, QA piksel 10 poin & loop `motion learn` |
| **[`motion-craft`](./skills/motion-craft/SKILL.md)** | `motion-camera-craft`, `style-whatsapp`, `style-editorial-scrapbook` | Rig kamera 3D PoV, `computeMinSafeZoom`, pendulum sway, tracker planar 3D, AM XML, 7 style pack, FX & SFX `$0` |
| **[`motion-kine`](./skills/motion-kine/SKILL.md)** | `kine` | Engine KINE v10.3.2 (`packages/kine-engine/`), 151 `fx.*`, 21 SDF 3D SIMD, `cam3d`, `flow-audit`, `-deactive` |
| **[`motion-remotion`](./skills/motion-remotion/SKILL.md)** | `remotion-best-practices` | Router Remotion v4 lengkap (markup, Studio, captions, peta 2D/3D, SaaS) + `@motion-studio/sdk` |
| **[`motion-3d-explainer`](./skills/motion-3d-explainer/SKILL.md)** | `3d-science-shorts`, `explainer3d-reel` | Dual-mode 9:16: `$0` lokal (`assets/studio3d` + Living Stills) atau hybrid cloud VidLab/ElevenLabs dengan quote biaya di depan |

---

## Instalasi per Platform AI

<details open>
<summary><strong>Gemini Web (Instalasi Via Prompt — Utama) &amp; Gem Knowledge Pack</strong></summary>

1. Buka [`integrations/gemini-web/INSTALL_VIA_PROMPT.md`](./integrations/gemini-web/INSTALL_VIA_PROMPT.md).
2. Salin blok prompt self-contained dan tempel langsung di Gemini Web (atau gunakan fitur **Import Code** ke repo `firgiawann/motion-studio`).
3. *(Opsional untuk Gemini Gem)* Tempel [`GEM_INSTRUCTIONS.md`](./integrations/gemini-web/GEM_INSTRUCTIONS.md) dan unggah 5 file di [`integrations/gemini-web/gem-knowledge/`](./integrations/gemini-web/gem-knowledge/).

</details>

<details>
<summary><strong>Antigravity, Claude Code, Cursor, OpenCode &amp; Gemini CLI</strong></summary>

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

# Jelajahi 105+ preset universal
motion library --category curves --json

# Panen kurva & null rig dari XML Alight Motion ke brankas rekursif
motion learn am-xml project.xml --license MIT --json
motion learn list --stage candidate --json
motion learn promote <entry_id> --json

# Hitung overscan aman anti-pinggiran-hitam
motion overscan --width 1080 --height 1920 --roll 4.0 --yaw 5.0 --blur 3.0 --json

# Render frame 3D cutaway offline via Three.js 0.188.0 + Chrome SwiftShader
motion render3d story.json -o out_frames/ --times 0.0,1.5,3.0

# Alias KINE Engine v10.3.2 tetap aktif penuh
kine --version
```

Lihat **[`docs/USER_PLAYBOOK.md`](./docs/USER_PLAYBOOK.md)** untuk panduan lengkap fungsi, *mention prompt* (bedah referensi, bikin dari nol, belajar rekursif, sampai export), dan template prompt siap pakai — serta [`AI_GUIDE.md`](./AI_GUIDE.md) untuk referensi teknis agen AI.
