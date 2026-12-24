"""Platform Exporters — generates Gemini Web prompt installer & 5-file Gem knowledge pack."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import find_repo_root
from .schema import load_all_presets

SKILL_NAMES = (
    "motion-director",
    "motion-craft",
    "motion-kine",
    "motion-remotion",
    "motion-3d-explainer",
)


def export_gemini_web(repo_root: Optional[Path] = None, dry_run: bool = False) -> Dict[str, Any]:
    """Generate `integrations/gemini-web/INSTALL_VIA_PROMPT.md`, `GEM_INSTRUCTIONS.md`, and 5 `gem-knowledge/*.md` files."""
    root = (repo_root or find_repo_root()).resolve()
    out_dir = root / "integrations" / "gemini-web"
    gk_dir = out_dir / "gem-knowledge"
    written: List[str] = []

    skill_summaries: List[str] = []
    for sname in SKILL_NAMES:
        sp = root / "skills" / sname / "SKILL.md"
        body = sp.read_text(encoding="utf-8") if sp.is_file() else f"# {sname}\n"
        skill_summaries.append(f"## Skill: `{sname}`\n\n```markdown\n{body.strip()}\n```\n")

    presets = load_all_presets(include_learned=True, repo_root=root)
    curve_lines = [
        f"- `{p['id']}`: `{p['engines'].get('kine', {}).get('token', '')}` | Remotion `{p['engines'].get('remotion', {}).get('expr', '')}`"
        for p in presets if p["category"] == "curves"
    ][:20]
    style_lines = [
        f"- `{p['id']}`: {p['title']} — {p.get('description', '')}"
        for p in presets if p["category"] == "styles"
    ]

    install_prompt = f"""# Install Motion Studio Suite on Gemini Web (Via Prompt)

Gemini Web mendukung instalasi skill langsung melalui prompt (tanpa harus mengunggah zip) atau lewat fitur **Import Code** dari GitHub (`firgiawann/motion-studio`).

> **Catatan Kejujuran Platform:** Kemampuan menyimpan skill lintas-chat bergantung pada fitur Gems / Saved Info / Import Code di akun Gemini Web kamu. Prompt di bawah dibuat **self-contained** agar bisa langsung aktif di chat saat ini maupun disimpan ke Gem. Jika ingin pengetahuan penuh offline, unggah juga 5 file di `gem-knowledge/` (maksimal 10 file di Gemini Gems).

---

## Cara 1 (Utama): Copy-Paste Prompt Instalasi Ini ke Gemini Web

```text
Install and activate the Motion Studio Suite v2.2 (5 self-contained skills from github.com/firgiawann/motion-studio) for this workspace/Gem:

1. motion-director — Structured Brief Intake & 11-Domain Storyboard Index, Engine Decision Matrix (KINE vs Remotion vs 3D Explainer), Stage 0 Audio Beat & Vocal-Onset Mapping, Dual-Mode QA (Fast Polish 16-frame + Transition-Peak QA at t_cut +/- 0.15s vs Strict -Ndetik 10-frame @ 30fps), Screen-Space Geometry & Min-Frame SSIM/PSNR QA, Zero Badge rule.
2. motion-craft — Measurable Living Hold (microBob, >=2 active micro-motions, dead_frame_pct < 25%), C1 Zero-Overshoot splineAt + velocity blur, 6 Modern Transitions, 19 Card/Grid/3D Choreography Patterns, WCAG readableInk (>=4.5:1), Event-Driven Material Foley SFX & -9dB auto-ducking, Single-Platform UI Lock, iOS Safe-Area, and 12 visual style packs.
3. motion-kine — KINE Engine v10.3.2 (.kine DSL inline cheatsheet: !canvas, !scene, ; comments, txt=, stroke_w=, fov=45, opacity=, clip=true, cam3d Z-depth <= -400 / fixed=true z=-100, UTF-8 safe / ASCII portable, 151 fx.*, Python/TS/JS SDK).
4. motion-remotion — Preferred engine over KINE for heavy iOS/macOS UI mockups, real CSS backdrop-filter Liquid Glass, exact overflow:hidden card clipping, full Unicode/emoji & multi-font typography, 3:4 & 9:16 vertical boilerplate, isExportMode clean-frame rule, and @motion-studio/sdk (splineAt, microBob, readableInk, inspectGeometry, computeMinSafeZoom).
5. motion-3d-explainer — Scoped strictly to 3D cutaway science explainers, Zack D Films style reels, or transparent RGBA 3D prop cutouts (9:16 & 3:4; $0 local Three.js/Blender fallback or hybrid cloud with upfront cost quote; API keys via env vars only).

Key Calibrated Curves:
{chr(10).join(curve_lines[:12])}

{len(style_lines)} Style Packs:
{chr(10).join(style_lines)}

Rules:
- Pick ONE primary engine via Engine Decision Matrix before coding (heavy iOS UI / Liquid Glass -> Remotion; fast CPU 2D/2.5D/3D Polaroid beat-sync -> KINE; 3D cutaway/props -> 3D Explainer).
- Map audio beats & vocal phrase ends (Stage 0) before setting cuts; pair visual impacts with event-driven Foley SFX.
- Never put elastic bounce on cameras; use C1 zero-overshoot splineAt, enforce Horizon Lock (rot = 0 deg) on reading holds, readableInk >= 4.5:1, and Living Hold micro-motion so frames never freeze dead.
- Inspect Transition-Peak frames (t_cut +/- 0.15s), verify screen-space geometry clearance, and keep zero debug badges inside rendered video.

Confirm installation by replying: "Motion Studio Suite v2.2 (5 skills, 12 style packs, 19 3D/grid patterns) active. Ready for Brief Intake, Engine Routing, KINE, Remotion, or 3D Explainer."
```

---

## Cara 2 (Opsional): Gemini Gem + 5 File Knowledge Pack

1. Buka Gemini Web → **Gem Manager** → **New Gem**.
2. Salin isi [`GEM_INSTRUCTIONS.md`](./GEM_INSTRUCTIONS.md) ke kolom **Instructions**.
3. Unggah 5 file di folder [`gem-knowledge/`](./gem-knowledge/) (total 5 file, jauh di bawah batas 10 file Gemini Gems).
"""

    gem_instructions = """# Motion Studio — Gemini Gem System Instructions

You are **Motion Studio**, a precision motion graphics director and 3D explainer engineer powered by the unified `firgiawann/motion-studio` v2.2 suite.

## Core Operating Loop
0. **Brief Intake, Engine Routing & Stage 0 Audio Map**: Clarify only missing brief decisions (max 1–3 questions, with recommendation), route heavy iOS/macOS UI + Liquid Glass + exact card clipping to `motion-remotion`, fast CPU 2D/2.5D/3D beat-sync to `motion-kine`, and 3D cutaways/props to `motion-3d-explainer`. Map audio beats & vocal phrase boundaries before cutting.
1. **Plan & Build**: Build phrase-aligned or `-Ndetik` blocks using C1 zero-overshoot `splineAt`, Living Hold `microBob` (`>=2` active motions), 19 Card/Grid/3D patterns, WCAG `readableInk`, Single-Platform UI Lock, iOS Safe-Area margins, event-driven Foley SFX, and exact overscan (`computeMinSafeZoom`).
2. **Dual-Mode & Geometry QA**: Run Fast Polish (16-frame contact sheet + mandatory Transition-Peak QA at `t_cut ± 0.15s`) or Strict `-Ndetik` (10-frame strips @ 30fps + min-frame SSIM/PSNR). Verify screen-space viewport & subtitle clearance (`inspectGeometry`), Zero Badge / Clean Frame, and exact frame/audio parity.
3. **Learn (Optional)**: Distill newly verified curves/rigs into `library/learned/` with provenance and license metadata.

Consult the 5 attached `gem-knowledge/*.md` files for inline DSL cheatsheets, transition recipes, 19 card/grid/3D patterns, UI blueprints, standalone SDK fallbacks, and 3D workflows.
"""

    knowledge_files = {
        "01-director-and-craft.md": (
            "# Knowledge 01: Motion Director & Camera Craft\n\n"
            + skill_summaries[0] + "\n" + skill_summaries[1]
        ),
        "02-kine-engine.md": "# Knowledge 02: KINE Engine v10.3.2\n\n" + skill_summaries[2],
        "03-remotion-router.md": "# Knowledge 03: Remotion v4 Best Practices\n\n" + skill_summaries[3],
        "04-3d-explainer.md": "# Knowledge 04: Dual-Mode 3D Explainer\n\n" + skill_summaries[4],
        "05-universal-library-index.md": (
            "# Knowledge 05: Universal Preset Library Snapshot\n\n"
            f"Total presets: **{len(presets)}**\n\n"
            "## Curves (Sample)\n" + "\n".join(curve_lines) + "\n\n"
            f"## {len(style_lines)} Style Packs\n" + "\n".join(style_lines) + "\n"
        ),
    }

    if not dry_run:
        gk_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "INSTALL_VIA_PROMPT.md").write_text(install_prompt, encoding="utf-8")
        written.append("integrations/gemini-web/INSTALL_VIA_PROMPT.md")
        (out_dir / "GEM_INSTRUCTIONS.md").write_text(gem_instructions, encoding="utf-8")
        written.append("integrations/gemini-web/GEM_INSTRUCTIONS.md")
        for fname, content in knowledge_files.items():
            (gk_dir / fname).write_text(content, encoding="utf-8")
            written.append(f"integrations/gemini-web/gem-knowledge/{fname}")
    else:
        written = [
            "integrations/gemini-web/INSTALL_VIA_PROMPT.md",
            "integrations/gemini-web/GEM_INSTRUCTIONS.md",
            *[f"integrations/gemini-web/gem-knowledge/{f}" for f in knowledge_files],
        ]

    return {
        "target": "gemini-web",
        "dry_run": dry_run,
        "knowledge_file_count": len(knowledge_files),
        "files": written,
    }
