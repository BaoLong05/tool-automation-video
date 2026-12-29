"""How a line is delivered: pauses, pace from sentence to sentence, and the colour of the voice.

A voice model reads a paragraph evenly, which is what makes it sound like a machine. Free local voices are
therefore read sentence by sentence with a storyteller's pauses, and every voice can be given a character
(deeper, warmer, closer) with ordinary studio processing in ffmpeg.
"""
from __future__ import annotations

import re
import subprocess

import numpy as np

# label, semitones, pause length, pace, ffmpeg filters
CHARACTERS: dict[str, tuple[str, float, float, float, str]] = {
    "natural": ("Nguyên bản", 0.0, 1.0, 1.0, ""),
    "story": ("Kể chuyện: ấm, trầm nhẹ", -0.7, 1.0, 1.0,
              "highpass=f=60,lowshelf=f=170:g=2.5,equalizer=f=330:t=q:w=1:g=-2,equalizer=f=3200:t=q:w=1:g=2,deesser=i=0.25,"
              "acompressor=threshold=-22dB:ratio=2.5:attack=8:release=130"),
    "cinema": ("Trailer phim: trầm, dày, uy lực", -2.0, 1.25, 0.94,
               "highpass=f=50,lowshelf=f=150:g=4,equalizer=f=360:t=q:w=1:g=-3,equalizer=f=2800:t=q:w=1:g=3,deesser=i=0.3,"
               "acompressor=threshold=-24dB:ratio=4:attack=5:release=150,aecho=0.95:0.5:29|47:0.09|0.05"),
    "suspense": ("Hồi hộp: thì thầm, gần tai", -1.2, 1.5, 0.92,
                 "highpass=f=70,lowshelf=f=180:g=2,equalizer=f=400:t=q:w=1:g=-3,equalizer=f=5000:t=q:w=0.8:g=3.5,deesser=i=0.4,"
                 "acompressor=threshold=-28dB:ratio=4:attack=4:release=180"),
    "radio": ("Phát thanh viên: rõ, chắc", -0.3, 0.8, 1.03,
              "highpass=f=80,lowshelf=f=160:g=2,equalizer=f=300:t=q:w=1:g=-2,equalizer=f=3800:t=q:w=1:g=3,deesser=i=0.3,"
              "acompressor=threshold=-24dB:ratio=4:attack=4:release=90"),
    "young": ("Trẻ trung: sáng, nhanh", 1.0, 0.75, 1.07,
              "highpass=f=90,equalizer=f=300:t=q:w=1:g=-1.5,highshelf=f=5000:g=2.5,acompressor=threshold=-22dB:ratio=3:attack=6:release=90"),
}
DEFAULT = "story"
PAUSE = {".": 0.34, "!": 0.36, "?": 0.44, "…": 0.62, ":": 0.26, ";": 0.26}
LEVEL = 0.085  # every line leaves at the same loudness (about -21 dBFS), whatever voice read it


def get(name: str) -> tuple[str, float, float, float, str]:
    return CHARACTERS.get(name) or CHARACTERS["natural"]


def phrases(text: str) -> list[str]:
    """Sentences, with very short ones joined to a neighbour: models stumble on a word or two alone."""
    text = re.sub(r"\.{3,}", "…", text)
    parts = [p for p in re.split(r"(?<=[.!?…:;])\s+|(?<=[.!?…][\"'”’])\s+", text) if re.search(r"\w", p)]
    out: list[str] = []
    for p in parts:
        if out and len(out[-1].split()) < 4:
            out[-1] += f" {p}"
        else:
            out.append(p)
    if len(out) > 1 and len(out[-1].split()) < 2:
        out[-2:] = [f"{out[-2]} {out[-1]}"]
    return out


def _end(phrase: str) -> str:
    m = re.search(r"([.!?…:;])[\"'”’)]*$", phrase)
    return m.group(1) if m else "."


def pace(phrase: str) -> float:
    """Exclamations rush, trailing thoughts and short punchlines take their time."""
    k = {"!": 1.05, "…": 0.93, "?": 0.98}.get(_end(phrase), 1.0)
    return k * (0.95 if len(phrase.split()) <= 5 else 1.0)


def trim(x: np.ndarray, sr: int) -> np.ndarray:
    """Cut the silence a model leaves around a sentence, so that pauses are ours to choose."""
    n = max(1, int(sr * 0.01))
    if len(x) < n * 4:
        return x
    env = np.sqrt((x[:len(x) // n * n].astype(np.float32).reshape(-1, n) ** 2).mean(1))
    loud = np.flatnonzero(env > max(60.0, env.max() * 0.02))
    if not len(loud):
        return x
    return x[max(0, (loud[0] - 3) * n):min(len(x), (loud[-1] + 6) * n)]


def join(parts: list[tuple[str, np.ndarray]], sr: int, stretch: float) -> np.ndarray:
    out: list[np.ndarray] = []
    for i, (phrase, pcm) in enumerate(parts):
        out.append(trim(pcm, sr))
        if i < len(parts) - 1:
            out.append(np.zeros(int(sr * PAUSE[_end(phrase)] * stretch), pcm.dtype))
    return np.concatenate(out)


def colour(pcm: np.ndarray, sr: int, name: str, ffmpeg: str) -> np.ndarray:
    """Apply a character. The length stays the same, so subtitles still fit."""
    _, semitones, _, _, chain = get(name)
    if not chain or not len(pcm):
        return pcm
    r = 2 ** (semitones / 12)  # lowers the pitch and the size of the throat together, like a bigger person
    shift = f"asetrate={round(sr * r)},aresample={sr},atempo={1 / r:.5f}," if semitones else ""
    fmt = ["-f", "s16le", "-ar", str(sr), "-ac", "1"]
    p = subprocess.run([ffmpeg, "-v", "error", *fmt, "-i", "-", "-af", shift + chain, *fmt, "-"],
                       input=pcm.astype(np.int16).tobytes(), capture_output=True)
    if p.returncode or not p.stdout:
        raise RuntimeError(f"Không xử lý được chất giọng: {p.stderr.decode(errors='replace')[-200:]}")
    x = np.frombuffer(p.stdout, np.int16).astype(np.float32) / 32768
    x = np.pad(x, (0, max(0, len(pcm) - len(x))))[:len(pcm)]
    voiced = x[np.abs(x) > 0.01]
    if len(voiced):
        x = x * min(6.0, LEVEL * 1.35 / float(np.sqrt(np.mean(voiced ** 2))))
    big = np.abs(x) > 0.75
    x[big] = np.sign(x[big]) * (0.75 + 0.2 * np.tanh((np.abs(x[big]) - 0.75) / 0.2))
    return (x * 32767).astype(np.int16)
