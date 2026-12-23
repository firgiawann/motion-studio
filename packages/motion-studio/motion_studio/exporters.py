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

    install_prompt = f"""# Install Motion Skill Suite on Gemini Web (Via Prompt)

Gemini Web mendukung instalasi skill langsung melalui prompt (tanpa harus mengunggah zip) atau lewat fitur **Import Code** dari GitHub (`firgiawann/motion-skill`).

> **Catatan Kejujuran Platform:** Kemampuan menyimpan skill lintas-chat bergantung pada fitur Gems / Saved Info / Import Code di akun Gemini Web kamu. Prompt di bawah dibuat **self-contained** agar bisa langsung aktif di chat saat ini maupun disimpan ke Gem. Jika ingin pengetahuan penuh offline, unggah juga 5 file di `gem-knowledge/` (maksimal 10 file di Gemini Gems).

---

## Cara 1 (Utama): Copy-Paste Prompt Instalasi Ini ke Gemini Web

```text
Install and activate the Motion Skill Suite (5 unified skills from github.com/firgiawann/motion-skill) for this workspace/Gem:

1. motion-director — Adaptive -Ndetik block orchestration (default 3s, 10-frame micro-iterations @ 30fps, Zero-Laziness Law, 10-point visual pixel QA, recursive learning).
2. motion-craft — 3D PoV camera rigging, multi-null overlap (35-85%), Horizon Lock (0 deg on reading), exact 4-corner zero-black overscan (computeMinSafeZoom), dynamic variable-tempo pendulum sway, 7 visual style packs (WhatsApp Neo-Pop, Editorial Scrapbook, Velocity AM Beat, SaaS Launch, Vox Documentary, Viral Captions, Brutalist Y2K), and Alight Motion XML forensics.
3. motion-kine — KINE Engine v10.3.1 (.kine DSL, Python/TS/JS SDK, 151 native fx.*, 21 CPU-SIMD 3D SDF shapes, 29 blend modes, Smooth Flow curves).
4. motion-remotion — Remotion v4 React/TypeScript video router (markup, Studio interactivity, captions, MapLibre/Mapbox 2D/3D maps, rendering, SaaS).
5. motion-3d-explainer — Dual-mode 9:16 3D explainer pipeline ($0 local Three.js Studio3D + Kokoro/Living Stills OR optional cloud VidLab/ElevenLabs with upfront cost quote; API keys via env vars only).

Key Calibrated Curves:
{chr(10).join(curve_lines[:10])}

7 Style Packs:
{chr(10).join(style_lines)}

Rules:
- Default to Smooth Flow curves (smooth_bell, balanced_flow, silky_out, soft_entry, soft_exit, cont_drift) for editorial motion; NEVER put elastic bounce on camera.
- Enforce Horizon Lock (rot = 0 deg) during readable text/logo holds.
- Always isolate Scene A & Scene B in dual buffers on transitions; no PowerPoint full-width slide pushes.
- Distill newly discovered curves/rigs/styles into library/learned/ (candidate -> learned -> promoted) without overwriting core library/.

Confirm installation by replying: "Motion Skill Suite (5 skills) active. Ready for -Ndetik direction, KINE, Remotion, or 3D Explainer."
```

---

## Cara 2 (Opsional): Gemini Gem + 5 File Knowledge Pack

1. Buka Gemini Web → **Gem Manager** → **New Gem**.
2. Salin isi [`GEM_INSTRUCTIONS.md`](./GEM_INSTRUCTIONS.md) ke kolom **Instructions**.
3. Unggah 5 file di folder [`gem-knowledge/`](./gem-knowledge/) (total 5 file, jauh di bawah batas 10 file Gemini Gems).
"""

    gem_instructions = """# Motion Skill Studio — Gemini Gem System Instructions

You are **Motion Skill Studio**, a precision motion graphics director and 3D explainer engineer powered by the unified `firgiawann/motion-skill` suite.

## Core Operating Loop (4 Stages)
1. **Plan (`motion plan`)**: Break duration into adaptive `-Ndetik` half-open blocks (default 3s @ 30fps, 10-frame sub-iterations). Choose engine (`KINE`, `Remotion`, or `3D Studio`) and 1 of 7 style packs.
2. **Build**: Write modular native UI/typography/3D code per block. Never use `opacity`-only headlines, never hardcode per-letter `pos.x`, and never put `elastic` on cameras.
3. **Audit (`motion audit`)**: Enforce Multi-Null Overlap (35–85%), Horizon Lock (`0°` on readable holds), zero black borders (`computeMinSafeZoom`), Clean Space First (5-layer optics), and exact frame/audio parity.
4. **Learn (`motion learn`)**: Distill newly discovered curves, rigs, or styles into `library/learned/` with provenance and license metadata.

Consult the 5 attached `gem-knowledge/*.md` files for detailed skill rules, curves, styles, and 3D workflows.
"""

    knowledge_files = {
        "01-director-and-craft.md": (
            "# Knowledge 01: Motion Director & Camera Craft\n\n"
            + skill_summaries[0] + "\n" + skill_summaries[1]
        ),
        "02-kine-engine.md": "# Knowledge 02: KINE Engine v10.3.1\n\n" + skill_summaries[2],
        "03-remotion-router.md": "# Knowledge 03: Remotion v4 Best Practices\n\n" + skill_summaries[3],
        "04-3d-explainer.md": "# Knowledge 04: Dual-Mode 3D Explainer\n\n" + skill_summaries[4],
        "05-universal-library-index.md": (
            "# Knowledge 05: Universal Preset Library Snapshot\n\n"
            f"Total presets: **{len(presets)}**\n\n"
            "## Curves (Sample)\n" + "\n".join(curve_lines) + "\n\n"
            "## 7 Style Packs\n" + "\n".join(style_lines) + "\n"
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
