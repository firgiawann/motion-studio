# Inline Style Pack Tokens (Standalone — Zero Monorepo Dependency)

Use these calibrated tokens directly when `library/styles/*.json` is not present in the working directory.

| Style Pack | Canvas / Surface | Accents & Ink | Shadow & Stroke | Fonts & Default Curves |
| :--- | :--- | :--- | :--- | :--- |
| **`whatsapp-neopop`** | `#FCF4EC` cream, `#FCFCFC` card, `#E4FCDC` mint | `#2CD464` green, `#1A1A1A` ink, `#ECBC5C` / `#E4A4B4` / `#63B3ED` | `0`-blur hard-offset `(+8,+10)` `#000000`, `3px` stroke `#0A0A0A` | Inter Bold/Reg · `am_ui`, `am_elastic` (badges only), `smooth_bell` |
| **`editorial-scrapbook`** | `#FCF7F4` paper, `#F6F1EC` grid, `#E6D4C6` gingham, `#A3AAB1` denim | `#141414` ink, `#1A78E9` Figma blue, `#C7D8EE` iOS highlight, `#FABB13` folder | Soft diffused `blur 14–24px` (`0.12–0.22` alpha); **0 shadow on Liquid Glass clock** | Inter Bold + Serif Italic + Nunito Bold · `smooth_bell`, `sway_out`, `stack_exit`, `app_switch` |
| **`velocity-am-beat`** | `#090A0F` obsidian | `#38BDF8` cyan, `#F43F5E` crimson, `#FFFFFF` flash | Velocity glow (`fx.chromaticzoomblur`, `fx.tiles`, `fx.exposure_flash`) | Space Grotesk Bold · `am_main`, `am_entry`, `am_exit`, `am_pre_cut_whip` |
| **`saas-product-launch`** | `#0B0F19` bg, `#111827` surface, `#1F2937` border | `#6366F1` indigo, `#10B981` mint, `#F9FAFB` ink | Soft ambient elevation + Triad 3D device perspective | Inter Bold + JetBrains Mono · `apple_settle`, `balanced_flow`, `silky_out` |
| **`vox-documentary`** | `#F5F2EB` archival paper | `#1C1917` charcoal, `#FACC15` highlighter yellow, `#DC2626` red, `#64748B` slate | Crisp editorial lines, minimal drop shadow | Space Grotesk Bold + Inter + JetBrains Mono · `editorial`, `balanced_flow`, `am_ui` |
| **`viral-creator-captions`** | 9:16 photo/3D canvas | `#FFFFFF` captions, `#2CD464` active highlight pill, `#141414` CTA ink | Soft dark text shadow (`blur 7px`, `alpha 0.75`), 69% height, `<=26 chars`, 2 lines max | Arimo Bold/Reg + Inter Bold · `fast_settle`, `smooth_bell` |
| **`brutalist-y2k-poster`** | `#ECEAE4` zine gray | `#0A0A0A` ink, `#CCFF00` acid lime, `#1D4ED8` cobalt, `#D4D4D8` chrome | Bold `3px` grid borders, hard offset, subtle halftone grain | Space Grotesk Bold + JetBrains Mono Bold · `linear`, `snap_out`, `step_beat` |

## Standalone Zero-Black-Canvas Overscan Formula (Python)
If `motion overscan` CLI is unavailable, drop this inline:
```python
import math
def compute_min_safe_zoom(w, h, tx=0, ty=0, roll_deg=0, yaw_deg=0, pitch_deg=0, persp=1180, blur_px=0, margin=0.026):
    hw, hh, p = w * 0.5, h * 0.5, max(100.0, float(persp))
    cz, sz = math.cos(math.radians(roll_deg)), math.sin(math.radians(roll_deg))
    cy, sy = math.cos(math.radians(yaw_deg)), math.sin(math.radians(yaw_deg))
    cx, sx = math.cos(math.radians(pitch_deg)), math.sin(math.radians(pitch_deg))
    r00, r01 = cy*cz + sy*sx*sz, -cy*sz + sy*sx*cz
    r10, r11 = cx*sz, cx*cz
    r20, r21 = -sy*cz + cy*sx*sz, sy*sz + cy*sx*cz
    z = 1.0
    for sx_s in (-1.0, 1.0):
        for sy_s in (-1.0, 1.0):
            vx, vy = sx_s*hw - tx, sy_s*hh - ty
            a11, a12, a21, a22 = p*r00 + vx*r20, p*r01 + vx*r21, p*r10 + vy*r20, p*r11 + vy*r21
            det = a11*a22 - a12*a21
            if abs(det) < 1e-6: continue
            u, v = (vx*p*a22 - vy*p*a12)/det, (a11*vy*p - a21*vx*p)/det
            z = max(z, abs(u)/max(1.0, hw), abs(v)/max(1.0, hh))
    return round(z * (1.0 + margin) + (4.5 * max(0.0, blur_px)) / max(1.0, min(w, h)), 5)
```
