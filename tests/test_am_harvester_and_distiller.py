"""Verify AM XML Harvester, Safe XML Guardrails, and Quality-Gated Recursive LearnedVault."""
from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from motion_studio import find_repo_root
from motion_studio.am_harvester import harvest_am_xml
from motion_studio.distiller import LearnedVault

SAMPLE_XML = """<?xml version="1.0" encoding="utf-8"?>
<scene title="VelocityDrop" width="1080" height="1920" fps="60" totalTime="1500" bgcolor="#ff090a0f">
  <nullobj id="1" label="DropCam" startTime="0" endTime="1500">
    <transform>
      <location value="540,960,0">
        <kf t="0.0" v="540,960,0" e="cubicBezier(0.82, 0.0, 0.14, 1.0)" />
        <kf t="1.0" v="640,960,0" />
      </location>
    </transform>
  </nullobj>
  <shape id="2" label="Card" s=".roundrect" startTime="0" endTime="1500">
    <fillColor value="#ff38bdf8" />
    <effect id="com.alightcreative.effects.tiles" />
  </shape>
</scene>
"""


class TestAMHarvesterAndDistiller(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="motion_vault_"))
        real_root = find_repo_root()
        shutil.copytree(real_root / "library" / "schemas", self.tmp / "library" / "schemas")
        (self.tmp / "packages").mkdir(parents=True, exist_ok=True)

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_harvest_dedup_promote_and_journal(self) -> None:
        res1 = harvest_am_xml(SAMPLE_XML, source="test://drop.xml", license_id="MIT", repo_root=self.tmp)
        self.assertEqual(res1["curves_found"], 1)
        self.assertEqual(res1["null_rigs_found"], 1)

        vault = LearnedVault(repo_root=self.tmp)
        self.assertEqual(vault.stats()["by_stage"]["candidate"], 2)

        # Re-ingesting identical XML deduplicates via content_hash and bumps usage_count
        res2 = harvest_am_xml(SAMPLE_XML, source="test://drop.xml", license_id="MIT", repo_root=self.tmp)
        self.assertEqual(res2["ingested"][0]["action"], "dedup_bump")
        self.assertEqual(vault.stats()["total_entries"], 2)

        # Promote candidate -> learned -> promoted
        cid = res1["ingested"][0]["entry"]["id"]
        p1 = vault.promote(cid, min_confidence=0.7)
        self.assertEqual(p1["to_stage"], "learned")
        p2 = vault.promote(cid, min_confidence=0.7)
        self.assertEqual(p2["to_stage"], "promoted")

        # Journal records provenance & license
        journal_lines = (self.tmp / "library" / "learned" / "journal.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertGreaterEqual(len(journal_lines), 4)
        first = json.loads(journal_lines[0])
        self.assertEqual(first["license"], "MIT")
        self.assertEqual(first["source"], "test://drop.xml")

    def test_vault_size_cap_enforced(self) -> None:
        tiny = LearnedVault(repo_root=self.tmp, max_vault_bytes=120)
        preset = {
            "id": "too_big",
            "category": "curves",
            "title": "Big Curve",
            "tags": ["test"],
            "params": {"kind": "bezier", "x1": 0.2, "y1": 0.0, "x2": 0.8, "y2": 1.0},
            "engines": {"kine": {"token": "~lin"}},
        }
        with self.assertRaises(ValueError):
            tiny.ingest_preset(preset, source="test", license_id="MIT")


if __name__ == "__main__":
    unittest.main()
