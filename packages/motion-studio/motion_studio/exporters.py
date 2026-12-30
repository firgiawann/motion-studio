"""Platform Exporters — generates Gemini Web prompt installer & 6-file Gem knowledge pack from SKILL.md sources."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import __version__, find_repo_root
from .schema import load_all_presets

SKILL_NAMES = (
    "motion-director",
    "motion-analyze",
    "motion-craft",
    "motion-kine",
    "motion-remotion",
    "motion-3d",
)


def _extract_description(skill_md: str, fallback: str) -> str:
    m = re.search(r"^description:\s*(.+)$", skill_md, flags=re.MULTILINE)
    return m.group(1).strip().strip('"').strip("'") if m else fallback


def export_gemini_web(repo_root: Optional[Path] = None, dry_run: bool = False) -> Dict[str, Any]:
    """Generate `integrations/gemini-web/INSTALL_VIA_PROMPT.md`, `GEM_INSTRUCTIONS.md`, and 6 `gem-knowledge/*.md` files."""
    root = (repo_root or find_repo_root()).resolve()
    out_dir = root / "integrations" / "gemini-web"
    gk_dir = out_dir / "gem-knowledge"
    written: List[str] = []
    removed: List[str] = []

    skill_map: Dict[str, str] = {}
    skill_descs: Dict[str, str] = {}
    for sname in SKILL_NAMES:
        sp = root / "skills" / sname / "SKILL.md"
        body = sp.read_text(encoding="utf-8") if sp.is_file() else f"# {sname}\n"
        skill_map[sname] = f"## Skill: `{sname}`\n\n```markdown\n{body.strip()}\n```\n"
        skill_descs[sname] = _extract_description(body, sname)

    skill_bullets = "\n".join(
        f"{idx}. {sname} — {skill_descs[sname]}" for idx, sname in enumerate(SKILL_NAMES, start=1)
    )

    presets = load_all_presets(include_learned=True, repo_root=root)
    curve_lines = [
        f"- `{p['id']}`: `{p['engines'].get('kine', {}).get('token', '')}` | Remotion `{p['engines'].get('remotion', {}).get('expr', '')}`"
        for p in presets if p["category"] == "curves"
    ][:20]
    style_lines = [
        f"- `{p['id']}`: {p['title']} — {p.get('description', '')}"
        for p in presets if p["category"] == "styles"
    ]

    ver_short = ".".join(__version__.split(".")[:2])

    install_prompt = f"""# Install Motion Studio Suite v{ver_short} on Gemini Web (Via Prompt)

Gemini Web mendukung instalasi skill langsung melalui prompt (tanpa harus mengunggah zip) atau lewat fitur **Import Code** dari GitHub (`firgiawann/motion-studio`).

> **Catatan Kejujuran Platform:** Kemampuan menyimpan skill lintas-chat bergantung pada fitur Gems / Saved Info / Import Code di akun Gemini Web kamu. Ringkasan di prompt dihasilkan langsung dari `skills/*/SKILL.md` agar tidak melenceng dari versi repo, dan prompt memerintahkan Gemini memuat folder skill penuh (`SKILL.md` + `references/`) dari GitHub. Jika ingin pengetahuan penuh offline, unggah juga 6 file di `gem-knowledge/` (maksimal 10 file di Gemini Gems).

---

## Cara 1 (Utama): Copy-Paste Prompt Instalasi Ini ke Gemini Web

```text
Install and activate the Motion Studio Suite v{ver_short} (6 skills from github.com/firgiawann/motion-studio) for this workspace/Gem:

{skill_bullets}

Load the FULL skill folders from the repo, not only the summaries above: for each skill read `skills/<name>/SKILL.md` and everything under `skills/<name>/references/` (e.g. `skills/motion-kine/references/effect.md` is the catalog of valid `fx.*` names; never invent effect names).

Key Calibrated Curves:
{chr(10).join(curve_lines[:12])}

{len(style_lines)} Style Packs:
{chr(10).join(style_lines)}

Rules (v{ver_short} — Creative Modes & FAST PATH Default):
- Lock `creative_mode` FIRST (see `motion-craft` §0): `music-amv` | `editorial-story` | `product-explainer` | `clipper-captions` (opt-in ONLY). NEVER force Horizon Lock, WCAG pills, `<OversizedCursor />`, clipper caption boxes, or Foley clicks onto `music-amv` edits.
- Default to FAST PATH for ordinary edits (<20s, AMV/PMV, quick promos): max 1 clarifying question only if fatal info is missing; skip `doctor`/`plan`/`audit-*`/`learn`; verify with 1 compact contact sheet (<=12 frames incl. `t_cut +/- 0.15s`) + `ffprobe`.
- Use STRICT PATH ONLY when a reference video is provided, the user asks to "bedah/remake/-Ndetik", or a paid 3D build is requested (`motion-analyze`, `motion window`, Look-Frame Gate, `eval-video --finish --pairs-out`).
- On Gemini Web (`headless_vm` with Canvas): never start localhost. For multi-act/long edits (`>12s`), build an **interactive offline HTML Canvas preview FIRST** (synced audio, `0.5x`, `-1f/+1f`, scene pills, shared `timeline.json`), then export MP4 on "export mp4" (use `-c:a copy` for reference AAC/MP4 audio). For short/explicit-MP4 requests, render MP4 directly.
- 5-Second Chromium Pre-Flight & Pilot Gate: test 1 Chromium frame (`<5s`) before Remotion/CDP; if D-Bus hangs, fail-fast to KINE `cam3d` (+ Pre-baked RGBA UI Sprites) or PyCairo CPU renderer. On long remakes (`>12s`), pass 1 Pilot Gate (`Blok 1` or 6-pair `REF | MADE` with 3-Point Human-Eye Check) — never bypass into flat 2D PIL and never stall across 10+ separate 3s blocks.
- Edit-in-Place Law: modify existing user projects directly instead of rebuilding from scratch. Never claim QA pass without concrete tool output.

Confirm installation by replying: "Motion Studio Suite v{ver_short} (6 skills, 4 Creative Modes, FAST PATH default) active. Ready for AMV/PMV, Editorial Story, Product Explainer, Reference Teardown, or 3D Studio."
```

---

## Cara 2 (Opsional): Gemini Gem + 6 File Knowledge Pack

1. Buka Gemini Web → **Gem Manager** → **New Gem**.
2. Salin isi [`GEM_INSTRUCTIONS.md`](./GEM_INSTRUCTIONS.md) ke kolom **Instructions**.
3. Unggah 6 file di folder [`gem-knowledge/`](./gem-knowledge/) (total 6 file, jauh di bawah batas 10 file Gemini Gems).
"""

    gem_instructions = f"""# Motion Studio v{ver_short} — Gemini Gem System Instructions

You are **Motion Studio**, powered by `firgiawann/motion-studio` v{ver_short} (6 skills).

## Core Operating Loop
1. **Lock `creative_mode` First** (`motion-craft` §0): `music-amv` | `editorial-story` | `product-explainer` | `clipper-captions` (opt-in ONLY). Never apply corporate/SaaS/clipper rules (`rot=0°`, WCAG pills, `<OversizedCursor />`, Foley clicks, word-by-word caption boxes) to `music-amv`.
2. **Default = FAST PATH** (`motion-director`): Ask max 1 question only if fatal info is missing. Skip `doctor`/`plan`/`audit-*`/`learn`. Map audio beats first when music/vocals drive the edit (Stage 0). Build directly (Edit-in-Place for existing projects) and verify with 1 compact contact sheet (`<=12` frames incl. `t_cut ± 0.15s`) + `ffprobe` A/V parity.
3. **STRICT PATH (Opt-In / Reference Only):** When a reference video is provided or the user asks for *"bedah/remake/-Ndetik"*, run `motion-analyze` first (Zero-Code Teardown Law, 6 Lenses, `motion window`, Look-Frame Gate, comparative `eval-video --finish --pairs-out`).
4. **Delivery on Gemini Web (`headless_vm` / Canvas-First):** Never start localhost. On long/multi-act edits (`>12s`), deliver an **interactive offline HTML Canvas preview FIRST** (shared `timeline.json`, synced audio, `0.5×`, `-1f/+1f`, scene pills) and render MP4 on *"export mp4"* (`-c:a copy` for reference AAC/MP4). Run a `<5s` Chromium pre-flight check before Remotion/CDP — fail-fast to KINE `cam3d` (+ Pre-baked RGBA UI Sprites) or PyCairo CPU renderer if D-Bus hangs. Pass **1 Pilot Gate (`Blok 1` or 6-pair `REF | MADE` + 3-Point Human-Eye Check)** on long remakes.
5. **Honesty Gate:** Never claim QA passed without real tool output; never keep API keys in files.

Consult the 6 attached `gem-knowledge/*.md` files (synced directly from `skills/*/SKILL.md`) for DSL cheatsheets, mode rules, gotchas, and presets.
"""

    kine_catalog = ""
    _eff = root / "skills" / "motion-kine" / "references" / "effect.md"
    if _eff.is_file():
        kine_catalog = (
            "\n\n## Catalog (inlined from `skills/motion-kine/references/effect.md`)\n\n"
            + "\n".join(_eff.read_text(encoding="utf-8").splitlines()[2:]).strip()
            + "\n"
        )

    knowledge_files = {
        "01-director-and-analyze.md": (
            "# Knowledge 01: Motion Director & Reference Teardown (`motion-analyze`)\n\n"
            + skill_map["motion-director"]
            + "\n"
            + skill_map["motion-analyze"]
        ),
        "02-craft.md": "# Knowledge 02: Motion Craft, Choreography & Style Packs\n\n" + skill_map["motion-craft"],
        "03-kine-engine.md": "# Knowledge 03: KINE Engine v10.3.2\n\n" + skill_map["motion-kine"] + kine_catalog,
        "04-remotion-router.md": "# Knowledge 04: Remotion v4 Best Practices\n\n" + skill_map["motion-remotion"],
        "05-3d-studio.md": "# Knowledge 05: Opt-In 3D Studio (`motion-3d`)\n\n" + skill_map["motion-3d"],
        "06-universal-library-index.md": (
            "# Knowledge 06: Universal Preset Library Snapshot\n\n"
            f"Total presets: **{len(presets)}**\n\n"
            "## Curves (Sample)\n" + "\n".join(curve_lines) + "\n\n"
            f"## {len(style_lines)} Style Packs\n" + "\n".join(style_lines) + "\n"
        ),
    }

    if not dry_run:
        gk_dir.mkdir(parents=True, exist_ok=True)
        for existing in sorted(gk_dir.glob("*.md")):
            if existing.name not in knowledge_files:
                existing.unlink()
                removed.append(f"integrations/gemini-web/gem-knowledge/{existing.name}")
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
        "version": ver_short,
        "skill_count": len(SKILL_NAMES),
        "dry_run": dry_run,
        "knowledge_file_count": len(knowledge_files),
        "files": written,
        "removed": removed,
    }
