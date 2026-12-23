---
name: chunked-3s
description: KINE Adaptive Chunked Workflow for motion graphics analysis and video remakes/ex-nihilo creation using dynamic -Ndetik blocks (default 3s), 10-frame micro-iterations at 30fps, optical flow audit, cam3d Z-depth mapping, and chunked checklist verification. Use when the user invokes chunked-3s, -1detik/-2detik/-3detik, or asks to dissect, storyboard, or build KINE motion graphics block by block.
---

# KINE Adaptive Chunked Workflow (`CHUNKED_3S_WORKFLOW.md`)
*Dynamic Windowed Analysis `-Ndetik` (Default 3s) + 10-Frame Micro-Iterations @ 30fps + Zero-Laziness Law + Mental Model Keyframe/Graph & Efek Proaktif + Chunked Checklist Build*

> **Dua Mode Resmi (Full Compatibility):**
> - **Mode A — Reference Remake / Adaptasi Video:** Membedah dan membangun ulang video referensi per 3 detik pada 30 fps secara presisi (gerak kamera, kurva/graph, gerak objek, dan efek).
> - **Mode Multi-Bahasa (`-typescript`, `-javascript`, `-python` — Hanya Aktif Jika Diketik Pengguna di Prompt):** Default tetap `.kine` DSL. Jika pengguna secara eksplisit mengetik `-typescript`, `-javascript`, atau `-python`, tulis kode per blok 3 detik memakai KINE SDK resminya (`ts_sdk/kine_sdk.ts` atau `kine/py_sdk.py`) — bukan Remotion/HTML Canvas — lalu jalankan `kine preview-render scene.{ts,js,py} --range ...` dan `kine render scene.{ts,js,py}` langsung dengan seluruh 6 Hukum Kinematika, 5-Lapisan Optik, dan Self-Audit 10 Poin tetap berlaku 100%.
> - **Mode B — Original *Ex Nihilo* (`TKKA.md` + `CHUNKED_3S_WORKFLOW.md`):** Jika dipakai bersama `TKKA.md`, **Fase 1 otomatis menjadi pembuatan *Detailed Storyboard* per blok 3 detik** berbasis kurva kognitif $\Delta S$, lompatan dunia $W_k$, dan jembatan $\Phi$ — lalu menerapkan **Model Mental Keyframe/Graph & Efek Proaktif** secara otomatis tanpa perlu disuruh pengguna.

---

## 0. FLAG DURASI BLOK DINAMIS (`-Ndetik`), SUB-ITERASI 10 FRAME @ 30 FPS & HUKUM ANTI-MALAS

### A. Flag Durasi Blok Dinamis (Default `3 detik`)
Pengguna dapat memadatkan atau mengatur panjang setiap blok analisis & build kapan saja lewat flag di prompt (mendukung variasi spasi/satuan):
- **Contoh Flag:** `-1detik` / `-1 detik` / `-1s`, `-2detik` / `-2 detik` / `-2s`, `-3detik` / `-3s`, `-5detik`, `-0.5detik`, dst.
- **Perhitungan Otomatis (`N` = durasi blok dalam detik; default `N = 3.0s` jika tidak ada flag):**
  - Frame per blok: **`F_blok = round(N × 30)` frame pada 30 fps penuh**.
  - Jumlah blok total: **`ceil(Durasi_Total / N)` blok** dengan batas ***half-open disjoint*** `[k·F_blok .. (k+1)·F_blok)`.
  - Nama checklist & rentang `preview-render` otomatis mengikuti `N` (`CHECKLIST_1S.md`, `CHECKLIST_2S.md`, `CHECKLIST_3S.md`; `--range 0.0s..1.0s`, `--range 1.0s..2.0s --pre-roll 0.5s`, dst.).

### B. Protokol Sub-Iterasi 10 Frame @ 30 FPS Penuh (ANTI CONTACT-SHEET 30 FRAME & ANTI 10 FPS!)
> **PERINGATAN KRITIS #1 (ANTI 10 FPS):** Memecah blok menjadi sub-iterasi 10 frame **BUKAN** menurunkan frame rate menjadi 10 fps! Frame rate analisis **WAJIB TETAP 30 FPS PENUH** (30 frame per detik).
> **PERINGATAN KRITIS #2 (HARD CAP 10 FRAME PER FILE PNG):** **DILARANG KERAS** menjejali 30 frame (1 detik) atau 90 frame (3 detik) ke dalam 1 file gambar contact sheet! Jika 30 frame digabung dalam 1 gambar, resolusi per frame menyusut sehingga kedip 1-frame, teks mikro, ketebalan stroke, dan RGB split pasti terlewat.

**Aturan Wajib Pemecahan File & Urutan Membaca (`view_file`):**
1. **Maksimal 10 Frame per File PNG (Grid `5×2` Beresolusi Tinggi + Label `Fxxx`):**
   - Setiap blok `N` detik (`F_blok = 30 × N` frame) **WAJIB** diekstrak menjadi **`K = ceil(F_blok / 10)` file PNG terpisah**, masing-masing berisi **TEPAT 10 FRAME** berurutan:
     - **`-1detik` (30 frame/blok):** Wajib 3 file terpisah per blok → `B1_I1_F000-F009.png`, `B1_I2_F010-F019.png`, `B1_I3_F020-F029.png` (Blok 2: `B2_I1_F030-F039.png`, `B2_I2_F040-F049.png`, `B2_I3_F050-F059.png`, dst.).
     - **`-2detik` (60 frame/blok):** Wajib 6 file terpisah × 10 frame per blok (`B1_I1` s/d `B1_I6`).
     - **`-3detik` (90 frame/blok, default):** Wajib 9 file terpisah × 10 frame per blok (`B1_I1` s/d `B1_I9`).
2. **DILARANG Memborong Lintas Blok Sekaligus:**
   - **DILARANG** memanggil `view_file` untuk detik `0–1`, `1–2`, `2–3`, `3–4` sekaligus dalam satu langkah!
   - **WAJIB Sekuensial 1 Blok per Langkah:**
     - **Langkah Blok 1:** Buka `B1_I1 (F000–F009)`, `B1_I2 (F010–F019)`, `B1_I3 (F020–F029)` → bedah detail per frame & langsung tulis Blok 1 ke `NOTE.TXT`.
     - **Langkah Blok 2:** Baru buka `B2_I1 (F030–F039)`, `B2_I2 (F040–F049)`, `B2_I3 (F050–F059)` → tulis Blok 2 ke `NOTE.TXT`.
     - Ulangi terus **1 blok per langkah** sampai blok terakhir!

### C. Hukum Anti-Malas & Kepatuhan Mutlak (*Zero-Laziness Law*)
**Semua instruksi pengguna WAJIB dituruti secara utuh tanpa pengecualian — berapa pun panjang videonya** (6 detik, 30 detik, 2 menit, atau 5 menit) dan berapa pun jumlah bloknya (misalnya `-1detik` pada video 30 detik = 30 blok × 3 iterasi = 90 sub-iterasi penuh):
1. **DILARANG KERAS menggabungkan, memperlebar, atau melompati blok** di tengah jalan dengan alasan video terlalu panjang atau menghemat ruang/waktu.
2. **DILARANG KERAS menurunkan FPS analisis** (dari 30 fps ke 10 fps / 5 fps / 1 fps) atau sekadar mengambil 3–5 frame sampel per blok.
3. **DILARANG KERAS menulis deskripsi malas/singkatan** seperti *"sama seperti blok sebelumnya"*, *"transisi standar"*, *"lanjut sampai akhir"*, atau `"..."` untuk memotong laporan.
4. **DILARANG KERAS menulis kode atau merender sebelum disetujui** jika pengguna meminta *"jangan dulu buat video, analisis aja dulu"*.
5. **Paritas Kualitas Blok 1 = Blok Terakhir:** Kedalaman, presisi nomor frame (`Fxxx`), analisis beat audio, graph/kurva, kamera, elemen, dan efek `effect.md` pada Blok terakhir **WAJIB 100% setara** dengan Blok 1!

---


### D. Protokol Presisi v10.3.0 — Smooth Flow, `cam3d` Z-Depth, Optical Flow Audit, Build 10-Frame, Aset JIT & Loop Modular (WAJIB!)
1. **Audit Optical Flow Sebelum Memilih Graph (`kine flow-audit`):**
   - Di Fase 1 (Mode A), **WAJIB** jalankan `python3 -m kine flow-audit ref.mp4 --block-size 10 -o ref_flow.json` untuk membaca kecepatan nyata (`p90 px/frame`), *Spike Ratio*, *Dead Frames (<1 px/f)*, dan `recommended_curve` pada setiap 10 frame.
   - **DILARANG** asal menempel `~am_main` (`4.38×` peak) atau `~am_entry` (`18×` snap) ke seluruh video! Untuk gerakan *smooth/editorial*, **WAJIB** gunakan 6 preset Smooth Flow v10.3.0 (`~smooth_bell`, `~balanced_flow`, `~silky_out`, `~soft_entry`, `~soft_exit`, `~cont_drift` / `~am_glide` yang sudah diperbaiki) dengan overlap `35%–55%` agar *dead frames* mendekati nol.
2. **Wajib `cam3d` + Peta Z-Depth Nyata (Anti-Datar `Z = 0`):**
   - **DILARANG KERAS** memakai `cam2d` dan menumpuk elemen di bidang datar `Z = 0` apabila video referensi menunjukkan *dolly-in/out*, parallax multi-bidang, kartu/objek bertumpuk di kedalaman Z, atau *foreground blur* melintas lensa!
   - Di Fase 1, `NOTE.TXT` wajib mencatat **Peta Koordinat Z-Depth** per scene (`Z < 0` background, `Z = 0` hero, `Z > 0` foreground, plus lintasan `cam3d.pos.z`). Di Fase 3, gunakan `cam3d` (`make_cam3d` / `makeCam3D`, `.dolly_z()`) dan wajib lolos `sc.audit_z_depth()` (`passed == True`).
3. **Granularitas Ketat `NOTE.TXT` & Build Per 10 Frame (Anti-Shortcut & Anti-Reward-Hacking):**
   - Untuk video kompleks / mode presisi, **`NOTE.TXT` wajib ditulis per 10 frame (3 entri per detik)** dengan 4 bagian tetap: (1) Ringkasan per frame, (2) Elemen & Konstruksi, (3) Keyframe + Overlapping + Graph + **Z-Depth**, (4) Efek `effect.md`.
   - Saat **Fase 3 (Build)**, **DILARANG KERAS** membangun 1 scene penuh sekaligus (mis. 77 frame) atau merender 1 grid raksasa! Kerjakan, `preview-render`, bandingkan langsung dengan strip `Bk_Ix`, perbaiki, **WAJIB preview-render ulang setiap revisi**, lalu centang `[x]` **per 10 frame satu per satu** (`CHECKLIST_10F.md`). **DILARANG** mencentang beberapa blok sekaligus (`sed -i` borongan) atau melompat ke blok berikutnya sebelum revisi terakhir diverifikasi pikselnya.
4. **Just-in-Time Asset Fetching + Wajib Inspeksi Visual Aset:**
   - Jangan mengunduh semua aset gambar sekaligus di awal; cari & unduh gambar tepat saat masuk ke 10 frame / scene yang membutuhkannya agar pose dan framing menyatu dengan komposisi.
   - **WAJIB** panggil `view_file` pada setiap gambar hasil unduhan atau generasi (`image_gen`) sebelum dipasang ke skrip (pastikan subjek benar, bukan salah orang/watermark/rusak).
5. **Deteksi & Arsitektur Modular untuk Video *Looping*:**
   - Di Fase 1, wajib petakan **Blok Unik vs Blok Loop (+ catatan delta transisi seperti crossfade overlap)** sebelum coding.
   - Di Fase 3, bangun scene yang berulang sebagai modul reusable (`!comp` di `.kine` atau fungsi modular di `-python`/`-typescript`) agar revisi Z-depth dan kurva pada scene unik otomatis sinkron 100% ke seluruh bagian loop tanpa duplikasi kode.

---

7. **Desain `cam3d` dari Nol untuk Ruang 3D (DILARANG Copy `dx`/`dy` dari `cam2d`!):**
   - Jangan pernah menyalin koordinat `dx`/`dy` atau zoom dari rig 2D (`cam2d`) ke `cam3d`. Hitung framing perspektif 3D sejati sejak awal: `scale = focal / (cam_z - obj_z)` dan kunci posisi `(cam_x, cam_y)` terhadap setiap hero di `obj_z` nyatanya.
   - Berkat perbaikan `kine/rasterizer.py` v10.3.0, seluruh entitas world-space — **termasuk layer di `pos_z = 0` dan `grid`** — ikut bergerak, dolly-Z, dan roll bersama `cam3d` (hanya layer `fixed=true` yang tetap menempel di layar).
8. **Hukum Inspeksi Visual 100% Tanpa Skip Strip (*Zero-Skipped-Strip `view_file` Law*):**
   - Menjalankan `kine preview-render` saja **BELUM CUKUP**. AI **WAJIB** membuka **100% setiap PNG strip 10-frame** (`B01_I1` sampai blok terakhir) via `view_file` dan mengaudit **elemen demi elemen** terhadap pergerakan kamera dan framing referensi — **DILARANG KERAS** melompati satu strip pun atau sekadar melirik sekilas.
   - Jika ditemukan elemen yang diam/tertinggal kamera, terpotong, melenceng dari Z-depth, atau gerak patah, wajib langsung diperbaiki dan di-re-preview sebelum lanjut ke blok berikutnya.
9. **Hukum Restraint FX Tipografi (*Anti-Brutal Opening FX*):**
   - Dilarang menempelkan `fx.wavewarp` agresif atau blur berlebihan (`sigma >= 7.5`) pada font display serif tipis/editorial saat referensi aslinya bersih dan minimalis.
   - Gunakan de-focus halus (`sigma <= 2.5`) dan dolly-out 3D yang bersih agar keterbacaan tipografi tetap tajam dan elegan.

## 1. MODEL MENTAL KEYFRAME & GRAPH (6 Hukum Emas Kinematika Mata Manusia)

> **Kenapa AI sering menghasilkan graph yang "terlalu tajam, patah, dan kaku" padahal sudah menonton 30 fps?**
> Karena AI melihat *curve* sebagai sekadar nama preset tempelan, bukan **fisika kecepatan terhadap waktu**. Berdasarkan bedah XML dua proyek produksi Alight Motion nyata (`New Project 86` & `Gemini 3 Mograph` @ 60fps), ada **6 Hukum Emas Kinematika** yang WAJIB menjadi insting otomatis AI di setiap blok 3 detik—baik saat meniru referensi maupun membuat dari nol:

### Hukum 1 — Durasi Menentukan "Rasa" Kurva (Anti-Durasi Pendek!)
Kurva yang sama (`~am_main` = `cubicBezier(0.42, 0, 0, 1)`) akan terasa **kasar/menampar** jika dipadatkan ke `0.30s`, tetapi terasa **licin seperti sutra** jika diberi ruang bernapas:
- **Kamera (`#cam`):** Median produksi nyata adalah **`1.23s – 1.65s`** (rentang sehat `0.75s – 2.00s`, maksimal `4.47s` untuk drift panjang). **DILARANG** membuat gerak kamera standar hanya `0.25s – 0.45s` lalu berhenti mati!
- **Objek & UI:** Median produksi nyata adalah **`0.87s – 1.00s`** (rentang sehat `0.60s – 1.40s`), kecuali *rapid-fire montage* memang berdurasi 4–10 frame.

### Hukum 2 — Peta Keputusan Memilih Graph Berdasarkan Fisika & Mata Manusia
Jangan menebak preset secara acak. Pilih kurva secara sadar dari **kondisi kecepatan awal ($v_0$) dan kecepatan akhir ($v_1$)** yang dilihat mata manusia:

| Situasi Gerak & Persepsi Mata | Kondisi Kecepatan | Kurva KINE Wajib | Proporsi Nyata | Kapan Dipakai |
| :--- | :--- | :--- | :---: | :--- |
| **1. Gerakan Utama / Kamera Standar** | Start halus dari diam ($v_0=0$) $\to$ puncak cepat $\to$ ekor rem panjang ($v_1 \to 0$) | `~am_main` (`bezier(0.42,0,0,1)`) | **67%–86%** kamera | Tulang punggung semua pan, zoom, tilt, dan gerak UI utama (`1.0s–1.8s`). |
| **2. Masuk Tepat Sesudah Hard Cut** | Sudah melaju kencang di frame 1 ($v_0=\text{max}$) $\to$ melambat mulus ($v_1=0$) | `~am_entry` (`bezier(0,0,0,1)`) + `pre_roll=` | **10%–14%** | Eksklusif tepat setelah potongan scene/cut agar momentum menembus halus (`0.72s–1.15s`). |
| **3. Keluar Menuju Hard Cut (Whip-Out)** | Menahan pelan ($v_0 \approx 0$) $\to$ ngebut menghantam cut ($v_1=\text{max}$) | `~am_exit` (`bezier(0.89,0,0.32,1)` / `bezier(0.63,0,0.35,1)`) + **`overhang=`** | **10%–19%** | Wajib dipanjangin `0.25s–0.70s` **melewati batas cut** agar kamera TIDAK pernah mengerem sebelum pindah scene! |
| **4. UI Reveal / Size Morph Ringan** | Tarikan awal lebih sigap dari `~am_main`, ekor tetap halus | `~am_ui` (`bezier(0.34,0,0,1)`) / `bezier(0.29,0,0,1)` | **10%** objek | Perubahan `box.w`/`box.h`, lingkaran mekar, kartu UI masuk. |
| **5. Pantulan Organik (Hero Objek Saja)** | Overshoot elastis "tuing-tuing" yang memantul lalu tenang | `~elastic` / `spring(...)` | **~5%** objek (**0% kamera!**) | **HANYA** untuk pop ikon/kartu hero jika cocok suasana. **DILARANG KERAS pada `#cam`!** |
| **6. Kanal Optik, Fase & Laju Konstan** | Laju stabil tanpa sentakan percepatan | `~linear` | **20%–49%** non-spasial | **Bukan untuk posisi kamera!** Khusus untuk `opacity` crossfade, `fx.exposure_flash`, `fx.dots2.phase`, `fx.progress`, `fx.textrand`, `fx.blink2`. |
| **7. Aksen Ritmis / Beat Glitch / Toggle** | Lompatan instan tepat di ketukan | `~step_beat` (`step 1 0`) | **7%–15%** | Khusus sinkronisasi beat keras, kedipan `fx.softglow`, atau potongan stroboskopik. |

### Hukum 3 — Wajib Multi-Null Overlapping Camera + Horizon Lock (Anti 0% Overlap / Anti Miring)
> **Penyakit nomor 1 AI pada mograph:** 0% overlap dan penuh *dead-gap* (kamera bergerak → berhenti mati ke kecepatan 0 → diam → baru mulai gerakan berikutnya), plus `#cam rot` yang dibiarkan miring saat teks/logo dibaca.

Di Alight Motion nyata, animator menumpuk `Null 1 → Null 2 → Null 3` sehingga rentang geraknya saling bertindih **35% – 96%**. Di KINE v10.3, AI **WAJIB** memodelkannya secara proaktif memakai:
- **Additive Overlapping (`+[t0..t1] 0 -> delta ~am_main`)** untuk `pos.x`, `pos.y`, dan `rot`.
- **Log-Space Multiplicative Overlapping (`*[t0..t1] 1.0 -> ratio ~am_main`)** untuk `zoom`.
- **Aturan Overlap Wajib:** Saat gerakan kamera A baru berjalan ~45%–65% (masih meluncur di ekor perlambatannya), gerakan kamera B **sudah mulai** menumpuk di atasnya. Dengan begitu, **kecepatan bersih kamera tidak pernah jatuh ke 0** di tengah aliran scene!
- **Multi-Axis Stagger (`0.03s – 0.10s`):** Geser sedikit waktu mulai antara `pos`, `zoom`, dan `rot` (±2°..±8°) agar lintasan kamera melengkung organik (*arc*), bukan bergeser lurus robotik.
- **Horizon Lock pada Fase Baca:** Rotasi kamera (`rot`) hanya dipakai untuk momentum ayunan/whip transisi dan **WAJIB kembali ke `0°`** tepat saat teks hero, kartu UI, atau logo resmi masuk fase baca (*hold*). Teks/UI/logo resmi tidak boleh miring aneh kecuali referensi memang sengaja memiringkannya.

### Hukum 4 — Wajib `pre_roll=` & `overhang=` di Batas Cut
- **DILARANG** mengakhiri keyframe keluar tepat di detik cut (karena kurva pasti mengerem dulu) dan **DILARANG** mereset `#cam` dengan `~step` yang memutus momentum.
- Gunakan `overhang=0.35s..0.75s` pada `~am_exit` sebelum cut, dan `pre_roll=0.15s..0.35s` pada elemen/kamera yang masuk membawa momentum setelah cut.

### Hukum 5 — Cara Membaca Graph dari Referensi 30 fps (Mode A)
Saat menonton 90 frame (3 detik), AI wajib mengukur jarak perpindahan piksel antar frame:
- Jika perpindahan terbesar ada di **3–5 frame pertama** lalu melambat panjang → `~am_entry` (`0,0,0,1`).
- Jika lambat 2–3 frame, ngebut di **sepertiga awal**, lalu ekor panjang 20–40 frame → `~am_main` (`0.42,0,0,1`).
- Jika makin cepat hingga **frame tepat sebelum cut** (disertai motion blur makin tebal) → `~am_exit` + `overhang=`.
- Jika objek melewati posisi target lalu balik lagi → `~elastic` (objek saja).

### Hukum 6 — Master-Slave Kinetic Coupling (Sinkronisasi Garis/Trail dengan Kamera)
- Setiap kali kamera mengikuti garis atau jalur yang sedang tergambar (*camera-following trail* antar node), `trim_end` **DILARANG** memakai kurva *harsh snap* (`~am_main` pendek) yang melesat 100% dalam 0,12 detik sehingga garis terlihat "tiba-tiba muncul" sementara kamera tertinggal.
- Kurva `trim_end` wajib **dikopel (*coupled*)** dengan kurva translasi kamera (misalnya `~am_ui` atau kurva S-halus dengan durasi setara pan kamera), sehingga ujung garis selalu terlihat aktif "berjalan" mendahului pusat kamera sebesar **10%–20% lebar layar** dari node A ke node B.

---

## 2. MODEL MENTAL KESADARAN EFEK PROAKTIF (Memaksimalkan 151 Efek `effect.md`)

> **Jebakan *High-Degree-of-Freedom*:** KINE v10.3 punya **151 efek visual `fx.*`**, **21 efek 3D CPU-SIMD**, **29 mode blending**, dan **Border & Shadow Pro**. Dua kesalahan ekstrem yang sama-sama fatal: (1) tidak memakai efek sama sekali sehingga datar, atau (2) menempel banyak efek tanpa disiplin sampai mengotori *clean space*.
> **Prinsip Disiplin Optik (*Clean Space First, Purposeful FX Only*):** Komposisi bersih, skala dominan, dan kejernihan visual selalu nomor satu. Setiap efek dari **5 Lapisan Optik** di bawah ini wajib punya alasan fungsional yang jelas—jika efek justru membuat kotor atau menurunkan kontras, **hapus efeknya**!

1. **Lapisan 1 — Atmosfer & Kedalaman Ruang (*Never Dead-Flat Canvas*):**
   - Jangan biarkan kanvas polos mati. Tambahkan kedalaman halus memakai `fx.fourcolor` / `fx.gradientoverlay` + pola ber-parallax (`fx.dots2` / `fx.grid2` pada `parallax=0.35..0.65`, opacity tipis `0.03–0.08`) atau `fx.clouds` / `fx.starfield` untuk tema gelap.
2. **Lapisan 2 — Fisika Kecepatan (*Velocity-Coupled Optics*):**
   - Setiap *whip-pan*, *whip-zoom*, sapuan kursor, atau bola orbit (`pin=#path`) **WAJIB** memicu efek kecepatan yang sesuai: `fx.motionblur`, `fx.directionalblur`, `fx.radialblur`, `fx.chromaticzoomblur`, atau `fx.zoomstreaks` tepat di puncak kecepatan (dan mereda saat pelan).
3. **Lapisan 3 — Lensa, Fokus, Materialitas & 3D Presence (*Tactile UI & Triad 3D*):**
   - Pemisahan foreground vs background gunakan `fx.lensblur` (bokeh optik nyata, bukan blur datar kusam).
   - Berikan dimensi material pada kartu/tombol/logo hero: `fx.lightsweep` (kilatan kaca terkontrol), `fx.innershadow` / `fx.innerglow`, `fx.softglow` / `fx.deepglow`.
   - **Protokol Triad 3D (Anti "Stiker 2D Datar"):** Setiap objek fisik atau hero visual berdimensi 3D (HP, kartu, badge, peta, logo hero) **WAJIB** menggabungkan 3 elemen:
     1. **Perspektif nyata:** `fx.flip3` atau tilt `rot.x`/`rot.y` yang terasa (`12°–28°`, bukan `2°` yang nyaris datar).
     2. **Ketebalan / Volume:** `fx.rasterextrude` dan/atau `fx.smoothbevel` (atau primitif 3D CPU-SIMD seperti `fx.torus3d`, `fx.box3d`, `fx.pagecurl`, `fx.fracture3d`).
     3. **Bayangan berarah:** `fx.longshadow` atau *blurred offset shadow* yang bereaksi terhadap sudut objek.
4. **Lapisan 4 — Jembatan Optik Antar-Scene (*Optical Cut Glue*):**
   - Di titik cut atau lompatan dunia $W_k \to W_{k+1}$, pasang jembatan optik singkat yang menyatukan potongan: `fx.exposure_flash` (kilatan halus 0.2s–0.4s), `fx.wipe` / `fx.radialwipe`, `fx.blockdissolve`, `fx.glitch`, atau `fx.chromaticzoomblur`.
5. **Lapisan 5 — Global Cinema Finishing (Polishing Konsisten):**
   - Tutup seluruh komposisi dengan finishing terkontrol: `fx.grade` (OkLCh warna konsisten) + `fx.sharpen` ringan (teks renyah) + `fx.filmgrain` mikro (`0.012–0.02` anti-banding) + `fx.vignette` tipis (`0.03–0.08`).
   - *Catatan Performa:* Hindari menumpuk 3+ blur raksasa sekaligus di atas zoom >2.5x jika tidak perlu; gunakan efek secara cerdas di rentang `span=` aktifnya saja.

### Hukum Kebersihan Optik & Anti-Flat-Aura
- **DILARANG KERAS membuat glow/aura memakai `circle` solid ber-opacity rendah tanpa blur!** Di latar putih atau hitam bersih, `circle` tanpa `fx.gaussianblur` besar / `fx.softglow` / `fx.deepglow` hanya akan terlihat seperti lingkaran abu-abu/biru flat berpinggir tajam yang murahan. Di latar putih bersih, utamakan *soft shadow* atau *tinted glow* sangat tipis.
- **Contrast & Readability Guard:** Setiap efek cahaya (`fx.lightsweep`, `fx.bloom`, `fx.lensflare`, `fx.softglow`) wajib diinspeksi di frame puncaknya agar teks utama tidak pernah "terbakar" atau hilang kontras.

---

## 3. HUKUM KONSTRUKSI UI MODULAR, PROPORSIONALITAS & TIPOGRAFI PRESISI

1. **Pemisahan Aset Unduhan vs Konstruksi UI Native Modular (Anti "PNG Pop-Up"):**
   - **WAJIB Download (`img`):** Foto, peta asli, logo brand resmi, avatar, dan ilustrasi kompleks.
   - **WAJIB Bangun Modular Native:** Komponen UI yang beranimasi (kartu *expanding pill*, search bar, panel, badge frame, mask reveal). Bangun memakai `rrect` + clip/mask + animasi `box.w`/`box.h`/`r` + ikon/logo unduhan di dalamnya agar bisa mekar horizontal dan bertransisi mulus. **DILARANG** menaruh seluruh kartu UI sebagai satu PNG statis lalu di-`scale 0.15 -> 1.0 ~elastic` (*plop!*).
2. **Proporsi Skala & Kepadatan Layar (*Scale & Occupancy Parity*):**
   - Jangan biarkan badge, kartu UI, atau isi layar HP menyusut terlalu kecil hingga kalah dominan atau menyisakan ruang kosong bocor. Di Mode A, cocokkan rasio ukuran elemen terhadap tinggi frame referensi; di Mode B, jaga hierarki skala tegas dengan *negative space* yang disengaja.
3. **Hukum Tipografi Presisi (Anti-Hardcode Kerning & Optical Centering):**
   - **DILARANG KERAS** memecah satu kata menjadi beberapa node `text` terpisah lalu menebak koordinat `pos.x` per huruf di kepala (seperti `s=1570, l=1612, ...`) — itu pasti merusak kerning dan simetri optik!
   - Untuk *tracking expansion* (melar jarak huruf) atau animasi per-huruf/per-kata, **WAJIB** gunakan properti native `tracking` atau `Text Transform` (`fx.texttransform`), dan jika memakai `split=words`, wajib audit jarak spasi serta titik tengah optiknya langsung di piksel preview 30 fps (jangan percaya sintaks secara buta).
4. **Larangan "Fade-Only Typography" & Elemen Filler Murahan:**
   - Teks utama/hero **DILARANG** hanya muncul dengan `opacity 0 -> 1` pucat. Pilih koreografi nyata: *kinetic push* (kata baru mendorong kata lama bergeser), *tracking expansion*, *focus-snap* (`gaussianblur` masuk tajam), atau `Text Transform`.
   - Jangan mengarang elemen tempelan (seperti progress bar kecil atau label status acak) yang tidak ada di referensi jika justru bertabrakan dan merusak *negative space*.

---

## 4. FASE EKSEKUSI CHUNKED DINAMIS PER `N` DETIK (Default 3s | Flag `-Ndetik`)

Pecah durasi total menjadi blok **`N` detik (`F_blok = round(N × 30)` frame @ 30 fps penuh)** sesuai flag pengguna (`-1detik` = 30 frame, `-2detik` = 60 frame, default `-3detik` = 90 frame) dengan batas ***half-open disjoint*** (`[0..F_blok)`, `[F_blok..2·F_blok)`, dst.) agar tidak ada satu frame pun yang ter-render ganda.

### Fase 1 — Analisis `N` Detik via Sub-Iterasi 10 Frame @ 30fps (Mode A) atau Storyboard `N` Detik (Mode B) → `NOTE.TXT`
- **Mode A (Reference Copy):** Ekstrak & tonton **30 fps penuh** HANYA `N` detik aktif yang dipecah per **10 frame × K iterasi** (mis. `-1detik` = 3 iterasi × 10 frame = 30 frame utuh), tulis lengkap ke `NOTE.TXT` sebelum lanjut ke blok berikutnya. **Patuhi Hukum Anti-Malas untuk seluruh durasi video.**
- **Mode B (Dipakai Bareng `TKKA.md` — Dari Nol):** Rancang **Detailed Storyboard per Blok `N` Detik** langsung ke `NOTE.TXT` (jangan langsung coding seluruh video!).

**Template Wajib Per Blok di `NOTE.TXT`:**
```text
=== BLOK XX (t0.00s – t1.00s | [fStart..fEnd) = F_blok frames @ 30fps) ===
[Mode A — Bedah Sub-Iterasi 10 Frame @ 30fps Penuh (WAJIB UTUH, ZERO LAZINESS)]
- Iterasi 1 (Fxxx–Fyyy | ...s–...s): (detail eksak per frame: onset, kedip 1-frame, teleport, warna, gerak)
- Iterasi 2 (Fxxx–Fyyy | ...s–...s): (...)
- Iterasi K (Fxxx–Fyyy | ...s–...s): (...)
[Mode B / TKKA Only]
- Target Kognitif ΔS: L_t=(...), T_t=(...), E_t=(...)
- Dunia Visual W_k & Jembatan Φ: Dunia=(...) | Jembatan=(Semantik/Morfologis/Kinetik) | Q(C)=R*N*I(Φ)

1. ARSITEKTUR KAMERA & GRAPH (#cam 4-DoF — WAJIB MULTI-NULL OVERLAP):
   - Track 1 (pos/zoom/rot): [tA..tB] (durasi >= 0.8s–1.7s) +[...]/[...] ~am_main | stagger=...
   - Track 2 (overlap 40%–85%): [tC..tD] +[...]/[...] ~am_main / ~am_exit overhang=...
   - Cek Dead-Gap & Horizon: TIDAK ADA titik kecepatan 0 mati; rot=0° pada fase baca teks/UI/logo.

2. OBJEK, UI MODULAR, TRAIL & TIPOGRAFI (Onset → Active Life → Exit):
   - #obj_1: Tipe=(Aset img / UI Modular Native / Triad 3D) | Skala=(% tinggi frame) | Onset=(kurva + durasi) | Active=(trail coupling / kinetic push / native tracking) | Exit=(kurva + overhang)

3. PETA EFEK 5-LAPISAN OPTIK (`effect.md` — PURPOSEFUL & CLEAN SPACE FIRST):
   - L1 Atmosfer: (...) | L2 Kecepatan: (...) | L3 Lensa/Material/Triad 3D: (...)
   - L4 Jembatan Cut: (...) | L5 Finishing & Blend/Mask: (...) | Cek Anti-Flat-Aura & Readability: OK

4. CARRY-OVER STATE KE BLOK XX+1:
   - #cam akhir di t1: pos=(x,y), zoom=z, rot=r, track yang masih overhang=(...)
```

### Fase 2 — Ubah `NOTE.TXT` Menjadi `CHECKLIST_<N>S.md` (mis. `CHECKLIST_1S.md` / `CHECKLIST_3S.md`)
Pecah setiap blok `N` detik menjadi item checklist yang memuat kriteria lulus: (1) Kamera Multi-Null Overlap + Horizon Lock, (2) Graph & Durasi natural + Trail Coupling, (3) UI Modular Native / Proporsi Skala / Triad 3D / Tipografi Presisi (nol hardcode kerning), (4) Efek 5-Lapisan dari `effect.md` fungsional & bersih (*Clean Space First*, bebas flat aura & silau), (5) Audit TKKA (jika Mode B).

### Fase 3 — Chunked Build → Preview 30fps → Audit Piksel Nyata → Centang `[x]`
> **Jangan pernah percaya sintaks DSL secara buta — verifikasi piksel hasil render setiap blok 3 detik!**

Kerjakan **TEPAT 1 BLOK (`N` detik) PER ITERASI** (jangan pernah melompat ke Blok `k+1` sebelum Blok `k` lolos audit piksel!):
1. **[Mode A] Buka Ulang Referensi 10-Frame Blok Aktif:** Sebelum menulis kode Blok `k`, panggil `view_file` pada strip 10-frame Blok `k` (`Bk_I1`, `Bk_I2`, `Bk_I3`) untuk mencocokkan warna, skala, posisi, dan timing frame eksak.
2. Tulis kode (`.kine`, atau `.ts`/`.js`/`.py` jika flag bahasa aktif) HANYA untuk Blok `k` mengikuti `NOTE.TXT` + Hukum Kinematika + 5-Lapisan Optik + Hukum UI/Tipografi di atas.
3. Render preview 30 fps **dengan overlap sambungan** sesuai `N` detik:
   - Blok 1: `kine preview-render scene.kine --range 0.0s..<N>s -o prev_b01/` (mis. `0.0s..1.0s` untuk `-1detik`)
   - Blok 2+: `kine preview-render scene.kine --range <tStart>s..<tEnd>s --pre-roll 0.5s -o prev_b02/`
4. **Bandingkan Langsung Piksel Preview vs Referensi `Bk_I1 / I2 / I3`:** Jika ada satu pun cacat (smear, warna meleset, kurva kaku, trim/comp/wipe meleset), **perbaiki kode Blok `k` dan preview-render ulang** sampai lolos 100%.
3. **Self-Audit 10 Poin Pada Piksel Nyata Sebelum Boleh Centang `[x]`:**
   - [ ] **Anti-Graph-Kaku:** Apakah durasi kamera ≥ 0.8s–1.7s dan kurvanya terasa licin di mata (tidak nyentak/terlalu tajam)?
   - [ ] **Anti-Dead-Gap (Multi-Null Overlap):** Apakah track `#cam` saling bertindih (`+[...]`/`*[...]`) 35%–85% dan sambungan dari `--pre-roll 0.5s` mengalir tanpa patah/reset `~step`?
   - [ ] **Horizon Lock & Anti-Kamera-Mati:** Apakah semua sumbu kamera hidup di transisi, dan `rot` kembali ke `0°` saat teks/UI/logo masuk fase baca?
   - [ ] **Trail Coupling & Anti-Objek-Beku:** Apakah garis/trail berjalan sinkron mendahului kamera (tidak tiba-tiba muncul) dan setiap objek punya onset, *active life*, serta exit yang mulus?
   - [ ] **UI Modular, Proporsi Skala & Triad 3D:** Apakah kartu/pill UI dibangun modular native (bukan PNG pop-up `~elastic`), proporsi skalanya dominan/seimbang, dan objek 3D punya perspektif + volume (`fx.flip3`/`fx.rasterextrude`/`fx.smoothbevel`) + bayangan?
   - [ ] **Tipografi Presisi & Simetri Optik:** Apakah nol hardcode `pos.x` per huruf (memakai `tracking`/`Text Transform` native), spasi `split=words` simetris di piksel nyata, bebas `opacity`-only, dan bebas filler murahan?
   - [ ] **Clean Space First & Anti-Flat-Aura (`effect.md`):** Apakah 5-Lapisan Optik fungsional (tidak cluttered), bebas lingkaran aura flat tanpa blur, dan bebas efek silau yang membakar teks?
   - [ ] **Zero Blank-Frame:** Apakah tidak ada frame putih/hitam polos tak disengaja di seluruh blok?
   - [ ] **[Mode B / TKKA]:** Apakah bebas *Inersia Domain*, *Lompatan Tanpa Jembatan*, *Abstraksi Hampa*, dan *Degradasi Statis*?
   - [ ] **Verifikasi Piksel Visual:** Apakah blok ini benar-benar sudah ditonton pikselnya (bukan sekadar berasumsi kode sudah benar)?
4. Jika ada satu pun yang gagal, perbaiki blok itu dan render preview ulang sampai lolos. Baru centang `[x]` dan lanjut ke blok berikutnya.

### Fase 4 — Final Render, Strict Frame-Accounting & Sabuk Pengaman `-deactive`
Setelah semua blok `[x]`:
1. **Clean Build & Strict Frame-Accounting (Anti-Audio-Desync):**
   - Jika merender via potongan chunk, **WAJIB hapus bersih (`rm -f`)** semua file chunk/frame lama sebelum render ulang.
   - Pastikan rentang frame setiap chunk ***half-open disjoint*** (`[start, end)`) sehingga tidak ada adegan yang ter-render ganda.
   - Jalankan **Frame-Count Assertion Gate** dengan `ffprobe` pada setiap chunk (`nb_frames`) dan verifikasi `sum(nb_frames) == exact_target_frames` **SEBELUM** concat & muxing audio.
   - **DILARANG diam-diam memakai `ffmpeg -shortest`** untuk menutupi selisih durasi! Jika selisih durasi video vs audio referensi `> 1 frame (±0.033s)`, pipeline WAJIB **STOP dan perbaiki**, bukan memotong ending secara paksa.
2. **3 Cek Ringan yang KEBAL dari `-deactive verify, hunter`:**
   - Walau pengguna memakai flag `-deactive verify, hunter` untuk mempercepat iterasi, **3 cek ringan ini TIDAK BOLEH DIMATIKAN**:
     1. **Frame-Count & Audio Duration Check** (`ffprobe`, toleransi `<= 1 frame`).
     2. **Zero Blank-Frame Scan** (pastikan 0 frame putih/hitam polos tak disengaja di tengah video).
     3. **Ending Frame Lock** (inspeksi visual 10 frame terakhir untuk memastikan logo/teks penutup sudah selesai animasi dan memiliki *hold* bersih sebelum frame terakhir).
