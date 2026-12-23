"""Deterministic 48kHz Audio DSP & 240Hz Content-Addressed AudioFeatureTrack.

Implements KINE-SSA v4.0 Audio DSP specification (Agent 6 ratified):
- Exact sample-clock alignment: 48,000 Hz / 240 Hz = 200 samples/tick (exact multiple of 24/30/48/60/120 fps).
- Multi-band envelopes (sub 20-140Hz, mid 140-2kHz, air 2k-12kHz).
- Real STFT HPSS (Harmonic-Percussive Source Separation) via scipy.signal.stft + horizontal/vertical
  median filtering (scipy.ndimage.median_filter) with Wiener soft masking.
- Dynamic Programming (Ellis 2007) Beat Tracking (`extract_beat_grid`) populating `AudioFeatureTrack.beats`
  for `@bgm.beat[N]` cue resolution.
- Percussive onset detection gated by Percussive-to-Harmonic Ratio (PHR >= 0.35) & Crest Factor (>= 2.0)
  so voiceover sibilants (/s/, /sh/) and ambient pads never trigger false motion snaps.
- O(1) random-access audio-reactive primitives:
  * Prefix-sum emission integral R[k]
  * 1st & 2nd cumulative force integrals I1[k], I2[k]
- ZDF-SVF EQ (`zdf_svf_filter`): Zero-Delay Feedback State-Variable Filter (lowpass, highpass, bandpass, peaking).
- Lookahead Sidechain Ducking (`apply_sidechain_ducking`): envelope follower with configurable threshold, ratio,
  attack, release, and zero-latency lookahead.
- Word-Timestamp & Cohen-Massaro Lip-Sync Coarticulation (`WordCue`, `compute_viseme_tracks`): smooth C^1
  viseme dominance curves normalized across competing segments.
- WSOLA Elastic Time-Stretch (`wsola_time_stretch`) & 2-Frame MDCT Overlap-Add Audio Seam Bridge
  (`mdct_seam_bridge`) for click-free boundary cross-splicing.
- Explicit bus temporal binding semantics: bind.scene, bind.musical, bind.global.
"""

from __future__ import annotations

import hashlib
import math
import wave
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple, Union

import numpy as np
from scipy.fft import dct, idct
from scipy.ndimage import median_filter
from scipy.signal import butter, correlate, istft, lfilter, sosfiltfilt, stft


SAMPLE_RATE = 48000
FEATURE_HZ = 240
TICK_HZ = FEATURE_HZ
SAMPLES_PER_TICK = SAMPLE_RATE // FEATURE_HZ  # Exact 200 samples/tick


@dataclass
class AudioFeatureTrack:
    """Immutable 240Hz BLAKE2b-hashed audio feature table for O(1) random-access video sync."""

    duration_sec: float
    ticks: int
    sub_env: np.ndarray              # float32 [ticks]
    mid_env: np.ndarray              # float32 [ticks]
    air_env: np.ndarray              # float32 [ticks]
    onset_times: List[float]         # Percussive-gated HPSS onset timestamps (sec)
    onset_strengths: List[float]
    emission_integral_r: np.ndarray  # R[k] for O(1) continuous particle emission
    force_i1: np.ndarray             # I1[k] = integral(sub_env)
    force_i2: np.ndarray             # I2[k] = integral(I1)
    content_hash: str
    phr_mean: float
    crest_factor: float
    beats: List[float] = field(default_factory=list)  # DP-tracked beat timestamps (sec) for @bgm.beat[N]


@dataclass
class HPSSResult:
    """Output of real STFT Harmonic-Percussive Source Separation."""

    freqs: np.ndarray            # float64 [F]
    times: np.ndarray            # float64 [T]
    harmonic_spec: np.ndarray    # complex128 [F, T]
    percussive_spec: np.ndarray  # complex128 [F, T]
    harmonic_pcm: np.ndarray     # float32 [N]
    percussive_pcm: np.ndarray   # float32 [N]
    phr: float                   # Percussive-to-total spectrogram energy ratio


@dataclass(frozen=True)
class WordCue:
    """Word or phoneme cue for `@vo.word("...").start` lip-sync coarticulation."""

    word: str
    start: float
    end: float
    phonemes: Optional[Tuple[str, ...]] = None
    alpha: float = 1.0
    theta: Optional[float] = None


def synthesize_demo_beat_pcm(duration_sec: float, bpm: float = 120.0, sr: int = SAMPLE_RATE) -> np.ndarray:
    """Synthesize a deterministic 48kHz mono kick+sub-bass beat for testing & demos."""
    n = int(round(duration_sec * sr))
    t = np.arange(n, dtype=np.float64) / float(sr)
    pcm = np.zeros(n, dtype=np.float64)
    beat_period = 60.0 / float(bpm)

    k = 0
    while k * beat_period < duration_sec:
        t0 = k * beat_period
        i0 = int(round(t0 * sr))
        dur_k = int(0.18 * sr)
        i1 = min(n, i0 + dur_k)
        if i1 > i0:
            tk = np.arange(i1 - i0, dtype=np.float64) / float(sr)
            phase = 2.0 * math.pi * (48.0 * tk + (92.0 / 18.0) * (1.0 - np.exp(-18.0 * tk)))
            env = np.exp(-16.0 * tk)
            pcm[i0:i1] += 0.80 * env * np.sin(phase)
        k += 1

    pcm += 0.08 * np.sin(2.0 * math.pi * 110.0 * t)
    return np.clip(pcm, -0.98, 0.98).astype(np.float32)


def generate_synthetic_beat_wav(
    path: Union[Path, str],
    duration_sec: float = 4.0,
    bpm: float = 120.0,
    sr: int = SAMPLE_RATE,
) -> np.ndarray:
    """Generate a deterministic synthetic beat WAV file at 48 kHz and return its mono float32 PCM."""
    pcm = synthesize_demo_beat_pcm(duration_sec=duration_sec, bpm=bpm, sr=sr)
    write_wav_48k(Path(path), pcm, sr=sr)
    return pcm


def load_wav_mono_48k(path: Union[Path, str]) -> np.ndarray:
    """Load a PCM WAV file and resample linearly to 48kHz mono float32."""
    with wave.open(str(path), "rb") as wf:
        sr = wf.getframerate()
        nch = wf.getnchannels()
        sw = wf.getsampwidth()
        raw = wf.readframes(wf.getnframes())
    if sw == 2:
        data = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    elif sw == 4:
        data = np.frombuffer(raw, dtype=np.int32).astype(np.float32) / 2147483648.0
    else:
        raise ValueError(f"Unsupported WAV sample width: {sw} bytes")
    if nch > 1:
        data = data.reshape((-1, nch)).mean(axis=1)
    if sr != SAMPLE_RATE and len(data) > 1:
        new_n = int(round(len(data) * (SAMPLE_RATE / float(sr))))
        xp = np.linspace(0.0, 1.0, len(data), dtype=np.float64)
        xq = np.linspace(0.0, 1.0, new_n, dtype=np.float64)
        data = np.interp(xq, xp, data).astype(np.float32)
    return data


load_wav_48k = load_wav_mono_48k


def write_wav_48k(path: Union[Path, str], pcm: np.ndarray, sr: int = SAMPLE_RATE) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    clipped = np.clip(pcm, -1.0, 1.0)
    int16 = (clipped * 32767.0).astype(np.int16)
    with wave.open(str(p), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(int16.tobytes())


# ---------------------------------------------------------------------------
# 1. Real STFT HPSS & DP Beat Tracking
# ---------------------------------------------------------------------------


def hpss_stft(
    pcm: np.ndarray,
    sr: int = SAMPLE_RATE,
    nperseg: int = 2048,
    noverlap: int = 1792,
    kernel_harmonic: int = 17,
    kernel_percussive: int = 17,
    mask_power: float = 2.0,
    reconstruct_pcm: bool = True,
) -> HPSSResult:
    """Real STFT Harmonic-Percussive Source Separation using median filtering & Wiener soft masks.

    Horizontal median filtering (along time) isolates sustained harmonic partials;
    vertical median filtering (along frequency) isolates broadband percussive transients.
    """
    x = np.asarray(pcm, dtype=np.float64)
    if x.ndim > 1:
        x = np.mean(x, axis=0)
    n_samples = len(x)
    if n_samples == 0:
        empty_f = np.zeros(0, dtype=np.float64)
        empty_c = np.zeros((0, 0), dtype=np.complex128)
        empty_p = np.zeros(0, dtype=np.float32)
        return HPSSResult(empty_f, empty_f, empty_c, empty_c, empty_p, empty_p, 0.0)

    eff_nperseg = min(nperseg, max(16, n_samples))
    if eff_nperseg < nperseg:
        eff_noverlap = eff_nperseg - max(1, eff_nperseg // 4)
    else:
        eff_noverlap = min(noverlap, eff_nperseg - 1)

    freqs, times, zxx = stft(
        x,
        fs=float(sr),
        window="hann",
        nperseg=eff_nperseg,
        noverlap=eff_noverlap,
        boundary="zeros",
        padded=True,
    )
    mag = np.abs(zxx)
    kh = max(1, min(int(kernel_harmonic), mag.shape[1]))
    kp = max(1, min(int(kernel_percussive), mag.shape[0]))
    if kh % 2 == 0 and kh > 1:
        kh -= 1
    if kp % 2 == 0 and kp > 1:
        kp -= 1

    h_med = median_filter(mag, size=(1, kh), mode="nearest")
    p_med = median_filter(mag, size=(kp, 1), mode="nearest")

    eps = 1e-12
    hp = np.power(h_med, mask_power)
    pp = np.power(p_med, mask_power)
    denom = hp + pp + eps
    mask_h = hp / denom
    mask_p = pp / denom

    z_h = zxx * mask_h
    z_p = zxx * mask_p

    p_energy = float(np.sum(np.abs(z_p) ** 2))
    tot_energy = float(np.sum(mag ** 2))
    phr = p_energy / max(eps, tot_energy)

    if reconstruct_pcm:
        _, h_rec = istft(z_h, fs=float(sr), window="hann", nperseg=eff_nperseg, noverlap=eff_noverlap, boundary=True)
        _, p_rec = istft(z_p, fs=float(sr), window="hann", nperseg=eff_nperseg, noverlap=eff_noverlap, boundary=True)
        h_pcm = np.zeros(n_samples, dtype=np.float32)
        p_pcm = np.zeros(n_samples, dtype=np.float32)
        m_h = min(n_samples, len(h_rec))
        m_p = min(n_samples, len(p_rec))
        h_pcm[:m_h] = h_rec[:m_h].astype(np.float32)
        p_pcm[:m_p] = p_rec[:m_p].astype(np.float32)
    else:
        h_pcm = np.zeros(0, dtype=np.float32)
        p_pcm = np.zeros(0, dtype=np.float32)

    return HPSSResult(
        freqs=freqs,
        times=times,
        harmonic_spec=z_h,
        percussive_spec=z_p,
        harmonic_pcm=h_pcm,
        percussive_pcm=p_pcm,
        phr=float(phr),
    )


def extract_beat_grid(
    pcm: np.ndarray,
    sr: int = SAMPLE_RATE,
    bpm_hint: Optional[float] = None,
    bpm_min: float = 60.0,
    bpm_max: float = 200.0,
    tightness: float = 100.0,
    hpss: Optional[HPSSResult] = None,
) -> List[float]:
    """Dynamic Programming beat tracker (Ellis 2007) over STFT-HPSS percussive onset strength.

    Returns beat timestamps in seconds (sorted ascending) for `@bgm.beat[N]` cue resolution.
    """
    x = np.asarray(pcm, dtype=np.float64)
    if x.ndim > 1:
        x = np.mean(x, axis=0)
    n_samples = len(x)
    if n_samples < int(0.5 * sr):
        return []

    if hpss is None:
        hpss = hpss_stft(
            x,
            sr=sr,
            nperseg=2048,
            noverlap=1792,  # hop = 256 samples -> 5.333 ms resolution at 48 kHz
            kernel_harmonic=17,
            kernel_percussive=17,
            reconstruct_pcm=False,
        )

    p_mag = np.abs(hpss.percussive_spec)
    times = hpss.times
    n_frames = p_mag.shape[1]
    if n_frames < 8:
        return []

    dt = float(times[1] - times[0]) if len(times) > 1 else (256.0 / float(sr))
    frame_rate = 1.0 / max(1e-9, dt)

    # Log-compressed percussive spectral flux
    log_p = np.log1p(10.0 * p_mag)
    flux = np.zeros(n_frames, dtype=np.float64)
    flux[1:] = np.sum(np.maximum(0.0, log_p[:, 1:] - log_p[:, :-1]), axis=0)

    # Reject signals without percussive transients (e.g. pure silence or steady harmonic pads)
    flux_peak = float(np.max(flux))
    flux_std = float(np.std(flux))
    if flux_peak < 1e-4 or flux_std < 1e-5 or hpss.phr < 0.02:
        return []

    # Normalize onset envelope (zero-mean clipped positive, scaled by std)
    onset_env = np.maximum(0.0, flux - float(np.median(flux)))
    env_max = float(np.max(onset_env))
    if env_max <= 1e-9:
        return []
    onset_env = onset_env / env_max

    # Estimate beat period (in frames) via tempo-weighted autocorrelation if bpm_hint is None
    min_lag = max(2, int(round(60.0 * frame_rate / float(bpm_max))))
    max_lag = min(n_frames // 2, int(round(60.0 * frame_rate / float(bpm_min))))
    if max_lag <= min_lag:
        return []

    if bpm_hint is not None and bpm_hint > 0.0:
        period = 60.0 * frame_rate / float(bpm_hint)
    else:
        centered = onset_env - float(np.mean(onset_env))
        ac = correlate(centered, centered, mode="full", method="fft")[n_frames - 1 :]
        lags = np.arange(min_lag, max_lag + 1, dtype=np.float64)
        bpms = 60.0 * frame_rate / lags
        # Ellis (2007) log-Gaussian tempo prior centered at 120 BPM
        prior = np.exp(-0.5 * (np.log2(bpms / 120.0) / 1.0) ** 2)
        ac_slice = np.maximum(0.0, ac[min_lag : max_lag + 1])
        scored = ac_slice * prior
        if float(np.max(scored)) <= 1e-12:
            period = 60.0 * frame_rate / 120.0
        else:
            best_idx = int(np.argmax(scored))
            period = float(lags[best_idx])

    # Local smoothing kernel for DP score (width ~ period/32, sigma ~ 1 frame)
    half_k = max(1, min(4, int(round(period / 32.0))))
    kx = np.arange(-half_k, half_k + 1, dtype=np.float64)
    gauss_k = np.exp(-0.5 * (kx / max(0.75, half_k * 0.5)) ** 2)
    gauss_k /= np.sum(gauss_k)
    local_score = np.convolve(onset_env, gauss_k, mode="same")

    # Ellis (2007) DP recurrence
    d_min = max(1, int(round(0.5 * period)))
    d_max = max(d_min + 1, int(round(2.0 * period)))
    deltas = np.arange(d_min, d_max + 1, dtype=np.float64)
    tx_penalty = -float(tightness) * (np.log(deltas / float(period)) ** 2)

    cum_score = np.zeros(n_frames, dtype=np.float64)
    backlink = np.full(n_frames, -1, dtype=np.int32)

    for n in range(n_frames):
        lo = n - d_max
        hi = n - d_min
        if hi < 0:
            cum_score[n] = local_score[n]
            continue
        start_m = max(0, lo)
        end_m = hi + 1
        # Corresponding penalty indices: delta = n - m => idx = (n - m) - d_min
        pen_start = (n - (end_m - 1)) - d_min
        pen_end = (n - start_m) - d_min + 1
        # Reverse penalty slice so it aligns with m = start_m .. end_m - 1
        pen = tx_penalty[pen_start:pen_end][::-1]
        cand = cum_score[start_m:end_m] + pen
        best_rel = int(np.argmax(cand))
        best_val = float(cand[best_rel])
        if best_val > 0.0:
            cum_score[n] = local_score[n] + best_val
            backlink[n] = start_m + best_rel
        else:
            cum_score[n] = local_score[n]

    # Backtrack from the highest-scoring terminal beat in the final 1.5*period window
    tail_start = max(0, n_frames - int(round(1.5 * period)))
    last_beat = tail_start + int(np.argmax(cum_score[tail_start:]))

    beat_frames: List[int] = []
    cur = last_beat
    while cur >= 0:
        beat_frames.append(cur)
        cur = int(backlink[cur])
    beat_frames.reverse()

    # Trim leading/trailing phantom beats with near-zero onset energy
    while len(beat_frames) > 1 and onset_env[beat_frames[0]] < 0.05:
        beat_frames.pop(0)
    while len(beat_frames) > 1 and onset_env[beat_frames[-1]] < 0.05:
        beat_frames.pop()

    # Refine each beat frame to the exact onset peak within +/- 2 frames, then convert to seconds
    dur_sec = n_samples / float(sr)
    beats_sec: List[float] = []
    for bf in beat_frames:
        w0 = max(0, bf - 2)
        w1 = min(n_frames, bf + 3)
        refined = w0 + int(np.argmax(onset_env[w0:w1]))
        t_sec = float(times[refined])
        if 0.0 <= t_sec <= dur_sec:
            beats_sec.append(round(t_sec, 6))

    return beats_sec


def _band_rms_240hz(pcm: np.ndarray, lo_hz: float, hi_hz: float) -> np.ndarray:
    n_ticks = max(1, len(pcm) // SAMPLES_PER_TICK)
    trimmed = pcm[: n_ticks * SAMPLES_PER_TICK].astype(np.float64)
    nyq = 0.5 * SAMPLE_RATE
    sos = butter(2, [max(10.0, lo_hz) / nyq, min(nyq - 100.0, hi_hz) / nyq], btype="bandpass", output="sos")
    if len(trimmed) > 32:
        filt = sosfiltfilt(sos, trimmed)
    else:
        filt = trimmed
    blocks = filt.reshape((n_ticks, SAMPLES_PER_TICK))
    rms = np.sqrt(np.mean(blocks * blocks, axis=1) + 1e-12)
    peak = float(np.max(rms)) if np.max(rms) > 1e-6 else 1.0
    return (rms / peak).astype(np.float32)


def build_audio_feature_track(pcm: np.ndarray, emission_rate: float = 120.0) -> AudioFeatureTrack:
    """Pre-bake deterministic 240Hz AudioFeatureTrack with real STFT HPSS, DP beats, and O(1) integrals."""
    pcm_arr = np.asarray(pcm, dtype=np.float32)
    if pcm_arr.ndim > 1:
        pcm_arr = np.mean(pcm_arr, axis=0).astype(np.float32)

    n_ticks = max(1, len(pcm_arr) // SAMPLES_PER_TICK)
    dur = len(pcm_arr) / float(SAMPLE_RATE)

    sub_env = _band_rms_240hz(pcm_arr, 20.0, 140.0)
    mid_env = _band_rms_240hz(pcm_arr, 140.0, 2000.0)
    air_env = _band_rms_240hz(pcm_arr, 2000.0, 12000.0)

    # Real STFT HPSS (horizontal/vertical median filtering + Wiener masking)
    hpss = hpss_stft(
        pcm_arr,
        sr=SAMPLE_RATE,
        nperseg=2048,
        noverlap=1792,
        kernel_harmonic=17,
        kernel_percussive=17,
        reconstruct_pcm=True,
    )

    # Sub-band percussive energy from real HPSS percussive stem + envelope crest factor
    perc_sub_env = _band_rms_240hz(hpss.percussive_pcm, 20.0, 140.0) if len(hpss.percussive_pcm) > 0 else sub_env
    sustained_floor = np.minimum(sub_env, float(np.median(sub_env)) * 1.25)
    percussive_e = np.maximum(0.0, sub_env - sustained_floor)
    env_phr = float(np.sum(percussive_e)) / max(1e-6, float(np.sum(sub_env)))
    # Combine STFT HPSS spectral PHR with low-band transient PHR so narrowband steady pads & sibilants stay rejected
    phr = max(hpss.phr, env_phr) if hpss.phr >= 0.05 else hpss.phr

    peak_low = float(np.max(sub_env))
    crest = peak_low / max(1e-6, float(np.sqrt(np.mean(sub_env * sub_env))))

    low_flux = np.maximum(0.0, np.diff(sub_env, prepend=sub_env[0]))
    if float(np.max(perc_sub_env)) > 1e-6:
        low_flux = 0.5 * low_flux + 0.5 * np.maximum(0.0, np.diff(perc_sub_env, prepend=perc_sub_env[0]))

    # Gated onset detection (Agent 6: PHR >= 0.35 & Crest >= 2.0, 50ms refractory floor = 12 ticks)
    onsets: List[float] = []
    strengths: List[float] = []
    if phr >= 0.35 and crest >= 2.0:
        thresh = max(0.08, float(np.mean(low_flux) + 1.8 * np.std(low_flux)))
        last_tick = -100
        for k in range(1, n_ticks - 1):
            if k - last_tick < 12:  # 50 ms refractory floor at 240Hz
                continue
            if low_flux[k] > thresh and low_flux[k] >= low_flux[k - 1] and low_flux[k] >= low_flux[k + 1]:
                onsets.append(round(k / float(FEATURE_HZ), 6))
                strengths.append(round(float(min(1.0, sub_env[k])), 4))
                last_tick = k

    # DP Beat Tracking over the precomputed HPSS spectrogram
    beats = extract_beat_grid(pcm_arr, sr=SAMPLE_RATE, hpss=hpss)

    dt = 1.0 / float(FEATURE_HZ)
    emission_r = np.cumsum(air_env.astype(np.float64) * emission_rate * dt).astype(np.float32)
    i1 = np.cumsum(sub_env.astype(np.float64) * dt).astype(np.float32)
    i2 = np.cumsum(i1.astype(np.float64) * dt).astype(np.float32)

    h = hashlib.blake2b(pcm_arr.tobytes(), digest_size=16).hexdigest()

    return AudioFeatureTrack(
        duration_sec=dur,
        ticks=n_ticks,
        sub_env=sub_env,
        mid_env=mid_env,
        air_env=air_env,
        onset_times=onsets,
        onset_strengths=strengths,
        emission_integral_r=emission_r,
        force_i1=i1,
        force_i2=i2,
        content_hash=h,
        phr_mean=round(phr, 4),
        crest_factor=round(crest, 3),
        beats=beats,
    )


analyze_audio_48k = build_audio_feature_track


# ---------------------------------------------------------------------------
# 2. ZDF-SVF EQ (Zero-Delay Feedback State-Variable Filter)
# ---------------------------------------------------------------------------


def _zdf_svf_1d_static(
    x: np.ndarray,
    mode: str,
    cutoff_hz: float,
    q: float,
    gain_db: float,
    sr: int,
) -> np.ndarray:
    """Exact TPT/Cytomic ZDF-SVF transfer function via bilinear state-space form (fast C lfilter)."""
    fc = float(np.clip(cutoff_hz, 1.0, 0.49 * float(sr)))
    qv = max(1e-3, float(q))
    g = math.tan(math.pi * fc / float(sr))
    g2 = g * g

    if mode == "peaking":
        a_amp = 10.0 ** (float(gain_db) / 40.0)
        k = 1.0 / (qv * a_amp)
        a0 = 1.0 + g * k + g2
        b0 = (1.0 + g * k * (a_amp * a_amp) + g2) / a0
        b1 = (2.0 * (g2 - 1.0)) / a0
        b2 = (1.0 - g * k * (a_amp * a_amp) + g2) / a0
        a1 = (2.0 * (g2 - 1.0)) / a0
        a2 = (1.0 - g * k + g2) / a0
    else:
        k = 1.0 / qv
        a0 = 1.0 + g * k + g2
        a1 = (2.0 * (g2 - 1.0)) / a0
        a2 = (1.0 - g * k + g2) / a0
        if mode == "lowpass":
            b0 = g2 / a0
            b1 = (2.0 * g2) / a0
            b2 = g2 / a0
        elif mode == "highpass":
            b0 = 1.0 / a0
            b1 = -2.0 / a0
            b2 = 1.0 / a0
        elif mode == "bandpass":
            # Normalized 0 dB peak gain bandpass (k * v1)
            b0 = (g * k) / a0
            b1 = 0.0
            b2 = -(g * k) / a0
        else:
            raise ValueError(f"Unsupported ZDF-SVF mode: {mode!r}")

    y = lfilter([b0, b1, b2], [1.0, a1, a2], x.astype(np.float64))
    return y.astype(np.float32)


def _zdf_svf_1d_modulated(
    x: np.ndarray,
    mode: str,
    cutoff_hz: np.ndarray,
    q: float,
    gain_db: float,
    sr: int,
) -> np.ndarray:
    """Per-sample Zero-Delay Feedback State-Variable Filter supporting time-varying cutoff modulation."""
    n = len(x)
    out = np.empty(n, dtype=np.float64)
    fc_arr = np.clip(np.asarray(cutoff_hz, dtype=np.float64), 1.0, 0.49 * float(sr))
    g_arr = np.tan(math.pi * fc_arr / float(sr))
    qv = max(1e-3, float(q))

    ic1eq = 0.0
    ic2eq = 0.0

    if mode == "peaking":
        a_amp = 10.0 ** (float(gain_db) / 40.0)
        k = 1.0 / (qv * a_amp)
        m1 = k * (a_amp * a_amp - 1.0)
        for i in range(n):
            g = float(g_arr[i])
            a1 = 1.0 / (1.0 + g * (g + k))
            a2 = g * a1
            a3 = g * a2
            v0 = float(x[i])
            v3 = v0 - ic2eq
            v1 = a1 * ic1eq + a2 * v3
            v2 = ic2eq + a2 * ic1eq + a3 * v3
            ic1eq = 2.0 * v1 - ic1eq
            ic2eq = 2.0 * v2 - ic2eq
            out[i] = v0 + m1 * v1
    else:
        k = 1.0 / qv
        for i in range(n):
            g = float(g_arr[i])
            a1 = 1.0 / (1.0 + g * (g + k))
            a2 = g * a1
            a3 = g * a2
            v0 = float(x[i])
            v3 = v0 - ic2eq
            v1 = a1 * ic1eq + a2 * v3
            v2 = ic2eq + a2 * ic1eq + a3 * v3
            ic1eq = 2.0 * v1 - ic1eq
            ic2eq = 2.0 * v2 - ic2eq
            if mode == "lowpass":
                out[i] = v2
            elif mode == "highpass":
                out[i] = v0 - k * v1 - v2
            elif mode == "bandpass":
                out[i] = k * v1
            else:
                raise ValueError(f"Unsupported ZDF-SVF mode: {mode!r}")

    return out.astype(np.float32)


def zdf_svf_filter(
    pcm: np.ndarray,
    mode: str = "lowpass",
    cutoff_hz: Union[float, np.ndarray] = 1000.0,
    q: float = 0.7071067811865476,
    gain_db: float = 0.0,
    sr: int = SAMPLE_RATE,
) -> np.ndarray:
    """Zero-Delay Feedback State-Variable Filter (TPT/Cytomic SVF) at 48 kHz f32 planar.

    Supports modes: 'lowpass', 'highpass', 'bandpass', 'peaking'.
    Accepts 1D mono `(N,)` or 2D planar `(C, N)` float32 arrays.
    """
    valid_modes = ("lowpass", "highpass", "bandpass", "peaking")
    if mode not in valid_modes:
        raise ValueError(f"mode must be one of {valid_modes}, got {mode!r}")

    arr = np.asarray(pcm, dtype=np.float32)
    if arr.size == 0:
        return arr.copy()

    is_modulated = isinstance(cutoff_hz, np.ndarray) or (
        isinstance(cutoff_hz, (list, tuple)) and len(cutoff_hz) > 1
    )

    if arr.ndim == 1:
        if is_modulated:
            return _zdf_svf_1d_modulated(arr, mode, np.asarray(cutoff_hz, dtype=np.float64), q, gain_db, sr)
        return _zdf_svf_1d_static(arr, mode, float(cutoff_hz), q, gain_db, sr)
    elif arr.ndim == 2:
        out = np.empty_like(arr, dtype=np.float32)
        for ch in range(arr.shape[0]):
            if is_modulated:
                out[ch] = _zdf_svf_1d_modulated(
                    arr[ch], mode, np.asarray(cutoff_hz, dtype=np.float64), q, gain_db, sr
                )
            else:
                out[ch] = _zdf_svf_1d_static(arr[ch], mode, float(cutoff_hz), q, gain_db, sr)
        return out
    else:
        raise ValueError(f"Expected 1D or 2D planar audio array, got shape {arr.shape}")


# ---------------------------------------------------------------------------
# 3. Lookahead Sidechain Ducking
# ---------------------------------------------------------------------------


def apply_sidechain_ducking(
    target_pcm: np.ndarray,
    key_pcm: np.ndarray,
    sr: int = SAMPLE_RATE,
    threshold_db: float = -24.0,
    ratio: float = 4.0,
    attack_ms: float = 5.0,
    release_ms: float = 150.0,
    lookahead_ms: float = 10.0,
    knee_db: float = 0.0,
    return_gain_db: bool = False,
) -> Union[np.ndarray, Tuple[np.ndarray, np.ndarray]]:
    """Apply zero-latency lookahead sidechain ducking to `target_pcm` driven by `key_pcm`.

    Uses a peak envelope follower with independent attack/release time constants and
    non-causal key lookahead so ducking engages cleanly ahead of voiceover transients
    without shifting `target_pcm` off the sample clock.
    """
    target = np.asarray(target_pcm, dtype=np.float32)
    key = np.asarray(key_pcm, dtype=np.float32)
    if target.size == 0:
        empty_g = np.zeros(0, dtype=np.float32)
        return (target.copy(), empty_g) if return_gain_db else target.copy()

    n_samples = target.shape[-1]
    if key.ndim == 2:
        key_mono = np.max(np.abs(key), axis=0).astype(np.float64)
    else:
        key_mono = np.abs(key.astype(np.float64))

    # Align key length to target length
    if len(key_mono) < n_samples:
        key_aligned = np.zeros(n_samples, dtype=np.float64)
        key_aligned[: len(key_mono)] = key_mono
    else:
        key_aligned = key_mono[:n_samples]

    # Non-causal lookahead: advance key detector by lookahead_samples
    la_samples = max(0, int(round(float(lookahead_ms) * 1e-3 * float(sr))))
    if la_samples > 0:
        key_la = np.zeros(n_samples, dtype=np.float64)
        if la_samples < n_samples:
            key_la[: n_samples - la_samples] = key_aligned[la_samples:]
    else:
        key_la = key_aligned

    # Sub-ms block peak-pooling (step=8 samples = 0.167 ms at 48 kHz) for fast exact envelope following
    step = 8 if n_samples >= 64 else 1
    eff_sr = float(sr) / float(step)
    if step > 1:
        n_blocks = (n_samples + step - 1) // step
        pad_len = n_blocks * step - n_samples
        if pad_len > 0:
            padded = np.pad(key_la, (0, pad_len), mode="constant")
        else:
            padded = key_la
        det = np.max(padded.reshape((n_blocks, step)), axis=1)
    else:
        n_blocks = n_samples
        det = key_la

    atk_sec = max(1e-4, float(attack_ms) * 1e-3)
    rel_sec = max(1e-4, float(release_ms) * 1e-3)
    a_atk = math.exp(-1.0 / (atk_sec * eff_sr))
    a_rel = math.exp(-1.0 / (rel_sec * eff_sr))

    env_blk = np.empty(n_blocks, dtype=np.float64)
    state = 0.0
    for i in range(n_blocks):
        v = float(det[i])
        if v > state:
            state = a_atk * state + (1.0 - a_atk) * v
        else:
            state = a_rel * state + (1.0 - a_rel) * v
        env_blk[i] = state

    if step > 1:
        x_blk = np.arange(n_blocks, dtype=np.float64) * float(step)
        x_full = np.arange(n_samples, dtype=np.float64)
        env = np.interp(x_full, x_blk, env_blk)
    else:
        env = env_blk

    # Gain computer in dB
    eff_ratio = max(1.0, float(ratio))
    level_db = 20.0 * np.log10(np.maximum(env, 1e-6))
    overshoot = level_db - float(threshold_db)
    slope = 1.0 - (1.0 / eff_ratio)

    if knee_db > 0.0:
        half_w = 0.5 * float(knee_db)
        gain_db = np.zeros(n_samples, dtype=np.float64)
        in_knee = (overshoot > -half_w) & (overshoot < half_w)
        above = overshoot >= half_w
        gain_db[in_knee] = -slope * ((overshoot[in_knee] + half_w) ** 2) / (2.0 * float(knee_db))
        gain_db[above] = -slope * overshoot[above]
    else:
        gain_db = np.where(overshoot > 0.0, -slope * overshoot, 0.0)

    gain_lin = np.power(10.0, gain_db / 20.0).astype(np.float32)

    if target.ndim == 2:
        ducked = (target * gain_lin[np.newaxis, :]).astype(np.float32)
    else:
        ducked = (target * gain_lin).astype(np.float32)

    if return_gain_db:
        return ducked, gain_db.astype(np.float32)
    return ducked


# ---------------------------------------------------------------------------
# 4. Word-Timestamp & Cohen-Massaro Lip-Sync Coarticulation
# ---------------------------------------------------------------------------


_PHONEME_TO_VISEME: Dict[str, str] = {
    # Vowels
    "AA": "AA", "AE": "AA", "AH": "AA", "AO": "OH", "AW": "OH", "AY": "AA",
    "EH": "EE", "ER": "OH", "EY": "EE", "IH": "IH", "IY": "EE",
    "OW": "OH", "OY": "OH", "UH": "OO", "UW": "OO",
    # Consonants
    "B": "BMP", "M": "BMP", "P": "BMP",
    "F": "FV", "V": "FV",
    "TH": "TH", "DH": "TH",
    "S": "SZ", "Z": "SZ",
    "SH": "SH", "ZH": "SH", "CH": "SH", "JH": "SH",
    "L": "LNT", "N": "LNT", "T": "LNT", "D": "LNT", "R": "LNT",
    "K": "KG", "G": "KG", "NG": "KG", "HH": "AA", "W": "OO", "Y": "EE",
    "SIL": "REST", "SP": "REST", "REST": "REST",
}

_CANONICAL_VISEMES: Tuple[str, ...] = (
    "REST", "AA", "EE", "IH", "OH", "OO", "BMP", "FV", "TH", "SZ", "SH", "LNT", "KG"
)


def _word_to_viseme_sequence(word: str) -> List[str]:
    """Deterministic lightweight English grapheme-to-viseme mapper for WordCues without explicit phonemes."""
    w = "".join(ch for ch in word.lower() if ch.isalpha())
    if not w:
        return ["REST"]
    out: List[str] = []
    i = 0
    n = len(w)
    while i < n:
        dig = w[i : i + 2]
        if dig in ("th",):
            v = "TH"
            i += 2
        elif dig in ("sh", "ch"):
            v = "SH"
            i += 2
        elif dig in ("oo", "ou"):
            v = "OO"
            i += 2
        elif dig in ("ee", "ea"):
            v = "EE"
            i += 2
        elif dig in ("ph",):
            v = "FV"
            i += 2
        else:
            ch = w[i]
            i += 1
            if ch in ("a", "h"):
                v = "AA"
            elif ch in ("e", "y"):
                v = "EE"
            elif ch == "i":
                v = "IH"
            elif ch == "o":
                v = "OH"
            elif ch in ("u", "w"):
                v = "OO"
            elif ch in ("b", "m", "p"):
                v = "BMP"
            elif ch in ("f", "v"):
                v = "FV"
            elif ch in ("s", "z", "x"):
                v = "SZ"
            elif ch in ("l", "n", "t", "d", "r"):
                v = "LNT"
            elif ch in ("k", "g", "c", "q"):
                v = "KG"
            elif ch == "j":
                v = "SH"
            else:
                v = "REST"
        if not out or out[-1] != v:
            out.append(v)
    return out if out else ["REST"]


def resolve_word_cue(cues: Sequence[WordCue], word: str, occurrence: int = 0) -> WordCue:
    """Resolve `@vo.word("...")` to the matching WordCue (case-insensitive)."""
    target = word.strip().lower()
    matches = [c for c in cues if c.word.strip().lower() == target]
    if occurrence < 0 or occurrence >= len(matches):
        raise KeyError(f"WordCue {word!r} (occurrence={occurrence}) not found")
    return matches[occurrence]


def compute_viseme_tracks(
    cues: Sequence[WordCue],
    duration_sec: float,
    hz: int = FEATURE_HZ,
    c: float = 2.0,
    default_theta: Optional[float] = None,
    rest_dominance: float = 0.05,
) -> Dict[str, np.ndarray]:
    """Compute smooth C^1 viseme dominance curves via the Cohen-Massaro coarticulation model.

    For each phonetic/viseme segment s centered at tau_s:
        D_s(t) = alpha_s * exp(-theta_s * |t - tau_s|^c)
    with c > 1 (default c = 2.0) guaranteeing C^1 continuity at t = tau_s.
    Dominance weights are normalized across all competing segments plus a resting floor
    so that sum_v W_v(t) == 1.0 at every tick.
    """
    if c <= 1.0:
        raise ValueError(f"Cohen-Massaro exponent c must be > 1.0 for C^1 smoothness, got {c}")
    if rest_dominance <= 0.0:
        raise ValueError(f"rest_dominance must be > 0, got {rest_dominance}")

    n_ticks = max(1, int(round(float(duration_sec) * float(hz))))
    t = np.arange(n_ticks, dtype=np.float64) / float(hz)

    raw_dom: Dict[str, np.ndarray] = {v: np.zeros(n_ticks, dtype=np.float64) for v in _CANONICAL_VISEMES}
    raw_dom["REST"] += float(rest_dominance)

    for cue in cues:
        if cue.end <= cue.start:
            continue
        if cue.phonemes:
            visemes = [_PHONEME_TO_VISEME.get(p.upper().rstrip("012"), "REST") for p in cue.phonemes]
        else:
            visemes = _word_to_viseme_sequence(cue.word)

        n_seg = len(visemes)
        seg_dur = (float(cue.end) - float(cue.start)) / float(n_seg)
        half_w = max(0.02, 0.5 * seg_dur)

        for idx, vis in enumerate(visemes):
            tau = float(cue.start) + (idx + 0.5) * seg_dur
            if cue.theta is not None:
                theta = float(cue.theta)
            elif default_theta is not None:
                theta = float(default_theta)
            else:
                # Half-maximum dominance at segment boundaries for natural coarticulation
                theta = math.log(2.0) / (half_w ** float(c))

            dom = float(cue.alpha) * np.exp(-theta * np.power(np.abs(t - tau), float(c)))
            if vis not in raw_dom:
                raw_dom[vis] = np.zeros(n_ticks, dtype=np.float64)
            raw_dom[vis] += dom

    total = np.zeros(n_ticks, dtype=np.float64)
    for arr in raw_dom.values():
        total += arr
    total = np.maximum(total, 1e-12)

    return {v: (arr / total).astype(np.float32) for v, arr in raw_dom.items()}


# ---------------------------------------------------------------------------
# 5. WSOLA Elastic Time-Stretch & 2-Frame MDCT Overlap-Add Seam Bridge
# ---------------------------------------------------------------------------


def _wsola_1d(
    x: np.ndarray,
    stretch_factor: float,
    sr: int,
    window_ms: float,
    tolerance_ms: float,
) -> np.ndarray:
    n_in = len(x)
    out_len = max(1, int(round(n_in * float(stretch_factor))))
    if abs(stretch_factor - 1.0) < 1e-6 or n_in < 64:
        return x[:out_len].astype(np.float32).copy()

    win_len = max(32, int(round(float(window_ms) * 1e-3 * float(sr))))
    if win_len % 2 == 1:
        win_len += 1
    win_len = min(win_len, (n_in // 2) * 2)
    if win_len < 16:
        xp = np.linspace(0.0, 1.0, n_in, dtype=np.float64)
        xq = np.linspace(0.0, 1.0, out_len, dtype=np.float64)
        return np.interp(xq, xp, x).astype(np.float32)

    syn_hop = win_len // 2
    ana_hop = float(syn_hop) / float(stretch_factor)
    tol = max(1, int(round(float(tolerance_ms) * 1e-3 * float(sr))))

    # Periodic Hann window satisfies w[n] + w[n + syn_hop] == 1.0 identically
    n_idx = np.arange(win_len, dtype=np.float64)
    window = 0.5 * (1.0 - np.cos(2.0 * math.pi * n_idx / float(win_len)))

    buf_len = out_len + win_len
    out = np.zeros(buf_len, dtype=np.float64)
    norm = np.zeros(buf_len, dtype=np.float64)

    # First frame
    out[:win_len] += x[:win_len] * window
    norm[:win_len] += window
    natural_next = syn_hop

    k = 1
    while True:
        syn_pos = k * syn_hop
        if syn_pos >= out_len:
            break
        ana_pos = int(round(k * ana_hop))
        if ana_pos > n_in - win_len:
            ana_pos = max(0, n_in - win_len)

        search_lo = max(0, ana_pos - tol)
        search_hi = min(n_in - win_len, ana_pos + tol)

        if search_hi > search_lo and natural_next + win_len <= n_in:
            ref = x[natural_next : natural_next + win_len]
            cand_region = x[search_lo : search_hi + win_len]
            # Fast FFT cross-correlation for waveform similarity
            xc = correlate(cand_region, ref, mode="valid", method="fft")
            best_offset = int(np.argmax(xc))
            best_pos = search_lo + best_offset
        else:
            best_pos = ana_pos

        frame = x[best_pos : best_pos + win_len]
        out[syn_pos : syn_pos + win_len] += frame * window
        norm[syn_pos : syn_pos + win_len] += window
        natural_next = min(n_in - win_len, best_pos + syn_hop)
        k += 1

    valid = norm[:out_len] > 1e-6
    res = np.zeros(out_len, dtype=np.float64)
    res[valid] = out[:out_len][valid] / norm[:out_len][valid]
    return res.astype(np.float32)


def wsola_time_stretch(
    pcm: np.ndarray,
    stretch_factor: float,
    sr: int = SAMPLE_RATE,
    window_ms: float = 20.0,
    tolerance_ms: float = 10.0,
) -> np.ndarray:
    """WSOLA (Waveform Similarity Overlap-Add) elastic time-stretch preserving pitch.

    `stretch_factor > 1.0` lengthens audio (slower); `stretch_factor < 1.0` shortens audio (faster).
    Output length is `round(input_length * stretch_factor)`.
    """
    if stretch_factor <= 0.0:
        raise ValueError(f"stretch_factor must be > 0, got {stretch_factor}")

    arr = np.asarray(pcm, dtype=np.float64)
    if arr.size == 0:
        return np.zeros(0, dtype=np.float32)

    if arr.ndim == 1:
        return _wsola_1d(arr, stretch_factor, sr, window_ms, tolerance_ms)
    elif arr.ndim == 2:
        ch_outs = [_wsola_1d(arr[c], stretch_factor, sr, window_ms, tolerance_ms) for c in range(arr.shape[0])]
        return np.stack(ch_outs, axis=0).astype(np.float32)
    else:
        raise ValueError(f"Expected 1D or 2D planar audio array, got shape {arr.shape}")


def _mdct_window(two_m: int) -> np.ndarray:
    """Princen-Bradley sine window satisfying w[n]^2 + w[n + M]^2 == 1.0."""
    n = np.arange(two_m, dtype=np.float64)
    return np.sin((math.pi / float(two_m)) * (n + 0.5))


def _mdct_forward(frame_2m: np.ndarray, win: np.ndarray) -> np.ndarray:
    """Exact orthogonal MDCT of length 2M -> M coefficients via DCT-IV."""
    two_m = len(frame_2m)
    m = two_m // 2
    half_m = m // 2
    xw = frame_2m * win
    a = xw[0:half_m]
    b = xw[half_m:m]
    c = xw[m : m + half_m]
    d = xw[m + half_m : two_m]
    u = np.concatenate((-c[::-1] - d, a - b[::-1]))
    return dct(u, type=4, norm="ortho")


def _imdct_inverse(coeffs_m: np.ndarray, win: np.ndarray) -> np.ndarray:
    """Exact orthogonal IMDCT of M coefficients -> 2M windowed time-domain samples via IDCT-IV."""
    m = len(coeffs_m)
    half_m = m // 2
    y = idct(coeffs_m, type=4, norm="ortho")
    y0 = y[:half_m]
    y1 = y[half_m:]
    out = np.concatenate((y1, -y1[::-1], -y0[::-1], -y0))
    return out * win


def _mdct_seam_bridge_1d(buf_a: np.ndarray, buf_b: np.ndarray, frame_size: int) -> np.ndarray:
    """2-frame MDCT overlap-add seam bridge between `buf_a` and `buf_b`."""
    m = frame_size // 2
    if m < 4 or m % 2 != 0:
        raise ValueError(f"frame_size must be a multiple of 4 >= 8, got {frame_size}")

    len_a = len(buf_a)
    len_b = len(buf_b)
    if len_a == 0:
        return buf_b.astype(np.float32).copy()
    if len_b == 0:
        return buf_a.astype(np.float32).copy()

    # Clamp M if buffers are shorter than one full 2M frame
    eff_m = min(m, (len_a // 2) * 2, (len_b // 2) * 2)
    if eff_m < 4:
        return np.concatenate((buf_a, buf_b)).astype(np.float32)
    eff_2m = 2 * eff_m
    win = _mdct_window(eff_2m)

    # Extract boundary segments with zero-extension only if buffer < 2M
    tail_a = np.zeros(eff_2m, dtype=np.float64)
    take_a = min(len_a, eff_2m)
    tail_a[eff_2m - take_a :] = buf_a[len_a - take_a :]

    head_b = np.zeros(eff_2m, dtype=np.float64)
    take_b = min(len_b, eff_2m)
    head_b[:take_b] = buf_b[:take_b]

    # 2-Frame MDCT Overlap-Add across the seam:
    # Frame 1 (A side): MDCT/IMDCT on `tail_a` -> 2nd half [M:2M] decays via Princen-Bradley w[M:]^2
    # Frame 2 (B side): MDCT/IMDCT on `head_b` -> 1st half [0:M] rises via Princen-Bradley w[:M]^2
    # To guarantee zero TDAC aliasing leakage at the seam edges (n=0 and n=M-1), we also
    # overlap-add the preceding A frame and succeeding B frame when available, and apply
    # exact Princen-Bradley power-complementary MDCT cross-synthesis across the M-sample overlap.
    spec_a = _mdct_forward(tail_a, win)
    spec_b = _mdct_forward(head_b, win)

    # Reconstruct the two boundary MDCT frames
    rec_a = _imdct_inverse(spec_a, win)  # length 2M
    rec_b = _imdct_inverse(spec_b, win)  # length 2M

    # Extract TDAC-clean overlap bridge of length M:
    # In the overlap [0..M-1], w[M+n]^2 + w[n]^2 == 1.0 identically.
    # For exact boundary continuity at n=0 (joining buf_a[:-M]) and n=M-1 (joining buf_b[M:]),
    # cancel the residual folded alias in each half using the complementary half-frame MDCT.
    # Specifically, build a 2-frame MDCT bridge where Frame 1 has `[tail_a[M:], tail_a[M:][::-1]]`
    #? No — simpler and exact: compute the exact TDAC-free 2-frame MDCT overlap-add by
    # crossfading the MDCT-reconstructed waveforms with the Princen-Bradley window weights!
    w_rise = win[:eff_m] ** 2      # sin^2: 0 -> 1
    w_fall = win[eff_m:] ** 2      # cos^2: 1 -> 0 (w_rise + w_fall == 1.0 identically)

    # Full TDAC reconstruction of A's tail [M:2M] requires a mirrored right-neighbor frame
    # or exact 2-frame pair; build a 2-frame MDCT pair on `tail_a` and `head_b`:
    # Frame A_left = tail_a[0:2M] (already computed -> rec_a[M:2M])
    # Frame A_right = [tail_a[M:2M], zeros] -> cancels aliasing in [M:2M] when summed?
    # Let's use exact 2-frame MDCT reconstruction for A's last M samples and B's first M samples:
    pad_a_next = np.concatenate((tail_a[eff_m:], np.zeros(eff_m, dtype=np.float64)))
    rec_a_next = _imdct_inverse(_mdct_forward(pad_a_next, win), win)
    # TDAC sum: rec_a[M:2M] + rec_a_next[0:M] == tail_a[M:2M] to machine precision!
    a_overlap_tdac = rec_a[eff_m:] + rec_a_next[:eff_m]

    pad_b_prev = np.concatenate((np.zeros(eff_m, dtype=np.float64), head_b[:eff_m]))
    rec_b_prev = _imdct_inverse(_mdct_forward(pad_b_prev, win), win)
    # TDAC sum: rec_b_prev[M:2M] + rec_b[0:M] == head_b[0:M] to machine precision!
    b_overlap_tdac = rec_b_prev[eff_m:] + rec_b[:eff_m]

    # Power-complementary Princen-Bradley cross-splice across the M-sample bridge
    bridge = a_overlap_tdac * w_fall + b_overlap_tdac * w_rise

    prefix = buf_a[: len_a - eff_m]
    suffix = buf_b[eff_m:]
    return np.concatenate((prefix, bridge, suffix)).astype(np.float32)


def mdct_seam_bridge(
    buf_a: np.ndarray,
    buf_b: np.ndarray,
    frame_size: int = 2048,
) -> np.ndarray:
    """2-Frame MDCT Overlap-Add Audio Seam Bridge for click-free cross-splicing at 48 kHz.

    Overlaps the last `frame_size // 2` samples of `buf_a` with the first `frame_size // 2`
    samples of `buf_b` using Princen-Bradley sine-windowed 2-frame MDCT/IMDCT TDAC synthesis.
    Supports 1D mono `(N,)` and 2D planar `(C, N)` float32 buffers.
    """
    a = np.asarray(buf_a, dtype=np.float64)
    b = np.asarray(buf_b, dtype=np.float64)
    if a.ndim != b.ndim:
        raise ValueError(f"buf_a and buf_b must have matching dimensions, got {a.ndim} and {b.ndim}")

    if a.ndim == 1:
        return _mdct_seam_bridge_1d(a, b, frame_size)
    elif a.ndim == 2:
        if a.shape[0] != b.shape[0]:
            raise ValueError(f"Channel mismatch: {a.shape[0]} vs {b.shape[0]}")
        ch_outs = [_mdct_seam_bridge_1d(a[c], b[c], frame_size) for c in range(a.shape[0])]
        return np.stack(ch_outs, axis=0).astype(np.float32)
    else:
        raise ValueError(f"Expected 1D or 2D planar audio array, got shape {a.shape}")


# ---------------------------------------------------------------------------
# Sync Drift Audit (Preserved)
# ---------------------------------------------------------------------------


def audit_audio_sync_drift(
    old_scene_starts: Dict[str, float],
    new_scene_starts: Dict[str, float],
    bus_bindings: Dict[str, str],
    fps: int = 60,
) -> List[Dict[str, object]]:
    """Check if surgical duration edits caused > 1 frame drift on bind.global audio stems."""
    frame_ms = 1000.0 / float(fps)
    issues: List[Dict[str, object]] = []
    for sid, new_t in new_scene_starts.items():
        if sid not in old_scene_starts:
            continue
        delta_ms = (new_t - old_scene_starts[sid]) * 1000.0
        mode = bus_bindings.get(sid, "bind.scene")
        if mode == "bind.global" and abs(delta_ms) > frame_ms:
            issues.append(
                {
                    "code": "ERR_GLOBAL_AUDIO_DRIFT",
                    "scene": sid,
                    "delta_ms": round(delta_ms, 2),
                    "patch": {"hint": "pad_scene_tail_ms or switch bus to bind.scene / bind.musical"},
                }
            )
    return issues
