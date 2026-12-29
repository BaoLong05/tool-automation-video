"""Sound effects and background music made with numpy, so there are no files to license."""
from __future__ import annotations

import numpy as np


def _t(sr, sec):
    return np.arange(int(sr * sec), dtype=np.float32) / sr


def _noise(n, seed=0):
    return np.random.default_rng(seed).uniform(-1, 1, n).astype(np.float32)


def _low(x, k):
    """Cheap low-pass: moving average of k samples."""
    k = max(1, int(k))
    c = np.cumsum(np.concatenate([np.zeros(k, np.float64), x]))
    return ((c[k:] - c[:-k]) / k).astype(np.float32)


def _sweep(sr, sec, f0, f1):
    t = _t(sr, sec)
    f = f0 * (f1 / f0) ** (t / sec)
    return np.sin(2 * np.pi * np.cumsum(f) / sr), t


def sfx(name: str, sr: int) -> np.ndarray:
    if name == "boom":
        s, t = _sweep(sr, 1.1, 130, 32)
        return 0.9 * s * np.exp(-t * 4) + 0.35 * _low(_noise(len(t)), sr / 1500) * np.exp(-t * 14)
    if name == "hit":
        s, t = _sweep(sr, 0.35, 210, 60)
        return 0.6 * s * np.exp(-t * 13) + 0.25 * _noise(len(t), 1) * np.exp(-t * 45)
    if name == "whoosh":
        t = _t(sr, 0.45)
        n = _noise(len(t), 2)
        env = np.sin(np.pi * t / 0.45) ** 2
        return 0.55 * (_low(n, sr / 5000) - _low(n, sr / 700)) * env
    if name == "riser":
        s, t = _sweep(sr, 1.1, 180, 900)
        return (0.13 * s + 0.2 * _low(_noise(len(t), 3), 4)) * (t / 1.1) ** 2.2
    if name == "thunder":
        t = _t(sr, 2.2)
        n = _low(_low(_noise(len(t), 4), sr / 420), sr / 420)
        rumble = 5.5 * n * (np.exp(-t * 1.7) * (1 + 0.6 * np.sin(17 * t)))
        return rumble + 0.35 * _noise(len(t), 5) * np.exp(-t * 26)
    if name == "heartbeat":
        t = _t(sr, 0.9)
        return sum(0.8 * np.sin(2 * np.pi * 52 * (t - d)) * np.exp(-(t - d) * 16) * (t >= d) for d in (0.0, 0.26))
    if name == "alarm":
        t = _t(sr, 1.0)
        return 0.13 * np.sign(np.sin(2 * np.pi * (620 + 180 * (np.sin(2 * np.pi * 2 * t) > 0)) * t)) * np.minimum(1, (1.0 - t) * 12)
    if name == "sparkle":
        t = _t(sr, 0.8)
        return sum(0.09 * np.sin(2 * np.pi * f * (t - i * 0.07)) * np.exp(-(t - i * 0.07) * 9) * (t >= i * 0.07)
                   for i, f in enumerate((1319, 1568, 2093, 2637, 3136)))
    if name == "glitch":
        t = _t(sr, 0.35)
        gate = (_noise(24, 6) > 0)[np.minimum((t / 0.35 * 24).astype(int), 23)]
        return 0.16 * np.sign(np.sin(2 * np.pi * 940 * t * (1 + gate))) * gate
    if name == "rain":
        t = _t(sr, 1.5)
        n = _noise(len(t), 7)
        return 0.05 * (n - _low(n, 6)) + 0.05 * _low(n, 10)
    if name == "pop":
        s, t = _sweep(sr, 0.09, 500, 1300)
        return 0.25 * s * np.exp(-t * 35)
    raise KeyError(name)


_A = 220.0
STYLES = {  # bpm, chord roots in semitones from A (one bar each), chord shape
    "tense": (112, [0, 0, -4, -5], (0, 3, 7)),
    "epic": (100, [0, -4, 3, -2], (0, 3, 7)),
    "mystery": (84, [0, 1, 0, -1], (0, 3, 6)),
    "sad": (72, [0, -4, 3, -5], (0, 3, 7)),
    "funny": (124, [3, 8, 10, 3], (0, 4, 7)),
}


def music(style: str, sec: float, sr: int) -> np.ndarray:
    """A looping bed that slowly gets stronger towards the end."""
    bpm, roots, shape = STYLES.get(style, STYLES["tense"])
    beat = 60 / bpm
    n_bar = int(sr * beat * 4)
    loop = np.zeros(n_bar * len(roots), np.float32)

    def put(at, wave):
        i = int(at * sr)
        idx = (i + np.arange(len(wave))) % len(loop)
        np.add.at(loop, idx, wave.astype(np.float32))

    def tone(f, d, decay, amp, bright=0.3):
        t = _t(sr, d)
        w = np.sin(2 * np.pi * f * t) + bright * np.sin(4 * np.pi * f * t) + bright * 0.5 * np.sin(6 * np.pi * f * t)
        return amp * w * np.exp(-t * decay) * np.minimum(1, t * 200) * np.minimum(1, (d - t) * 60)

    for b, root in enumerate(roots):
        t0 = b * beat * 4
        f = _A * 2 ** (root / 12)
        pad = _t(sr, beat * 4)
        env = np.minimum(1, np.minimum(pad * 4, (beat * 4 - pad) * 4))
        for k, semi in enumerate(shape):  # detuned strings
            g = f * 2 ** (semi / 12) * (0.5 if style in ("tense", "mystery") else 1)
            put(t0, 0.022 * env * (np.sin(2 * np.pi * g * pad) + np.sin(2 * np.pi * g * 1.006 * pad) + 0.35 * np.sin(4 * np.pi * g * pad)))
        if style in ("tense", "epic"):
            for e in range(8):
                put(t0 + e * beat / 2, tone(f / 4, beat * 0.45, 7, 0.13 if e % 4 else 0.17, 0.5))
            for q in range(4):
                put(t0 + q * beat, 0.28 * sfx("hit", sr) * (1.2 if q % 2 == 0 else 0.6))
            for e in range(16 if style == "tense" else 8):
                d = _t(sr, 0.05)
                put(t0 + e * beat / (4 if style == "tense" else 2), 0.018 * _noise(len(d), e) * np.exp(-d * 90))
        if style == "epic":
            for i, e in enumerate((0, 1.5, 3)):
                put(t0 + e * beat, tone(f * 2 ** (shape[i] / 12) * 2, beat * 1.4, 3, 0.05, 0.6))
        elif style == "mystery":
            for i, e in enumerate((0, 1.5, 2.5)):
                put(t0 + e * beat, tone(f * 2 * 2 ** (shape[i] / 12), 1.6, 2.6, 0.055, 0.12))
            put(t0, 0.35 * sfx("heartbeat", sr))
        elif style == "sad":
            for i in range(8):
                put(t0 + i * beat / 2, tone(f * 2 ** (shape[(0, 1, 2, 1)[i % 4]] / 12) * (2 if i % 4 == 2 else 1), 1.3, 3, 0.07, 0.18))
        elif style == "funny":
            for q in range(4):
                put(t0 + q * beat, tone(f / 2 * (1 if q % 2 == 0 else 1.5), 0.2, 14, 0.13, 0.5))
                for semi in shape:
                    put(t0 + (q + 0.5) * beat, tone(f * 2 ** (semi / 12), 0.14, 20, 0.05, 0.4))
            for i, e in enumerate((0, 0.75, 1.5, 2, 3)):
                put(t0 + e * beat, tone(f * 2 * 2 ** (shape[i % 3] / 12), 0.25, 11, 0.055, 0.25))
    n = int(sec * sr)
    out = np.resize(loop, n)
    return out * np.linspace(0.75, 1.15, n, dtype=np.float32)
