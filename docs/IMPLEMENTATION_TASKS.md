# Runbook Implementasi untuk Gemini Neon

## Aturan wajib
1. Kerjakan task berurutan. Satu modul per generasi, jangan file raksasa.
2. Test-first: buat test yang gagal, lalu implementasi, lalu jalankan test. Gagal = berhenti dan perbaiki.
3. BACA kode yang ada sebelum menulis. Dilarang mengarang API: `curves.py`, `am_interop.py`, `render.py`, `sound.py`, `build.py`.
4. Satu commit per milestone. Jangan push kalau test merah.
5. API key hanya lewat env var (VIDLAB_API_KEY, ELEVENLABS_API_KEY), jangan ditulis ke file.
6. SKILL.md: `name` == nama folder, `description` <=1024 karakter, isi <=150 baris, detail di `references/`.
7. Pin versi dependensi + checksum. Tandai langkah yang butuh jaringan.
8. Semua command CLI punya `--json` dan `--dry-run`.

## Berhenti dan tanya user jika
- Ragu soal lisensi (font, preset eksternal)
- Chrome / ffmpeg tidak tersedia
- Test baseline gagal sebelum perubahan apa pun
- Budget assets >10 MB

## Setup lingkungan
python3 -m venv .venv && . .venv/bin/activate
pip install numpy pillow opencv-python-headless scipy fonttools defusedxml
sudo apt-get install -y ffmpeg

## M0 - Relokasi KINE (DoD: test hijau)
- T0.1 Jalankan baseline: `python3 -W default -m unittest discover -s skills/kine/tests -p "test_*.py"`. Catat hasil.
- T0.2 `git mv skills/kine packages/kine-engine` (tanpa edit isi). Jalankan ulang test dengan path baru. Commit.
- T0.3 Putuskan versi: tetap 10.3.x atau bump konsisten di `kine/__init__.py`, `pyproject.toml`, docstring, test.
- T0.4 Alias CLI `kine` tetap ada. Tambah test fallback numpy bila `libkine_simd.so` tidak ada.
- T0.5 `install.sh`: buat venv, compile SIMD (fallback), jalankan `motion doctor`.

## M1 - Library + vault learned (DoD: schema test hijau)
- T1.1 `library/schemas/*.json` (preset universal: kine/remotion/three/am) + contoh.
- T1.2 `scripts/build_index.py` -> `library/INDEX.json`, `MANIFEST.json`.
- T1.3 `library/learned/{candidate,...}`, `journal.jsonl` (provenance, lisensi, hash).
- T1.4 `motion learn list|stats|promote`: validasi schema, dedup hash, tidak menimpa `library/` inti, batas ukuran vault.
- T1.5 `motion doctor`.

## M2 - Studio 3D vertical slice (DoD: 1 frame PNG ter-render)
- T2.1 Bangun `assets/studio3d` (importmap, three.module.min.js, lampu/environment). Pertahankan kontrak `window.STORY`, `CLOCK`, `setT(t)`, `READY`, `ERR`.
- T2.2 Hubungkan `render.py` (flag swiftshader, `--allow-file-access-from-files`). Subset `story.json` minimal dulu.
- T2.3 Rewire path font di explainer3d (`assets/fonts`). Font statis (bukan variable) + lisensi OFL.
- T2.4 Test dengan `skipUnless(chrome)`.

## M3 - Tracker + AM harvester (DoD: test sintetis hijau)
- T3.1 `tracker3d`: homography, hanya scene planar; validasi reprojection <=1.5 px pada sekuens sintetis; OpenCV opsional.
- T3.2 `am_harvester`: defusedxml + batas ukuran. Export nullobj/embedScene/hollowbox = EXPERIMENTAL, uji round-trip saja.
- T3.3 `typography`, `fx_assets`, `sound`.

## M4 - Skill + adapter + Gemini (DoD: lint frontmatter lulus)
- T4.1 5 skill: motion-director, motion-craft, motion-kine, motion-remotion, motion-3d-explainer.
- T4.2 Adapter: AGENTS.md, CLAUDE.md, GEMINI.md, `.claude-plugin/plugin.json`, `.cursor/rules/*.mdc`, `plugin.json` Antigravity.
- T4.3 `integrations/gemini-web/INSTALL_VIA_PROMPT.md` (self-contained) + fallback 5 file `.md`.
- T4.4 Hapus 8 skill lama HANYA setelah parity terverifikasi.

## M5 - README + visual + CI (DoD: CI hijau)
- T5.1 Render 3 showcase PNG, periksa visual.
- T5.2 README (hero SVG, loop rekursif SVG, install per platform).
- T5.3 GitHub Actions: lint, validasi schema, unit test, lint frontmatter.
- T5.4 Update `AI_GUIDE.md`, `MANIFEST.json`; push ke `main`.
