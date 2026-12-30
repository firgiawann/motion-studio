"""Lint all 6 unified Agent Skills frontmatter, v3.0 self-contained sections, platform manifests & Gemini Web pack."""
from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

import yaml

from motion_studio import find_repo_root

EXPECTED_SKILLS = {
    "motion-director": ["chunked-3s", "Engine Decision Matrix", "Stage 0"],
    "motion-analyze": ["kunchenguid/reav", "6 Lenses", "motion window", "Look-Frame Gate"],
    "motion-craft": ["motion-camera-craft", "style-whatsapp", "style-editorial-scrapbook", "Living Hold"],
    "motion-kine": ["kine", "cam3d", "v10.3.2"],
    "motion-remotion": ["remotion-best-practices", "@motion-studio/sdk"],
    "motion-3d": ["motion-3d-explainer", "3d-science-shorts", "explainer3d-reel", "3D prop"],
}
EXPECTED_BODY_SECTIONS = {
    "motion-director": ["Engine Decision Matrix", "Stage 0", "Transition-Peak QA", "Zero Badge"],
    "motion-analyze": ["Zero-Code Teardown Law", "6 Lenses", "Slide-Deck Test", "Look-Frame Gate", "motion window", "motion animatic"],
    "motion-craft": ["Living Hold", "Recent Apps", "Single-Platform Lock"],
    "motion-kine": ["Mini-Cheatsheet", "cam3d", "clip=true", "ffmpeg"],
    "motion-remotion": ["When to Choose Remotion Over KINE", "isExportMode", "standalone-sdk-fallback.md"],
    "motion-3d": ["Opt-In Collaboration Guard", "Mode C", "Mode D", "standalone-3d-fallback.md"],
}
EXPECTED_REFERENCES = [
    "skills/motion-director/references/web-preview-shell.md",
    "skills/motion-director/references/field-lessons.md",
    "skills/motion-director/references/brief-intake.md",
    "skills/motion-analyze/references/teardown-protocol.md",
    "skills/motion-craft/references/card-grid-3d-patterns.md",
    "skills/motion-craft/references/ae-to-engine-map.md",
    "skills/motion-craft/references/transition-recipes.md",
    "skills/motion-craft/references/ui-blueprints.md",
    "skills/motion-craft/references/style-tokens-inline.md",
    "skills/motion-remotion/references/standalone-sdk-fallback.md",
    "skills/motion-3d/references/standalone-3d-fallback.md",
]
NAME_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?$")


def _parse_frontmatter(md_path: Path) -> tuple[dict, str]:
    raw = md_path.read_text(encoding="utf-8")
    assert raw.startswith("---\n"), f"{md_path} missing YAML frontmatter"
    _, fm_raw, body = raw.split("---\n", 2)
    return yaml.safe_load(fm_raw), body


class TestSkillsAndAdapters(unittest.TestCase):
    def test_six_unified_skills_frontmatter_and_parity(self) -> None:
        root = find_repo_root()
        skills_dir = root / "skills"
        actual_skill_dirs = sorted(p.name for p in skills_dir.iterdir() if p.is_dir() and (p / "SKILL.md").is_file())
        self.assertEqual(actual_skill_dirs, sorted(EXPECTED_SKILLS.keys()))

        for sname, keywords in EXPECTED_SKILLS.items():
            sdir = skills_dir / sname
            md = sdir / "SKILL.md"
            self.assertTrue(md.is_file(), f"Missing {md}")
            fm, body = _parse_frontmatter(md)
            self.assertEqual(fm.get("name"), sname, f"Frontmatter name must match dirname {sname}")
            self.assertRegex(fm["name"], NAME_RE)
            self.assertNotIn("--", fm["name"])
            desc = str(fm.get("description", ""))
            self.assertGreater(len(desc), 20)
            self.assertLessEqual(len(desc), 1024, f"{sname} description exceeds 1024 chars ({len(desc)})")
            for kw in keywords:
                self.assertIn(kw, desc, f"{sname} description missing keyword '{kw}'")
            for sec in EXPECTED_BODY_SECTIONS[sname]:
                self.assertIn(sec, body, f"{sname} SKILL.md body missing required section '{sec}'")
            line_count = len(body.strip().splitlines())
            self.assertLessEqual(line_count, 150, f"{sname} SKILL.md body too long ({line_count} > 150 lines)")

        for ref in EXPECTED_REFERENCES:
            self.assertTrue((root / ref).is_file(), f"Missing standalone reference {ref}")

    def test_platform_manifests_valid_json(self) -> None:
        root = find_repo_root()
        for rel in ("plugin.json", ".claude-plugin/plugin.json", "gemini-extension.json"):
            p = root / rel
            self.assertTrue(p.is_file(), f"Missing manifest {rel}")
            data = json.loads(p.read_text(encoding="utf-8"))
            self.assertEqual(data.get("name"), "motion-studio")
            self.assertEqual(data.get("version"), "3.2.1")
            if rel == "plugin.json":
                self.assertEqual(
                    data.get("skills"),
                    [
                        "skills/motion-director",
                        "skills/motion-analyze",
                        "skills/motion-craft",
                        "skills/motion-kine",
                        "skills/motion-remotion",
                        "skills/motion-3d",
                    ],
                )
        for rel in ("AGENTS.md", "CLAUDE.md", "GEMINI.md", ".cursor/rules/motion-studio.mdc", "rules/AGENTS.md"):
            self.assertTrue((root / rel).is_file(), f"Missing adapter {rel}")

    def test_gemini_web_integration_pack(self) -> None:
        root = find_repo_root()
        gw = root / "integrations" / "gemini-web"
        prompt_text = (gw / "INSTALL_VIA_PROMPT.md").read_text(encoding="utf-8")
        self.assertIn("firgiawann/motion-studio", prompt_text)
        self.assertIn("FAST PATH", prompt_text)
        self.assertIn("music-amv", prompt_text)
        gem_text = (gw / "GEM_INSTRUCTIONS.md").read_text(encoding="utf-8")
        self.assertIn("FAST PATH", gem_text)
        self.assertIn("music-amv", gem_text)
        gk = sorted((gw / "gem-knowledge").glob("*.md"))
        self.assertEqual(len(gk), 6)

    def test_remotion_duplicate_docs_removed(self) -> None:
        root = find_repo_root()
        rem_refs = root / "skills" / "motion-remotion" / "references"
        self.assertTrue((rem_refs / "standalone-sdk-fallback.md").is_file())
        stale_dirs = [p.name for p in rem_refs.iterdir() if p.is_dir() and p.name.startswith("remotion-")]
        self.assertEqual(stale_dirs, [], f"Duplicate Remotion reference folders should be removed: {stale_dirs}")


if __name__ == "__main__":
    unittest.main()
