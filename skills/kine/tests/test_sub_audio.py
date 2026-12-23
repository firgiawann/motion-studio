"""Comprehensive unit tests for KINE-SSA v4.0 Audio DSP (`kine/audio.py`)."""

from __future__ import annotations

import math
import tempfile
import unittest
from pathlib import Path

import numpy as np

from kine.audio import (
    FEATURE_HZ,
    SAMPLE_RATE,
    SAMPLES_PER_TICK,
    TICK_HZ,
    AudioFeatureTrack,
    HPSSResult,
    WordCue,
    _imdct_inverse,
    _mdct_forward,
    _mdct_window,
    analyze_audio_48k,
    apply_sidechain_ducking,
    audit_audio_sync_drift,
    build_audio_feature_track,
    compute_viseme_tracks,
    extract_beat_grid,
    generate_synthetic_beat_wav,
    hpss_stft,
    load_wav_48k,
    load_wav_mono_48k,
    mdct_seam_bridge,
    resolve_word_cue,
    wsola_time_stretch,
    zdf_svf_filter,
)


def _make_click_track(duration_sec: float, bpm: float = 120.0, sr: int = SAMPLE_RATE) -> tuple[np.ndarray, list[float]]:
    """Synthesize a crisp broadband click track at exact beat timestamps."""
    n = int(round(duration_sec * sr))
    pcm = np.zeros(n, dtype=np.float64)
    period = 60.0 / float(bpm)
    rng = np.random.default_rng(42)
    true_beats: list[float] = []
    k = 0
    while True:
        t0 = k * period
        if t0 >= duration_sec - 0.05:
            break
        true_beats.append(t0)
        i0 = int(round(t0 * sr))
        click_len = min(int(0.015 * sr), n - i0)
        if click_len > 0:
            tc = np.arange(click_len, dtype=np.float64) / float(sr)
            env = np.exp(-tc / 0.0025)
            burst = (0.65 * np.sin(2.0 * math.pi * 1200.0 * tc) + 0.35 * rng.standard_normal(click_len)) * env
            pcm[i0 : i0 + click_len] += 0.9 * burst
        k += 1
    return np.clip(pcm, -0.98, 0.98).astype(np.float32), true_beats


class TestKineAudioV4(unittest.TestCase):
    def test_preserved_public_symbols_and_wav_roundtrip(self) -> None:
        self.assertEqual(SAMPLE_RATE, 48000)
        self.assertEqual(FEATURE_HZ, 240)
        self.assertEqual(TICK_HZ, 240)
        self.assertEqual(SAMPLES_PER_TICK, 200)
        self.assertIs(analyze_audio_48k, build_audio_feature_track)
        self.assertIs(load_wav_48k, load_wav_mono_48k)

        with tempfile.TemporaryDirectory() as td:
            wav_path = Path(td) / "beat.wav"
            pcm = generate_synthetic_beat_wav(wav_path, duration_sec=2.0, bpm=120.0)
            self.assertTrue(wav_path.exists())
            loaded = load_wav_48k(wav_path)
            self.assertEqual(len(loaded), len(pcm))
            self.assertLess(float(np.max(np.abs(loaded - pcm))), 1e-3)

        issues = audit_audio_sync_drift(
            {"s1": 0.0, "s2": 1.0},
            {"s1": 0.0, "s2": 2.0},
            {"s2": "bind.global"},
            fps=60,
        )
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0]["code"], "ERR_GLOBAL_AUDIO_DRIFT")

    def test_real_stft_hpss_separation_and_pad_rejection(self) -> None:
        dur = 2.0
        n = int(dur * SAMPLE_RATE)
        t = np.arange(n, dtype=np.float64) / float(SAMPLE_RATE)

        # Pure harmonic chord + sibilant sine -> percussive energy must be near zero
        pad = (0.35 * np.sin(2.0 * math.pi * 220.0 * t) + 0.25 * np.sin(2.0 * math.pi * 6500.0 * t)).astype(np.float32)
        res_pad = hpss_stft(pad)
        self.assertIsInstance(res_pad, HPSSResult)
        self.assertLess(res_pad.phr, 0.01)
        track_pad = build_audio_feature_track(pad)
        self.assertEqual(len(track_pad.onset_times), 0)
        self.assertEqual(len(track_pad.beats), 0)

        # Pure percussive click track -> high percussive ratio (> 0.70)
        clicks, _ = _make_click_track(dur, bpm=120.0)
        res_clicks = hpss_stft(clicks)
        self.assertGreater(res_clicks.phr, 0.70)

        # Mixed harmonic 440Hz tone + sharp percussive clicks
        mixed = np.clip(0.3 * np.sin(2.0 * math.pi * 440.0 * t) + 0.7 * clicks, -0.99, 0.99).astype(np.float32)
        res_mix = hpss_stft(mixed)
        self.assertEqual(len(res_mix.harmonic_pcm), n)
        self.assertEqual(len(res_mix.percussive_pcm), n)
        self.assertGreater(res_mix.phr, 10.0 * res_pad.phr)
        # Harmonic stem retains strong 440Hz energy while percussive stem rejects it
        spec_h = np.abs(np.fft.rfft(res_mix.harmonic_pcm))
        spec_p = np.abs(np.fft.rfft(res_mix.percussive_pcm))
        freqs = np.fft.rfftfreq(n, 1.0 / SAMPLE_RATE)
        bin_440 = int(np.argmin(np.abs(freqs - 440.0)))
        self.assertGreater(float(spec_h[bin_440]), 10.0 * float(spec_p[bin_440]))

    def test_dp_beat_tracking_120bpm_click_track_accuracy(self) -> None:
        # 6 seconds at 120 BPM -> beats at 0.0, 0.5, 1.0, ..., 5.5 s
        clicks, true_beats = _make_click_track(duration_sec=6.0, bpm=120.0)
        detected = extract_beat_grid(clicks, sr=SAMPLE_RATE)
        self.assertGreaterEqual(len(detected), len(true_beats) - 2)

        # Compare interior beats (exclude t=0.0 edge where half-window starts) to ground truth
        interior_true = [bt for bt in true_beats if 0.4 <= bt <= 5.1]
        errors_ms = []
        for bt in interior_true:
            nearest_err = min(abs(d - bt) for d in detected) * 1000.0
            errors_ms.append(nearest_err)
        max_err_ms = max(errors_ms)
        self.assertLessEqual(max_err_ms, 20.0, f"Beat tracking error {max_err_ms:.2f} ms exceeded 20 ms")

        # Also verify AudioFeatureTrack.beats is populated by analyze_audio_48k
        track = analyze_audio_48k(clicks)
        self.assertIsInstance(track, AudioFeatureTrack)
        self.assertEqual(track.beats, detected)
        self.assertGreaterEqual(len(track.beats), 8)

    def test_zdf_svf_filter_modes_and_modulated_equivalence(self) -> None:
        n = SAMPLE_RATE  # 1.0 s
        t = np.arange(n, dtype=np.float64) / float(SAMPLE_RATE)
        sig_lo = np.sin(2.0 * math.pi * 100.0 * t).astype(np.float32)
        sig_mid = np.sin(2.0 * math.pi * 1000.0 * t).astype(np.float32)
        sig_hi = np.sin(2.0 * math.pi * 8000.0 * t).astype(np.float32)

        # Skip initial transient (first 0.1 s) when measuring steady-state RMS
        s0 = int(0.1 * SAMPLE_RATE)

        def rms_db(x: np.ndarray, ref: np.ndarray) -> float:
            r_x = float(np.sqrt(np.mean(x[s0:].astype(np.float64) ** 2)))
            r_ref = float(np.sqrt(np.mean(ref[s0:].astype(np.float64) ** 2)))
            return 20.0 * math.log10(max(r_x, 1e-12) / max(r_ref, 1e-12))

        # Lowpass at 500 Hz: passes 100 Hz (~0 dB), strongly attenuates 8000 Hz (< -35 dB)
        lp_lo = zdf_svf_filter(sig_lo, mode="lowpass", cutoff_hz=500.0, q=0.70710678)
        lp_hi = zdf_svf_filter(sig_hi, mode="lowpass", cutoff_hz=500.0, q=0.70710678)
        self.assertGreater(rms_db(lp_lo, sig_lo), -0.5)
        self.assertLess(rms_db(lp_hi, sig_hi), -35.0)

        # Highpass at 2000 Hz: attenuates 100 Hz (< -40 dB), passes 8000 Hz (~0 dB)
        hp_lo = zdf_svf_filter(sig_lo, mode="highpass", cutoff_hz=2000.0, q=0.70710678)
        hp_hi = zdf_svf_filter(sig_hi, mode="highpass", cutoff_hz=2000.0, q=0.70710678)
        self.assertLess(rms_db(hp_lo, sig_lo), -40.0)
        self.assertGreater(rms_db(hp_hi, sig_hi), -0.5)

        # Bandpass at 1000 Hz: ~0 dB at 1000 Hz, strongly attenuated at 100 Hz & 8000 Hz
        bp_mid = zdf_svf_filter(sig_mid, mode="bandpass", cutoff_hz=1000.0, q=2.0)
        bp_lo = zdf_svf_filter(sig_lo, mode="bandpass", cutoff_hz=1000.0, q=2.0)
        bp_hi = zdf_svf_filter(sig_hi, mode="bandpass", cutoff_hz=1000.0, q=2.0)
        self.assertAlmostEqual(rms_db(bp_mid, sig_mid), 0.0, delta=0.25)
        self.assertLess(rms_db(bp_lo, sig_lo), -20.0)
        self.assertLess(rms_db(bp_hi, sig_hi), -20.0)

        # Peaking EQ: +6 dB at 1000 Hz, ~0 dB at 100 Hz
        pk_mid = zdf_svf_filter(sig_mid, mode="peaking", cutoff_hz=1000.0, q=2.0, gain_db=6.0)
        pk_lo = zdf_svf_filter(sig_lo, mode="peaking", cutoff_hz=1000.0, q=2.0, gain_db=6.0)
        self.assertAlmostEqual(rms_db(pk_mid, sig_mid), 6.0, delta=0.2)
        self.assertAlmostEqual(rms_db(pk_lo, sig_lo), 0.0, delta=0.25)

        # Static vs per-sample modulated ZDF-SVF must match to float32 precision
        short = sig_mid[:4096]
        fc_const = np.full(len(short), 1000.0, dtype=np.float64)
        for mode in ("lowpass", "highpass", "bandpass", "peaking"):
            y_stat = zdf_svf_filter(short, mode=mode, cutoff_hz=1000.0, q=1.5, gain_db=4.0)
            y_mod = zdf_svf_filter(short, mode=mode, cutoff_hz=fc_const, q=1.5, gain_db=4.0)
            self.assertLess(float(np.max(np.abs(y_stat - y_mod))), 1e-5, f"Mismatch in {mode}")

        # 2D planar stereo support
        stereo = np.stack([sig_lo[:2048], sig_hi[:2048]], axis=0)
        out_st = zdf_svf_filter(stereo, mode="lowpass", cutoff_hz=500.0)
        self.assertEqual(out_st.shape, stereo.shape)
        self.assertEqual(out_st.dtype, np.float32)

    def test_lookahead_sidechain_ducking(self) -> None:
        dur = 2.0
        n = int(dur * SAMPLE_RATE)
        t = np.arange(n, dtype=np.float64) / float(SAMPLE_RATE)

        # Constant background music bed (-6 dBFS sine)
        bgm = (0.5 * np.sin(2.0 * math.pi * 220.0 * t)).astype(np.float32)

        # Voiceover key active from 0.6s to 1.4s at -6 dBFS (peak = 0.5 -> ~ -6 dB)
        vo = np.zeros(n, dtype=np.float32)
        i_start = int(0.6 * SAMPLE_RATE)
        i_end = int(1.4 * SAMPLE_RATE)
        vo[i_start:i_end] = (0.5 * np.sin(2.0 * math.pi * 440.0 * t[i_start:i_end])).astype(np.float32)

        ducked, gain_db = apply_sidechain_ducking(
            bgm,
            vo,
            sr=SAMPLE_RATE,
            threshold_db=-24.0,
            ratio=4.0,
            attack_ms=5.0,
            release_ms=120.0,
            lookahead_ms=10.0,
            return_gain_db=True,
        )
        self.assertEqual(ducked.shape, bgm.shape)
        self.assertEqual(ducked.dtype, np.float32)

        # Region well before VO (0.1s..0.4s): no ducking (~0 dB)
        pre_s, pre_e = int(0.1 * SAMPLE_RATE), int(0.4 * SAMPLE_RATE)
        self.assertAlmostEqual(float(np.min(gain_db[pre_s:pre_e])), 0.0, delta=0.05)

        # Region inside steady VO (0.8s..1.2s): expected ~ (-6 - (-24)) * (1 - 1/4) = 13.5 dB reduction
        mid_s, mid_e = int(0.8 * SAMPLE_RATE), int(1.2 * SAMPLE_RATE)
        rms_orig = float(np.sqrt(np.mean(bgm[mid_s:mid_e].astype(np.float64) ** 2)))
        rms_duck = float(np.sqrt(np.mean(ducked[mid_s:mid_e].astype(np.float64) ** 2)))
        reduction_db = 20.0 * math.log10(rms_orig / max(rms_duck, 1e-12))
        self.assertGreater(reduction_db, 10.0)
        self.assertLess(reduction_db, 16.0)

        # Lookahead check: 5 ms BEFORE VO starts (i_start - 240 samples), ducking must already be engaged
        pre_transient_idx = i_start - int(0.005 * SAMPLE_RATE)
        self.assertLess(float(gain_db[pre_transient_idx]), -1.0)

    def test_cohen_massaro_viseme_tracks_smoothness_and_normalization(self) -> None:
        cues = [
            WordCue(word="hello", start=0.20, end=0.55, phonemes=("HH", "EH", "L", "OW")),
            WordCue(word="world", start=0.70, end=1.10),
        ]
        resolved = resolve_word_cue(cues, "hello")
        self.assertAlmostEqual(resolved.start, 0.20)

        tracks = compute_viseme_tracks(cues, duration_sec=1.5, hz=FEATURE_HZ, c=2.0)
        n_ticks = int(round(1.5 * FEATURE_HZ))
        self.assertIn("REST", tracks)
        self.assertIn("OH", tracks)
        self.assertIn("EE", tracks)

        # 1. Strict normalization: sum across all visemes == 1.0 at every tick, all values in [0, 1]
        total = np.zeros(n_ticks, dtype=np.float64)
        for name, curve in tracks.items():
            self.assertEqual(len(curve), n_ticks, f"Wrong length for viseme {name}")
            self.assertTrue(np.all(np.isfinite(curve)))
            self.assertGreaterEqual(float(np.min(curve)), 0.0)
            self.assertLessEqual(float(np.max(curve)), 1.0)
            total += curve.astype(np.float64)
        self.assertLess(float(np.max(np.abs(total - 1.0))), 1e-5)

        # 2. C^1 smoothness: second finite difference (change in derivative per tick) must be small
        for name, curve in tracks.items():
            d1 = np.diff(curve.astype(np.float64))
            d2 = np.diff(d1)
            self.assertLess(float(np.max(np.abs(d2))), 0.05, f"Non-smooth cusp detected in {name}")

        # 3. REST dominates in silence (t=1.4s), while speech visemes dominate during "hello" (t=0.35s)
        t_sil = int(1.4 * FEATURE_HZ)
        t_speech = int(0.35 * FEATURE_HZ)
        self.assertGreater(float(tracks["REST"][t_sil]), 0.90)
        self.assertLess(float(tracks["REST"][t_speech]), 0.25)

    def test_wsola_time_stretch_length_ratio_and_pitch_preservation(self) -> None:
        dur = 0.5
        n = int(dur * SAMPLE_RATE)
        t = np.arange(n, dtype=np.float64) / float(SAMPLE_RATE)
        f0 = 220.0
        tone = (0.7 * np.sin(2.0 * math.pi * f0 * t)).astype(np.float32)

        for factor in (1.5, 0.75):
            stretched = wsola_time_stretch(tone, stretch_factor=factor, sr=SAMPLE_RATE)
            expected_len = int(round(n * factor))
            self.assertEqual(len(stretched), expected_len)
            self.assertEqual(stretched.dtype, np.float32)
            self.assertTrue(np.all(np.isfinite(stretched)))

            # Verify dominant frequency stays at ~220 Hz (pitch preserved)
            win = np.hanning(len(stretched))
            spec = np.abs(np.fft.rfft(stretched.astype(np.float64) * win))
            freqs = np.fft.rfftfreq(len(stretched), 1.0 / SAMPLE_RATE)
            peak_hz = float(freqs[int(np.argmax(spec))])
            self.assertAlmostEqual(peak_hz, f0, delta=8.0)

    def test_mdct_tdac_and_seam_bridge_continuity(self) -> None:
        # 1. Verify exact orthogonal MDCT/IMDCT TDAC reconstruction on a smooth signal
        m = 512
        two_m = 2 * m
        win = _mdct_window(two_m)
        t_tdac = np.arange(3 * m, dtype=np.float64) / float(SAMPLE_RATE)
        sig = np.sin(2.0 * math.pi * 440.0 * t_tdac) + 0.3 * np.cos(2.0 * math.pi * 1100.0 * t_tdac)
        f0 = _imdct_inverse(_mdct_forward(sig[0:two_m], win), win)
        f1 = _imdct_inverse(_mdct_forward(sig[m : m + two_m], win), win)
        reconstructed_mid = f0[m:two_m] + f1[0:m]
        self.assertLess(float(np.max(np.abs(reconstructed_mid - sig[m:two_m]))), 1e-12)

        # 2. Splice two 180-degree phase-inverted 440Hz sine waves:
        #    Raw concat has a massive jump, MDCT seam bridge must have zero click/discontinuity
        n = 8192
        t = np.arange(n, dtype=np.float64) / float(SAMPLE_RATE)
        buf_a = (0.8 * np.cos(2.0 * math.pi * 440.0 * t)).astype(np.float32)
        buf_b = (-0.8 * np.cos(2.0 * math.pi * 440.0 * t)).astype(np.float32)

        raw_jump = abs(float(buf_b[0]) - float(buf_a[-1]))
        self.assertGreater(raw_jump, 0.5)

        frame_size = 2048
        bridged = mdct_seam_bridge(buf_a, buf_b, frame_size=frame_size)
        self.assertEqual(len(bridged), len(buf_a) + len(buf_b) - frame_size // 2)
        self.assertEqual(bridged.dtype, np.float32)
        self.assertTrue(np.all(np.isfinite(bridged)))

        # Max sample-to-sample derivative across the entire bridged buffer stays near
        # the natural 440 Hz sine step (no discontinuity/click at splice)
        natural_max_step = float(np.max(np.abs(np.diff(buf_a.astype(np.float64)))))
        bridged_max_step = float(np.max(np.abs(np.diff(bridged.astype(np.float64)))))
        self.assertLess(bridged_max_step, natural_max_step * 1.25)

        # Stereo 2D planar bridge
        st_a = np.stack([buf_a, buf_a * 0.5], axis=0)
        st_b = np.stack([buf_b, buf_b * 0.5], axis=0)
        st_bridged = mdct_seam_bridge(st_a, st_b, frame_size=frame_size)
        self.assertEqual(st_bridged.shape, (2, len(bridged)))


if __name__ == "__main__":
    unittest.main()
