"""Tests for C1 spline, WCAG readable_ink, screen-space geometry QA, procedural Foley SFX & ducking."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

from kine.curves import CURVE_PRESETS, eval_curve
from motion_studio.qa_geometry import inspect_geometry
from motion_studio.rigging import (
    apply_analog_35mm_finish,
    contrast_ratio,
    micro_bob,
    readable_ink,
    spline_at,
    spline_velocity_at,
)
from motion_studio.sound import (
    BGM_MOODS,
    SFX_KINDS,
    SR,
    mix_with_ducking,
    synth_bgm,
    synth_sfx,
)


class TestMotionCraftAdoptions(unittest.TestCase):
    def test_c1_spline_zero_overshoot_hold_and_velocity_blur(self) -> None:
        kfs = [
            [0, 1.0, 0.0, 0.0, 0.0],
            [20, 1.5, -240.0, -120.0, 0.0],
            [50, 1.5, -240.0, -120.0, 0.0],
            [70, 1.0, 0.0, 0.0, 0.0],
        ]
        for f in range(20, 51, 5):
            pose = spline_at(f, kfs)
            self.assertAlmostEqual(pose["scale"], 1.5, places=6)
            self.assertAlmostEqual(pose["tx"], -240.0, places=6)
            self.assertAlmostEqual(pose["ty"], -120.0, places=6)
        hold_v = spline_velocity_at(35, kfs)
        whip_v = spline_velocity_at(10, kfs)
        self.assertEqual(hold_v["blur_px"], 0.0)
        self.assertGreater(whip_v["speed_px"], 18.0)
        self.assertGreater(whip_v["blur_px"], 0.0)
        self.assertLessEqual(whip_v["blur_px"], 3.8)

    def test_micro_bob_phase_shifted(self) -> None:
        b0 = micro_bob(12.0, element_index=0)
        b1 = micro_bob(12.0, element_index=1)
        self.assertNotAlmostEqual(b0["dy"], b1["dy"])

    def test_readable_ink_wcag_45(self) -> None:
        self.assertEqual(readable_ink("#0D1117", "#E6EDF3"), "#E6EDF3")
        self.assertEqual(readable_ink("#FFFFFF", "#E0E0E0"), "#000000")
        self.assertEqual(readable_ink("#111111", "#222222"), "#FFFFFF")
        self.assertGreaterEqual(contrast_ratio("#000000", "#FFFFFF"), 20.9)

    def test_kine_ae_curves_registered(self) -> None:
        for name in ("ease_out_expo", "swiss_cut", "heavy_out", "heavy_in"):
            self.assertIn(name, CURVE_PRESETS)
            self.assertAlmostEqual(eval_curve(CURVE_PRESETS[name], 0.0).p, 0.0, places=3)
            self.assertAlmostEqual(eval_curve(CURVE_PRESETS[name], 1.0).p, 1.0, places=3)

    def test_inspect_geometry_pass_fail_and_partial(self) -> None:
        ok = inspect_geometry(
            {
                "viewport": {"width": 1080, "height": 1920},
                "subtitleRect": {"x": 80, "y": 1620, "w": 920, "h": 140},
                "objects": [{"id": "card_1", "x": 100, "y": 240, "w": 880, "h": 620}],
                "required": ["card_1"],
            }
        )
        self.assertEqual(ok["status"], "PASS")
        self.assertEqual(ok["exit_code"], 0)

        bad = inspect_geometry(
            {
                "viewport": {"width": 1080, "height": 1920},
                "subtitleRect": {"x": 80, "y": 1620, "w": 920, "h": 140},
                "objects": [
                    {"id": "clipped", "x": -10, "y": 100, "w": 200, "h": 200},
                    {"id": "overlap_sub", "x": 120, "y": 1590, "w": 400, "h": 100},
                ],
            }
        )
        self.assertEqual(bad["status"], "FAIL")
        self.assertEqual(len(bad["violations"]), 2)

        partial = inspect_geometry(
            {
                "viewport": {"width": 1080, "height": 1920},
                "objects": [{"id": "card_1", "x": 100, "y": 240, "w": 400, "h": 400}],
                "required": ["card_1", "card_2"],
            },
            require_complete=False,
        )
        self.assertEqual(partial["status"], "PARTIAL")
        self.assertEqual(partial["exit_code"], 2)

    def test_procedural_foley_sfx_and_bgm_moods_with_ducking(self) -> None:
        for kind in ("click", "pop", "paper_feed", "ink_stamp", "flap_train", "glass_contact", "whoosh"):
            self.assertIn(kind, SFX_KINDS)
            sig = synth_sfx(kind)
            self.assertGreater(len(sig), 1000)
            self.assertLessEqual(float(np.abs(sig).max()), 1.0)

        for mood in BGM_MOODS:
            bed = synth_bgm(1.0, mood=mood)
            self.assertEqual(len(bed), SR)
            self.assertGreater(float(np.abs(bed).max()), 0.01)

        # Verify auto-ducking visibly lowers music bed where voice is active
        t = np.arange(SR * 2, dtype=np.float64) / SR
        bed = 0.5 * np.sin(2.0 * np.pi * 220.0 * t)
        voice = np.zeros_like(bed)
        voice[SR // 2 : SR + SR // 2] = 0.4 * np.sin(2.0 * np.pi * 660.0 * t[:SR])
        mixed = mix_with_ducking(bed, voice, duck_db=-10.0)
        # Subtract voice to inspect residual bed amplitude in silent vs voiced region
        bed_residual = mixed - voice
        rms_quiet = float(np.sqrt(np.mean(bed_residual[: SR // 4] ** 2)))
        rms_voiced = float(np.sqrt(np.mean(bed_residual[int(SR * 0.8) : int(SR * 1.2)] ** 2)))
        self.assertLess(rms_voiced, rms_quiet * 0.55)

    def test_cli_audit_geo_and_sound_sfx(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            geo_file = Path(td) / "geo.json"
            geo_file.write_text(
                json.dumps(
                    {
                        "viewport": {"width": 1080, "height": 1920},
                        "subtitleRect": {"x": 80, "y": 1620, "w": 920, "h": 140},
                        "objects": [{"id": "hero", "x": 100, "y": 200, "w": 880, "h": 600}],
                        "required": ["hero"],
                    }
                ),
                encoding="utf-8",
            )
            proc = subprocess.run(
                [sys.executable, "-m", "motion_studio.cli", "audit-geo", str(geo_file), "--require-complete", "--json"],
                capture_output=True,
                text=True,
                check=True,
            )
            rep = json.loads(proc.stdout)
            self.assertEqual(rep["status"], "PASS")

            wav_out = Path(td) / "stamp.wav"
            proc2 = subprocess.run(
                [sys.executable, "-m", "motion_studio.cli", "sound", "sfx", "--sfx-type", "ink_stamp", "-o", str(wav_out), "--json"],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertTrue(wav_out.is_file())
            self.assertGreater(wav_out.stat().st_size, 1000)
            self.assertEqual(json.loads(proc2.stdout)["sfx_type"], "ink_stamp")

    def test_apply_analog_35mm_finish(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            vid_in = td_p / "silent.mp4"
            aud_in = td_p / "audio.wav"
            dst = td_p / "finished_35mm.mp4"

            subprocess.run(
                [
                    "ffmpeg", "-y", "-v", "error",
                    "-f", "lavfi", "-i", "color=c=0x1a1a2e:s=320x240:r=30:d=1.0",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    str(vid_in),
                ],
                check=True,
            )
            subprocess.run(
                [
                    "ffmpeg", "-y", "-v", "error",
                    "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100:duration=1.0",
                    str(aud_in),
                ],
                check=True,
            )

            out = apply_analog_35mm_finish(vid_in, aud_in, dst)
            self.assertEqual(out, dst)
            self.assertTrue(dst.is_file())
            self.assertGreater(dst.stat().st_size, 1000)

            probe = subprocess.run(
                [
                    "ffprobe", "-v", "error",
                    "-show_entries", "stream=codec_type:format=duration",
                    "-of", "json",
                    str(dst),
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            meta = json.loads(probe.stdout)
            codec_types = {s["codec_type"] for s in meta.get("streams", [])}
            self.assertIn("video", codec_types)
            self.assertIn("audio", codec_types)
            dur = float(meta["format"]["duration"])
            self.assertLessEqual(abs(dur - 1.0), 0.15)


if __name__ == "__main__":
    unittest.main()
