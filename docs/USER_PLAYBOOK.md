# Panduan Lengkap Pengguna & AI: Fungsi, Mention Prompt & Workflow (`motion-studio` v2.1)

> **Baru pertama kali pakai atau belum terbiasa dengan istilah teknis?** Mulai dari **[Panduan Super Simpel untuk Pemula (`QUICKSTART_AWAM.md`)](./QUICKSTART_AWAM.md)** — alur 4 langkah santai, terjemahan jargon sehari-hari, dan 6 contoh chat siap copy-paste tanpa bahasa programmer!

Dokumen ini adalah buku pegangan praktis agar kamu (baik pemula maupun *power user*) dan AI tahu persis **harus mention skill/flag apa**, **fungsi apa saja yang tersedia**, dan **alur kerja lengkap** dari bedah referensi, bikin dari nol, belajar rekursif, sampai preview & export final.

---

## 1. Cheat Sheet Cepat: "Mau Ngapain → Mention Apa?"

> **Aturan emas untuk pemula:** Kalau bingung memilih engine, cukup mention **`@motion-director`** saja — AI otomatis memilihkan engine, gaya visual, dan alur kerja yang paling pas.

| Tujuan Kamu | Skill yang Di-mention | Flag / Keyword Opsional (*Power User*) |
| :--- | :--- | :--- |
| **Baru mulai / bikin video dari nol, gak tau pakai engine apa** | `@motion-director` | Ceritakan ide bebas; AI tanya max 1–3 hal penting dulu (*Brief Intake*) |
| **Tampilan iPhone, chat WhatsApp/iMessage, Liquid Glass, atau peta** | `@motion-remotion` + `@motion-craft` | `@motion-studio/sdk`, `--scale=1.5` (render 1080p60), MapLibre/Mapbox/Cesium |
| **Edit cepat ala Alight Motion, Polaroid 3D, atau beat-sync 2D/2.5D** | `@motion-kine` + `@motion-craft` | `-python` / `-typescript` / `-javascript`, 12 style pack (`editorial-scrapbook`, `velocity-am-beat`, dll.) |
| **Ganti gaya warna, font, SFX, atau poles transisi biar gak kaku** | `@motion-craft` | `Living Hold`, 12 style pack, 19 pola Card/Grid/3D, `motion sound sfx` |
| **Bedah video referensi dulu (analisis tanpa langsung coding)** | `@motion-director` + `@motion-kine` | `-1detik` / `-2detik` / `-3detik`, `"analisis aja dulu, jangan dulu buat video"` |
| **Remake / tiru video referensi secara presisi** | `@motion-director` + `@motion-craft` + `@motion-kine` | `-1detik` / `-3detik`, *Slow-Mo Dissection* (`0.5×`/`0.25×`), `motion eval-video` |
| **Bikin video Explainer 3D gratis `$0` (lokal) atau tambah objek 3D** | `@motion-3d-explainer` | `"mode lokal $0"`, `assets/studio3d` (Three.js), `living stills`, atau prop 3D RGBA |
| **Bikin video 3D cutaway ala Zack D Films (hybrid cloud)** | `@motion-3d-explainer` | `"mode hybrid"`, wajib quote biaya dulu (`VIDLAB_API_KEY`, `ELEVENLABS_API_KEY` via env) |
| **Panen kurva / rig dari XML Alight Motion (belajar rekursif)** | `@motion-craft` + `@motion-director` | `motion learn am-xml`, `motion learn promote` |
| **Percepat iterasi KINE (matikan verify/hunter sementara)** | `@motion-kine` | `-deactive verify, hunter` *(hanya aktif jika kamu sendiri yang mengetiknya)* |
| **Bikin preview interaktif di browser & export hasil akhir** | `@motion-director` / `@motion-kine` | `motion preview video.mp4 -o preview.html`, `kine render`, `motion export gemini-web` |

---

## 2. Daftar 5 Skill & Perannya

1. **`motion-director`** *(pengganti `chunked-3s`)*
   - **Fungsi:** Sutradara & pengatur tempo kerja. Melakukan *Brief Intake*, memilih engine utama, memetakan beat/vokal (*Stage 0*), memecah video menjadi blok adaptif `-Ndetik` (default `3 detik` @ 30fps penuh), menjalankan *Dual-Mode QA* (termasuk *Transition-Peak QA* `t_cut ± 0.15s` & *Zero Badge*), lalu memicu tahap belajar rekursif (`motion learn`) di akhir proyek.
2. **`motion-craft`** *(pengganti `motion-camera-craft`, `style-whatsapp`, `style-editorial-scrapbook`)*
   - **Fungsi:** Ahli estetika, kamera, dan kurva. Mengatur rig kamera 3D PoV, *Living Hold* (`microBob`), C1 zero-overshoot `splineAt`, overscan anti-pinggiran-hitam (`computeMinSafeZoom`), 19 pola Card/Grid/3D, **12 style pack** siap pakai, tracker planar 3D (`tracker3d`), forensik XML Alight Motion, kontras WCAG `readableInk`, 8 filter IG Story, 16 LUT `.cube`, dan audio/Foley prosedural `$0`.
3. **`motion-kine`** *(pengganti `kine`)*
   - **Fungsi:** Engine render motion graphics CPU-SIMD (`packages/kine-engine/`, KINE v10.3.2). Mendukung `.kine` DSL (default), serta mode `-python`, `-typescript`, `-javascript`, 151 efek `fx.*`, 21 bentuk 3D SDF, 29 blend mode, `cam3d`, `flow-audit`, dan `preview-render` 30fps.
4. **`motion-remotion`** *(pengganti `remotion-best-practices`)*
   - **Fungsi:** Router lengkap untuk video React/TypeScript (Remotion v4): tampilan iOS/macOS, Liquid Glass (`backdrop-filter`), clipping kompleks, emoji/Unicode, peta 2D/3D (MapLibre/Mapbox/Cesium), rendering, OpenTimelineIO, dan SaaS/Lambda, dipadukan dengan `@motion-studio/sdk`.
5. **`motion-3d-explainer`** *(pengganti `3d-science-shorts` & `explainer3d-reel`)*
   - **Fungsi:** Pipeline khusus video explainer vertikal `1080×1920` (9:16) & `3:4` dengan mode `$0` Lokal via Three.js offline (`assets/studio3d/`) atau Living Stills + Kokoro TTS, mode Hybrid Viral Zack D Films via VidLab + ElevenLabs + edit FFmpeg lokal, serta ekspor prop 3D RGBA.

---

## 3. Flag Khusus yang Bisa Kamu Ketik di Prompt

| Flag di Prompt | Efek Otomatis pada AI |
| :--- | :--- |
| **`-1detik` / `-2detik` / `-3detik` / `-5detik`** | Mengatur panjang 1 blok analisis & build (`-1detik` = 30 frame = 3 strip × 10 frame; default `-3detik` = 90 frame = 9 strip × 10 frame). |
| **`-python` / `-typescript` / `-javascript`** | Mengubah bahasa penulisan scene KINE dari `.kine` DSL ke KINE Python SDK / TS SDK / JS SDK (tetap 100% dirender di KINE Engine). |
| **`-deactive verify, hunter`** *(atau `all`)* | Mematikan modul audit berat KINE untuk iterasi cepat. **Catatan:** `preview-render`, cek jumlah frame/audio, cek blank-frame, dan ending lock tetap jalan sebagai pengaman. |
| **Nama Style Pack** (12 pilihan: `whatsapp-neopop`, `editorial-scrapbook`, `saas-product-launch`, `vox-documentary`, `velocity-am-beat`, `viral-creator-captions`, `brutalist-y2k-poster`, `apple-keynote-cinema`, `swiss-international`, `terminal-cli`, `risograph-zine`, `blueprint-technical`) | Otomatis memuat palet warna, shadow, tipografi, dan kurva default dari `library/styles/<nama>.json`. |

---

## 4. Workflow End-to-End (Dari Awal Sampai Export)

### Workflow A — Bedah & Remake Video Referensi (Mode A)

**Kapan dipakai:** Kamu punya video referensi (`ref.mp4`) dan ingin membedah gerak kamera, kurva, ritme beat, dan efeknya, lalu membangun ulang (remake) atau mengadaptasinya.

1. **Cek Lingkungan (Opsional, 1× per sesi):**
   ```bash
   motion doctor --json
   ```
2. **Tahap 1 — Bedah Referensi (Analisis):**
   - AI menjalankan optical flow & radar transisi:
     ```bash
     kine flow-audit ref.mp4 --block-size 10 -o ref_flow.json
     kine hunt-ref ref.mp4 -o ref_radar/
     kine audio-analyze ref_audio.wav -o beats.json   # jika perlu sinkronisasi beat
     ```
   - AI memecah video per `-Ndetik` (mis. `-1detik` = 3 file PNG × 10 frame per blok) pada **30 fps penuh** dan menuliskan detail kamera, kurva, Z-depth, dan efek `effect.md` ke `NOTE.TXT` satu blok per langkah.
   - *(Jika kamu minta "analisis aja dulu", AI wajib berhenti di sini sampai kamu setujui.)*
3. **Tahap 2 — Checklist:**
   - AI mengubah `NOTE.TXT` menjadi `CHECKLIST_<N>S.md` (atau `CHECKLIST_10F.md` untuk mode presisi tinggi).
4. **Tahap 3 — Build 1 Blok → Preview 30fps → Audit 10 Poin:**
   - AI menulis kode hanya untuk **Blok 1**, lalu merender preview:
     ```bash
     kine preview-render scene.kine --range 0.0s..3.0s -o prev_b01/
     # Blok 2 dst. wajib memakai --pre-roll 0.5s agar sambungan dicek:
     kine preview-render scene.kine --range 3.0s..6.0s --pre-roll 0.5s -o prev_b02/
     ```
   - AI membuka 100% strip 10-frame hasil render, membandingkan dengan strip referensi, memperbaiki jika meleset, lalu mencentang `[x]` sebelum lanjut ke blok berikutnya.
5. **Tahap 4 — Export Final & Verifikasi Audio/Frame:**
   ```bash
   kine verify scene.kine
   kine render scene.kine -o out_video.mp4 --workers 0
   # Mux audio tanpa memotong paksa (-shortest dilarang):
   ffmpeg -y -i out_video.mp4 -i ref_audio.m4a -c:v copy -c:a aac -b:a 192k -movflags +faststart final.mp4
   ```
   - Cek jumlah frame & durasi dengan `ffprobe` (toleransi `<= 1 frame`).
6. **Tahap 5 — Belajar Rekursif (Opsional):**
   - Simpan pola/kurva baru yang ditemukan ke `library/learned/` via `motion learn`.

---

### Workflow B — Bikin Motion Graphics dari Nol (*Ex Nihilo*, Mode B)

**Kapan dipakai:** Tidak ada video referensi — kamu mulai dari ide, naskah, atau aset foto/logo sendiri.

1. **Plan Blok Adaptif:**
   ```bash
   motion plan --dur 12 --block 3 --fps 30 --style saas-product-launch --mode ex-nihilo --json -o plan.json
   ```
2. **Storyboard per Blok → `NOTE.TXT`:**
   - AI menentukan style pack dari `library/styles/*.json`, kurva Smooth Flow (`smooth_bell`, `balanced_flow`, `silky_out`, `cont_drift`), peta Z-depth (`cam3d`), dan 5 Lapisan Optik (*Clean Space First*).
3. **Build & Preview per Blok:**
   - Bangun modular native (kartu `rrect`, tipografi `tracking`/`Text Transform`, Triad 3D), render preview per blok (`kine preview-render`), audit 10 poin (Horizon Lock `0°` di fase baca, nol dead-gap, nol flat-aura).
4. **Audio & Export Final:**
   - Buat background music / whoosh `$0` jika belum ada audio:
     ```bash
     motion sound bed -o bed.wav --dur 12 --bpm 96
     motion sound whoosh -o whoosh.wav --dur 0.32
     ```
   - Render MP4 final (`kine render scene.kine -o final.mp4 --workers 0`), lalu buat **Web Preview Shell (`preview.html`)** yang bersih (*Zero Badge*, kontrol `0.25x`/`0.5x`/`1x`, stepper `-1f`/`+1f`, dan loop) lewat `motion preview final.mp4 -o preview.html`.

---

### Workflow C — Video React/TypeScript dengan Remotion

**Kapan dipakai:** Kamu ingin video berbasis komponen React/Tailwind/CSS, peta interaktif (MapLibre/Mapbox/Cesium), atau sudah punya proyek Remotion `.tsx`.

1. Mention `motion-remotion` (dan `motion-craft` untuk kurva & style).
2. Untuk proyek baru: `npx create-video@latest --yes --blank --no-tailwind my-video`, lalu pasang paket lewat `npx remotion add ...`.
3. Import kurva & overscan aman langsung dari `@motion-studio/sdk`:
   ```ts
   import { curves, computeMinSafeZoom, STYLE_PACKS } from "@motion-studio/sdk";
   ```
4. Preview interaktif di `npx remotion studio`, lalu export final:
   ```bash
   npx remotion render MyComp out/final.mp4 --scale=1.5 --codec=h264 --crf=16 --gl=swiftshader
   ```
   *(Aturan wajib: jangan pernah menulis ulang proyek Remotion `.tsx` yang sudah jadi ke `.kine`.)*

---

### Workflow D — Video Explainer 3D Vertikal 9:16 (`motion-3d-explainer`)

#### Mode A — `$0` Lokal Offline (Three.js Studio3D / Living Stills)
1. Tulis `story.json` (`subject: "model"` dengan `parts[]`, `camera[]`, `shots[]`, atau `subject: "blocks"`).
2. Render frame / still secara offline memakai Three.js 0.188.0 + Chrome SwiftShader:
   ```bash
   motion render3d story.json -o out_frames/ --times 0.0,1.5,3.0 --width 1080 --height 1920
   ```
3. Gabungkan frame + audio narasi (Kokoro TTS lokal atau rekaman sendiri) dengan FFmpeg menjadi `short.mp4`.

#### Mode B — Hybrid Viral 3D Cutaway (Gaya Zack D Films)
1. Mention `motion-3d-explainer` + topik `"what happens if..."`.
2. Pastikan API key hanya di env var (`export VIDLAB_API_KEY=...`, `export ELEVENLABS_API_KEY=...`).
3. Alur: Tulis naskah 8-beat (180–220 kata) → **Minta quote biaya dulu** → Rekam VO + word timings → Buat cast sheet & crop per karakter (dilarang pakai sheet utuh sebagai ref) → Generate stills & clips → Edit lokal (whip-cut 3 frame, caption Arimo 69% tinggi layar, musik `$0` + whoosh) → Export `video.mp4` + `cover.jpg`.

---

### Workflow E — Belajar Rekursif & Panen Preset (`motion learn`)

**Kapan dipakai:** Kamu punya file XML proyek Alight Motion (`project.xml`) atau menemukan pola kurva/rig baru yang ingin disimpan permanen ke pustaka AI.

```bash
# 1. Panen aman XML Alight Motion (defusedxml, batas 5 MB, masuk ke stage candidate/)
motion learn am-xml project.xml --source "tiktok-edit-01" --license MIT --json

# 2. Lihat isi brankas learned/
motion learn list --stage candidate --json
motion learn stats --json

# 3. Promosikan preset yang bagus lewat quality gate (candidate -> learned -> promoted)
motion learn promote am_myscene_curve_1 --min-confidence 0.7 --json

# 4. Validasi ulang indeks pustaka
.venv/bin/python scripts/build_index.py --json
```
*(Keamanan: `motion learn` otomatis deduplikasi via SHA-256 `content_hash`, mencatat provenance & lisensi di `library/learned/journal.jsonl`, membatasi ukuran brankas 5 MB, dan **tidak pernah menimpa** file inti di `library/`.)*

---

### Workflow F — Export ke Platform AI Lain & Delivery Akhir

- **Export paket Gemini Web (Prompt Installer + 5 file Knowledge Pack):**
  ```bash
  motion export gemini-web --json
  ```
  Hasilnya ditulis ke `integrations/gemini-web/INSTALL_VIA_PROMPT.md`, `GEM_INSTRUCTIONS.md`, dan 5 file `gem-knowledge/*.md`.
- **Export Web Preview Shell Interaktif (`preview.html`, 1 file mandiri, Zero Badge):**
  ```bash
  motion preview final.mp4 -o preview.html --title "My Edit" --subtitle "1080x1920 @ 30fps"
  ```
- **Muffled Low-Pass Audio Outro Fade:**
  ```bash
  .venv/bin/python -c "from motion_studio.rigging import make_muffled_outro_audio; make_muffled_outro_audio('audio.m4a', 'audio_outro.m4a', fade_sec=2.5)"
  ```

---

## 5. Kamus Lengkap Fungsi & Perintah CLI

### A. CLI `motion` (`packages/motion-studio/`) — Semua mendukung `--json` & `--dry-run`

| Perintah | Fungsi |
| :--- | :--- |
| `motion doctor` | Cek Python deps, `ffmpeg`, `ffprobe`, `gcc`, `node`, `Chrome`, `libkine_simd.so`, font statis, Three.js vendor, dan budget aset `<10 MB`. |
| `motion plan` | Hitung rencana blok adaptif `-Ndetik` + sub-iterasi 10 frame + checklist QA 10 poin. |
| `motion library` | Cari/daftar 120+ preset universal lintas-engine (`--category curves|rigs|typography|transitions|styles|3d`, `--tag`). |
| `motion learn am-xml` | Panen kurva, null rig, efek, dan palet dari file XML Alight Motion ke `library/learned/candidate/`. |
| `motion learn list\|stats\|promote` | Kelola brankas rekursif (`candidate` → `learned` → `promoted`) dan pantau kapasitas vault. |
| `motion overscan` | Hitung zoom minimum anti-pinggiran-hitam 4-sudut (`compute_min_safe_zoom`) untuk kamera yang miring/yaw/pitch + DoF blur. |
| `motion sound bed\|whoosh\|sfx` | Sintesis WAV `$0` bebas lisensi: 5 mood BGM (`--mood documentary\|keynote\|saas\|lofi\|cinematic`), `whoosh`, atau 17 *event-driven Foley/UI SFX* (`--sfx-type paper_feed\|ink_stamp\|glass_contact\|click\|pop\|...`). |
| `motion audit-geo` | Validasi geometri *screen-space* dari JSON (`--require-complete`) untuk mendeteksi objek keluar *viewport* atau menabrak *subtitle*. |
| `motion eval-video` | Audit metadata video via `ffprobe` + gerbang kualitas *min-frame* SSIM/PSNR terhadap video referensi (`--reference`). |
| `motion preview` | Bangun **Web Preview Shell (`preview.html`)** mandiri (Dark Studio Glass, *Zero Badge* di dalam video, toolbar eksternal `0.25x`/`0.5x`/`1x`, stepper `-1f`/`+1f`, loop, & lompat adegan via `--scenes`, `--title`, `--subtitle`, `--max-h`, `--crf`). |
| `motion render3d` | Render frame PNG/JPG dari `story.json` lewat runtime Three.js 0.188.0 offline + headless Chrome SwiftShader. |
| `motion export gemini-web` | Generate ulang `INSTALL_VIA_PROMPT.md`, `GEM_INSTRUCTIONS.md`, dan 5 file `gem-knowledge/*.md`. |

### B. CLI `kine` (`packages/kine-engine/` — KINE v10.3.2)

| Kategori | Perintah Utama |
| :--- | :--- |
| **Bedah & Audit Referensi** | `kine flow-audit`, `kine hunt-ref`, `kine track-kinematics`, `kine tp-transfer-cam`, `kine audio-analyze`, `kine grid` |
| **Build & Transpile Multi-Bahasa** | `kine compile` (`.ts`/`.js`/`.py` → `.kine`), `kine patch`, `kine simulate-patch`, `kine bake-physics` |
| **Preview & QA Visual** | `kine preview-render` (`slice`), `kine preview` (HTTP server), `kine contact-sheet`, `kine verify`, `kine heal`, `kine hunt`, `kine inspect`, `kine gate`, `kine audit-diff` |
| **Interop Alight Motion** | `kine import-am` (XML → `.kine`, aman `defusedxml`), `kine export-am` (`.kine` → XML) |
| **Export Render Final** | `kine render scene.{kine,py,ts,js} -o out.mp4 --workers 0` (`--alpha`, `--codec h264|prores|vp9`, `--scale`) |

### C. Modul Python (`motion_studio.*`) & TypeScript (`@motion-studio/sdk`)

- **Python (`motion_studio`):** `director`, `rigging` (`compute_min_safe_zoom`, `spline_at`, `spline_velocity_at`, `micro_bob`, `readable_ink`, `eval_dynamic_pendulum`, `make_muffled_outro_audio`), `qa_geometry` (`inspect_geometry`, `evaluate_video`), `tracker3d` (`track_planar_sequence`, `export_blender_bpy_script` — *khusus scene planar*), `typography` (`chunk_words`, `render_caption_rgba`, `resolve_bundled_font`), `fx_assets` (`make_bokeh_backdrop`, `build_liquid_glass_clock`, `generate_ig_filters`, `write_cube_lut`), `sound` (`synth_bgm`, `synth_sfx`, `mix_with_ducking`), `preview`, `am_harvester`, `distiller` (`LearnedVault`), `explainer3d.render3d`.
- **TypeScript/ESM (`@motion-studio/sdk`):** `curves` (30 preset bezier terkalibrasi), `cubicBezier`, `speedGraphToCubicBezier`, `splineAt`, `splineVelocityAt`, `microBob`, `buildTypingCameraSpline`, `readableInk`, `contrastRatio`, `inspectGeometry`, `computeMinSafeZoom`, `integratePiecewiseLinear`, `quadArc`, `STYLE_PACKS` (12 palet).
  *(Sebagian pola koreografi 3D/grid, `splineAt`, `readableInk`, `inspectGeometry`, dan resep Foley diadaptasi dari [RajaskaJanuardani/motion-craft](https://github.com/RajaskaJanuardani/motion-craft), MIT License.)*

---

## 6. Template Prompt Siap Copy-Paste

### 1. Bedah Referensi Dulu (Tanpa Langsung Coding)
> "Pakai skill `motion-director` dan `motion-kine` mode `-1detik`. Bedah video `ref.mp4` ini dulu (analisis aja dulu, jangan dulu buat video). Jalankan `kine flow-audit`, pecah jadi strip 10 frame @ 30fps penuh, lalu tulis detail kamera, kurva, Z-depth, dan efek `effect.md` per blok ke `NOTE.TXT`."

### 2. Remake Video Referensi Sampai Export MP4
> "Pakai `motion-director`, `motion-craft`, dan `motion-kine` mode `-2detik` `-python`. Remake video `ref.mp4` ini blok demi blok. Wajib `preview-render` + inspeksi visual setiap blok sebelum lanjut, lalu export ke `final.mp4` lengkap dengan audio yang sinkron dan preview HTML mobile."

### 3. Bikin Motion Graphics dari Nol (*Ex Nihilo*)
> "Pakai `motion-director`, `motion-craft`, dan `motion-kine` dengan style pack `editorial-scrapbook` mode `-3detik`. Buatkan video motion graphics durasi 12 detik (1080×1920 @ 30fps) tentang [topik] memakai foto di folder `./photos/`. Mulai dari `motion plan` dan storyboard ke `NOTE.TXT`, bangun per blok, audit 10 poin, lalu export `final.mp4` + `preview.html`."

### 4. Bikin Explainer 3D Gratis (`$0` Lokal)
> "Pakai `motion-3d-explainer` mode lokal `$0` (`assets/studio3d`). Buatkan video explainer 3D cutaway 9:16 durasi 15 detik yang menjelaskan cara kerja [topik]. Tulis `story.json`, render still draft untuk saya cek dulu, baru render semua frame dan gabungkan dengan audio + caption."

### 5. Panen Preset Baru dari Alight Motion XML (Rekursif)
> "Pakai `motion-craft` dan `motion-director`. Panen kurva, palet warna, dan null rig dari file `preset_am.xml` (lisensi MIT) ke brankas `library/learned/` lewat `motion learn am-xml`, tampilkan hasilnya, lalu promosikan kurva terbaiknya."
