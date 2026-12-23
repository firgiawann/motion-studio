# Panduan AI Lengkap: Bundel 8 Skill Editing Motion Graphics & Animasi Explainer 3D

Dokumen ini adalah panduan operasional terpadu bagi agen AI (maupun developer manusia) untuk memasang, memahami, mengorkestrasi, dan menjalankan seluruh **8 skill** yang ada di repositori ini.

Repositori ini mencakup **253 file skill** lengkap (termasuk paket asli penuh `kine-engine-v10.3-mograph` untuk `kine` dan `chunked-3s`):
- **6 Skill Editing & Motion Graphics:** `chunked-3s`, `kine`, `motion-camera-craft`, `remotion-best-practices`, `style-editorial-scrapbook`, `style-whatsapp`
- **2 Skill Animasi Explainer 3D:** `3d-science-shorts`, `explainer3d-reel`

---

## 1. Struktur Repositori & Daftar Lengkap Skill

```text
motion-skill/
├── README.md                             # Ringkasan repositori & panduan cepat
├── AI_GUIDE.md                           # Dokumen panduan AI ini
├── MANIFEST.json                         # Indeks lengkap seluruh file, ukuran byte & SHA-256
└── skills/
    ├── chunked-3s/                       # 1 file (SKILL.md — workflow asli CHUNKED_3S_WORKFLOW.md)
    ├── kine/                             # 123 file (paket lengkap KINE Engine v10.3.0: SKILL.md, CHEATSHEET.md, CHUNKED_3S_WORKFLOW.md, README.md, effect.md, install.sh, pyproject.toml, kine/, ts_sdk/, grammar/, examples/, scripts/, benchmark/, tests/)
    ├── motion-camera-craft/              # 4 file (SKILL.md + 3 script Python/TS)
    ├── remotion-best-practices/          # 72 file (SKILL.md + seluruh REFERENCE.md, markup, captions, maps, render, saas, interactivity, dll.)
    ├── style-editorial-scrapbook/        # 3 file (SKILL.md + 2 script Python)
    ├── style-whatsapp/                   # 1 file (SKILL.md)
    ├── 3d-science-shorts/                # 37 file (SKILL.md, LICENSE, 13 script Python, 14 reference docs/JSON, 7 file contoh harbour & turtle)
    └── explainer3d-reel/                 # 12 file (SKILL.md, README.md, plan.example.json, 7 script Python, 2 prompt docs)
```

> **Catatan Kejujuran File:** Seluruh file `SKILL.md`, dokumentasi referensi, paket asli penuh KINE v10.3.0 (termasuk `pyproject.toml`, bobot `kine_pulse_v1_int8.npz`, grammar, contoh, benchmark, dan test suite), skrip Python/TypeScript/C, dan contoh JSON telah disertakan. Beberapa aset eksternal opsional seperti font `.ttf` (`assets/fonts/` pada `explainer3d-reel`) atau aset vendor Three.js lokal (`renderer/` pada `3d-science-shorts`) perlu disiapkan sesuai panduan instalasi di Bagian 3. Biner hasil kompilasi (`*.so`) dan cache runtime (`.kine_html_cache/`) dikecualikan lewat `.gitignore` dan dibuat otomatis saat instalasi/eksekusi.

---

## 2. Matriks Kegunaan: Kapan Memakai Skill Apa?

| Skill | Kategori | Kegunaan Utama | Output Khas |
| :--- | :--- | :--- | :--- |
| **`chunked-3s`** | Orkestrasi Motion | Membedah, menyusun storyboard, dan membangun video motion graphics per blok adaptif `-Ndetik` (default 3 detik) dengan micro-iterasi 10 frame @ 30fps | Rencana blok, script per-chunk, checklist QA 10 poin |
| **`kine`** (v10.3.0) | Engine Render | Engine motion graphics CPU-only/C99-OpenMP SIMD dengan `.kine` DSL (6 sigil), Python SDK, TypeScript/JS SDK, 151 efek `fx.*`, 21 shape 3D SDF, 29 blend mode | Video MP4, preview HTML/frame, XML interop Alight Motion |
| **`motion-camera-craft`** | Koreografi Kamera | Kurva gerak kamera 3D PoV, pendulum sway, kalkulasi anti-canvas-hitam (`computeMinSafeZoom`), transisi J-arc, beat shake teredam, shutter blur 180°, dan HTML preview mobile | Helper curves (`camera_curves.py`, `curves_remotion.ts`, `mobile_preview_builder.py`) |
| **`remotion-best-practices`** (v4.0.551) | Engine React Video | Router resmi pembuatan video berbasis React/TypeScript (Remotion): markup, timeline interaktif Studio, caption/transkripsi, peta 2D/3D (Mapbox/MapLibre/MapTiler/Cesium), audio/SFX, render lokal & SaaS/Lambda, OpenTimelineIO | Proyek React Remotion, MP4/ProRes/WebM transparan, `.otio` |
| **`style-editorial-scrapbook`** | Sistem Desain Visual | Gaya kolase editorial tactile & Apple OS: Polaroid, kertas grafik kusut, jam Liquid Glass iOS 26 (5-pass prismatic), dek jendela macOS Sequoia 3D, 8 filter warna IG Story | Aset Liquid Glass PNG & script pengganti media (`liquid_glass_assets.py`, `replace_media.py`) |
| **`style-whatsapp`** | Sistem Desain Visual | Gaya Neo-pop WhatsApp (v1 Flat-Pop & v2 2.5D Card Storytelling): palet hijau `#2CD464` / krem `#FCF4EC`, bubble chat, shadow offset keras 0-blur, tipografi kinetik | Spesifikasi visual & parameter animasi KINE |
| **`3d-science-shorts`** | Explainer 3D Vertikal | Video explainer sains vertikal 9:16 dari *living stills* (OpenCV lokal + Kokoro TTS gratis, tanpa API wajib) **atau** renderer 3D prosedural lokal (Three.js + Chrome/Edge headless) | `short.mp4` (1080×1920, 30fps), `cover.jpg`, `sheet.jpg`, `sources.md` |
| **`explainer3d-reel`** | Explainer 3D Viral | Video cerita 3D cutaway bergaya Zack D Films ("what happens if..."), estimasi biaya ~$2.61/menit (VidLab `gpt-image-2` + `seedance-1.0-pro-fast` + ElevenLabs word timings + edit Python/FFmpeg lokal) | `video.mp4` (1080×1920, 30fps), `cover.jpg`, `cost.json`, `ledger.jsonl` |

---

## 3. Panduan Instalasi Lengkap

### A. Kebutuhan Umum Sistem
- **Python 3.10+** (disarankan **Python 3.11** untuk `3d-science-shorts`)
- **FFmpeg & FFprobe** tersedia di `PATH`
- **Node.js 20/22+** & npm/bun (untuk Remotion & `kine` TypeScript SDK)
- **GCC / Clang dengan dukungan OpenMP** (opsional namun direkomendasikan untuk kompilasi akselerasi SIMD `kine_simd.c`)

### B. Instalasi `kine` Engine + Motion Styles (`chunked-3s`, `motion-camera-craft`, `style-*`)
```bash
cd skills/kine
chmod +x install.sh
./install.sh
```
Dependensi Python utama yang digunakan ekosistem KINE & style helper:
```bash
pip install numpy pillow opencv-python-headless scipy fonttools weasyprint pypdfium2
```
Untuk mempercepat kompilasi C99 SIMD (`kine/c_accel/kine_simd.c`):
```bash
gcc -O3 -fopenmp -shared -fPIC kine/c_accel/kine_simd.c -o kine/c_accel/libkine_simd.so
```

### C. Instalasi `remotion-best-practices` (Remotion v4.0.551)
Untuk proyek baru di folder kosong:
```bash
npx create-video@latest --yes --blank --no-tailwind .
```
Untuk proyek di subfolder baru:
```bash
npx create-video@latest --yes --blank --no-tailwind my-video
cd my-video
```
Menambah modul Remotion (selalu gunakan `npx remotion add` agar versi sinkron):
```bash
npx remotion add @remotion/media @remotion/transitions @remotion/effects @remotion/captions @remotion/google-fonts @remotion/paths @remotion/rough-notation @remotion/motion-blur
```
Untuk peta:
- MapLibre (gratis tanpa API key): `npm i maplibre-gl @turf/turf`
- Mapbox (butuh token): `npm i mapbox-gl @turf/turf`
- Transkripsi Whisper lokal (butuh GPU): `npx remotion add @remotion/whisper-webgpu @huggingface/transformers mediabunny @mediabunny/server`

### D. Instalasi `3d-science-shorts` (Gratis / Lokal)
Jalankan dari dalam direktori `skills/3d-science-shorts`:
```bash
# Untuk mode Living Stills (voice Kokoro + OpenCV + editor lokal, tanpa browser)
python scripts/setup.py --stills --alive --install

# Untuk mode Renderer 3D Prosedural Lokal (butuh Chrome atau Edge terpasang)
python scripts/setup.py --install
```
Paket yang otomatis dipasang: `numpy`, `Pillow`, `websockets`, `imageio-ffmpeg`, `kokoro-onnx`, `soundfile`, `faster-whisper`, `opencv-python-headless`, serta model lokal `kokoro-v1.0.onnx`, `voices-v1.0.bin`, dan Whisper `tiny.en`.

### E. Instalasi `explainer3d-reel` (Hybrid Cloud AI + Edit Lokal)
```bash
pip install pillow numpy
# Pastikan ffmpeg & ffprobe ada di PATH
```
Set environment variable API key (jangan pernah ditulis ke file proyek atau dikirim ke chat):
```bash
export VIDLAB_API_KEY="vl_..."          # atau VIDLAB_KEY_FILE=/path/to/key
export ELEVENLABS_API_KEY="sk_..."      # atau ELEVENLABS_KEY_FILE=/path/to/key
```
Siapkan font `Arimo-Regular.ttf` (Apache 2.0) dan `Inter.ttf` (SIL OFL) di `skills/explainer3d-reel/assets/fonts/` sebelum menjalankan `build.py` / `sheet.py` / `side_by_side.py`.

---

## 4. Cara Pakai & Orkestrasi Workflow untuk AI

### Workflow 1: Motion Graphics KINE (Edits, Lyric Videos, UI Collages)
Kombinasikan skill secara berurutan:
1. **`chunked-3s`** — Pecah durasi video menjadi blok `-Ndetik` (default `-3detik`). Terapkan hukum *Zero-Laziness*, audit 10-frame micro-iteration @ 30fps, dan siapkan checklist QA 10 poin.
2. **Visual Style Skill** — Pilih `style-whatsapp` (neo-pop flat/2.5D) atau `style-editorial-scrapbook` (kolase kertas, Polaroid, iOS 26 Liquid Glass, macOS Sequoia 3D tab deck).
3. **`motion-camera-craft`** — Terapkan rumus `computeMinSafeZoom` agar rotasi/shake tidak pernah memunculkan sudut hitam, gunakan transisi J-arc, pendulum sway variabel tempo, dan motion blur linear-light 180°.
4. **`kine`** — Bangun scene memakai salah satu antarmuka:
   - `.kine` DSL (6 sigil: `!`, `@`, `~`, `#`, `>`, `?`)
   - Python SDK (`-python` via `kine/py_sdk.py` & `kine/py_bridge.py`)
   - TypeScript/JS SDK (`-typescript` / `-javascript` via `ts_sdk/kine_sdk.ts` & `kine/ts_bridge.py`)
5. **Audit & Render:** Jalankan `kine flow-audit` untuk memeriksa optical flow, `kine preview-render` untuk pratinjau cepat, dan pastikan protokol `-deactive` (`kine/deactive.py`) dipatuhi bila diminta.

### Workflow 2: Video React Terprogram (`remotion-best-practices`)
1. Buat atau buka proyek Remotion lalu jalankan **`npx remotion studio`** (atau `--no-open` bila memakai browser in-app).
2. Tulis markup interaktif:
   - Bungkus elemen yang perlu diedit user dengan `<Interactive.*>` atau `Interactive.create()`.
   - Pastikan nilai `style`, `interpolate()`, `effects`, `from`, `trimBefore`, `durationInFrames`, dan `defaultProps` selalu **inline**.
   - Gunakan `scale`, `translate`, `rotate` (hindari `transform` string jika bisa).
   - Jangan gunakan CSS `transition` / `animation` atau class animasi Tailwind — semua wajib berbasis `useCurrentFrame()`.
3. Untuk peta 2D bergerak (MapTiler/Mapbox/MapLibre), gunakan pola **fixed map plate** (render sekali, geser via CSS `translate`/`scale`) agar tidak shimmer saat headless render. Untuk 3D flyover gunakan CesiumJS dengan `viewer.render()` (bukan `scene.render()`).
4. Render akhir:
   ```bash
   npx remotion compositions
   npx remotion render <composition-id> out/video.mp4
   # Untuk WebGL / maps / effects:
   npx remotion render <composition-id> out/video.mp4 --gl=angle --concurrency=1
   # Untuk video transparan (ProRes 4444):
   npx remotion render <composition-id> out.mov --image-format=png --pixel-format=yuva444p10le --codec=prores --prores-profile=4444
   ```

### Workflow 3: Explainer Sains Vertikal Lokal (`3d-science-shorts`)
#### Jalur A — Living Stills (Manual Image Prompts + Kokoro + OpenCV)
```bash
# 1. Buat folder proyek berisi script.txt & plan.json
python scripts/voice_plan.py PROJECT
python scripts/prompts.py PROJECT

# 2. Generate cast.png dari prompts/cast.txt (pakai image app gratis atau tool image_gen)
#    Ukur bounding box tiap karakter ke PROJECT/boxes.json, lalu crop:
python scripts/prompts.py PROJECT crop --sheet PROJECT/cast.png --boxes PROJECT/boxes.json

# 3. Generate tiap shots/sNN.png (1080x1920 PNG) HANYA melampirkan file crop di refs_for/sNN.txt
python scripts/stills.py PROJECT check
python scripts/stills.py PROJECT fit

# 4. Tandai region gerak (spray/steam/lava/waves/water/ash) di plan.json, cek mask:
python scripts/alive.py PROJECT --shot 1 --masks
python scripts/alive.py PROJECT

# 5. Edit & mastering akhir (target -14 LUFS, true peak < -1 dBTP)
python scripts/edit.py PROJECT
```
#### Jalur B — Procedural 3D Renderer (Three.js + Chrome/Edge Headless)
```bash
python scripts/new_story.py EPISODE --example harbour
python scripts/render.py EPISODE stills --draft
python scripts/check.py EPISODE --stills
python scripts/voice.py EPISODE
python scripts/render.py EPISODE stills
python scripts/render.py EPISODE frames
python scripts/check.py EPISODE
python scripts/encode.py EPISODE
```

### Workflow 4: 3D Cutaway Story Reel Viral (`explainer3d-reel`)
```bash
# 1. Cek saldo & estimasi biaya GRATIS sebelum mengeluarkan uang
python3 scripts/vl.py balance
python3 scripts/voice.py --script runs/x/script.txt --out runs/x/voice
python3 scripts/shots.py quote runs/x/plan.json

# 2. Generate cast sheet & potong crop per karakter/prop
python3 scripts/shots.py cast runs/x/plan.json
python3 scripts/shots.py crop runs/x/plan.json --box HERO=x0,y0,x1,y1

# 3. Generate stills & video clips paralel (default: gpt-image-2 + seedance-1.0-pro-fast 720p)
python3 scripts/shots.py images runs/x/plan.json
python3 scripts/shots.py clips runs/x/plan.json

# 4. Edit lokal (whip motion-blur, slow camera move, caption Arimo di Y=69%, bed musik + whoosh $0)
python3 scripts/build.py runs/x/plan.json --preview
python3 scripts/build.py runs/x/plan.json

# 5. Cetak struk biaya aktual
python3 scripts/shots.py receipt runs/x/plan.json
```

---

## 5. Referensi Tool Call & CLI untuk Agen AI

Ketika agen AI beroperasi di lingkungan berbasis skill & tool:
- **Memuat skill:** `lookup_skills(skill_names=["user:<nama-skill>"], explanation="...")`
- **Mengambil file skrip/referensi bundel skill:** `get_skill_resources(name="user:<nama-skill>", filenames=["scripts/...", "reference/..."], explanation="...")`
- **Menjalankan perintah shell/Python/FFmpeg/Remotion:** `execute_bash(command="...", Cwd="...", WaitMsBeforeAsync=10000)`
- **Inspeksi gambar/sheet hasil render (QA visual):** `view_file(AbsolutePath="/path/to/sheet.jpg")`
- **Generate aset visual (opsional untuk `3d-science-shorts` jalur manual atau aset scrapbook):** `image_gen:generate_image(query="...", aspect_ratio="9:16", image_references=[...])`
- **Menampilkan file final ke user:** `google:show_file(file_path="/path/to/output.mp4")`

### Ringkasan Flag Penting per Skill
- **`chunked-3s` / `kine`**: `-1detik`, `-2detik`, `-3detik`, `-python`, `-typescript`, `-javascript`, `-deactive`, `kine flow-audit`, `kine preview-render`
- **`3d-science-shorts`**:
  - `setup.py`: `--stills`, `--alive`, `--install`
  - `voice_plan.py` / `voice.py`: `--voice`, `--speed`, `--gap`, `--reuse-from`
  - `stills.py`: `manual`, `check`, `fit`, `quote`, `--backend openai|gemini`, `--usd-per-image`, `--shot`, `--fit-mode crop|pad`
  - `alive.py`: `--shot N`, `--masks`, `--replace`, `--spec FILE`, `--words`, `--wav`
  - `edit.py`: `--cuts hard`, `--no-whips`, `--no-punch`, `--stills-only`, `--fx whoosh.wav`, `--font FILE.ttf`
- **`explainer3d-reel`**:
  - `shots.py`: `quote`, `cast`, `crop`, `images`, `clips`, `receipt`, `--only s01,s02`, `--model`, `--res 720p`, `--parallel 6`
  - `vl.py`: `balance`, `image`, `clip`, `--quote`, `--ref`, `--start`, `--end`, `--max-cost`
  - `build.py`: `--preview`, `--out`
  - `sound.py`: `--tempo`, `--cuts`, `--bed-db -24`, `--whoosh-db -20`, `--bpm 96`, `--seed 3`
  - `side_by_side.py`: `--left`, `--left-note`, `--right`, `--right-note`, `--hide`, `--blur`, `--audio ours|original`, `--loops`

---

## 6. Guardrails, Gotchas & Checklist Kualitas

1. **Jangan pernah melampirkan full `cast.png` ke prompt shot** (baik pada `3d-science-shorts` maupun `explainer3d-reel`) — panel grid akan bocor ke dalam frame. Selalu lampirkan crop individual dari `refs/`.
2. **Jangan pernah menggambar teks di dalam prompt AI image** — semua caption, angka, dan label wajib digambar secara programatik di kode (`edit.py`, `build.py`, atau Remotion `<BasicCaptions>`).
3. **Verifikasi harga sebelum panggilan berbayar** (`stills.py quote` atau `shots.py quote`) dan catat API key hanya melalui environment variable.
4. **Cek loudness audio:** `3d-science-shorts` mewajibkan integrated loudness **-14 LUFS (±1 LU)** dan true peak **< -1 dBTP** (diverifikasi otomatis di `build/loudness.json`).
5. **KINE & `motion-camera-craft` anti-black-canvas:** selalu hitung `computeMinSafeZoom` sebelum rotasi/shake kamera agar tepi kanvas tidak terbuka hitam.
6. **Remotion WebGL/Maps/Effects:** selalu tambahkan `--gl=angle` saat render CLI, gunakan `preserveDrawingBuffer: true` untuk canvas WebGL, dan gunakan `viewer.render()` (bukan `scene.render()`) pada CesiumJS.
7. **Inspeksi visual wajib:** jangan hanya percaya exit code 0 — selalu cek contact sheet (`stills_review.jpg`, `stills_sheet.jpg`, `frames_sheet.jpg`, `sheet.jpg`) dan periksa 3 detail kecil per shot di ukuran layar HP.
