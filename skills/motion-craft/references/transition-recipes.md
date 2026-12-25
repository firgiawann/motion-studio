# Transition Recipe Book (Modern, Non-Repetitive Choreography)

Use these concrete recipes to avoid repetitive cuts or generic whip-pans. Always inspect the transition peak (`t_cut - 0.15s`, `t_cut`, `t_cut + 0.15s`) during QA.

---

## 1. iOS Recent Apps Card-Switcher
- **Feel:** Current screen shrinks into a rounded card (`scale: 1.0 -> 0.78`, `r: 0 -> 44`), glides left off-stage while the incoming app card enters from the right and expands to full screen (`scale: 0.78 -> 1.0`, `r: 44 -> 0`).
- **Timing & Curves:** `0.55s–0.75s` total. Use `~app_switch` (`cubic-bezier(0.32, 0.72, 0.0, 1.0)`) for lift/land and `~smooth_bell` (`cubic-bezier(0.42, 0.0, 0.22, 1.0)`) for horizontal glide.
- **Anti-Overflow Clipping Rule:**
  - **Remotion:** Wrap each app card in `<div style={{ borderRadius: r, overflow: "hidden", transform: ... }}>` (100% pixel-perfect clipping).
  - **KINE:** Put `clip=true` on the card container (`#card rect ... r=44 clip=true`) with children using `parent=#card`, OR fade in wide side-carousel items only after the card reaches `scale >= 0.96` so wide strips never bleed past the card border.

## 2. Whip-Pullback to 3D Room
- **Feel:** Fast outgoing whip (`~soft_exit` + `overhang=0.35s`) into a 3D `cam3d` room where Polaroids/props are pre-placed across `Z = -260 .. +140`, pulling back from `cam.pos.z = 520` → `1200` on `~silky_out`.
- **Gotcha Prevention:** Place background layer at `pos=(0,0,-400)` or `fixed=true z=-100` so `Z < 0` objects are never occluded.
- **Peak Blur:** Apply directional/shutter blur (`180deg` or `fx.directionalblur` peaking at `t_cut`, returning to `0` by `t_cut + 0.18s`).

## 3. 3D Spotlight-to-Elastic-Pullback
- **Feel:** Start zoomed tight on 1 hero Polaroid/object tilted `rot.y = -18deg`, snap focus onto it (`0.35s`), then pull back into the full scattered 3D collage (`0.95s`, `~balanced_flow`) while secondary cards fan out with `~am_card_fan` (`0.93, 0, 0.05, 1`) and micro-bounce (`~am_elastic` on **cards only, NEVER on `#cam`**).

## 4. 35mm Film Strip Roll
- **Feel:** Consecutive frames travel inside a dark perforated film strip (`#111111` frame + sprocket cutouts) sliding smoothly horizontally or vertically (`~smooth_bell`, `0.65s`), with brief subtle exposure flash (`opacity 0 -> 0.18 -> 0`) on the frame-bar crossing.
- **Living Motion:** Keep subtle `1.01 -> 1.03` inner photo drift and `0.015` film grain active even while a frame holds.

## 5. Swipe-Up Lock Screen Reveal
- **Feel:** iOS Lock Screen (Liquid Glass clock + single-platform notification banner) lifts cleanly upward (`pos.y: 0 -> +1100`, `~app_switch`, `0.50s`) as the blurred wallpaper sharpens (`blur: 14 -> 0`) into the active app below.
- **Consistency Check:** Notification banner icon & app name MUST match the app that opens next (e.g. iMessage notification → iMessage thread, NEVER WhatsApp → iMessage).

## 6. Beat-Sync Scale Morph
- **Feel:** Triggered directly on a mapped audio transient (`Stage 0` beat timestamp). Outgoing element scales `1.0 -> 1.18` with `~am_pre_cut_whip` (`1.0, 0, 1.0, 0`, `0.22s`), hard-cuts on the beat, and incoming element lands `0.86 -> 1.0` via `~fast_settle` (`0.16, 0.97, 0.18, 1.0`, `0.28s`) with brief `fx.chromaticzoomblur` decay.

## 7. Seamless TikTok / Reels Loop
- **Feel:** Closes the final beat by routing naturally back to the opening app/card via **Recent Apps** (`Apple Music → glide past Camera → opener card/Clock`) followed by a smooth **POV blur-zoom** matching frame `0.00s`.
- **Timing & Breath:** Reserve **`0.30s–0.40s`** soft audio/visual fade-breath right before the wrap (`0.00s`) so the replay feels intentional rather than abruptly chopped.
- **Matching Pose:** Match the final frame's `scale`, background brightness, and focal point to frame `0` (verify visually by placing the last 3 frames beside the first 3 frames).

