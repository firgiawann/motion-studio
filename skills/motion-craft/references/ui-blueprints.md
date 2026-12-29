# UI Blueprints, Narrative Consistency & Organic Scatter Rules

Concrete layout and visual discipline rules distilled from real multi-iteration iOS + Polaroid edits.

---

## 1. Single-Platform Consistency Rule (Zero Mix-Ups)
- Pick **ONE** messaging/OS ecosystem per story arc and keep it 100% consistent across Lock Screen notifications, chat threads, icons, and sound cues:
  - **iMessage / Apple Ecosystem:** Blue outgoing bubbles (`#007AFF`), light gray incoming (`#E9E9EB`), SF/Inter clean header, iOS Lock Screen glass banner with Messages icon.
  - **WhatsApp Neo-Pop Ecosystem:** Green accent (`#2CD464`), mint outgoing (`#E4FCDC`), cream canvas (`#FCF4EC`), `3px` dark stroke + hard-offset `0`-blur shadow, WhatsApp notification banner.
- Never open a WhatsApp notification into an iMessage thread (or vice versa) unless the script explicitly portrays switching apps.

## 2. iOS Safe-Area & Dynamic Island Margins (1080×1920 & 1080×1440)
- **Top Status Bar / Dynamic Island Reserve:** Keep top **`110px–135px`** (or ~`7%–9%` of height) strictly for time (`9:41`), Dynamic Island pill (`240×68`, `r=34`, `#0A0A0A`), and signal/battery indicators.
- **Navigation Header (`< Back`, Contact Avatar, Title):** Start below the safe-area reserve (`y >= 150px` from top edge, NEVER colliding with Dynamic Island or top bezel).
- **Bottom Home Indicator:** Reserve bottom `48px` for the centered home pill (`320×10`, `r=5`).

## 3. Modern Component Blueprints
- **iOS 26/27 Lock Screen Liquid Glass Clock:**
  - Bold rounded numerals (`Nunito-Bold` / `Inter-Bold`), refractive magnified backdrop (`1.08x`), soft blur (`3.5–4.6px`), vertical milky-pearl wash (`0.34 -> 0.14`), diagonal specular sheen, crisp white Fresnel rim, **ZERO drop shadow**.
  - Prefer **Remotion** (`backdrop-filter: blur(22px) saturate(190%)`) when animating live moving video/photos behind glass.
- **iOS Gallery Carousel + Share Sheet:**
  - Clip carousel strip cleanly inside card bounds (`overflow: hidden` in Remotion; `clip=true` in KINE).
  - Animate smooth horizontal slide (`~smooth_bell`) during holds so the gallery never looks frozen.
  - Share sheet rises from bottom (`~app_switch`, `r=36` top corners) with subtle background dim (`0 -> 0.35`).
- **Apple Music Pill + Live Equalizer:**
  - Translucent glass pill + album art thumbnail (`r=10`, `fit=cover`) + **3–5 animated equalizer bars** pulsing to the mapped BPM so the hold stays visibly alive.
- **Figma Selection Box:**
  - `#1A78E9` vector outline (`2.5px`) + 8 white-filled `#FFFFFF` square handles (`10×10`) + optional bottom dimension pill (`420 × 128`).

## 4. Messy Organic Polaroid Scatter vs. Center Reading Safe-Zone
- Avoid robotic grid alignment when designing nostalgic/scrapbook Polaroid collages:
  - Scatter surrounding Polaroids with **organic varied angles (`±8°` to `±20°`)** and staggered depths (`Z = -220, -140, -60, +40`).
  - Vary frame overlaps slightly around the **outer 20%–30% perimeter**.
  - **Center Text Safe-Zone Guard:** Keep the central lyric/headline band (middle `35%–65%` height, or caption band at `69%` height) free of busy high-contrast photo edges, or gently lower backdrop photo opacity/blur while text reads.

## 5. Layered Optical Blur & Dark-Studio Liquid Glass Calibration
- **Balanced Dark-Studio Lighting:** Avoid overexposed studio glow or aggressive frosted refraction that washes out UI typography. Pair an obsidian/dark-studio ambient backdrop with subtle, thin frosted glass refraction and crisp diagonal specular bevels so text stays razor-sharp.
- **4-Layer Cinematic Optical Blur Stack:**
  1. **Stepped Depth-of-Field (DoF):** Lightly defocus peripheral props, background Polaroids, and ambient light beams so the active hero card and lyric stay crisp.
  2. **Transition Rack-Focus:** Pull focus smoothly across cuts (e.g., `sigma 12–14 -> 0` on entry, softening briefly before exit).
  3. **Directional / Radial Zoom Blur:** Trigger only on fast whip pans or dolly punch-ins, returning cleanly to `0` on holds.
  4. **Text Blur-In/Out & Subtle Beat-Synced Exposure Flashes:** Use gentle text focus-in/out and brief beat-synced exposure flashes instead of high-frequency global strobe flickers.
- **Size-Scaled Peak Blur Rule** *(adapted from [heygen-com/hyperframes](https://github.com/heygen-com/hyperframes), Apache-2.0)*: Cap transition peak blur at **`10px`** for text-scale swaps and compact pills vs **`18–20px`** for full-frame surfaces — always apply blur to the outer **wrapper**, never independently to children (see [seam-doctrine.md](./seam-doctrine.md)).

## 6. Oversized Cursor ("The Eye-Carrier")
- **Stage-Scaled Presence** *(adapted from [heygen-com/hyperframes](https://github.com/heygen-com/hyperframes), Apache-2.0)*: Size cursors at **`7cqw`** on full-frame hero canvases or **`4.6–5.5cqw`** inside framed device/browser mockups so mobile viewers track interactions immediately.
- **Physical Entry & Tip-Anchored Asymmetric Click:** Always animate the cursor physically from off-screen (never opacity fade-in), anchor scale at the pointer tip (`transformOrigin: "21% 14%"`), and fire an asymmetric **1:2 click tap** (`scale 1.0 -> 0.84` in `0.10s`, returning `0.84 -> 1.0` in `0.22s`) to ignite the next beat; optionally pair a brand-motif multiplayer nameplate (`<OversizedCursor />`). Full choreography rules & Vector Law: [seam-doctrine.md](./seam-doctrine.md).
