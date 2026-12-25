"""Verify Motion Studio Web Preview Shell builder and `motion preview` CLI."""
from __future__ import annotations

from html.parser import HTMLParser
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from motion_studio.preview import build_mobile_preview_html, probe_video


class _VideoStageInspector(HTMLParser):
    """Parse HTML to verify `.video-stage` has only `<video>` with zero overlay children."""

    def __init__(self) -> None:
        super().__init__()
        self.in_stage = False
        self.stage_depth = 0
        self.stage_children: List[Tuple[str, Dict[str, Optional[str]]]] = []
        self.video_attrs: Optional[Dict[str, Optional[str]]] = None
        self.speed_rates: List[str] = []
        self.button_ids: List[str] = []
        self.has_range_scrubber = False

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        attr_map = dict(attrs)
        classes = (attr_map.get("class") or "").split()

        if self.in_stage:
            self.stage_children.append((tag, attr_map))
            if tag not in {"img", "input", "br", "hr", "meta", "link", "source"}:
                self.stage_depth += 1

        if tag == "section" and "video-stage" in classes:
            self.in_stage = True
            self.stage_depth = 1

        if tag == "video":
            self.video_attrs = attr_map
        if tag == "button":
            if attr_map.get("id"):
                self.button_ids.append(str(attr_map["id"]))
            if "speed-btn" in classes and attr_map.get("data-rate"):
                self.speed_rates.append(str(attr_map["data-rate"]))
        if tag == "input" and attr_map.get("type") == "range" and attr_map.get("id") == "scrubber":
            self.has_range_scrubber = True

    def handle_endtag(self, tag: str) -> None:
        if self.in_stage:
            self.stage_depth -= 1
            if self.stage_depth <= 0:
                self.in_stage = False


def _make_test_mp4(dst: Path, width: int = 180, height: int = 320, dur: float = 1.0, fps: int = 30) -> Path:
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            f"color=c=#1d4ed8:s={width}x{height}:r={fps}:d={dur}",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(dst),
        ],
        check=True,
    )
    return dst


class TestPreviewShell(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="motion_preview_"))
        self.mp4_portrait = _make_test_mp4(self.tmp / "portrait.mp4", width=180, height=320, dur=1.0, fps=30)
        self.mp4_landscape = _make_test_mp4(self.tmp / "landscape.mp4", width=320, height=180, dur=1.0, fps=30)

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_cli_preview_dry_run_inline_and_file_scenes(self) -> None:
        out_html = self.tmp / "dry_preview.html"
        inline_scenes = json.dumps([{"label": "Hook", "t": 0.0}, {"label": "CTA", "t": 0.5}])
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "motion_studio.cli",
                "preview",
                str(self.mp4_portrait),
                "-o",
                str(out_html),
                "--title",
                "Dry Run Cut",
                "--subtitle",
                "9:16 30fps",
                "--scenes",
                inline_scenes,
                "--max-h",
                "480",
                "--crf",
                "25",
                "--dry-run",
                "--json",
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        payload = json.loads(proc.stdout)
        self.assertTrue(payload["dry_run"])
        self.assertEqual(payload["output"], str(out_html))
        self.assertEqual(payload["title"], "Dry Run Cut")
        self.assertEqual(payload["max_h"], 480)
        self.assertEqual(payload["crf"], 25)
        self.assertEqual(len(payload["scenes"]), 2)
        self.assertFalse(out_html.exists())

        scenes_file = self.tmp / "scenes.json"
        scenes_file.write_text(json.dumps([{"label": "Intro", "t": 0.0}]), encoding="utf-8")
        proc2 = subprocess.run(
            [
                sys.executable,
                "-m",
                "motion_studio.cli",
                "preview",
                str(self.mp4_portrait),
                "-o",
                str(out_html),
                "--scenes",
                str(scenes_file),
                "--dry-run",
                "--json",
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        payload2 = json.loads(proc2.stdout)
        self.assertTrue(payload2["dry_run"])
        self.assertEqual(payload2["scenes"], [{"label": "Intro", "t": 0.0}])
        self.assertFalse(out_html.exists())

    def test_build_mobile_preview_html_contract(self) -> None:
        info = probe_video(self.mp4_portrait)
        self.assertEqual(info["width"], 180)
        self.assertEqual(info["height"], 320)
        self.assertAlmostEqual(info["fps"], 30.0, delta=0.1)

        out_html = self.tmp / "portrait_preview.html"
        scenes = [{"label": "Hook", "t": 0.0}, {"label": "Beat 2", "t": 0.5}]
        written = build_mobile_preview_html(
            self.mp4_portrait,
            out_html,
            title="Studio Cut <v1>",
            subtitle="Portrait 9:16",
            scenes=scenes,
            max_h=320,
            crf=28,
        )
        self.assertEqual(written, out_html)
        self.assertTrue(out_html.is_file())

        html_text = out_html.read_text(encoding="utf-8")
        self.assertTrue(html_text.startswith("<!DOCTYPE html>"))
        self.assertIn("</html>", html_text)
        self.assertIn("data:video/mp4;base64,", html_text)
        self.assertIn("Studio Cut &lt;v1&gt;", html_text)

        inspector = _VideoStageInspector()
        inspector.feed(html_text)

        # Zero overlay badges/HUDs inside video stage; only <video> allowed
        self.assertEqual([tag for tag, _ in inspector.stage_children], ["video"])
        self.assertIsNotNone(inspector.video_attrs)
        self.assertNotIn("controls", inspector.video_attrs or {})

        # External Studio Toolbar controls
        self.assertTrue(inspector.has_range_scrubber)
        self.assertEqual(inspector.speed_rates, ["0.25", "0.5", "1"])
        for req_id in ("btn-play", "btn-prev-frame", "btn-next-frame", "btn-loop"):
            self.assertIn(req_id, inspector.button_ids)

        # Speed labels, frame steppers, keyboard shortcuts, timecode, frame counter, scenes
        for token in (
            "0.25x",
            "0.5x",
            "1x",
            "-1f",
            "+1f",
            "Loop",
            "ArrowLeft",
            "ArrowRight",
            "Space",
            "00:00.00 / 00:01.00",
            "f=0 / 30",
            '"label": "Hook"',
            "object-fit: contain",
            "--shell-max-w: 440px",
        ):
            self.assertIn(token, html_text)

    def test_landscape_responsive_and_cli_real_render(self) -> None:
        out_html = self.tmp / "landscape_preview.html"
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "motion_studio.cli",
                "preview",
                str(self.mp4_landscape),
                "-o",
                str(out_html),
                "--title",
                "Widescreen 16:9",
                "--json",
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        payload = json.loads(proc.stdout)
        self.assertFalse(payload["dry_run"])
        self.assertGreater(payload["bytes"], 1000)
        html_text = out_html.read_text(encoding="utf-8")
        self.assertIn("--shell-max-w: 920px", html_text)
        self.assertIn("aspect-ratio: 320 / 180", html_text)


if __name__ == "__main__":
    unittest.main()
