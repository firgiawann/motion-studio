# Structured Brief Intake & 11-Domain Storyboard Index

> Adapted from [RajaskaJanuardani/motion-craft](https://github.com/RajaskaJanuardani/motion-craft) (MIT License) for Motion Studio.

## 1. Brief Intake Contract (Ask Smart, Never Assume Blindly)

Before writing scene code on an under-specified prompt, check which core decisions are still missing:
1. **Creative Mode (`creative_mode`):** Lock the genre first so rules never clash — `music-amv` (AMV / PMV / Velocity / Alight Motion), `editorial-story` (Scrapbook / Polaroid / iOS Story), `product-explainer` (SaaS / Keynote / Documentary / 3D Science), or `clipper-captions` *(opt-in ONLY for podcast/talking-head clips; never default for music edits)*.
2. **Format & Aspect Ratio:** `9:16` (1080×1920 Reels/TikTok), `3:4` (1080×1440 Feed/Polaroid), `16:9` (1920×1080 Keynote/YouTube), or `1:1` (1080×1080).
3. **Primary Visual Style:** Pick one of our **12 Style Packs** (`apple-keynote-cinema`, `editorial-scrapbook`, `whatsapp-neopop`, `swiss-international`, `saas-product-launch`, `terminal-cli`, `vox-documentary`, `risograph-zine`, `blueprint-technical`, `velocity-am-beat`, `viral-creator-captions` *(opt-in clipper only)*, `brutalist-y2k-poster`).
4. **Duration & Audio Driver:** Target duration (`12s–30s`), whether a music track / vocal / voiceover exists (triggers **Stage 0 Audio Mapping**), or whether to use `$0` procedural BGM (`documentary | keynote | saas | lofi | cinematic`) + event-driven Foley SFX (`product-explainer` only).
5. **Hero Subject & Copy Language:** Exact headlines, UI platform lock (e.g., iMessage *or* WhatsApp, never mixed), and CTA (if applicable).
6. **Optional 3D Contribution (`motion-3d`):** If the concept could shine with real 3D props/stages (rotating device mockup, 3D product hero, 3D room) and the user didn't specify, ask 1 short opt-in question (*"Mau tambahkan objek/stage 3D nyata via `motion-3d`, atau cukup 2.5D/CSS?"*) — never force 3D uninvited.
7. **Post-Process Handoff (`clean-frame` vs `fully-finished`):** Clarify whether the user will add camcorder/analog overlays later in an external NLE such as CapCut/AE/Resolve (`clean-frame`, zero recorder HUD) or wants the 35mm indie-film post-pass (subtle grain, vignette, audio fade) baked directly into the export (`fully-finished`).
8. **Outro Mode (`personal` vs `showcase`):** For personal music/lyric edits, default to a subtle embedded creator handle (e.g., `@handle`, zero dark end-screen card or AI logo); reserve brand/skill credit pills (e.g., `Made by motion-studio skill`) strictly for showcase/ad edits.
9. **Delivery Mode (`localhost-preview` vs `direct-mp4`):**
   - On **`headless_vm` (e.g., Gemini Web VM):** Default directly to **`direct-mp4`** export (never start a `localhost` server the user cannot reach).
   - On **`local_interactive` (Antigravity Desktop, Claude Code, OpenCode, Cursor):** If the user didn't specify, ask 1 quick choice: *"Mau **Live Localhost Preview dulu** (`motion studio` — bisa ganti slot foto/audio & klik Export MP4 lokal) atau **langsung render MP4**?"*

### Interaction Rules
- **Only ask what is missing** — never re-ask facts already given by the user.
- **Max 1–3 high-impact questions per turn**, each offering an explicit **Agent Recommendation** + custom write-in option.
- **Explicit Delegation:** If the user says *"sisanya bebas"* / *"up to you"* / *"just build it"*, record remaining decisions with `"source": "delegated"` and proceed immediately without nagging.
- **Never treat empty input or timeout as implicit approval.**
- Save the resolved brief as `resolved-brief.json` (optional in Fast Polish Mode, recommended for full productions):

```json
{
  "creative_mode": "editorial-story",
  "aspect": "9:16",
  "engine": "motion-remotion",
  "style_pack": "apple-keynote-cinema",
  "duration_sec": 20,
  "bgm_mood": "keynote",
  "platform_lock": "ios-imessage",
  "post_process_handoff": "fully-finished",
  "outro_mode": "personal",
  "decisions": [
    { "key": "creative_mode", "value": "editorial-story", "source": "user" },
    { "key": "aspect", "value": "9:16", "source": "user" },
    { "key": "style_pack", "value": "apple-keynote-cinema", "source": "delegated" }
  ]
}
```

---

## 2. 11-Domain Storyboard Pattern Index (Choose Structure Before Animating)

Use this compact index to pick a proven narrative arc + camera/SFX grammar before authoring scenes:

| # | Domain | Best Storyboard Arcs | Recommended Style Pack | Default BGM Mood |
| :--- | :--- | :--- | :--- | :--- |
| 01 | **Promo & Commerce** | Product Teaser (`15s`), Flash Sale Countdown (`12s`), Before–After Split (`15s`), Pricing Tiers (`18s`) | `apple-keynote-cinema` / `whatsapp-neopop` | `keynote` / `saas` |
| 02 | **Corporate & Startup** | Pitch Deck 4-Act (`30s`), Quarterly KPI Report (`25s`), Product Roadmap (`25s`) | `swiss-international` / `saas-product-launch` | `saas` |
| 03 | **Education & Science** | Concept Explainer (`30s`), Step-by-Step Formula (`20s`), Cutaway Anatomy (`25s`, route to `motion-3d`) | `vox-documentary` / `blueprint-technical` | `documentary` |
| 04 | **Tech, SaaS & DevTools** | CLI Install Demo (`18s`, `buildTypingCameraSpline`), Feature Bento Showcase (`20s`), UI Walkthrough (`25s`) | `terminal-cli` / `saas-product-launch` | `saas` |
| 05 | **Social, Lyrics & Reels** | Polaroid Scrapbook Story (`20s`), iOS Recent Apps Lyric Edit (`25s`), Hook-Listicle (`15s`) | `editorial-scrapbook` / `velocity-am-beat` | user track / `lofi` |
| 06 | **Events & Trailers** | Kinetic Date Reveal (`15s`), Speaker Lineup Coverflow (`20s`), Countdown Opener (`12s`) | `brutalist-y2k-poster` / `velocity-am-beat` | `cinematic` |
| 07 | **Campaign & Awareness** | Empathy Hook → Proof → Action (`20s`), Chat Testimony Reel (`18s`) | `whatsapp-neopop` / `risograph-zine` | `documentary` |
| 08 | **Entertainment & Music** | Beat-Sync Velocity Edit (`15s`), Vinyl / Album Coverflow (`20s`), Film Roll Montage (`20s`) | `velocity-am-beat` / `editorial-scrapbook` | user track |
| 09 | **Lifestyle & Food** | Cafe Menu Zine (`20s`), Polaroid Table Drop (`18s`), Minimal Recipe Cards (`20s`) | `risograph-zine` / `editorial-scrapbook` | `lofi` |
| 10 | **Data & Infographics** | Animated Bar/KPI Counter (`20s`), Map Fly-To Route (`25s`, Remotion MapLibre), Timeline Comparison (`25s`) | `vox-documentary` / `swiss-international` | `documentary` |
| 11 | **Apple / Hardware Interactive** | Bento Reveal → Grid-to-Carousel Morph → Spotlight Pullback (`25s`) | `apple-keynote-cinema` | `keynote` |

### Storyboard Camera & SFX Shorthand
- **Cam Codes:** `HOLD` (Living Hold with `microBob` + subtle breathing), `PUSH` (`1.0 -> 1.15x` with 3-frame `0.982x` anticipation), `PULL` (wide reveal), `TYPE` (`buildTypingCameraSpline`), `GLIDE` (wide canvas C1 `splineAt` pan).
- **Event-Driven SFX Law:** Bind every SFX (`click`, `pop`, `paper_feed`, `ink_stamp`, `hinge_latch`, `flap_train`, `glass_contact`, `whoosh`) strictly to the exact frame an object impacts, clicks, or morphs. **Never** fire SFX on random timers or on every subtitle word.
