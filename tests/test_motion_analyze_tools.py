"""Unit and CLI tests for motion-analyze tools: finish, window, animatic, eval-video --finish/--pairs-out, and v3.0 exporter."""
from __future__ import annotations

import csv
import json
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path

import numpy as np
from PIL import Image

from motion_studio.animatic import build_animatic
from motion_studio.exporters import SKILL_NAMES, export_gemini_web
from motion_studio.finish import (
    build_compare_pairs_sheet,
    compare_finish,
    measure_audio_finish,
    measure_finish,
    measure_texture,
)
from motion_studio.qa_geometry import evaluate_video
from motion_studio.window import inspect_window


def _make_wav(path: Path, duration: float, left_freq: float, right_freq: float | None = None, sr: int = 48000) -> Path:
    n = int(round(duration * sr))
    t = np.arange(n, dtype=np.float64) / float(sr)
    left = 0.5 * np.sin(2.0 * np.pi * left_freq * t)
    right = left if right_freq is None else 0.5 * np.sin(2.0 * np.pi * right_freq * t)
    stereo = np.stack([left, right], axis=1)
    pcm16 = (np.clip(stereo, -0.98, 0.98) * 32767.0).astype("<i2")
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm16.tobytes())
    return path


def _make_solid_mp4(
    out_mp4: Path,
    color_hex: str = "0x204080",
    duration: float = 1.5,
    size: str = "320x180",
    fps: int = 30,
    wav_path: Path | None = None,
) -> Path:
    cmd = [
        "ffmpeg",
        "-y",
        "-v",
        "error",
        "-f",
        "lavfi",
        "-i",
        f"color=c={color_hex}:s={size}:r={fps}:d={duration}",
    ]
    if wav_path is not None:
        cmd += ["-i", str(wav_path), "-c:a", "aac", "-b:a", "128k", "-shortest"]
    cmd += ["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(out_mp4)]
    subprocess.run(cmd, check=True, capture_output=True)
    return out_mp4


def _make_shaded_gradient_mp4(
    out_mp4: Path,
    duration: float = 1.5,
    width: int = 320,
    height: int = 180,
    fps: int = 30,
    wav_path: Path | None = None,
) -> Path:
    with tempfile.TemporaryDirectory() as td:
        img_path = Path(td) / "grad.png"
        x = np.linspace(20, 240, width, dtype=np.float64)
        y = np.linspace(30, 220, height, dtype=np.float64)
        xx, yy = np.meshgrid(x, y)
        r = np.clip(xx, 0, 255).astype(np.uint8)
        g = np.clip(yy, 0, 255).astype(np.uint8)
        b = np.clip(255 - 0.5 * (xx + yy), 0, 255).astype(np.uint8)
        rgb = np.stack([r, g, b], axis=-1)
        Image.fromarray(rgb, mode="RGB").save(img_path)

        cmd = ["ffmpeg", "-y", "-v", "error", "-loop", "1", "-t", str(duration), "-i", str(img_path)]
        if wav_path is not None:
            cmd += ["-i", str(wav_path), "-c:a", "aac", "-b:a", "128k", "-shortest"]
        cmd += ["-r", str(fps), "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(out_mp4)]
        subprocess.run(cmd, check=True, capture_output=True)
    return out_mp4


def _make_cut_mp4(out_mp4: Path, cut_sec: float = 1.0, total_sec: float = 2.0, fps: int = 30) -> Path:
    """Create a 2-shot video with a sharp hard cut exactly at `cut_sec`."""
    d1 = cut_sec
    d2 = max(0.2, total_sec - cut_sec)
    cmd = [
        "ffmpeg",
        "-y",
        "-v",
        "error",
        "-f",
        "lavfi",
        "-i",
        f"color=c=0x102030:s=320x180:r={fps}:d={d1}",
        "-f",
        "lavfi",
        "-i",
        f"color=c=0xF5D042:s=320x180:r={fps}:d={d2}",
        "-filter_complex",
        "[0:v][1:v]concat=n=2:v=1:a=0[v]",
        "-map",
        "[v]",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-pix_fmt",
        "yuv420p",
        str(out_mp4),
    ]
    subprocess.run(cmd, check=True, capture_output=True)
    return out_mp4


class TestMotionAnalyzeTools(unittest.TestCase):
    def test_measure_texture_black_flat_grain_and_shaded(self) -> None:
        # Black frame returns None
        black = np.full((90, 160, 3), 10, dtype=np.uint8)
        self.assertIsNone(measure_texture(black))

        # Pure flat gray frame
        flat = np.full((90, 160, 3), 140, dtype=np.uint8)
        m_flat = measure_texture(flat)
        assert m_flat is not None
        self.assertEqual(m_flat["tones_bits"], 0.0)
        self.assertEqual(m_flat["flat_share"], 1.0)
        self.assertEqual(m_flat["shaded_share"], 0.0)
        self.assertEqual(m_flat["colourfulness"], 0.0)

        # Grainy flat frame still suppresses grain into high flat_share
        rng = np.random.default_rng(7)
        grainy = np.clip(140 + rng.normal(0, 2.5, (90, 160, 3)), 0, 255).astype(np.uint8)
        m_grain = measure_texture(grainy)
        assert m_grain is not None
        self.assertGreater(m_grain["flat_share"], 0.85)

        # Smooth colorful shaded gradient
        x = np.linspace(20, 240, 320)
        y = np.linspace(20, 230, 180)
        xx, yy = np.meshgrid(x, y)
        grad = np.stack([xx, yy, 255 - xx], axis=-1).astype(np.uint8)
        m_grad = measure_texture(grad)
        assert m_grad is not None
        self.assertGreater(m_grad["tones_bits"], 5.0)
        self.assertGreater(m_grad["shaded_share"], 0.80)
        self.assertLess(m_grad["flat_share"], 0.15)
        self.assertGreater(m_grad["colourfulness"], 40.0)

    def test_measure_audio_finish_no_audio_mono_and_stereo(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            silent_mp4 = _make_solid_mp4(tdp / "silent.mp4", duration=0.8)
            a_none = measure_audio_finish(silent_mp4)
            self.assertEqual(a_none, {"has_audio": False})

            mono_wav = _make_wav(tdp / "mono_bass.wav", duration=1.0, left_freq=120.0, right_freq=None)
            mono_mp4 = _make_solid_mp4(tdp / "mono.mp4", duration=1.0, wav_path=mono_wav)
            a_mono = measure_audio_finish(mono_mp4)
            self.assertTrue(a_mono["has_audio"])
            self.assertAlmostEqual(a_mono["stereo_width"], 0.0, places=3)
            self.assertGreater(a_mono["bands"]["bass"], 0.70)
            self.assertAlmostEqual(sum(a_mono["bands"].values()), 1.0, places=2)

            stereo_wav = _make_wav(tdp / "stereo.wav", duration=1.0, left_freq=500.0, right_freq=3500.0)
            stereo_mp4 = _make_solid_mp4(tdp / "stereo.mp4", duration=1.0, wav_path=stereo_wav)
            a_st = measure_audio_finish(stereo_mp4)
            self.assertTrue(a_st["has_audio"])
            self.assertGreater(a_st["stereo_width"], 0.25)
            self.assertGreater(a_st["bands"]["mid"], 0.25)
            self.assertGreater(a_st["bands"]["presence"], 0.25)

    def test_measure_finish_compare_finish_and_pairs_sheet(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            flat_a = _make_solid_mp4(tdp / "flat_a.mp4", color_hex="0x336699", duration=1.2)
            flat_b = _make_solid_mp4(tdp / "flat_b.mp4", color_hex="0x336699", duration=1.2)
            shaded = _make_shaded_gradient_mp4(tdp / "shaded.mp4", duration=1.2)
            tiny = _make_solid_mp4(tdp / "tiny.mp4", color_hex="0x4488CC", duration=0.2)

            f_flat_a = measure_finish(flat_a)
            f_flat_b = measure_finish(flat_b)
            f_shaded = measure_finish(shaded)
            f_tiny = measure_finish(tiny)

            self.assertGreaterEqual(f_tiny["picture"]["frames_sampled"], 1)
            self.assertGreater(f_flat_a["picture"]["flat_share"], 0.90)
            self.assertGreater(f_shaded["picture"]["shaded_share"], 0.75)

            # Strictly relative: matching flat styles produce zero gaps
            cmp_same = compare_finish(f_flat_a, f_flat_b)
            self.assertEqual(cmp_same["gaps"], [])

            # Flat made vs shaded ref reports relative gaps neutrally
            cmp_diff = compare_finish(f_shaded, f_flat_a)
            self.assertGreater(len(cmp_diff["gaps"]), 0)
            self.assertLess(cmp_diff["picture_deltas"]["shaded_share"], -0.5)

            # Compare pairs sheet
            pairs_jpg = tdp / "pairs.jpg"
            out_path = build_compare_pairs_sheet(shaded, flat_a, pairs_jpg, count=4)
            self.assertEqual(out_path, pairs_jpg)
            self.assertTrue(pairs_jpg.is_file())
            with Image.open(pairs_jpg) as im:
                self.assertGreater(im.width, 400)
                self.assertGreater(im.height, 400)

    def test_inspect_window_diff_prev_motion_at_beats_and_rejection(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            cut_mp4 = _make_cut_mp4(tdp / "cut.mp4", cut_sec=1.0, total_sec=2.0, fps=30)

            # Reject <= 0 and > 3.0s
            with self.assertRaises(ValueError):
                inspect_window(cut_mp4, 1.0, 1.0, tdp / "bad0")
            with self.assertRaises(ValueError):
                inspect_window(cut_mp4, 0.0, 3.5, tdp / "bad4")
            with self.assertRaises(ValueError):
                inspect_window(cut_mp4, -0.5, 0.5, tdp / "badneg")

            out_dir = tdp / "win"
            res = inspect_window(cut_mp4, 0.5, 1.5, out_dir, beats=[1.0])
            self.assertGreaterEqual(res["frame_count"], 25)
            self.assertGreater(res["max_diff"], 50.0)
            self.assertIsNotNone(res["motion_at_beats"])
            self.assertGreater(res["motion_at_beats"], 2.0)

            sheet = out_dir / "window_sheet.jpg"
            meta_json = out_dir / "window.json"
            self.assertTrue(sheet.is_file())
            self.assertTrue(meta_json.is_file())
            with Image.open(sheet) as im:
                self.assertGreater(im.width, 300)
            loaded = json.loads(meta_json.read_text(encoding="utf-8"))
            self.assertEqual(loaded["frame_count"], res["frame_count"])
            self.assertTrue(any(f["is_beat"] for f in loaded["frames"]))

    def test_build_animatic_edl_warnings_and_timescale(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            recipe = {
                "fps": 30,
                "width": 360,
                "height": 640,
                "beats": [0.0, 0.5, 1.0, 1.5, 2.0],
                "shots": [
                    {
                        "start": 0.0,
                        "end": 1.0,
                        "label": "Fast Hook",
                        "color": "#1A2233",
                        "text": "One two three four five six seven eight words",
                    },
                    {
                        "start": 1.0,
                        "end": 2.0,
                        "label": "Low Contrast Follow",
                        "color": "#1E2638",
                        "text": "Short copy",
                    },
                    {
                        "start": 2.0,
                        "end": 3.0,
                        "label": "Bright CTA",
                        "color": "#F5D042",
                        "text": "Tap now",
                    },
                ],
            }
            out_mp4 = tdp / "rough_cut.mp4"
            res = build_animatic(recipe, out_mp4)
            self.assertTrue(out_mp4.is_file())
            edl = Path(res["edl_csv"])
            self.assertEqual(edl.name, "rough_cut.edl.csv")
            self.assertTrue(edl.is_file())
            self.assertEqual(res["shot_count"], 3)
            self.assertAlmostEqual(res["duration_sec"], 3.0, places=2)
            # >3 wps warning on shot 1 (8 words / 1.0s)
            self.assertEqual(len(res["reading_pace_warnings"]), 1)
            self.assertIn("Fast Hook", res["reading_pace_warnings"][0])
            # Low luma contrast warning between shot 1 (#1A2233) and shot 2 (#1E2638)
            self.assertEqual(len(res["contrast_warnings"]), 1)

            # Check EDL CSV rows
            with edl.open(encoding="utf-8") as fh:
                rows = list(csv.DictReader(fh))
            self.assertEqual(len(rows), 3)
            self.assertEqual(rows[0]["label"], "Fast Hook")

            # Verify video_track_timescale=90000 and audio track via ffprobe
            probe = subprocess.run(
                [
                    "ffprobe",
                    "-v",
                    "error",
                    "-show_entries",
                    "stream=codec_type,time_base",
                    "-of",
                    "json",
                    str(out_mp4),
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            streams = json.loads(probe.stdout)["streams"]
            v_stream = next(s for s in streams if s["codec_type"] == "video")
            a_stream = next((s for s in streams if s["codec_type"] == "audio"), None)
            self.assertEqual(v_stream["time_base"], "1/90000")
            self.assertIsNotNone(a_stream)

    def test_cli_eval_video_window_and_animatic(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            ref_mp4 = _make_solid_mp4(tdp / "ref.mp4", color_hex="0x225588", duration=1.0)
            made_mp4 = _make_solid_mp4(tdp / "made.mp4", color_hex="0x225588", duration=1.0)
            pairs_jpg = tdp / "cmp_pairs.jpg"

            # eval-video --dry-run --json
            p_dry = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "motion_studio.cli",
                    "eval-video",
                    str(made_mp4),
                    "--reference",
                    str(ref_mp4),
                    "--finish",
                    "--pairs-out",
                    str(pairs_jpg),
                    "--dry-run",
                    "--json",
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            dry_data = json.loads(p_dry.stdout)
            self.assertTrue(dry_data["dry_run"])
            self.assertTrue(dry_data["include_finish"])
            self.assertFalse(pairs_jpg.exists())

            # eval-video --finish --pairs-out --json
            p_ev = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "motion_studio.cli",
                    "eval-video",
                    str(made_mp4),
                    "--reference",
                    str(ref_mp4),
                    "--finish",
                    "--pairs-out",
                    str(pairs_jpg),
                    "--json",
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            ev_data = json.loads(p_ev.stdout)
            self.assertEqual(ev_data["status"], "PASS")
            self.assertIn("finish", ev_data)
            self.assertIn("finish_comparison", ev_data)
            self.assertEqual(ev_data["finish_comparison"]["gaps"], [])
            self.assertTrue(pairs_jpg.is_file())

            # Also verify evaluate_video API directly
            direct = evaluate_video(made_mp4, reference_path=ref_mp4, include_finish=True)
            self.assertEqual(direct["status"], "PASS")
            self.assertIn("finish", direct)

            # window CLI: dry-run, >3s rejection, and live run with --beats
            cut_mp4 = _make_cut_mp4(tdp / "cli_cut.mp4", cut_sec=1.0, total_sec=2.0)
            beats_json = tdp / "beats.json"
            beats_json.write_text(json.dumps({"beats": [1.0]}), encoding="utf-8")
            win_out = tdp / "cli_win"

            p_wdry = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "motion_studio.cli",
                    "window",
                    str(cut_mp4),
                    "0.5",
                    "1.5",
                    "-o",
                    str(win_out),
                    "--beats",
                    str(beats_json),
                    "--dry-run",
                    "--json",
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertTrue(json.loads(p_wdry.stdout)["dry_run"])
            self.assertFalse(win_out.exists())

            p_wbad = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "motion_studio.cli",
                    "window",
                    str(cut_mp4),
                    "0.0",
                    "4.0",
                    "-o",
                    str(win_out),
                    "--json",
                ],
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(p_wbad.returncode, 0)

            p_wrun = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "motion_studio.cli",
                    "window",
                    str(cut_mp4),
                    "0.5",
                    "1.5",
                    "-o",
                    str(win_out),
                    "--beats",
                    str(beats_json),
                    "--json",
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            w_data = json.loads(p_wrun.stdout)
            self.assertFalse(w_data["dry_run"])
            self.assertGreater(w_data["motion_at_beats"], 2.0)
            self.assertTrue((win_out / "window_sheet.jpg").is_file())
            self.assertTrue((win_out / "window.json").is_file())

            # animatic CLI: dry-run and live run
            recipe_json = tdp / "recipe.json"
            recipe_json.write_text(
                json.dumps(
                    {
                        "fps": 24,
                        "width": 320,
                        "height": 480,
                        "beats": [0.0, 0.5, 1.0],
                        "shots": [
                            {"start": 0.0, "end": 0.8, "label": "S1", "color": "#101820", "text": "a b c d e f"},
                            {"start": 0.8, "end": 1.6, "label": "S2", "color": "#EAECEF", "text": "clean"},
                        ],
                    }
                ),
                encoding="utf-8",
            )
            ani_out = tdp / "cli_animatic.mp4"

            p_adry = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "motion_studio.cli",
                    "animatic",
                    str(recipe_json),
                    "-o",
                    str(ani_out),
                    "--dry-run",
                    "--json",
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            adry_data = json.loads(p_adry.stdout)
            self.assertTrue(adry_data["dry_run"])
            self.assertEqual(len(adry_data["reading_pace_warnings"]), 1)
            self.assertFalse(ani_out.exists())

            p_arun = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "motion_studio.cli",
                    "animatic",
                    str(recipe_json),
                    "-o",
                    str(ani_out),
                    "--json",
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            arun_data = json.loads(p_arun.stdout)
            self.assertFalse(arun_data["dry_run"])
            self.assertTrue(ani_out.is_file())
            self.assertTrue(Path(arun_data["edl_csv"]).is_file())

    def test_exporter_v3_six_skills_and_stale_cleanup(self) -> None:
        self.assertEqual(
            SKILL_NAMES,
            ("motion-director", "motion-analyze", "motion-craft", "motion-kine", "motion-remotion", "motion-3d"),
        )
        # Dry run on real repo (no files modified)
        dry_res = export_gemini_web(dry_run=True)
        self.assertEqual(dry_res["knowledge_file_count"], 6)
        self.assertEqual(dry_res["skill_count"], 6)

        # Live export in an isolated temp repo root to verify stale filename cleanup
        with tempfile.TemporaryDirectory() as td:
            fake_root = Path(td)
            (fake_root / "library").mkdir(parents=True)
            (fake_root / "packages").mkdir(parents=True)
            for sname in SKILL_NAMES:
                sdir = fake_root / "skills" / sname
                sdir.mkdir(parents=True)
                (sdir / "SKILL.md").write_text(f"# {sname}\n", encoding="utf-8")

            gk_dir = fake_root / "integrations" / "gemini-web" / "gem-knowledge"
            gk_dir.mkdir(parents=True)
            stale = gk_dir / "01-director-and-craft.md"
            stale.write_text("stale content", encoding="utf-8")

            res = export_gemini_web(repo_root=fake_root, dry_run=False)
            self.assertEqual(res["knowledge_file_count"], 6)
            self.assertFalse(stale.exists())
            emitted = sorted(p.name for p in gk_dir.glob("*.md"))
            self.assertEqual(
                emitted,
                [
                    "01-director-and-analyze.md",
                    "02-craft.md",
                    "03-kine-engine.md",
                    "04-remotion-router.md",
                    "05-3d-studio.md",
                    "06-universal-library-index.md",
                ],
            )
            prompt_txt = (fake_root / "integrations" / "gemini-web" / "INSTALL_VIA_PROMPT.md").read_text(encoding="utf-8")
            self.assertIn("v3.0", prompt_txt)
            self.assertIn("6 self-contained skills", prompt_txt)
            self.assertIn("motion-analyze", prompt_txt)
            self.assertIn("motion-3d", prompt_txt)


if __name__ == "__main__":
    unittest.main()
