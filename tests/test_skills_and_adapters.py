"""Lint all 5 unified Agent Skills frontmatter, legacy keyword parity, platform manifests & Gemini Web pack."""
from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

import yaml

from motion_studio import find_repo_root

EXPECTED_SKILLS = {
    "motion-director": ["chunked-3s", "-Ndetik"],
    "motion-craft": ["motion-camera-craft", "style-whatsapp", "style-editorial-scrapbook"],
    "motion-kine": ["kine", "cam3d"],
    "motion-remotion": ["remotion-best-practices", "@motion-skill/sdk"],
    "motion-3d-explainer": ["3d-science-shorts", "explainer3d-reel"],
}
NAME_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?$")


def _parse_frontmatter(md_path: Path) -> tuple[dict, str]:
    raw = md_path.read_text(encoding="utf-8")
    assert raw.startswith("---\n"), f"{md_path} missing YAML frontmatter"
    _, fm_raw, body = raw.split("---\n", 2)
    return yaml.safe_load(fm_raw), body


class TestSkillsAndAdapters(unittest.TestCase):
    def test_five_unified_skills_frontmatter_and_parity(self) -> None:
        root = find_repo_root()
        skills_dir = root / "skills"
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
                self.assertIn(kw, desc, f"{sname} description missing legacy keyword '{kw}'")
            line_count = len(body.strip().splitlines())
            self.assertLessEqual(line_count, 150, f"{sname} SKILL.md body too long ({line_count} > 150 lines)")

    def test_platform_manifests_valid_json(self) -> None:
        root = find_repo_root()
        for rel in ("plugin.json", ".claude-plugin/plugin.json", "gemini-extension.json"):
            p = root / rel
            self.assertTrue(p.is_file(), f"Missing manifest {rel}")
            data = json.loads(p.read_text(encoding="utf-8"))
            self.assertIn("name", data)
        for rel in ("AGENTS.md", "CLAUDE.md", "GEMINI.md", ".cursor/rules/motion-studio.mdc", "rules/AGENTS.md"):
            self.assertTrue((root / rel).is_file(), f"Missing adapter {rel}")

    def test_gemini_web_integration_pack(self) -> None:
        root = find_repo_root()
        gw = root / "integrations" / "gemini-web"
        self.assertTrue((gw / "INSTALL_VIA_PROMPT.md").is_file())
        self.assertTrue((gw / "GEM_INSTRUCTIONS.md").is_file())
        gk = sorted((gw / "gem-knowledge").glob("*.md"))
        self.assertEqual(len(gk), 5)


if __name__ == "__main__":
    unittest.main()
