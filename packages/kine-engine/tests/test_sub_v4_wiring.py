"""Unit tests for KINE-SSA v4 Audio DSP Master Chain, MDCT Seam Bridging, and Alpha Video Export."""

from __future__ import annotations

import json
import math
import subprocess
import tempfile
import unittest
from pathlib import Path

import numpy as np

from kine.audio import SAMPLE_RATE, synthesize_demo_beat_pcm
from kine.dag import compile_graph
from kine.dsl import parse_kine
from kine.io_pipeline import (
    AudioMixConfig,
    WordCue,
    _render_frame_rgba8,
    compute_viseme_tracks,
    process_audio_master_chain,
    render_video_cas,
)


MULTI_SCENE_SCRIPT = """\
!canvas 320x180@24 dur=2.0s bg=#0B1120 profile=kinetic
~snap_k bezier(0.10,0.96,0.16,1.0)

!scene s01 dur=1.0s at=0.0s
#bg1 rect z=-1 pos=(0,0) box=(280,140) r=12 fill=#111827
#t1  text z=2  pos=(0,0) box=(240,60) size=32 font="sans-bold" txt="SCENE 1" fill=#F8FAFC
> #t1 pos.y [0.0s..0.4s] -30 -> 0 ~snap_k role=kinetic

!scene s02 dur=1.0s at=1.0s
#bg2 rect z=-1 pos=(0,0) box=(280,140) r=12 fill=#1E293B
#t2  text z=2  pos=(0,0) box=(240,60) size=32 font="sans-bold" txt="SCENE 2" fill=#38BDF8
> #t2 pos.y [1.0s..1.4s] -30 -> 0 ~snap_k role=kinetic

> #s01->#s02 trans.dissolve [0.875s..1.125s]
"""

TRANSPARENT_ALPHA_SCRIPT = """\
!canvas 320x180@24 dur=0.5s bg=#00000000 profile=kinetic

!scene s01 dur=0.5s at=0.0s
#badge rect z=1 pos=(0,0) box=(120,80) r=10 fill=#38BDF8
"""


def _ffprobe_streams(path: Path) -> list[dict]:
    res = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "stream=codec_type,codec_name,pix_fmt:stream_tags=alpha_mode",
            "-of",
            "json",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(res.stdout).get("streams", [])


def _decode_first_rgba_frame(path: Path, width: int, height: int, decoder: str | None = None) -> np.ndarray:
    cmd = ["ffmpeg", "-v", "error"]
    if decoder:
        cmd.extend(["-c:v", decoder])
    cmd.extend(["-i", str(path), "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgba", "-"])
    res = subprocess.run(cmd, capture_output=True, check=True)
    arr = np.frombuffer(res.stdout, dtype=np.uint8)
    return arr.reshape((height, width, 4))


class TestAudioMasterChainAndVisemes(unittest.TestCase):
    def test_zdf_svf_eq_lowpass_attenuates_high_freq(self):
        sr = SAMPLE_RATE
        dur = 0.5
        t = np.arange(int(sr * dur), dtype=np.float64) / float(sr)
        low_tone = 0.4 * np.sin(2.0 * math.pi * 150.0 * t)
        high_tone = 0.4 * np.sin(2.0 * math.pi * 6000.0 * t)
        bgm = (low_tone + high_tone).astype(np.float32)

        filtered = process_audio_master_chain(
            bgm,
            eq_cutoff_hz=400.0,
            eq_q=0.707,
            eq_mode="lowpass",
            sr=sr,
        )
        self.assertEqual(filtered.dtype, np.float32)
        self.assertEqual(len(filtered), len(bgm))

        # Compare high-frequency (6 kHz) vs low-frequency (150 Hz) FFT magnitudes
        spec_in = np.abs(np.fft.rfft(bgm))
        spec_out = np.abs(np.fft.rfft(filtered))
        freqs = np.fft.rfftfreq(len(bgm), d=1.0 / sr)
        idx_lo = int(np.argmin(np.abs(freqs - 150.0)))
        idx_hi = int(np.argmin(np.abs(freqs - 6000.0)))

        lo_ratio = float(spec_out[idx_lo]) / max(1e-6, float(spec_in[idx_lo]))
        hi_ratio = float(spec_out[idx_hi]) / max(1e-6, float(spec_in[idx_hi]))
        self.assertGreater(lo_ratio, 0.75)
        self.assertLess(hi_ratio, 0.05)

    def test_wsola_time_stretch_and_sidechain_ducking_no_clip(self):
        sr = SAMPLE_RATE
        dur = 1.0
        n = int(sr * dur)
        t = np.arange(n, dtype=np.float64) / float(sr)
        bgm = (0.65 * np.sin(2.0 * math.pi * 220.0 * t)).astype(np.float32)

        # Stretch by 1.25x -> ~1.25s output
        stretched = process_audio_master_chain(bgm, stretch_ratio=1.25, sr=sr)
        self.assertAlmostEqual(len(stretched) / float(len(bgm)), 1.25, delta=0.02)

        # Sidechain ducking: loud VO burst in [0.35s, 0.75s]
        vo = np.zeros(n, dtype=np.float32)
        i0, i1 = int(0.35 * sr), int(0.75 * sr)
        vo[i0:i1] = (0.7 * np.sin(2.0 * math.pi * 440.0 * t[i0:i1])).astype(np.float32)

        cfg = AudioMixConfig(
            eq_cutoff_hz=3000.0,
            eq_q=0.707,
            eq_mode="lowpass",
            duck_threshold_db=-24.0,
            duck_ratio=6.0,
            stretch_ratio=1.0,
            sr=sr,
        )
        mixed = process_audio_master_chain(bgm, vo_pcm=vo, config=cfg)
        self.assertEqual(len(mixed), n)
        self.assertLessEqual(float(np.max(np.abs(mixed))), 0.99)

        # Verify peak protection prevents clipping when naive sum > 1.0
        unducked_peak = float(np.max(np.abs(bgm + vo)))
        self.assertGreater(unducked_peak, 1.0)
        self.assertLessEqual(float(np.max(np.abs(mixed))), 0.99)

        # Measure ducking directly with moderate levels (peak < 0.98)
        bgm_quiet = (0.4 * np.sin(2.0 * math.pi * 220.0 * t)).astype(np.float32)
        vo_burst = np.zeros(n, dtype=np.float32)
        vo_burst[i0:i1] = (0.35 * np.sin(2.0 * math.pi * 880.0 * t[i0:i1])).astype(np.float32)
        mixed_q = process_audio_master_chain(
            bgm_quiet,
            vo_pcm=vo_burst,
            duck_threshold_db=-24.0,
            duck_ratio=8.0,
            sr=sr,
        )
        bgm_residual = mixed_q - vo_burst
        rms_before = float(np.sqrt(np.mean(bgm_residual[int(0.05 * sr) : int(0.25 * sr)] ** 2)))
        rms_during = float(np.sqrt(np.mean(bgm_residual[int(0.45 * sr) : int(0.65 * sr)] ** 2)))
        self.assertLess(rms_during, rms_before * 0.65)

    def test_viseme_track_generation_wired(self):
        cues = [
            WordCue(word="hello", start=0.1, end=0.5),
            WordCue(word="world", start=0.6, end=1.0, phonemes=("W", "ER", "L", "D")),
        ]
        tracks = compute_viseme_tracks(cues, duration_sec=1.2)
        self.assertIn("REST", tracks)
        self.assertIn("OO", tracks)
        self.assertIn("OH", tracks)

        # Dominance weights must sum to 1.0 at every tick
        total = np.zeros_like(tracks["REST"], dtype=np.float64)
        for arr in tracks.values():
            total += arr.astype(np.float64)
        self.assertTrue(np.allclose(total, 1.0, atol=1e-5))

        # During silence (t=0.0), REST dominates; during "world" (t=0.7), non-REST dominates
        self.assertGreater(float(tracks["REST"][0]), 0.5)
        self.assertLess(float(tracks["REST"][int(0.7 * 240)]), 0.3)


class TestVideoCasAudioSeamsAndAlphaExport(unittest.TestCase):
    def test_multi_scene_render_video_cas_bridges_audio_seams(self):
        prog = parse_kine(MULTI_SCENE_SCRIPT)
        graph = compile_graph(prog)
        audio_pcm = synthesize_demo_beat_pcm(duration_sec=2.0, bpm=120.0, sr=SAMPLE_RATE)

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            out_mp4 = td_p / "multi_scene_audio.mp4"
            stats = render_video_cas(
                graph,
                out_mp4,
                cache_dir=td_p / "cas",
                scale=1.0,
                audio_pcm=audio_pcm,
            )

            self.assertEqual(stats["segment_count"], 3)
            self.assertGreaterEqual(int(stats["audio_seam_bridges"]), 1)
            self.assertEqual(int(stats["audio_seam_bridges"]), 2)
            self.assertFalse(bool(stats["alpha"]))
            self.assertEqual(stats["codec"], "h264")
            self.assertTrue(out_mp4.exists() and out_mp4.stat().st_size > 2000)

            streams = _ffprobe_streams(out_mp4)
            v_streams = [s for s in streams if s.get("codec_type") == "video"]
            a_streams = [s for s in streams if s.get("codec_type") == "audio"]
            self.assertEqual(len(v_streams), 1)
            self.assertEqual(v_streams[0]["codec_name"], "h264")
            self.assertEqual(v_streams[0]["pix_fmt"], "yuv420p")
            self.assertEqual(len(a_streams), 1)
            self.assertEqual(a_streams[0]["codec_name"], "aac")

    def test_alpha_export_prores_mov_and_vp9_webm(self):
        prog = parse_kine(TRANSPARENT_ALPHA_SCRIPT)
        graph = compile_graph(prog)

        # Direct RGBA8 frame helper check: corner transparent, center opaque
        rgba = _render_frame_rgba8(graph, t=0.1, scale=1.0)
        self.assertEqual(rgba.shape, (180, 320, 4))
        self.assertEqual(rgba.dtype, np.uint8)
        self.assertEqual(int(rgba[2, 2, 3]), 0)
        self.assertEqual(int(rgba[90, 160, 3]), 255)

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            cas_dir = td_p / "cas"

            # 1. ProRes 4444 (.mov) with alpha=True
            out_mov = td_p / "overlay_alpha.mov"
            stats_mov = render_video_cas(
                graph,
                out_mov,
                cache_dir=cas_dir,
                scale=1.0,
                alpha=True,
                codec="prores",
            )
            self.assertTrue(out_mov.exists() and out_mov.stat().st_size > 1000)
            self.assertTrue(bool(stats_mov["alpha"]))
            self.assertEqual(stats_mov["codec"], "prores")

            mov_streams = _ffprobe_streams(out_mov)
            v_mov = [s for s in mov_streams if s.get("codec_type") == "video"][0]
            self.assertEqual(v_mov["codec_name"], "prores")
            self.assertTrue(
                v_mov["pix_fmt"].startswith("yuva444p"),
                f"Expected ProRes alpha pix_fmt (yuva444p*), got {v_mov['pix_fmt']!r}",
            )
            dec_mov = _decode_first_rgba_frame(out_mov, 320, 180)
            self.assertLessEqual(int(dec_mov[2, 2, 3]), 4)
            self.assertGreaterEqual(int(dec_mov[90, 160, 3]), 250)

            # 2. VP9 (.webm) with alpha=True
            out_webm = td_p / "overlay_alpha.webm"
            stats_webm = render_video_cas(
                graph,
                out_webm,
                cache_dir=cas_dir,
                scale=1.0,
                alpha=True,
                codec="vp9",
            )
            self.assertTrue(bool(stats_webm["alpha"]))
            actual_webm = Path(str(stats_webm["output"]))
            self.assertTrue(actual_webm.exists() and actual_webm.stat().st_size > 500)

            webm_streams = _ffprobe_streams(actual_webm)
            v_webm = [s for s in webm_streams if s.get("codec_type") == "video"][0]
            if stats_webm["codec"] == "vp9":
                self.assertEqual(v_webm["codec_name"], "vp9")
                tags_lc = {str(k).lower(): str(v) for k, v in v_webm.get("tags", {}).items()}
                has_alpha_tag = tags_lc.get("alpha_mode") == "1"
                has_alpha_fmt = v_webm.get("pix_fmt") == "yuva420p"
                self.assertTrue(
                    has_alpha_fmt or has_alpha_tag,
                    f"Expected VP9 alpha stream (yuva420p or alpha_mode=1), got {v_webm}",
                )
                dec_webm = _decode_first_rgba_frame(actual_webm, 320, 180, decoder="libvpx-vp9")
                self.assertLessEqual(int(dec_webm[2, 2, 3]), 10)
                self.assertGreaterEqual(int(dec_webm[90, 160, 3]), 245)
            else:
                # Fallback path to ProRes 4444 .mov
                self.assertEqual(v_webm["codec_name"], "prores")
                self.assertTrue(v_webm["pix_fmt"].startswith("yuva444p"))


if __name__ == "__main__":
    unittest.main()
