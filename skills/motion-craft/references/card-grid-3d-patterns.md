# 19 Card, Grid & 3D Choreography Patterns + Event-Driven Foley Map

> Adapted from [RajaskaJanuardani/motion-craft](https://github.com/RajaskaJanuardani/motion-craft) (MIT License) for cross-engine execution in **Remotion** and **KINE (`cam3d`)**.

Every pattern below pairs **geometry math**, **calibrated curve**, and a **physical material Foley SFX** (`motion sound sfx --sfx-type <kind> -o out.wav`).

---

## A. 7 3D Card Layouts (Showcase, Catalog, Portfolio)

| # | Pattern | Geometry & Motion Law | Curve | Paired Foley SFX |
| :--- | :--- | :--- | :--- | :--- |
| 1 | **Coverflow 3D** | Center card flat at `rotY=0, z=0`; neighbors angled `±52°` at `z=-180`, spacing `260px`. | `~app_switch` | `paper_feed` |
| 2 | **Ferris Wheel Cards** | Cards orbit circular path `(R cos θ, R sin θ)` while counter-rotating `-θ` to stay upright. | `~smooth_bell` | `hinge_latch` |
| 3 | **Cube Roll 3D** | 4 faces arranged on cube perimeter `translateZ(W/2)`; rotate container `90°` per beat/scene. | `~swiss_cut` | `flap_train` |
| 4 | **Cylinder Cards 3D** | `N` cards placed around vertical cylinder `rotY = i * (360/N)`, `translateZ(R)`; pan `rotY` smoothly. | `~balanced_flow` | `vinyl_catch` |
| 5 | **Helix Cards 3D** | Spiral DNA ascent: `rotY = i * 40°`, `y = i * 110px`, `z = R`; camera cranes up along axis. | `~silky_out` | `air_valve` |
| 6 | **Sphere Cards 3D** | Fibonacci sphere `(lat, lon)` distribution; camera orbits smoothly into one hero tile. | `~cont_drift` | `glass_contact` |
| 7 | **Z-Depth Tunnel** | Repeating cards/frames along `-Z` (`step = -260`); camera dollies `+Z` (`~cont_drift`) with depth fog. | `~cont_drift` | `whoosh` |

---

## B. 5 Grid Animations (Bento, Dashboard, Overview → Detail)

| # | Pattern | Geometry & Motion Law | Curve | Paired Foley SFX |
| :--- | :--- | :--- | :--- | :--- |
| 8 | **Bento Grid Reveal** | Hero tile enters first (`f=0..10`), then remaining tiles cascade by diagonal index `(row + col) * 5f`. | `~ease_out_expo` | `pop` |
| 9 | **Explode to Grid** | Start stacked at center (`rot ±12°`), then burst simultaneously into clean `N×M` grid slots. | `~heavy_out` | `flap_train` |
| 10 | **Layout Morph (Grid → Carousel)** | Shared-element interpolation of each card's `(x, y, w, h)` from overview grid into single horizontal strip. | `~swiss_cut` | `hinge_latch` |
| 11 | **Masonry Zoom Detail** | Select 1 masonry card; expand its bounds to full viewport while siblings fade/drift outward. | `~app_switch` | `glass_contact` |
| 12 | **Grid Recap Zoom-Out** | Finale shot: pull camera out from final hero slide (`scale 1.0 -> 0.28`) to reveal every prior scene tiled in a mosaic. | `~silky_out` | `chime` |

---

## C. 7 Tactile Card Interactions (Editorial, Scrapbook, Storytelling)

| # | Pattern | Geometry & Motion Law | Curve | Paired Foley SFX |
| :--- | :--- | :--- | :--- | :--- |
| 13 | **Card Stack Swipe** | Top card flicks along curved arc (`tx +600, rot +18deg, ~stack_exit`); cards below promote (`~stack_up1`, `~stack_up2`). | `~stack_exit` | `paper_feed` |
| 14 | **Fan Spread Cards** | Pivot at bottom-center (`anchor=(0.5, 1.15)`); fan angles `-24°, -12°, 0°, +12°, +24°` symmetrically. | `~am_card_fan` | `bristle_swipe` |
| 15 | **Polaroid Drop Table** | Print falls from `scale=1.45, opacity=0 -> scale=1.0` onto warm textured table with organic `±8°–20°` angle. | `~heavy_out` | `ink_stamp` |
| 16 | **Card Flip 3D** | `rotY: 0 -> 180°` around center axis; swap front/back face cleanly at `90°` (`backfaceVisibility: hidden`). | `~swiss_cut` | `flap_train` |
| 17 | **Page Curl Card** | Diagonal mask wipe + specular highlight band sweeping from bottom-right corner (`~am_page_curl`). | `~am_page_curl` | `paper_feed` |
| 18 | **Page Turn Book** | Left-spine hinge (`originX=0`); rotate `rotY: 0 -> -180°` with soft spine shadow gradient. | `~smooth_bell` | `paper_feed` |
| 19 | **Accordion Fold Card** | 3 hinged strips folding alternately (`+75° / -75° / +75°`) into a flat card (`0°`). | `~apple_settle` | `rubber_flex` |

---

## D. Event-Driven Foley & Auto-Ducking Audio Law

1. **Zero Random Audio:** Every SFX must align to the exact frame of a visual contact, click, drop, or morph (`frame_impact`).
2. **Material Match:** Paper/Polaroid → `paper_feed` / `ink_stamp`; Glass/iOS UI → `glass_contact` / `click`; Mechanical Grid/Cube → `flap_train` / `hinge_latch` / `relay_switch`; Brush/Chalk → `chalk_stroke` / `bristle_swipe`.
3. **Narration Auto-Ducking:** When mixing voiceover over BGM, duck music by **`-9 dB`** (`0.35x`) smoothly while speech is active (`motion_studio.sound.mix_with_ducking(bed, voice, duck_db=-9.0)`).
4. **Zero-Cost CLI Synthesis:**
   ```bash
   motion sound bed --mood keynote --dur 15 -o bgm.wav
   motion sound sfx --sfx-type ink_stamp -o drop.wav
   ```
