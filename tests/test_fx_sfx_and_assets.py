"""Verify FX/LUT generators, $0 Procedural Sound Design, Typography Chunker & CLI JSON/Dry-Run."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from motion_studio.fx_assets import build_liquid_glass_clock, generate_ig_filters, make_bokeh_backdrop, write_cube_lut
from motion_studio.sound import synth_documentary_bed, synth_whoosh, write_wav_mono
from motion_studio.typography import chunk_words, render_caption_rgba


class TestFxSfxAndCLI(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="motion_fx_"))
        self.portrait = self.tmp / "portrait.jpg"
        arr = np.zeros((320, 240, 3), dtype=np.uint8)
        arr[..., 0] = np.linspace(40, 220, 240, dtype=np.uint8)[None, :]
        arr[..., 1] = np.linspace(60, 180, 320, dtype=np.uint8)[:, None]
        arr[..., 2] = 140
        Image.fromarray(arr).save(self.portrait)

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_bokeh_liquid_glass_ig_filters_and_lut(self) -> None:
        bokeh = make_bokeh_backdrop(self.portrait, self.tmp / "bokeh.jpg", width=270, height=360, blur_r=8.0)
        self.assertTrue(bokeh.is_file())
        clk = build_liquid_glass_clock(self.portrait, self.tmp / "clock.png", width=270, height=360, font_size=80)
        self.assertTrue(clk.is_file())
        self.assertEqual(Image.open(clk).mode, "RGBA")
        filters = generate_ig_filters(self.portrait, self.tmp / "filters")
        self.assertEqual(len(filters), 8)
        lut = write_cube_lut(self.tmp / "warm.cube", "WarmFilm", (1.06, 1.01, 0.94), size=5)
        self.assertIn("LUT_3D_SIZE 5", lut.read_text(encoding="utf-8"))

    def test_procedural_sound_and_caption_chunker(self) -> None:
        bed = synth_documentary_bed(1.5, bpm=96.0)
        wh = synth_whoosh(0.3)
        self.assertGreater(float(np.abs(bed).max()), 0.01)
        self.assertGreater(float(np.abs(wh).max()), 0.1)
        wav_p = write_wav_mono(self.tmp / "bed.wav", bed)
        self.assertGreater(wav_p.stat().st_size, 1000)

        words = [
            {"w": "If", "start": 0.0, "end": 0.2},
            {"w": "you", "start": 0.2, "end": 0.4},
            {"w": "bury", "start": 0.4, "end": 0.7},
            {"w": "a", "start": 0.7, "end": 0.8},
            {"w": "container,", "start": 0.8, "end": 1.2},
            {"w": "water", "start": 1.3, "end": 1.6},
            {"w": "pushes", "start": 1.6, "end": 1.9},
            {"w": "up.", "start": 1.9, "end": 2.2},
        ]
        beats = chunk_words(words, max_chars=24)
        self.assertGreaterEqual(len(beats), 2)
        im = render_caption_rgba(beats[0]["text"], width=540, size=40)
        self.assertEqual(im.mode, "RGBA")

    def test_motion_cli_json_and_dry_run(self) -> None:
        p1 = subprocess.run([sys.executable, "-m", "motion_studio.cli", "doctor", "--json", "--dry-run"], capture_output=True, text=True, check=True)
        d1 = json.loads(p1.stdout)
        self.assertIn("status", d1)
        self.assertTrue(d1["dry_run"])

        p2 = subprocess.run([sys.executable, "-m", "motion_studio.cli", "plan", "--dur", "6", "--block", "2", "--json", "--dry-run"], capture_output=True, text=True, check=True)
        d2 = json.loads(p2.stdout)
        self.assertEqual(d2["block_count"], 3)
        self.assertEqual(len(d2["blocks"][0]["sub_iterations"]), 6)


if __name__ == "__main__":
    unittest.main()
