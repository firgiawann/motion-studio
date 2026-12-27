# AI Guide — Motion Studio v3.0

Panduan operasional lengkap untuk agen AI (Antigravity, Claude Code, Cursor, OpenCode, Gemini CLI, Gemini Web) dan developer.

## 1. Peta Arsitektur Monorepo

| Lapisan | Lokasi | Peran |
| :--- | :--- | :--- |
| **Agent Skills (6)** | `skills/motion-{director,analyze,craft,kine,remotion,3d}/` | Instruksi ramping (`<=150` baris/SKILL.md) + `references/` mandiri |
| **Engines & CLI** | `packages/kine-engine/`, `packages/motion-studio/`, `packages/motion-sdk/`, `bin/` | KINE v10.3.2 SIMD, CLI `motion` (`window`, `animatic`, `eval-video --finish --pairs-out`, `preview`, `render3d`, dll.), SDK `@motion-studio/sdk` (`./audio` + 5 TSX), `npx` CLI |
| **Universal Library** | `library/{curves,rigs,typography,transitions,styles,3d}/` + `library/learned/` | **120 preset** lintas-engine (12 style pack) tervalidasi JSON Schema + brankas rekursif |
| **Offline Core Assets** | `assets/{fonts,vendor/three,studio3d,luts}/` | Font statis OFL/Apache, Three.js 0.188.0, Studio3D, 16 LUT `.cube` (~5.2 MB) |
| **Integrations** | `integrations/gemini-web/` (6 file `gem-knowledge/`), `plugin.json`, `.claude-plugin/`, `.cursor/` | Adapter siap pakai lintas platform AI |

## 2. Alur Kerja Terpadu (Selaras dengan `motion-director` & `motion-analyze`)

1. **Diagnosa & Brief Intake:** Jalankan `motion doctor --json` sebelum render; tanya hanya keputusan yang belum jelas (maks. 1–3 pertanyaan + rekomendasi). Pilih 1 engine utama lewat **Engine Decision Matrix** (`motion-kine` | `motion-remotion` | opt-in `motion-3d`) dan muat **`motion-craft`** sebagai pendamping koreografi.
2. **Bedah Referensi (`motion-analyze` — Otomatis dipanggil oleh `motion-director`):** Saat user memberi video referensi atau meminta *"bedah/analisis dulu"*, jalankan protokol 6 Lenses + *Slide-Deck Test* (terinspirasi dari `kunchenguid/reav`, MIT): pisahkan **Measured / Seen / Inferred**, bedah segmen kritis `<= 3.0s` via `motion window`, hormati *Zero-Code Teardown Law* bila diminta analisis saja, jalankan **Look-Frame Gate** (1 hero frame berdampingan dengan referensi) sebelum render penuh, dan gunakan `motion animatic` (opsional) untuk verifikasi tempo & batas baca `<= 3 kata/detik`.
3. **Stage 0 Audio Map & Plan:** Petakan beat/onset vokal (`kine audio-analyze`) sebelum memotong scene; gunakan `Edit-in-Place` jika user memberi proyek jadi, dan `Slow-Mo 0.5×/0.25×` untuk referensi cepat.
4. **Build, Preview & Dual-Mode QA:** Bangun bertahap, hasilkan preview standar via `motion preview final.mp4 -o preview.html`, lalu jalankan **Mode 1 Fast Polish** (16-frame + *Transition-Peak QA* `t_cut ± 0.15s`) atau **Mode 2 Strict `-Ndetik`** (strip 10-frame @ 30fps + `motion eval-video render.mp4 --reference ref.mp4 --finish --pairs-out compare-pairs.jpg --min-ssim 0.80`) + **7-item Core Visual QA Gate** (`motion audit-geo`, Living Hold, Horizon Lock, `readableInk`, Zero Badge).
5. **Learn (Opsional):** Panen kurva/rig baru ke `library/learned/candidate/` via `motion learn`, atau catat *gotcha* lapangan permanen di `skills/motion-director/references/field-lessons.md`. Jangan pernah menimpa file inti di `library/<category>/`.

## 3. Verifikasi & CI

```bash
# Validasi seluruh preset & rebuild INDEX.json + MANIFEST.json
.venv/bin/python scripts/build_index.py --dry-run --json

# Test suite motion-studio (presets, harvester/vault, motion-analyze tools, planar tracker3d, FX/SFX, preview shell, Studio3D, frontmatter lint)
.venv/bin/python -W default -m unittest discover -s tests -p "test_*.py" -v

# Test suite KINE Engine v10.3.2
.venv/bin/python -W default -m pytest packages/kine-engine/tests/test_v1032_field_fixes.py packages/kine-engine/tests/test_m0_kine_upgrades.py

# Test suite @motion-studio/sdk & npx CLI
npm run test:sdk && npm run test:cli
```

## 4. Batasan & Kejujuran Teknis

- **Comparative Finish (`eval-video --finish`):** Selalu bersifat komparatif terhadap video referensi (tidak pernah menghukum gaya flat yang disengaja seperti `whatsapp-neopop` atau `swiss-international`).
- **`tracker3d`:** Dekomposisi homografi ke pose 3D hanya valid untuk **scene planar** (meja, layar, poster, atau rotasi murni).
- **Alight Motion Export (`nullobj`, `embedScene`, `hollowbox` quaternion):** Ditandai **experimental** dan diuji round-trip secara terprogram; belum terverifikasi di aplikasi mobile native.
- **API Keys (`VIDLAB_API_KEY`, `ELEVENLABS_API_KEY`):** Hanya dibaca dari environment variable; dilarang keras menulis key ke file proyek atau chat.
