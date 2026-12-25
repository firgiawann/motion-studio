# AI Guide — Motion Studio v2.5

Panduan operasional lengkap untuk agen AI (Antigravity, Claude Code, Cursor, OpenCode, Gemini CLI, Gemini Web) dan developer.

## 1. Peta Arsitektur Monorepo

| Lapisan | Lokasi | Peran |
| :--- | :--- | :--- |
| **Agent Skills (5)** | `skills/motion-{director,craft,kine,remotion,3d-explainer}/` | Instruksi ramping (`<=150` baris/SKILL.md) + `references/` mandiri |
| **Engines & CLI** | `packages/kine-engine/`, `packages/motion-studio/`, `packages/motion-sdk/`, `bin/` | KINE v10.3.2 SIMD, CLI `motion`, SDK `@motion-studio/sdk` (`./audio` + 5 TSX), `npx` CLI |
| **Universal Library** | `library/{curves,rigs,typography,transitions,styles,3d}/` + `library/learned/` | **120 preset** lintas-engine (12 style pack) tervalidasi JSON Schema + brankas rekursif |
| **Offline Core Assets** | `assets/{fonts,vendor/three,studio3d,luts}/` | Font statis OFL/Apache, Three.js 0.188.0, Studio3D, 16 LUT `.cube` (~5.2 MB) |
| **Integrations** | `integrations/gemini-web/`, `plugin.json`, `.claude-plugin/`, `.cursor/` | Adapter siap pakai lintas platform AI |

## 2. Alur Kerja Terpadu (Selaras dengan `motion-director`)

1. **Diagnosa & Brief Intake:** Jalankan `motion doctor --json` sebelum render; tanya hanya keputusan yang belum jelas (maks. 1–3 pertanyaan + rekomendasi). Pilih 1 engine utama lewat **Engine Decision Matrix** dan muat **`motion-craft`** sebagai pendamping koreografi.
2. **Stage 0 Audio Map & Plan:** Petakan beat/onset vokal (`kine audio-analyze`) sebelum memotong scene; gunakan `Edit-in-Place` jika user memberi proyek jadi, dan `Slow-Mo 0.5×/0.25×` untuk referensi cepat.
3. **Build, Preview & Dual-Mode QA:** Bangun bertahap, hasilkan preview standar via `motion preview final.mp4 -o preview.html`, lalu jalankan **Mode 1 Fast Polish** (16-frame + *Transition-Peak QA* `t_cut ± 0.15s`) atau **Mode 2 Strict `-Ndetik`** (strip 10-frame @ 30fps + `motion eval-video` min-frame SSIM/PSNR) + **7-item Core Visual QA Gate** (`motion audit-geo`, Living Hold, Horizon Lock, `readableInk`, Zero Badge).
4. **Learn (Opsional):** Panen kurva/rig baru ke `library/learned/candidate/` via `motion learn`, atau catat *gotcha* lapangan permanen di `skills/motion-director/references/field-lessons.md`. Jangan pernah menimpa file inti di `library/<category>/`.

## 3. Verifikasi & CI

```bash
# Validasi seluruh preset & rebuild INDEX.json + MANIFEST.json
.venv/bin/python scripts/build_index.py --dry-run --json

# Test suite motion-studio (presets, harvester/vault, planar tracker3d, FX/SFX, preview shell, Studio3D, frontmatter lint)
.venv/bin/python -W default -m unittest discover -s tests -p "test_*.py" -v

# Test suite KINE Engine v10.3.2
.venv/bin/python -W default -m pytest packages/kine-engine/tests/test_v1032_field_fixes.py packages/kine-engine/tests/test_m0_kine_upgrades.py

# Test suite @motion-studio/sdk & npx CLI
npm run test:sdk && npm run test:cli
```

## 4. Batasan & Kejujuran Teknis

- **`tracker3d`:** Dekomposisi homografi ke pose 3D hanya valid untuk **scene planar** (meja, layar, poster, atau rotasi murni).
- **Alight Motion Export (`nullobj`, `embedScene`, `hollowbox` quaternion):** Ditandai **experimental** dan diuji round-trip secara terprogram; belum terverifikasi di aplikasi mobile native.
- **API Keys (`VIDLAB_API_KEY`, `ELEVENLABS_API_KEY`):** Hanya dibaca dari environment variable; dilarang keras menulis key ke file proyek atau chat.
