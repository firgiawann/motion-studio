"""Zero-Cost Procedural Sound Design: Multi-Mood BGM, Event-Driven Material Foley SFX & Auto-Ducking.

Includes 12 deterministic physical Foley recipes adapted from RajaskaJanuardani/motion-craft (MIT)
implemented purely via NumPy synthesis (0 bytes of binary WAV assets).
"""
from __future__ import annotations

import math
import wave
from pathlib import Path
from typing import Any, Dict, Sequence, Tuple

import numpy as np

SR = 44100

# 12 Physical Material Foley recipes (adapted from RajaskaJanuardani/motion-craft, MIT)
# Each entry: duration (s), lowpass cutoff (Hz), noise weight, modal resonances [(hz, gain)],
# contact pulses [(start_s, strength, decay_s)].
MATERIAL_SFX_RECIPES: Dict[str, Dict[str, Any]] = {
    "paper_feed": {
        "duration": 0.32, "cutoff": 2800.0, "noise": 0.35,
        "modes": [(115.0, 0.06)],
        "pulses": [(0.0, 0.80, 0.09), (0.12, 0.45, 0.12), (0.25, 0.90, 0.026)],
    },
    "ink_stamp": {
        "duration": 0.16, "cutoff": 1200.0, "noise": 0.32,
        "modes": [(106.0, 0.50), (233.0, 0.18)],
        "pulses": [(0.0, 1.00, 0.038), (0.065, 0.15, 0.024)],
    },
    "hinge_latch": {
        "duration": 0.14, "cutoff": 4200.0, "noise": 0.26,
        "modes": [(180.0, 0.26), (750.0, 0.23), (1190.0, 0.08)],
        "pulses": [(0.0, 0.32, 0.019), (0.034, 1.00, 0.023)],
    },
    "flap_train": {
        "duration": 0.29, "cutoff": 3200.0, "noise": 0.36,
        "modes": [(204.0, 0.18), (620.0, 0.16)],
        "pulses": [(0.0, 0.50, 0.018), (0.045, 0.55, 0.016), (0.091, 0.70, 0.018), (0.149, 1.00, 0.029)],
    },
    "chalk_stroke": {
        "duration": 0.38, "cutoff": 2200.0, "noise": 0.42,
        "modes": [(760.0, 0.036), (1090.0, 0.020)],
        "pulses": [(0.0, 0.50, 0.10), (0.09, 0.85, 0.13), (0.245, 0.50, 0.055)],
    },
    "bristle_swipe": {
        "duration": 0.32, "cutoff": 1580.0, "noise": 0.38,
        "modes": [(156.0, 0.05)],
        "pulses": [(0.0, 0.50, 0.12), (0.10, 0.70, 0.17)],
    },
    "vinyl_catch": {
        "duration": 0.22, "cutoff": 1900.0, "noise": 0.26,
        "modes": [(72.0, 0.26), (164.0, 0.12)],
        "pulses": [(0.0, 0.20, 0.05), (0.065, 1.00, 0.025), (0.112, 0.22, 0.015)],
    },
    "glass_contact": {
        "duration": 0.40, "cutoff": 5000.0, "noise": 0.16,
        "modes": [(744.0, 0.34), (1169.0, 0.21), (2163.0, 0.12)],
        "pulses": [(0.0, 1.00, 0.10), (0.074, 0.12, 0.074)],
    },
    "rubber_flex": {
        "duration": 0.25, "cutoff": 1250.0, "noise": 0.22,
        "modes": [(148.0, 0.45), (305.0, 0.16)],
        "pulses": [(0.0, 0.45, 0.075), (0.095, 1.00, 0.052)],
    },
    "air_valve": {
        "duration": 0.38, "cutoff": 3600.0, "noise": 0.55,
        "modes": [(155.0, 0.09)],
        "pulses": [(0.0, 0.18, 0.038), (0.052, 0.90, 0.11), (0.16, 0.40, 0.12)],
    },
    "water_bloom": {
        "duration": 0.44, "cutoff": 1050.0, "noise": 0.22,
        "modes": [(288.0, 0.26), (468.0, 0.14), (813.0, 0.06)],
        "pulses": [(0.0, 1.00, 0.075), (0.091, 0.24, 0.135)],
    },
    "relay_switch": {
        "duration": 0.13, "cutoff": 4800.0, "noise": 0.30,
        "modes": [(274.0, 0.20), (941.0, 0.19), (1410.0, 0.07)],
        "pulses": [(0.0, 1.00, 0.016), (0.041, 0.40, 0.028)],
    },
    # Tactile UI micro-SFX
    "click": {
        "duration": 0.08, "cutoff": 4600.0, "noise": 0.28,
        "modes": [(1420.0, 0.35), (2840.0, 0.16)],
        "pulses": [(0.0, 1.00, 0.012)],
    },
    "pop": {
        "duration": 0.14, "cutoff": 2400.0, "noise": 0.12,
        "modes": [(310.0, 0.55), (620.0, 0.22)],
        "pulses": [(0.0, 1.00, 0.032)],
    },
    "tick": {
        "duration": 0.06, "cutoff": 5200.0, "noise": 0.22,
        "modes": [(1980.0, 0.28)],
        "pulses": [(0.0, 0.85, 0.009)],
    },
    "chime": {
        "duration": 0.52, "cutoff": 6000.0, "noise": 0.04,
        "modes": [(523.25, 0.32), (659.25, 0.26), (1046.5, 0.20), (1567.98, 0.12)],
        "pulses": [(0.0, 0.90, 0.18), (0.06, 0.65, 0.24)],
    },
    "glitch_cut": {
        "duration": 0.12, "cutoff": 5400.0, "noise": 0.58,
        "modes": [(410.0, 0.22), (1680.0, 0.25)],
        "pulses": [(0.0, 0.90, 0.018), (0.042, 1.00, 0.022), (0.075, 0.60, 0.015)],
    },
}

SFX_KINDS: Tuple[str, ...] = tuple(["whoosh", *MATERIAL_SFX_RECIPES.keys()])
BGM_MOODS: Tuple[str, ...] = ("documentary", "keynote", "saas", "lofi", "cinematic")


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


def synth_bgm(
    duration_sec: float,
    mood: str = "documentary",
    bpm: float | None = None,
    seed: int = 3,
) -> np.ndarray:
    """Synthesize procedural royalty-free BGM across 5 production moods."""
    mood_key = mood.lower().strip()
    if mood_key == "documentary":
        return synth_documentary_bed(duration_sec, bpm=bpm or 96.0, seed=seed)

    configs: Dict[str, Dict[str, Any]] = {
        "keynote": {
            "bpm": 116.0,
            "chords": [[60, 64, 67, 71], [57, 60, 64, 67], [53, 57, 60, 64], [55, 59, 62, 67]],
            "scale": [72, 74, 76, 79, 81, 84],
            "pad_gain": 0.18,
            "pluck_gain": 0.16,
            "pattern": [0, None, 2, None, 4, None, 3, None],
        },
        "saas": {
            "bpm": 122.0,
            "chords": [[57, 60, 64, 67], [53, 57, 60, 64], [60, 64, 67, 71], [55, 59, 62, 67]],
            "scale": [69, 72, 74, 76, 79, 81],
            "pad_gain": 0.16,
            "pluck_gain": 0.21,
            "pattern": [0, 2, None, 3, 0, None, 4, 2],
        },
        "lofi": {
            "bpm": 84.0,
            "chords": [[50, 53, 57, 60], [55, 59, 62, 65], [48, 52, 55, 59], [45, 48, 52, 55]],
            "scale": [62, 65, 67, 69, 72, 74],
            "pad_gain": 0.24,
            "pluck_gain": 0.13,
            "pattern": [0, None, None, 2, None, 3, None, 1],
        },
        "cinematic": {
            "bpm": 90.0,
            "chords": [[45, 52, 57, 64], [41, 48, 53, 60], [48, 55, 60, 67], [43, 50, 55, 62]],
            "scale": [69, 71, 72, 76, 79, 81],
            "pad_gain": 0.26,
            "pluck_gain": 0.11,
            "pattern": [0, None, None, None, 3, None, 2, None],
        },
    }
    if mood_key not in configs:
        raise ValueError(f"Unknown BGM mood '{mood}'. Supported: {', '.join(BGM_MOODS)}")

    cfg = configs[mood_key]
    use_bpm = float(bpm or cfg["bpm"])
    rng = np.random.default_rng(seed)
    n = int(duration_sec * SR) + SR
    out = np.zeros(n, dtype=np.float64)
    beat = 60.0 / use_bpm
    bar = 4.0 * beat
    chords = cfg["chords"]
    scale = cfg["scale"]
    pat = cfg["pattern"]

    for b in range(int(duration_sec / bar) + 2):
        s = int(b * bar * SR)
        ch = chords[b % len(chords)]
        m = min(int(bar * SR), n - s)
        if m <= 0:
            break
        out[s : s + m] += cfg["pad_gain"] * synth_pad([midi_to_hz(x) for x in ch], m)
        out[s : s + m] += 0.11 * synth_pad([midi_to_hz(ch[0] - 12)], m)
        for k, step in enumerate(pat):
            if step is None or rng.random() < 0.08:
                continue
            p = int((b * bar + k * beat * 0.5) * SR)
            note = scale[(step + (b % len(chords))) % len(scale)]
            L = min(int(0.55 * SR), n - p)
            if L > 0:
                out[p : p + L] += cfg["pluck_gain"] * synth_pluck(midi_to_hz(note), L)

    res = out[: int(duration_sec * SR)]
    peak = float(np.abs(res).max()) if len(res) else 0.0
    if peak > 0.85:
        res = res * (0.85 / peak)
    return res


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


def synth_sfx(kind: str, seed: int = 7, duration_sec: float | None = None) -> np.ndarray:
    """Synthesize deterministic event-driven material Foley or tactile UI SFX purely in NumPy."""
    key = kind.lower().strip().replace("-", "_")
    if key == "whoosh":
        return synth_whoosh(duration_sec or 0.32, seed=seed)
    if key not in MATERIAL_SFX_RECIPES:
        raise ValueError(f"Unknown SFX kind '{kind}'. Supported: {', '.join(SFX_KINDS)}")

    recipe = MATERIAL_SFX_RECIPES[key]
    dur = float(duration_sec if duration_sec is not None else recipe["duration"])
    n = max(64, int(round(dur * SR)))
    rng = np.random.default_rng(seed)

    # One-pole low-pass filtered deterministic noise
    alpha = 1.0 - math.exp(-2.0 * math.pi * float(recipe["cutoff"]) / SR)
    raw = rng.uniform(-1.0, 1.0, n)
    noise = np.empty(n, dtype=np.float64)
    acc = 0.0
    for i in range(n):
        acc += (raw[i] - acc) * alpha
        noise[i] = acc

    t = np.arange(n, dtype=np.float64) / SR
    samples = np.zeros(n, dtype=np.float64)
    modes = recipe["modes"]
    n_weight = float(recipe["noise"])

    for start_s, strength, decay_s in recipe["pulses"]:
        age = t - float(start_s)
        mask = age >= 0.0
        if not np.any(mask):
            continue
        a = age[mask]
        env = float(strength) * (1.0 - np.exp(-a * 1800.0)) * np.exp(-a / max(float(decay_s), 1e-4))
        ring = np.zeros_like(a)
        for hz, gain in modes:
            ring += float(gain) * np.sin(2.0 * np.pi * float(hz) * a)
        samples[mask] += env * (n_weight * noise[mask] + ring)

    # Smooth tail fade-out (16ms) to eliminate click artifacts
    tail_n = max(1, int(SR * 0.016))
    tail_ramp = np.minimum(1.0, np.arange(n - 1, -1, -1, dtype=np.float64) / tail_n)
    samples *= tail_ramp

    peak = float(np.abs(samples).max()) if len(samples) else 0.0
    if peak > 1e-9:
        samples = samples / peak * 0.88
    return samples


def mix_with_ducking(
    bed: np.ndarray,
    voice: np.ndarray,
    duck_db: float = -9.0,
    attack_sec: float = 0.08,
    release_sec: float = 0.25,
    threshold: float = 0.03,
    sr: int = SR,
) -> np.ndarray:
    """Mix voice over BGM while smoothly ducking the BGM whenever voice energy exceeds threshold."""
    n = max(len(bed), len(voice))
    b = np.zeros(n, dtype=np.float64)
    v = np.zeros(n, dtype=np.float64)
    b[: len(bed)] = bed
    v[: len(voice)] = voice

    duck_gain = 10.0 ** (duck_db / 20.0)
    win = max(1, int(sr * 0.02))
    # Fast block RMS envelope
    abs_v = np.abs(v)
    kernel = np.ones(win, dtype=np.float64) / win
    env = np.convolve(abs_v, kernel, mode="same")
    target = np.where(env > threshold, duck_gain, 1.0)

    att_coeff = 1.0 - math.exp(-1.0 / max(1.0, attack_sec * sr))
    rel_coeff = 1.0 - math.exp(-1.0 / max(1.0, release_sec * sr))
    gain = np.empty(n, dtype=np.float64)
    cur = 1.0
    for i in range(n):
        tgt = target[i]
        c = att_coeff if tgt < cur else rel_coeff
        cur += (tgt - cur) * c
        gain[i] = cur

    mixed = b * gain + v
    peak = float(np.abs(mixed).max()) if len(mixed) else 0.0
    if peak > 0.98:
        mixed = mixed * (0.98 / peak)
    return mixed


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
