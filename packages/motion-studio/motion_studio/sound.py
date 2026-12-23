"""Zero-Cost Procedural Sound Design: Documentary Bed (Pluck + Pad + Shaker) & Airy Cut Whooshes."""
from __future__ import annotations

import wave
from pathlib import Path
from typing import Sequence

import numpy as np

SR = 44100


def midi_to_hz(m: float) -> float:
    return 440.0 * (2.0 ** ((m - 69.0) / 12.0))


def _env(n: int, attack: float, decay: float) -> np.ndarray:
    t = np.arange(n, dtype=np.float64) / SR
    return np.minimum(1.0, t / max(attack, 1e-4)) * np.exp(-t / max(decay, 1e-4))


def synth_pluck(freq: float, n: int) -> np.ndarray:
    t = np.arange(n, dtype=np.float64) / SR
    x = (
        np.sin(2.0 * np.pi * freq * t)
        + 0.35 * np.sin(2.0 * np.pi * 4.0 * freq * t) * np.exp(-t * 18.0)
        + 0.15 * np.sin(2.0 * np.pi * 2.0 * freq * t)
    )
    return x * _env(n, 0.004, 0.28)


def synth_pad(freqs: Sequence[float], n: int) -> np.ndarray:
    t = np.arange(n, dtype=np.float64) / SR
    x = sum(np.sin(2.0 * np.pi * f * t) + 0.3 * np.sin(2.0 * np.pi * f * 1.003 * t) for f in freqs)
    a = np.minimum(1.0, t / 0.6) * np.minimum(1.0, (n / SR - t) / 0.6)
    return np.asarray(x * a / max(1, len(freqs)), dtype=np.float64)


def synth_documentary_bed(duration_sec: float, bpm: float = 96.0, seed: int = 3) -> np.ndarray:
    """Synthesize a clean, royalty-free F-major curious documentary music bed."""
    rng = np.random.default_rng(seed)
    n = int(duration_sec * SR) + SR
    out = np.zeros(n, dtype=np.float64)
    beat = 60.0 / bpm
    bar = 4.0 * beat
    chords = [[53, 57, 60, 64], [50, 53, 57, 60], [46, 50, 53, 57], [48, 52, 55, 58]]
    scale = [65, 67, 69, 72, 74, 77, 79, 81]
    for b in range(int(duration_sec / bar) + 2):
        s = int(b * bar * SR)
        ch = chords[b % 4]
        m = min(int(bar * SR), n - s)
        if m <= 0:
            break
        out[s : s + m] += 0.22 * synth_pad([midi_to_hz(x) for x in ch], m)
        out[s : s + m] += 0.10 * synth_pad([midi_to_hz(ch[0] - 12)], m)
        pat = [0, None, 2, 4, None, 3, 2, None] if b % 2 == 0 else [4, None, 3, 2, None, 1, 2, None]
        for k, step in enumerate(pat):
            if step is None or rng.random() < 0.12:
                continue
            p = int((b * bar + k * beat * 0.5) * SR)
            note = scale[(step + (b % 4)) % len(scale)]
            L = min(int(0.6 * SR), n - p)
            if L > 0:
                out[p : p + L] += 0.18 * synth_pluck(midi_to_hz(note), L)
    return out[: int(duration_sec * SR)]


def synth_whoosh(duration_sec: float = 0.32, seed: int = 7) -> np.ndarray:
    """Synthesize an airy band-pass FFT camera-whip whoosh."""
    n = max(64, int(duration_sec * SR))
    rng = np.random.default_rng(seed)
    x = rng.standard_normal(n)
    X = np.fft.rfft(x)
    f = np.fft.rfftfreq(n, 1.0 / SR)
    X *= np.exp(-((np.log(f + 1.0) - np.log(1800.0)) ** 2) / 1.2)
    y = np.fft.irfft(X, n)
    t = np.linspace(0.0, 1.0, n)
    shape = (np.sin(np.pi * t) ** 2) * (0.6 + 0.4 * t)
    return y / (np.abs(y).max() + 1e-9) * shape


def write_wav_mono(path: str | Path, samples: np.ndarray, sr: int = SR) -> Path:
    out_p = Path(path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    clipped = np.clip(samples, -1.0, 1.0)
    with wave.open(str(out_p), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes((clipped * 32767.0).astype(np.int16).tobytes())
    return out_p
