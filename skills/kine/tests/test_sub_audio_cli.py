"""Tests for Declarative Audio-CLI Pipeline (`build_audio_from_program`, `parse_kine_with_audio`, and `kine.cli`)."""

from __future__ import annotations

import json
import math
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

from kine.audio import SAMPLE_RATE, WordCue, generate_synthetic_beat_wav, write_wav_48k
from kine.dsl import parse_kine
from kine.io_pipeline import build_audio_from_program, parse_kine_with_audio


DECLARATIVE_AUDIO_SCRIPT = """\
!canvas 320x180@24 dur=2.0s bg=#0B1120 profile=kinetic
~snap_k bezier(0.10,0.96,0.16,1.0)

#bgm audio.src src="synthetic:120bpm"
#bus audio.bus bgm=#bgm eq_cutoff=4000

!scene s01 dur=2.0s at=0.0s
#bg1 rect z=-1 pos=(0,0) box=(280,140) r=12 fill=#111827
#title text z=2 pos=(0,0) box=(240,60) size=32 font="sans-bold" txt="BEAT SYNC" fill=#F8FAFC
> #title pos.y [@bgm.beat[1]..@bgm.beat[1]+0.4s] -40 -> 0 ~snap_k role=kinetic
"""

NO_AUDIO_SCRIPT = """\
!canvas 320x180@24 dur=1.0s bg=#0B1120
!scene s01 dur=1.0s at=0.0s
#box rect z=1 pos=(0,0) box=(120,80) fill=#38BDF8
"""


def _ffprobe_streams(path: Path) -> list[dict]:
    res = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "stream=codec_type,codec_name,sample_rate,channels",
            "-of",
            "json",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(res.stdout).get("streams", [])


class TestDeclarativeAudioPipelineAndCLI(unittest.TestCase):
    def test_build_audio_from_program_empty_when_no_audio_src(self) -> None:
        prog = parse_kine(NO_AUDIO_SCRIPT)
        audio_pcm, audio_track, beat_tracks, word_tracks = build_audio_from_program(prog)
        self.assertIsNone(audio_pcm)
        self.assertIsNone(audio_track)
        self.assertEqual(beat_tracks, {})
        self.assertEqual(word_tracks, {})

        prog2, pcm2, track2 = parse_kine_with_audio(NO_AUDIO_SCRIPT)
        self.assertIsNone(pcm2)
        self.assertIsNone(track2)
        self.assertIn("box", prog2.entities)

    def test_parse_kine_with_audio_synthetic_120bpm_and_beat_cue(self) -> None:
        prog, audio_pcm, audio_track = parse_kine_with_audio(DECLARATIVE_AUDIO_SCRIPT)

        self.assertIsNotNone(audio_pcm)
        self.assertIsNotNone(audio_track)
        assert audio_pcm is not None
        assert audio_track is not None

        # Verify 48kHz float32 PCM buffer matches 2.0s duration
        self.assertEqual(audio_pcm.dtype, np.float32)
        self.assertEqual(audio_pcm.ndim, 1)
        self.assertGreater(len(audio_pcm), 0)
        self.assertEqual(len(audio_pcm), int(round(2.0 * SAMPLE_RATE)))
        self.assertLessEqual(float(np.max(np.abs(audio_pcm))), 0.99)

        # Verify AudioFeatureTrack.beats is populated
        self.assertGreater(len(audio_track.beats), 0)

        # Verify @bgm.beat[1] resolved to ~0.5s (within 0.05s) on the motion track
        self.assertEqual(len(prog.tracks), 1)
        tr = prog.tracks[0]
        self.assertEqual(tr.target_id, "title")
        self.assertAlmostEqual(tr.t0, 0.5, delta=0.05)
        self.assertAlmostEqual(tr.t1, tr.t0 + 0.4, delta=1e-4)

    def test_parse_kine_with_audio_wav_vo_words_and_ducking_bus(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            bgm_wav = td_p / "bgm.wav"
            vo_wav = td_p / "vo.wav"
            words_json = td_p / "vo_words.json"

            generate_synthetic_beat_wav(bgm_wav, duration_sec=2.0, bpm=120.0, sr=SAMPLE_RATE)
            t = np.arange(int(2.0 * SAMPLE_RATE), dtype=np.float64) / float(SAMPLE_RATE)
            vo = np.zeros_like(t, dtype=np.float32)
            i0, i1 = int(0.4 * SAMPLE_RATE), int(1.0 * SAMPLE_RATE)
            vo[i0:i1] = (0.5 * np.sin(2.0 * math.pi * 440.0 * t[i0:i1])).astype(np.float32)
            write_wav_48k(vo_wav, vo, sr=SAMPLE_RATE)

            words_json.write_text(
                json.dumps(
                    [
                        {"word": "launch", "start": 0.42, "end": 0.95},
                        {"word": "now", "start": 1.10, "end": 1.45},
                    ]
                ),
                encoding="utf-8",
            )

            script = """\
!canvas 320x180@24 dur=2.0s bg=#0B1120
#bgm audio.src src="bgm.wav"
#vo  audio.src src="vo.wav" words="vo_words.json"
#bus audio.bus bgm=#bgm vo=#vo eq_cutoff=3500 duck_threshold_db=-24 duck_ratio=6
@w_start @vo.word("launch").start
@w_end   @vo.word("launch").end
!scene s01 dur=2.0s at=0.0s
#caption text pos=(0,0) box=(240,60) txt="LAUNCH" fill=#F8FAFC
> #caption opacity [@w_start..@w_end] 0 -> 1 ~snap
"""
            prog, audio_pcm, audio_track = parse_kine_with_audio(script, base_dir=td_p)
            self.assertIsNotNone(audio_pcm)
            self.assertIsNotNone(audio_track)
            assert audio_pcm is not None
            self.assertEqual(audio_pcm.dtype, np.float32)
            self.assertEqual(len(audio_pcm), int(round(2.0 * SAMPLE_RATE)))
            self.assertLessEqual(float(np.max(np.abs(audio_pcm))), 0.99)

            # Word cues resolved automatically
            self.assertAlmostEqual(prog.cues["w_start"], 0.42, places=4)
            self.assertAlmostEqual(prog.cues["w_end"], 0.95, places=4)
            self.assertAlmostEqual(prog.tracks[0].t0, 0.42, places=4)
            self.assertAlmostEqual(prog.tracks[0].t1, 0.95, places=4)

            # Direct build_audio_from_program returns List[WordCue]
            _pcm, _tr, beat_tracks, word_tracks = build_audio_from_program(prog, base_dir=td_p)
            self.assertIn("bgm", beat_tracks)
            self.assertIn("vo", word_tracks)
            self.assertTrue(all(isinstance(c, WordCue) for c in word_tracks["vo"]))
            self.assertEqual(word_tracks["vo"][0].word, "launch")

    def test_cli_render_and_verify_declarative_audio_produces_mp4_with_audio_stream(self) -> None:
        repo_root = Path(__file__).resolve().parent.parent
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            script_path = td_p / "declarative_audio.kine"
            out_mp4 = td_p / "declarative_audio.mp4"
            cas_dir = td_p / "cas"
            script_path.write_text(DECLARATIVE_AUDIO_SCRIPT, encoding="utf-8")

            # 1. End-to-end CLI verify
            ver_res = subprocess.run(
                [sys.executable, "-m", "kine.cli", "verify", str(script_path)],
                cwd=str(repo_root),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(
                ver_res.returncode,
                0,
                f"kine.cli verify failed:\nSTDOUT:\n{ver_res.stdout}\nSTDERR:\n{ver_res.stderr}",
            )
            manifest = json.loads(ver_res.stdout)
            self.assertIn("verify", manifest)

            # 2. End-to-end CLI render (without --demo-beat; audio comes purely from declarative #bgm/#bus!)
            ren_res = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "kine.cli",
                    "render",
                    str(script_path),
                    "-o",
                    str(out_mp4),
                    "--cache-dir",
                    str(cas_dir),
                    "--scale",
                    "1.0",
                ],
                cwd=str(repo_root),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(
                ren_res.returncode,
                0,
                f"kine.cli render failed:\nSTDOUT:\n{ren_res.stdout}\nSTDERR:\n{ren_res.stderr}",
            )
            self.assertTrue(out_mp4.exists() and out_mp4.stat().st_size > 2000)

            streams = _ffprobe_streams(out_mp4)
            v_streams = [s for s in streams if s.get("codec_type") == "video"]
            a_streams = [s for s in streams if s.get("codec_type") == "audio"]
            self.assertEqual(len(v_streams), 1, f"Expected 1 video stream, got {streams}")
            self.assertEqual(len(a_streams), 1, f"Expected 1 audio stream, got {streams}")
            self.assertEqual(v_streams[0]["codec_name"], "h264")
            self.assertEqual(a_streams[0]["codec_name"], "aac")
            self.assertEqual(int(a_streams[0]["sample_rate"]), SAMPLE_RATE)


if __name__ == "__main__":
    unittest.main()
