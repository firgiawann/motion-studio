"""Verify universal cross-engine preset library schemas and index builder."""
from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path

from motion_studio import find_repo_root
from motion_studio.schema import CATEGORIES, load_all_presets, validate_preset


class TestUniversalPresets(unittest.TestCase):
    def test_all_core_presets_validate_and_cover_categories(self) -> None:
        root = find_repo_root()
        all_p = load_all_presets(include_learned=False, repo_root=root)
        self.assertGreaterEqual(len(all_p), 100)
        counts = {c: 0 for c in CATEGORIES}
        for p in all_p:
            errs = validate_preset(p, repo_root=root)
            self.assertEqual(errs, [], f"Invalid preset {p.get('id')}: {errs}")
            counts[p["category"]] += 1
        self.assertGreaterEqual(counts["curves"], 44)
        self.assertGreaterEqual(counts["rigs"], 20)
        self.assertGreaterEqual(counts["typography"], 18)
        self.assertGreaterEqual(counts["transitions"], 12)
        self.assertEqual(counts["styles"], 12)
        self.assertGreaterEqual(counts["3d"], 10)

    def test_build_index_dry_run_exits_clean(self) -> None:
        root = find_repo_root()
        proc = subprocess.run(
            [sys.executable, str(root / "scripts" / "build_index.py"), "--dry-run", "--json"],
            capture_output=True, text=True, check=True,
        )
        self.assertIn('"library_presets":', proc.stdout)


if __name__ == "__main__":
    unittest.main()
