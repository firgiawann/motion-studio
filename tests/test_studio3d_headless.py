"""Headless Studio3D Three.js vertical-slice render test (skipped cleanly if Chrome unavailable)."""
from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from motion_studio.explainer3d.render3d import find_chrome, render_story_frames

SPINNING_BAR_STORY = {
    "title": "The spinning bar",
    "subject": "model",
    "height": 0.38,
    "tail": 0.6,
    "parts": [
        {"shape": "box", "at": [0, -0.23, 0], "size": [2.42, 0.34, 2.42], "color": "#14394b", "gloss": 15},
        {"shape": "box", "at": [0, -0.03, 0], "size": [2.37, 0.06, 2.37], "color": "#3f6977", "gloss": 42},
        {"shape": "sphere", "at": [0, 0, 0], "size": [0.83, 0.075, 0.83], "color": "#dceae8", "gloss": 24},
        {"shape": "sphere", "at": [0, 0.16, 0], "size": [0.105, 0.18, 0.105], "color": "#c88a38", "gloss": 80},
        {"shape": "box", "at": [0, 0.21, 0], "size": [1.35, 0.10, 0.20], "color": "#145bda", "gloss": 56, "spin": 2.1},
        {"shape": "sphere", "at": [0, 0.31, 0], "size": [0.145, 0.075, 0.145], "color": "#f2bd61", "gloss": 80},
        {"shape": "ring", "at": [0, 0.119, 0], "size": [0.99, 0.99, 0.70], "rotation": [1.571, 0, 0], "color": "#ffb328", "gloss": 66, "enter": [1.62, 3.24], "offset": [0, 2.1, 0]},
    ],
    "camera": [
        [0, 3.65, 0, 0.51, 0, -0.68, 0.57, -0.02, 52],
        [1.6, 2.20, 0, 0.58, 0, 0.16, 0.75, 0.01, 42],
        [4.0, 3.54, 0, 0.48, 0, 1.12, 0.72, -0.01, 50],
    ],
    "shots": [
        {"at": 0, "end": 1.6, "scene": "clinic", "voice": "The blue bar spins."},
        {"at": 1.6, "end": 4.0, "scene": "clinic", "voice": "A gold rim settles around it."},
    ],
}


class TestStudio3DHeadless(unittest.TestCase):
    @unittest.skipUnless(find_chrome() is not None, "Chrome/Chromium binary not available")
    def test_renders_non_empty_animated_frames(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="studio3d_test_"))
        try:
            frames = render_story_frames(
                SPINNING_BAR_STORY,
                times=[0.2, 2.8],
                out_dir=tmp,
                width=540,
                height=960,
                ext=".png",
                software=True,
            )
            self.assertEqual(len(frames), 2)
            with Image.open(frames[0]) as im0, Image.open(frames[1]) as im1:
                a0 = np.asarray(im0.convert("RGB"), dtype=np.float32)
                a1 = np.asarray(im1.convert("RGB"), dtype=np.float32)
            self.assertEqual(a0.shape, (960, 540, 3))
            self.assertGreater(float(a0.std()), 8.0, "Frame 0 looks flat/blank")
            self.assertGreater(float(np.abs(a1 - a0).mean()), 2.0, "Frame 1 did not animate from Frame 0")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
