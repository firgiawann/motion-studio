# AI Guide — Motion Skill Suite v2.1

Panduan operasional lengkap untuk agen AI (Antigravity, Claude Code, Cursor, OpenCode, Gemini CLI, Gemini Web) dan developer.

## 1. Peta Arsitektur Monorepo

| Lapisan | Lokasi | Peran |
| :--- | :--- | :--- |
| **Agent Skills (5)** | `skills/motion-{director,craft,kine,remotion,3d-explainer}/` | Instruksi ramping (`<=150` baris/SKILL.md) + `references/` |
| **Engines & CLI** | `packages/kine-engine/`, `packages/motion-studio/`, `packages/motion-sdk/` | KINE v10.3.2 SIMD, CLI `motion`, SDK `@motion-studio/sdk` |
| **Universal Library** | `library/{curves,rigs,typography,transitions,styles,3d}/` + `library/learned/` | 105+ preset lintas-engine tervalidasi JSON Schema + brankas rekursif |
| **Offline Core Assets** | `assets/{fonts,vendor/three,studio3d,luts}/` | Font statis OFL/Apache, Three.js 0.188.0, Studio3D, 16 LUT `.cube` (~5.2 MB) |
| **Integrations** | `integrations/gemini-web/`, `plugin.json`, `.claude-plugin/`, `.cursor/` | Adapter siap pakai lintas platform AI |

## 2. Alur Kerja 4-Tahap

1. **Diagnosa:** Jalankan `motion doctor --json` sebelum render.
2. **Plan (`motion plan`):** Pecah durasi ke blok `-Ndetik` (default 3s @ 30fps, 10 frame/strip). Pilih style pack dari `library/styles/*.json`.
3. **Build & Audit:** Bangun 1 blok per iterasi; cek 10 poin QA piksel (Smooth Flow, Multi-Null Overlap 35–85%, Horizon Lock `0°`, zero-black overscan, native tracking, Clean Space First, exact frame/audio parity).
4. **Learn (`motion learn`):** Panen kurva/rig baru ke `library/learned/candidate/`, promosikan via `motion learn promote` setelah verifikasi. Jangan pernah menimpa file inti di `library/<category>/`.

## 3. Verifikasi & CI

```bash
# Validasi seluruh preset & rebuild INDEX.json + MANIFEST.json
.venv/bin/python scripts/build_index.py --dry-run --json

# Test suite motion-studio (presets, harvester/vault, planar tracker3d, FX/SFX, Studio3D headless, frontmatter lint)
.venv/bin/python -W default -m unittest discover -s tests -p "test_*.py" -v

# Test suite KINE Engine v10.3.2 (termasuk Pillow 13 multiline & NumPy fallback)
.venv/bin/python -W default -m unittest discover -s packages/kine-engine/tests -p "test_*.py"

# Test suite @motion-studio/sdk
npm --prefix packages/motion-sdk test
```

## 4. Batasan & Kejujuran Teknis

- **`tracker3d`:** Dekomposisi homografi ke pose 3D hanya valid untuk **scene planar** (meja, layar, poster, atau rotasi murni).
- **Alight Motion Export (`nullobj`, `embedScene`, `hollowbox` quaternion):** Ditandai **experimental** dan diuji round-trip secara terprogram; belum terverifikasi di aplikasi mobile native.
- **API Keys (`VIDLAB_API_KEY`, `ELEVENLABS_API_KEY`):** Hanya dibaca dari environment variable; dilarang keras menulis key ke file proyek atau chat.
