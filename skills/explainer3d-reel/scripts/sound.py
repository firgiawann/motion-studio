#!/usr/bin/env python3
"""The sound, made on your computer for $0: a light, curious documentary bed + a whoosh on every cut, under the narration.

  python3 sound.py --voice runs/x/vo/voice.mp3 --tempo 1.08 --cuts 3.4,5.5,... --dur 59.8 --out runs/x/mix.wav [--bed-db -25] [--seed 3]

The originals run a quiet bed about 15 dB under the voice and a soft whoosh on the fast camera whips. Don't put a song
you don't own under it: this bed is a soft marimba-like pluck pattern over a warm pad (major-key, curious, 96 bpm).
On TikTok you can also post it and add a trending sound at low volume in the app.
"""
import argparse, subprocess, tempfile, os
import numpy as np

SR = 44100


def hz(m):
    return 440.0 * 2 ** ((m - 69) / 12)


def env(n, a, d):
    t = np.arange(n) / SR
    return np.minimum(1, t / max(a, 1e-4)) * np.exp(-t / d)


def pluck(f, n):
    t = np.arange(n) / SR
    x = np.sin(2 * np.pi * f * t) + 0.35 * np.sin(2 * np.pi * 4 * f * t) * np.exp(-t * 18) + 0.15 * np.sin(2 * np.pi * 2 * f * t)
    return x * env(n, 0.004, 0.28)


def pad(freqs, n):
    t = np.arange(n) / SR
    x = sum(np.sin(2 * np.pi * f * t) + 0.3 * np.sin(2 * np.pi * f * 1.003 * t) for f in freqs)
    a = np.minimum(1, t / 0.6) * np.minimum(1, (n / SR - t) / 0.6)
    return x * a / len(freqs)


def bed(dur, bpm, seed):
    rng = np.random.default_rng(seed)
    n = int(dur * SR) + SR
    out = np.zeros(n)
    beat = 60 / bpm
    bar = 4 * beat
    # I - vi - IV - V in F major, voiced low and soft
    chords = [[53, 57, 60, 64], [50, 53, 57, 60], [46, 50, 53, 57], [48, 52, 55, 58]]
    scale = [65, 67, 69, 72, 74, 77, 79, 81]   # F major pentatonic-ish, above the pad
    for b in range(int(dur / bar) + 2):
        s = int(b * bar * SR)
        ch = chords[b % 4]
        m = min(int(bar * SR), n - s)
        if m <= 0:
            break
        out[s:s + m] += 0.22 * pad([hz(x) for x in ch], m)
        out[s:s + m] += 0.10 * pad([hz(ch[0] - 12)], m)
        # 8th-note plucks: a little pattern that repeats every bar with small changes
        pat = [0, None, 2, 4, None, 3, 2, None] if b % 2 == 0 else [4, None, 3, 2, None, 1, 2, None]
        for k, step in enumerate(pat):
            if step is None or rng.random() < 0.12:
                continue
            p = int((b * bar + k * beat / 2) * SR)
            note = scale[(step + (b % 4)) % len(scale)]
            L = min(int(0.6 * SR), n - p)
            if L > 0:
                out[p:p + L] += 0.18 * pluck(hz(note), L)
        # soft shaker on the off-beats
        for k in range(8):
            p = int((b * bar + k * beat / 2 + beat / 4) * SR)
            L = min(int(0.05 * SR), n - p)
            if L > 0:
                out[p:p + L] += 0.025 * rng.standard_normal(L) * env(L, 0.002, 0.015)
    return out[:int(dur * SR)]


def whoosh(n, seed):
    rng = np.random.default_rng(seed)
    x = rng.standard_normal(n)
    X = np.fft.rfft(x)
    f = np.fft.rfftfreq(n, 1 / SR)
    X *= np.exp(-((np.log(f + 1) - np.log(1800)) ** 2) / 1.2)   # airy band
    y = np.fft.irfft(X, n)
    t = np.linspace(0, 1, n)
    shape = np.sin(np.pi * t) ** 2 * (0.6 + 0.4 * t)
    return y / (np.abs(y).max() + 1e-9) * shape


def db(x):
    return 10 ** (x / 20)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--voice', required=True)
    ap.add_argument('--tempo', type=float, default=1.0)
    ap.add_argument('--cuts', default='')
    ap.add_argument('--dur', type=float, required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--bed-db', type=float, default=-24)
    ap.add_argument('--whoosh-db', type=float, default=-20)
    ap.add_argument('--bpm', type=float, default=96)
    ap.add_argument('--seed', type=int, default=3)
    a = ap.parse_args()
    tmp = tempfile.mkdtemp()
    vw = os.path.join(tmp, 'v.wav')
    af = f'atempo={a.tempo}' if abs(a.tempo - 1) > 1e-3 else 'anull'
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', a.voice, '-af', af, '-ac', '1', '-ar', str(SR), vw], check=True)
    import wave
    w = wave.open(vw)
    v = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float64) / 32768
    n = int(a.dur * SR)
    voice = np.zeros(n)
    voice[:min(n, len(v))] = v[:n]
    voice = voice / (np.abs(voice).max() + 1e-9) * db(-1.5)
    b = bed(a.dur, a.bpm, a.seed)
    b = b / (np.abs(b).max() + 1e-9) * db(a.bed_db)
    fade = np.minimum(1, np.arange(n) / (0.4 * SR)) * np.minimum(1, (n - np.arange(n)) / (1.2 * SR))
    mix = voice + b * fade
    for i, c in enumerate([float(x) for x in a.cuts.split(',') if x]):
        L = int(0.32 * SR)
        p = int((c - 0.2) * SR)
        if 0 <= p and p + L < n:
            mix[p:p + L] += whoosh(L, a.seed + i) * db(a.whoosh_db)
    mix = np.clip(mix, -1, 1)
    out = wave.open(a.out, 'wb')
    out.setnchannels(1); out.setsampwidth(2); out.setframerate(SR)
    out.writeframes((mix * 32767).astype(np.int16).tobytes())
    out.close()
    print(f'wrote {a.out} ({a.dur:.1f} s, bed {a.bed_db} dB, {len(a.cuts.split(",")) if a.cuts else 0} whooshes)')


if __name__ == '__main__':
    main()
