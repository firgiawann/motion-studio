"""Token Budget & AI-Agent Comprehension Regression Suite.

Enforces v3.2 lean skill guarantees:
- Every SKILL.md <= 150 lines, AGENTS.md <= 30 lines
- Always-loaded 6 skill frontmatter descriptions <= 3,500 chars
- FAST PATH mandatory read budgets stay well below v3.1 baseline
- Zero broken internal markdown links across entrypoints & skills (AI comprehension check)
- No contradictory rules between AGENTS.md, motion-director, motion-craft, and Gemini Web pack
- All 3 KINE starter templates resolve cleanly and pass `kine verify` with 0 errors
"""
from __future__ import annotations

import json
import re
import tempfile
import unittest
from pathlib import Path

from motion_studio import find_repo_root

LINK_RE = re.compile(r"\[[^\]]+\]\(([^)#\s]+)")


def _est_tokens(paths: list[Path]) -> int:
    total_bytes = sum(p.stat().st_size for p in paths)
    return round(total_bytes / 3.8)


class TestTokenBudgetAndAIComprehension(unittest.TestCase):
    def test_entrypoint_and_skill_line_budgets(self) -> None:
        root = find_repo_root()
        agents_lines = (root / "AGENTS.md").read_text(encoding="utf-8").splitlines()
        self.assertLessEqual(len(agents_lines), 24, f"AGENTS.md exceeds 24 lines ({len(agents_lines)})")

        director_lines = (root / "skills/motion-director/SKILL.md").read_text(encoding="utf-8").splitlines()
        self.assertLessEqual(len(director_lines), 75, f"motion-director/SKILL.md exceeds 75 lines ({len(director_lines)})")

        kine_tok = _est_tokens([root / "skills/motion-kine/SKILL.md"])
        self.assertLessEqual(kine_tok, 1750, f"motion-kine/SKILL.md exceeds 1750 tokens ({kine_tok})")

        fm_chars = 0
        for smd in sorted((root / "skills").glob("*/SKILL.md")):
            txt = smd.read_text(encoding="utf-8")
            self.assertLessEqual(len(txt.splitlines()), 150, f"{smd.name} exceeds 150 lines")
            m = re.search(r"^description:\s*(.+)$", txt, flags=re.MULTILINE)
            self.assertIsNotNone(m, f"{smd} missing description")
            fm_chars += len(m.group(0))
        self.assertLessEqual(fm_chars, 3500, f"Total frontmatter descriptions too large: {fm_chars} chars")

    def test_fast_path_token_budgets_vs_v31_baseline(self) -> None:
        root = find_repo_root()
        # Baseline v3.1 was ~13,805 tok (AMV) and ~15,368 tok (Explainer)
        fast_amv = [
            root / "AGENTS.md",
            root / "skills/motion-director/SKILL.md",
            root / "skills/motion-craft/references/amv-pmv-velocity.md",
            root / "skills/motion-kine/SKILL.md",
        ]
        fast_explainer = [
            root / "AGENTS.md",
            root / "skills/motion-director/SKILL.md",
            root / "skills/motion-craft/SKILL.md",
            root / "skills/motion-remotion/SKILL.md",
        ]
        amv_tok = _est_tokens(fast_amv)
        exp_tok = _est_tokens(fast_explainer)
        self.assertLessEqual(amv_tok, 5500, f"FAST PATH AMV token budget exceeded: {amv_tok} > 5500")
        self.assertLessEqual(exp_tok, 6500, f"FAST PATH Explainer token budget exceeded: {exp_tok} > 6500")

    def test_zero_broken_relative_markdown_links_for_ai_navigation(self) -> None:
        root = find_repo_root()
        md_files = [
            root / "AGENTS.md",
            root / "CLAUDE.md",
            root / "GEMINI.md",
            root / "rules/AGENTS.md",
            *sorted((root / "skills").glob("*/SKILL.md")),
        ]
        broken: list[str] = []
        for md in md_files:
            txt = md.read_text(encoding="utf-8")
            for raw_target in LINK_RE.findall(txt):
                if raw_target.startswith(("http://", "https://", "mailto:", "file://")):
                    continue
                target = (md.parent / raw_target).resolve()
                if not target.exists():
                    broken.append(f"{md.relative_to(root)} -> {raw_target}")
        self.assertEqual(broken, [], f"Broken internal markdown links confuse AI agents: {broken}")

    def test_ai_routing_consistency_across_entrypoints_and_skills(self) -> None:
        root = find_repo_root()
        agents = (root / "AGENTS.md").read_text(encoding="utf-8")
        director = (root / "skills/motion-director/SKILL.md").read_text(encoding="utf-8")
        craft = (root / "skills/motion-craft/SKILL.md").read_text(encoding="utf-8")
        kine_md = (root / "skills/motion-kine/SKILL.md").read_text(encoding="utf-8")
        remotion_md = (root / "skills/motion-remotion/SKILL.md").read_text(encoding="utf-8")

        # 1. FAST PATH default + Creative Mode first + v3.2 laws must appear consistently
        for label, txt in (("AGENTS.md", agents), ("motion-director", director)):
            self.assertIn("FAST PATH", txt, f"{label} missing FAST PATH")
            self.assertIn("STRICT PATH", txt, f"{label} missing STRICT PATH")
            self.assertIn("music-amv", txt, f"{label} missing music-amv mode")
            self.assertIn("Nano Banana 3", txt, f"{label} missing 3-Tier Asset Sourcing Law")
            self.assertIn("local_interactive", txt, f"{label} missing No-Premature-Render Law")
            self.assertIn("headless_vm", txt, f"{label} missing headless_vm delivery rule")
            self.assertIn("@motion-studio/sdk", txt, f"{label} missing SDK requirement for Remotion/HTML")

        # 2. Single source of truth for Creative Mode table & Anti-Vanilla-HTML rule in motion-craft
        for mode in ("music-amv", "editorial-story", "product-explainer", "clipper-captions"):
            self.assertIn(mode, craft, f"motion-craft missing mode {mode}")
        for kw in ("~am_main", "splineAt", "easeOutCubic"):
            self.assertIn(kw, craft, f"motion-craft missing Anti-Vanilla-HTML keyword '{kw}'")

        # 3. KINE doc reflects verified native audio.src + restored v10.3 power primitives
        for kw in ("audio.src", "shutter=180", "+[", "pin_u", "fx.flip3", "fx.chromaticzoomblur", "!html", "clipping_mask", "autoshake"):
            self.assertIn(kw, kine_md, f"motion-kine missing v10.3 primitive '{kw}'")

        # 4. Remotion doc routes preview honestly to native remotion studio --props
        self.assertIn("npx remotion studio --props=project.json", remotion_md)
        self.assertIn("Context7", remotion_md)

    def test_all_three_kine_starters_exist_and_verify_clean(self) -> None:
        root = find_repo_root()
        from kine.dag import compile_graph
        from kine.dsl import parse_kine
        from kine.qa_engine import verify_program

        for mode in ("music-amv", "editorial-story", "product-explainer"):
            tmpl_path = root / "starters" / mode / "scene.kine.tmpl"
            self.assertTrue(tmpl_path.is_file(), f"Missing starter template {tmpl_path}")
            tmpl = tmpl_path.read_text(encoding="utf-8")
            # Resolve minimal valid tokens to verify DSL compiles & passes kine verify
            resolved = (
                re.sub(r"\{\{#bgm_track\}\}[\s\S]*?\{\{/bgm_track\}\}", "", tmpl)
                .replace("{{#hero_photo}}", "")
                .replace("{{/hero_photo}}", "")
                .replace("{{width}}", "1080")
                .replace("{{height}}", "1920")
                .replace("{{fps}}", "30")
                .replace("{{dur}}", "2.0")
                .replace("{{headline}}", "MOTION STUDIO")
                .replace("{{subline}}", "TEST EDIT")
                .replace("{{accent_color}}", "#38BDF8")
            )
            # Remove hero_photo line when testing without file
            resolved = "\n".join(ln for ln in resolved.splitlines() if "{{hero_photo}}" not in ln)
            with tempfile.TemporaryDirectory() as td:
                p = Path(td) / "scene.kine"
                p.write_text(resolved + "\n", encoding="utf-8")
                prog = parse_kine(p.read_text(encoding="utf-8"), base_dir=Path(td))
                graph = compile_graph(prog, base_dir=Path(td))
                rep = verify_program(graph)
                errors = [v for v in rep.get("top_violations", []) if v.get("severity") == "ERROR"]
                self.assertEqual(errors, [], f"Starter '{mode}' failed kine verify: {json.dumps(errors)}")


if __name__ == "__main__":
    unittest.main()
