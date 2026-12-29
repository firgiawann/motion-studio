# Panduan Super Simpel untuk Pemula (`motion-studio`)

> **Belum pernah ngoding atau bikin motion graphics sebelumnya?** Tenang, kamu tidak perlu paham istilah teknis apa pun! Cukup ngobrol pakai bahasa sehari-hari seperti chatting sama editor video, dan AI yang akan mengurus semuanya dari awal sampai jadi file MP4.

---

## 1. Cara Kerja dalam 4 Langkah Sederhana

Bikin video motion graphics pakai AI di sini alurnya cuma **4 langkah santai**:

1. **Ceritakan ide kamu (atau kirim contoh video/foto)**
   Cukup tulis mau bikin video apa — misalnya *"Bikinin video Reels 10 detik buat promo kedai kopi aku, nuansanya hangat dan estetik"*, atau kirim video TikTok/IG referensi yang kamu suka.
2. **AI bakal tanya 1–3 hal penting aja**
   Kalau ada detail yang belum jelas (misalnya ukuran video vertikal/horizontal, warna favorit, atau mau pakai musik apa), AI akan bertanya singkat dengan pilihan rekomendasi. Kalau malas mikir, kamu tinggal jawab *"sisanya bebas, ikut rekomendasi kamu aja"*.
3. **Cek hasil sementara di browser (`preview.html`)**
   Sebelum render final, AI bisa kasih file `preview.html` yang bisa langsung kamu buka di browser HP atau laptop. Di sana kamu bisa play/pause, pelankan video (`0.25×` / `0.5×`), geser per frame, dan cek bagian mana yang ingin diubah — bersih tanpa tulisan aneh di atas videonya.
4. **Terima video MP4 jadi (siap upload!)**
   Kalau sudah cocok, AI akan render video kualitas penuh (`.mp4`) lengkap dengan suara/musik yang pas, siap langsung di-upload ke TikTok, Instagram Reels, atau YouTube Shorts.

---

## 2. Kapan Harus Mention Skill Apa?

Kamu cukup ketik `@nama-skill` di awal chat biar AI langsung pakai "topi" yang tepat. Pilih saja yang paling cocok dengan keinginanmu:

| Keinginan Kamu | Mention Ini di Chat | Kenapa? |
| :--- | :--- | :--- |
| **Cuma mau bikin video dari nol, gak tau mau pakai engine apa** | `@motion-director` | Sutradara utama — otomatis merencanakan adegan, memilihkan mesin & gaya terbaik, dan memanggil `@motion-analyze` otomatis kalau kamu kirim referensi. |
| **Mau bedah video referensi dulu sebelum bikin ulang** | `@motion-analyze` | Ahli bedah video — mengupas ritme potongan, gerakan kamera, warna, suara, dan teks frame-per-frame dulu tanpa langsung ngoding, supaya hasil tiruanmu jauh lebih akurat. |
| **Mau tampilan iPhone, chat WhatsApp/iMessage, efek kaca (Liquid Glass), atau peta** | `@motion-remotion` | Paling jago bikin tampilan aplikasi HP, teks emoji, animasi kaca transparan, dan peta interaktif yang rapi. |
| **Mau edit cepat ala Alight Motion, Polaroid 3D, atau video jedag-jedug / beat-sync** | `@motion-kine` | Mesin cepat khusus efek 2D/2.5D, kamera goyang mulus, efek retro/scrapbook, dan tiru editan Alight Motion. |
| **Mau tambahin objek 3D, panggung 3D, atau bikin video edukasi/explainer 3D** | `@motion-3d` | Studio 3D opt-in — khusus bikin prop 3D transparan (RGBA), panggung 3D `@remotion/three`, dan video edukasi cutaway 3D (gratis lokal maupun gaya viral). |
| **Mau ganti gaya warna, font, efek suara, atau bikin transisi biar gak kaku** | `@motion-craft` | Desainer estetika — punya 12 tema warna siap pakai, transisi modern, dan efek suara (*whoosh*, *click*, kertas, dll.). |

> **Tips paling aman buat pemula:** Kalau masih bingung mau pilih yang mana, **cukup mention `@motion-director` saja**. AI akan otomatis memanggil skill lain yang dibutuhkan di belakang layar!

---

## 3. Kamus Istilah Santai (Terjemahan Jargon → Bahasa Sehari-hari)

Kadang saat bekerja, AI mungkin menyebut beberapa istilah teknis. Ini arti gampangnya dalam 1 kalimat:

| Istilah AI | Arti Bahasa Sehari-harinya |
| :--- | :--- |
| **Living Hold** | Saat teks diam untuk dibaca, layar tetap dibuat "bernapas" pelan (zoom tipis atau melayang lembut) supaya video tidak terlihat seperti gambar mati/kaku. |
| **Stage 0** | Langkah pertama mendengarkan lagu atau suara narasi dulu sebelum mengedit, supaya pergantian adegan selalu pas ketukan dan tidak memotong orang yang sedang bicara. |
| **Transition-Peak QA** | Kebiasaan AI mengecek persis di detik sebelum, pas, dan sesudah pergantian adegan untuk memastikan tidak ada gambar terpotong atau kedip kosong. |
| **Zero Badge** | Jaminan bahwa hasil video kamu 100% bersih tanpa stiker tulisan debug, watermark, atau tombol-tombol aneh yang nempel di dalam layar video. |
| **Edit-in-Place** | Kalau kamu mengirim file proyek yang sudah ada untuk direvisi, AI langsung membetulkan proyek aslimu tanpa membongkar ulang semuanya dari nol. |
| **Slow-Mo Dissection** | Cara AI memperlambat video referensi (`0.5×` atau `0.25×`) supaya detail gerakan kecil—seperti lipatan kertas atau kemiringan kartu—bisa ditiru dengan akurat. |
| **Slide-Deck Test** | Tes "presentasi PowerPoint" saat membedah video referensi: mengecek apakah video itu cuma ganti-ganti gambar diam seperti slide, atau benar-benar punya transisi dan gerakan kamera yang hidup. |
| **Look-Frame Gate** | Cek 1 gambar contoh dulu sebelum render video penuh: AI bikin 1 frame jagoan lalu menjejerkannya dengan video referensi supaya warna, teks, dan gayanya dipastikan cocok sebelum lanjut render panjang. |

---

## 4. 6 Contoh Chat Sehari-hari Siap Copy-Paste

Langsung salin, ganti bagian di dalam tanda `[...]`, lalu kirim ke AI!

### 1. Bikin Video dari Nol (Paling Praktis, Nggak Perlu Pikir Teknis)
> `@motion-director` Aku mau bikin video vertikal buat Instagram Reels durasi sekitar 12 detik tentang `[promo diskon 30% kopi susu gula aren di Kedai Kopi Senja]`. Nuansanya hangat, estetik, dan modern. Aku gak paham soal engine-nya, tolong pilihkan yang paling bagus, kasih preview HTML dulu buat aku cek, baru jadiin MP4 ya!

### 2. Bikin Video Gaya Chat iPhone / Liquid Glass
> `@motion-remotion` `@motion-craft` Tolong buatin video pendek 10 detik tampilan layar iPhone yang nunjukin chat masuk soal `[kabar gajian / promo flash sale]`, terus geser mulus ke kartu info pakai efek kaca transparan (Liquid Glass). Teksnya besar, gampang dibaca di HP, dan kasih efek suara notifikasi tipis biar kerasa nyata.

### 3. Bedah Dulu Lalu Remake Video Referensi yang Kamu Suka
> `@motion-analyze` `@motion-director` Aku punya video referensi `ref.mp4` yang transisinya keren banget. Tolong bedah dulu gerakannya pelan-pelan (ritme, kamera, warna, teks) biar gak ada detail yang kelewat, tunjukin 1 frame contohnya dulu (*Look-Frame Gate*), baru bikinin versi baru pakai teks dan foto produkku di folder `./foto/` yang pas sama ketukan lagunya ya.

### 4. Edit Foto Jadi Scrapbook / Polaroid 3D Estetik
> `@motion-kine` `@motion-craft` Aku punya 5 foto liburan di folder `./liburan/`. Tolong jadiin video kolase Polaroid 3D ala scrapbook kertas yang kameranya meluncur halus dari satu foto ke foto lain, durasi 15 detik ukuran 9:16. Kasih judul di awal `"[Liburan Bali 2026]"` dan musik santai di belakangnya.

### 5. Bikin Video Edukasi / Explainer 3D Gratis
> `@motion-3d` Aku mau bikin video edukasi 3D vertikal durasi 15 detik yang ngejelasin secara simpel `[bagaimana cara kerja mesin espresso / kenapa langit berwarna biru]`. Pakai mode lokal gratis aja ya, tunjukin dulu gambar draft-nya sebelum kamu render semua biar aku bisa cek tampilannya.

### 6. Poles Video yang Sudah Jadi Biar Lebih Halus & Tidak Kaku
> `@motion-craft` Aku udah punya proyek video di folder `./proyek-ku/`, tapi kerasa masih agak kaku pas teksnya diam dan transisinya kurang mulus. Tolong poles langsung proyek aslinya (jangan bikin ulang dari nol), tambahin gerakan napas halus saat teks dibaca, samain kontras warnanya biar jelas, dan tambahin efek suara transisi yang pas.

---

## 5. Cara Pasang Paling Gampang

Pilih salah satu cara di bawah ini sesuai aplikasi AI yang biasa kamu pakai:

### Opsi A — Pasang 1 Baris di Terminal (Untuk Claude Code, Cursor, Antigravity, OpenCode, Gemini CLI)
Buka terminal, salin dan tempel 1 baris perintah ini, lalu ikuti menu pilihannya:

```bash
npx github:firgiawann/motion-studio
```

Perintah ini otomatis mengecek kesiapan komputer kamu dan memasang 6 skill (lengkap dengan penjelasan singkat tiap skill) ke aplikasi AI pilihanmu tanpa ribet.

### Opsi B — Tanpa Install Apa-apa (Untuk Gemini Web di Browser)
1. Buka file [`integrations/gemini-web/INSTALL_VIA_PROMPT.md`](../integrations/gemini-web/INSTALL_VIA_PROMPT.md).
2. Salin seluruh teks prompt di dalamnya, lalu tempel langsung ke chat **Gemini Web** kamu.
3. Selesai! Kamu bisa langsung mulai chatting pakai 6 contoh prompt di atas.

---

## Mau Belajar Lebih Dalam?

Kalau nanti kamu sudah nyaman dan ingin mencoba fitur lanjutan (seperti bedah frame `motion window`, uji tempo `motion animatic`, panen preset dari XML Alight Motion, atau daftar lengkap perintah CLI `motion` & `kine`), langsung buka **[Panduan Lengkap Pengguna & AI (`USER_PLAYBOOK.md`)](./USER_PLAYBOOK.md)**.
