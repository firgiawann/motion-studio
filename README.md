# motion-skill

Koleksi **8 Agent Skill** lengkap untuk **Motion Graphics Editing** (KINE Engine v10.3.0, Remotion v4, koreografi kamera, dan visual style system) serta **Animasi Explainer 3D** (`3d-science-shorts` & `explainer3d-reel`).

Untuk panduan instalasi, alur kerja, dan referensi CLI lengkap bagi AI maupun developer, lihat **[`AI_GUIDE.md`](./AI_GUIDE.md)**.

## Struktur Repositori

```text
motion-skill/
├── README.md                             # Ringkasan repositori
├── AI_GUIDE.md                           # Panduan lengkap instalasi & orkestrasi 8 skill
├── MANIFEST.json                         # Indeks file, ukuran byte & checksum SHA-256
└── skills/
    ├── chunked-3s/                       # Workflow adaptif per blok -Ndetik (CHUNKED_3S_WORKFLOW.md)
    ├── kine/                             # Paket asli penuh KINE Engine v10.3.0 (Python/C99 SIMD/TS SDK, grammar, examples, benchmark, tests)
    ├── motion-camera-craft/              # Kurva kamera 3D PoV, computeMinSafeZoom, J-arc & preview mobile
    ├── remotion-best-practices/          # Panduan & referensi lengkap Remotion v4.0.551
    ├── style-editorial-scrapbook/        # Sistem desain kolase editorial, iOS 26 Liquid Glass & macOS Sequoia
    ├── style-whatsapp/                   # Sistem desain Neo-pop WhatsApp (v1 Flat-Pop & v2 2.5D)
    ├── 3d-science-shorts/                # Explainer sains vertikal 9:16 lokal (Living Stills & Three.js prosedural)
    └── explainer3d-reel/                 # Explainer cerita 3D cutaway viral (hybrid cloud AI + edit lokal)
```

## Daftar Skill

| Skill | Direktori | Ringkasan |
| :--- | :--- | :--- |
| **`chunked-3s`** | [`skills/chunked-3s`](./skills/chunked-3s) | Orkestrasi pembuatan/remake motion graphics per blok adaptif `-Ndetik` (default 3 detik) & micro-iterasi 10 frame @ 30fps |
| **`kine`** (v10.3.0) | [`skills/kine`](./skills/kine) | Engine motion graphics lengkap (`kine-engine-v10.3-mograph`): `.kine` DSL, Python SDK, TypeScript/JS SDK, C99/OpenMP SIMD, KINE-PULSE INT8, 151 `fx.*`, grammar, contoh, benchmark & test suite |
| **`motion-camera-craft`** | [`skills/motion-camera-craft`](./skills/motion-camera-craft) | Koreografi kamera, kalkulasi anti-canvas-hitam (`computeMinSafeZoom`), transisi J-arc, beat shake & preview mobile |
| **`remotion-best-practices`** | [`skills/remotion-best-practices`](./skills/remotion-best-practices) | Best practices lengkap React/TypeScript video dengan Remotion (markup, Studio interactivity, captions, maps 2D/3D, render, SaaS) |
| **`style-editorial-scrapbook`** | [`skills/style-editorial-scrapbook`](./skills/style-editorial-scrapbook) | Gaya kolase editorial tactile, Polaroid, jam Liquid Glass iOS 26, dan dek jendela macOS Sequoia 3D |
| **`style-whatsapp`** | [`skills/style-whatsapp`](./skills/style-whatsapp) | Sistem visual Neo-pop WhatsApp (palet `#2CD464`/`#FCF4EC`, bubble chat, shadow offset keras, tipografi kinetik) |
| **`3d-science-shorts`** | [`skills/3d-science-shorts`](./skills/3d-science-shorts) | Pipeline lokal gratis untuk video explainer sains 9:16 (Kokoro TTS + OpenCV Living Stills atau Three.js headless) |
| **`explainer3d-reel`** | [`skills/explainer3d-reel`](./skills/explainer3d-reel) | Pipeline explainer 3D cutaway bergaya Zack D Films dengan estimasi biaya & edit FFmpeg lokal |

## Mulai Cepat (KINE Engine)

```bash
cd skills/kine
chmod +x install.sh
./install.sh
```

Lihat [`AI_GUIDE.md`](./AI_GUIDE.md) untuk panduan instalasi tiap skill lainnya (`remotion-best-practices`, `3d-science-shorts`, `explainer3d-reel`).
