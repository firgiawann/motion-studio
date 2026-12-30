"""Tests for clean-room kinetic seam doctrine validator and `motion audit-seams` CLI.

Inspired by heygen-com/hyperframes (Apache-2.0, clean-room implementation).
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from motion_studio.qa_geometry import validate_seam_ledger


class TestSeamDoctrine(unittest.TestCase):
    def test_valid_ledger_passes_and_exempts_match_cut(self) -> None:
        ledger = {
            "fps": 30,
            "current": {"axis": "x", "dir": 1},
            "seams": [
                {
                    "id": "s1_hook_to_demo",
                    "cut": 2.0,
                    "exit": {"axis": "x", "dir": 1},
                    "entry": {"axis": "x", "dir": 1},
                },
                {
                    "id": "s2_demo_to_feature",
                    "cut": 4.5,
                    "exit": {"axis": "x", "dir": 1},
                    "entry": {"axis": "x", "dir": 1},
                },
                {
                    "id": "s3_shape_match_cut",
                    "cut": 6.0,
                    "type": "match-cut",
                    "exit": {"axis": "x", "dir": 1},
                    "entry": {"axis": "z", "dir": -1},
                },
            ],
        }
        rep = validate_seam_ledger(ledger)
        self.assertEqual(rep["status"], "PASS")
        self.assertEqual(rep["exit_code"], 0)
        self.assertEqual(rep["seam_count"], 3)
        self.assertEqual(rep["violations"], [])
        self.assertEqual(rep["warnings"], [])

    def test_z_scale_sign_mirror_fails(self) -> None:
        ledger = {
            "fps": 30,
            "seams": [
                {
                    "id": "s_z_mirror",
                    "cut": 3.0,
                    "exit": {"axis": "z", "dir": -1},
                    "entry": {"axis": "z", "dir": 1},
                }
            ],
        }
        rep = validate_seam_ledger(ledger)
        self.assertEqual(rep["status"], "FAIL")
        self.assertEqual(rep["exit_code"], 1)
        self.assertEqual(len(rep["violations"]), 1)
        self.assertEqual(rep["violations"][0]["code"], "Z_SCALE_SIGN_MIRROR")
        self.assertEqual(rep["violations"][0]["id"], "s_z_mirror")

    def test_non_z_mirrored_vector_fails(self) -> None:
        ledger = {
            "fps": 30,
            "seams": [
                {
                    "id": "s_x_mirror",
                    "cut": 1.5,
                    "exit": {"axis": "x", "dir": 1},
                    "entry": {"axis": "x", "dir": -1},
                }
            ],
        }
        rep = validate_seam_ledger(ledger)
        self.assertEqual(rep["status"], "FAIL")
        self.assertEqual(rep["exit_code"], 1)
        self.assertEqual(rep["violations"][0]["code"], "MIRRORED_VECTOR")

    def test_axis_mismatch_fails(self) -> None:
        ledger = {
            "fps": 30,
            "seams": [
                {
                    "id": "s_axis_break",
                    "cut": 2.0,
                    "exit": {"axis": "x", "dir": 1},
                    "entry": {"axis": "y", "dir": 1},
                }
            ],
        }
        rep = validate_seam_ledger(ledger)
        self.assertEqual(rep["status"], "FAIL")
        self.assertEqual(rep["exit_code"], 1)
        self.assertEqual(len(rep["violations"]), 1)
        self.assertEqual(rep["violations"][0]["code"], "AXIS_MISMATCH")

    def test_ping_pong_current_without_cause_fails(self) -> None:
        ledger = {
            "fps": 30,
            "seams": [
                {
                    "id": "s1",
                    "cut": 2.0,
                    "exit": {"axis": "x", "dir": 1},
                    "entry": {"axis": "x", "dir": 1},
                },
                {
                    "id": "s2_ping_pong",
                    "cut": 4.0,
                    "exit": {"axis": "x", "dir": -1},
                    "entry": {"axis": "x", "dir": -1},
                },
            ],
        }
        rep = validate_seam_ledger(ledger)
        self.assertEqual(rep["status"], "FAIL")
        self.assertEqual(rep["exit_code"], 1)
        self.assertEqual(len(rep["violations"]), 1)
        self.assertEqual(rep["violations"][0]["code"], "PING_PONG_CURRENT")
        self.assertEqual(rep["violations"][0]["id"], "s2_ping_pong")
        self.assertEqual(rep["violations"][0]["previous_id"], "s1")

    def test_ping_pong_with_explicit_cause_passes(self) -> None:
        ledger = {
            "fps": 30,
            "seams": [
                {
                    "id": "s1",
                    "cut": 2.0,
                    "exit": {"axis": "x", "dir": 1},
                    "entry": {"axis": "x", "dir": 1},
                },
                {
                    "id": "s2_motivated_reverse",
                    "cut": 4.0,
                    "cause": "OversizedCursor clicks Back CTA to reverse drawer flow",
                    "exit": {"axis": "x", "dir": -1},
                    "entry": {"axis": "x", "dir": -1},
                },
            ],
        }
        rep = validate_seam_ledger(ledger)
        self.assertEqual(rep["status"], "PASS")
        self.assertEqual(rep["exit_code"], 0)
        self.assertEqual(rep["violations"], [])

    def test_off_frame_grid_warning_vs_strict_fail(self) -> None:
        # At 30fps, frame 60 is 2.000s and frame 61 is 2.0333s; 2.012s deviates by 12ms (> 2ms)
        ledger = {
            "fps": 30,
            "seams": [
                {
                    "id": "s_off_grid",
                    "cut": 2.012,
                    "exit": {"axis": "y", "dir": -1},
                    "entry": {"axis": "y", "dir": -1},
                }
            ],
        }
        soft = validate_seam_ledger(ledger, strict_grid=False)
        self.assertEqual(soft["status"], "PASS")
        self.assertEqual(soft["exit_code"], 0)
        self.assertEqual(soft["violations"], [])
        self.assertEqual(len(soft["warnings"]), 1)
        self.assertEqual(soft["warnings"][0]["code"], "OFF_FRAME_GRID")

        strict = validate_seam_ledger(ledger, strict_grid=True)
        self.assertEqual(strict["status"], "FAIL")
        self.assertEqual(strict["exit_code"], 1)
        self.assertEqual(strict["warnings"], [])
        self.assertEqual(len(strict["violations"]), 1)
        self.assertEqual(strict["violations"][0]["code"], "OFF_FRAME_GRID")

    def test_cli_audit_seams_json_and_dry_run(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            pass_file = Path(td) / "pass_ledger.json"
            pass_file.write_text(
                json.dumps(
                    {
                        "fps": 30,
                        "current": {"axis": "x", "dir": 1},
                        "seams": [
                            {
                                "id": "s1",
                                "cut": 1.5,
                                "exit": {"axis": "x", "dir": 1},
                                "entry": {"axis": "x", "dir": 1},
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            dry_proc = subprocess.run(
                [sys.executable, "-m", "motion_studio.cli", "audit-seams", str(pass_file), "--dry-run", "--json"],
                capture_output=True,
                text=True,
                check=True,
            )
            dry_rep = json.loads(dry_proc.stdout)
            self.assertTrue(dry_rep["dry_run"])
            self.assertEqual(dry_rep["ledger_json"], str(pass_file))
            self.assertFalse(dry_rep["strict_grid"])

            pass_proc = subprocess.run(
                [sys.executable, "-m", "motion_studio.cli", "audit-seams", str(pass_file), "--json"],
                capture_output=True,
                text=True,
                check=True,
            )
            pass_rep = json.loads(pass_proc.stdout)
            self.assertEqual(pass_rep["status"], "PASS")
            self.assertEqual(pass_rep["exit_code"], 0)
            self.assertFalse(pass_rep["dry_run"])

            fail_file = Path(td) / "fail_ledger.json"
            fail_file.write_text(
                json.dumps(
                    {
                        "fps": 30,
                        "seams": [
                            {
                                "id": "s_bad_grid",
                                "cut": 2.015,
                                "exit": {"axis": "x", "dir": 1},
                                "entry": {"axis": "x", "dir": 1},
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            strict_proc = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "motion_studio.cli",
                    "audit-seams",
                    str(fail_file),
                    "--strict-grid",
                    "--json",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(strict_proc.returncode, 1)
            strict_rep = json.loads(strict_proc.stdout)
            self.assertEqual(strict_rep["status"], "FAIL")
            self.assertEqual(strict_rep["violations"][0]["code"], "OFF_FRAME_GRID")

    def test_music_amv_relaxes_ping_pong_but_keeps_z_scale_sign(self):
        amv_whips = {
            "fps": 30,
            "creative_mode": "music-amv",
            "seams": [
                {"id": "beat1", "cut": 1.0, "exit": {"axis": "x", "dir": -1}, "entry": {"axis": "x", "dir": -1}},
                {"id": "beat2", "cut": 2.0, "exit": {"axis": "x", "dir": 1}, "entry": {"axis": "x", "dir": 1}},
            ],
        }
        rep = validate_seam_ledger(amv_whips)
        self.assertEqual(rep["status"], "PASS")
        self.assertEqual(rep["creative_mode"], "music-amv")

        amv_bad_z = {
            "fps": 30,
            "creative_mode": "music-amv",
            "seams": [
                {"id": "bad_z", "cut": 1.0, "exit": {"axis": "z", "dir": -1}, "entry": {"axis": "z", "dir": 1}},
            ],
        }
        rep_bad = validate_seam_ledger(amv_bad_z)
        self.assertEqual(rep_bad["status"], "FAIL")
        self.assertEqual(rep_bad["violations"][0]["code"], "Z_SCALE_SIGN_MIRROR")


if __name__ == "__main__":
    unittest.main()
