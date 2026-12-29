"""Turn scene audio + visuals into a vertical 1080x1920 or horizontal 1920x1080 MP4 with karaoke subtitles.

Pure Python (Pillow + OpenCV + numpy) and the ffmpeg binary shipped by `imageio-ffmpeg`,
so it runs on Windows without a browser or a system ffmpeg.
"""
from __future__ import annotations

import logging
import math
import random
import subprocess
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from . import sound
from .direction import Stage
from .stage import ScenePlayer, transition, voice_envelope
from .toon import Look
from .tts import read_wav, write_wav

log = logging.getLogger("renderer")
FPS = 30
FONT_DIR = Path(__file__).parent / "fonts"
INK = (43, 45, 66)
PALETTES = [("#a8e6cf", "#dcedc1"), ("#cdb4db", "#ffc8dd"), ("#bde0fe", "#a2d2ff"), ("#ffe5b4", "#ffd6a5"),
            ("#caffbf", "#9bf6ff"), ("#1d3557", "#457b9d"), ("#ffd6e0", "#ffefcf"), ("#d0f4de", "#a9def9")]
NIGHT = {"#1d3557"}


@dataclass(frozen=True)
class Canvas:
    w: int = 1080
    h: int = 1920

    @property
    def wide(self) -> bool:
        return self.w > self.h

    @property
    def floor_y(self) -> int:
        return 800 if self.wide else 1380

    @property
    def subtitle_y(self) -> int:
        return 850 if self.wide else 1480

    @property
    def banner_y(self) -> int:
        return 20 if self.wide else 110


VERTICAL = Canvas()


@dataclass
class SceneInput:
    narration: str
    audio: Path
    kind: str = "builtin"            # builtin | stage | image | clip
    visual: Path | None = None
    on_screen_text: str = ""
    mood: str = "happy"
    stage: Stage | None = None       # directions for the drama cartoon; photos use its camera and effects


@dataclass
class RenderOptions:
    mascot_color: str = "#ff9f45"
    music: str = "synth"             # none | synth | file
    music_file: Path | None = None
    seed: int = 0
    canvas: Canvas = VERTICAL
    crf: int = 22
    preset: str = "veryfast"
    looks: dict[str, Look] = field(default_factory=dict)  # cast of the drama cartoon
    music_style: str = ""            # tense | epic | mystery | sad | funny; empty = the light old tune
    extra: dict = field(default_factory=dict)


def ffmpeg_exe() -> str:
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"


def hex2rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


@lru_cache(maxsize=32)
def font(size: int, weight: str = "Bold") -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT_DIR / f"FiraSans-{weight}.ttf"), size)


def nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s or "")


# ---------------- drawing (at 2x, then downscaled for smooth edges) ----------------
def gradient(top: str, bottom: str, c: Canvas) -> np.ndarray:
    t, b = np.array(hex2rgb(top), np.float32), np.array(hex2rgb(bottom), np.float32)
    ramp = np.linspace(0, 1, c.h, dtype=np.float32)[:, None]
    col = (t * (1 - ramp) + b * ramp).astype(np.uint8)
    return np.repeat(col[:, None, :], c.w, axis=1)  # H x W x 3 RGB


def draw_mascot(img: Image.Image, cx: float, cy: float, r: float, mood: str, body: str) -> None:
    """Round blob mascot. Drawn on a 2x canvas; all numbers are in that canvas' pixels."""
    d = ImageDraw.Draw(img)
    ink, bc = INK, hex2rgb(body)
    lw = max(2, int(r * 0.07))
    # shadow
    d.ellipse([cx - r * 0.9, cy + r * 0.92, cx + r * 0.9, cy + r * 1.12], fill=(0, 0, 0, 40))
    # arms
    arms = {"shrug": [(-1.25, -0.55), (1.25, -0.55)], "proud": [(-1.2, -0.9), (1.3, 0.15)],
            "wired": [(-1.3, -0.3), (1.3, -0.3)]}.get(mood, [(-1.25, 0.25), (1.25, 0.25)])
    for side, (ax, ay) in zip((-1, 1), arms):
        p0, p1 = (cx + side * r * 0.85, cy + r * 0.15), (cx + ax * r, cy + ay * r)
        d.line([p0, p1], fill=ink, width=int(r * 0.17))
        d.line([p0, p1], fill=bc, width=int(r * 0.09))
        for p, rr, col in ((p1, r * 0.085, ink), (p1, r * 0.045, bc)):
            d.ellipse([p[0] - rr, p[1] - rr, p[0] + rr, p[1] + rr], fill=col)
    # feet
    for side in (-1, 1):
        fx, fy = cx + side * r * 0.42, cy + r * 0.98
        d.ellipse([fx - r * 0.24, fy - r * 0.13, fx + r * 0.24, fy + r * 0.13], fill=bc, outline=ink, width=lw)
    # body
    d.ellipse([cx - r, cy - r * 0.95, cx + r, cy + r * 0.95], fill=bc, outline=ink, width=lw)
    d.ellipse([cx - r * 0.57, cy - r * 0.6, cx - r * 0.13, cy - r * 0.32], fill=(255, 255, 255, 90))
    for side in (-1, 1):  # cheeks
        x = cx + side * r * 0.55
        d.ellipse([x - r * 0.12, cy + r * 0.08, x + r * 0.12, cy + r * 0.32], fill=(255, 93, 115, 110))
    ex, ey, er = r * 0.33, cy - r * 0.15, r * 0.2
    for side in (-1, 1):
        x = cx + side * ex
        box = [x - er, ey - er, x + er, ey + er]
        if mood in ("relaxed", "proud"):
            d.arc([x - er * 0.75, ey - er * 0.2, x + er * 0.75, ey + er * 1.0], 200, 340, fill=ink, width=lw)
        elif mood == "wired":
            big = [x - er * 1.15, ey - er * 1.15, x + er * 1.15, ey + er * 1.15]
            d.ellipse(big, fill=(255, 255, 255), outline=ink, width=max(2, lw // 2))
            pts = [(x + (er * 0.05 + k * er * 0.016) * math.cos(k * 0.35),
                    ey + (er * 0.05 + k * er * 0.016) * math.sin(k * 0.35)) for k in range(60)]
            d.line(pts, fill=ink, width=max(2, int(r * 0.035)))
        elif mood == "bored":
            d.ellipse(box, fill=(255, 255, 255), outline=ink, width=max(2, lw // 2))
            pr = er * 0.45
            d.ellipse([x - pr, ey + er * 0.35 - pr, x + pr, ey + er * 0.35 + pr], fill=ink)
            d.rectangle([x - er * 1.1, ey - er * 1.15, x + er * 1.1, ey - er * 0.05], fill=bc)
            d.line([(x - er, ey - er * 0.05), (x + er, ey - er * 0.05)], fill=ink, width=max(2, lw // 2))
        else:
            k = 1.25 if mood == "shocked" else 1.0
            d.ellipse([x - er * k, ey - er * k, x + er * k, ey + er * k], fill=(255, 255, 255), outline=ink,
                      width=max(2, lw // 2))
            pr = er * (0.35 if mood == "shocked" else 0.55)
            px, py = x + er * 0.15, ey + er * 0.1
            d.ellipse([px - pr, py - pr, px + pr, py + pr], fill=ink)
            hr = pr * 0.35
            d.ellipse([px + er * 0.15 - hr, py - er * 0.2 - hr, px + er * 0.15 + hr, py - er * 0.2 + hr],
                      fill=(255, 255, 255))
    my = cy + r * 0.32
    if mood == "shocked":
        d.ellipse([cx - r * 0.1, my - r * 0.08, cx + r * 0.1, my + r * 0.18], fill=(141, 27, 61), outline=ink,
                  width=max(2, lw // 2))
    elif mood in ("proud", "wired"):
        d.chord([cx - r * 0.2, my - r * 0.26, cx + r * 0.2, my + r * 0.14], 15, 165, fill=(141, 27, 61),
                outline=ink, width=max(2, lw // 2))
    elif mood in ("happy", "relaxed"):
        d.arc([cx - r * 0.2, my - r * 0.26, cx + r * 0.2, my + r * 0.14], 20, 160, fill=ink, width=lw)
    elif mood == "shrug":
        d.line([(cx - r * 0.15, my), (cx - r * 0.05, my - r * 0.05), (cx + r * 0.05, my + r * 0.05),
                (cx + r * 0.15, my)], fill=ink, width=lw, joint="curve")
    else:
        d.line([(cx - r * 0.12, my), (cx + r * 0.12, my)], fill=ink, width=lw)
    if mood in ("worried", "bored"):
        sx, sy = cx + r * 0.78, cy - r * 0.5
        d.polygon([(sx, sy - r * 0.2), (sx + r * 0.11, sy + r * 0.02), (sx - r * 0.11, sy + r * 0.02)],
                  fill=(127, 209, 247))
        d.ellipse([sx - r * 0.11, sy - r * 0.06, sx + r * 0.11, sy + r * 0.15], fill=(127, 209, 247))


def wrap(draw: ImageDraw.ImageDraw, text: str, fnt, max_w: int) -> list[str]:
    lines, cur = [], ""
    for word in text.split():
        trial = f"{cur} {word}".strip()
        if draw.textlength(trial, font=fnt) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def builtin_scene(idx: int, text: str, mood: str, mascot_color: str, seed: int, c: Canvas = VERTICAL) -> np.ndarray:
    """Mascot + a big sign with the on-screen text. Returns BGR."""
    top, bottom = PALETTES[(idx + seed) % len(PALETTES)]
    base = Image.fromarray(gradient(top, bottom, c)).convert("RGBA")
    S, W, H = 2, c.w, c.h
    layer = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    rnd = random.Random(idx * 7 + seed)
    for _ in range(26):  # soft bubbles / stars
        x, y, rr = rnd.random() * W * S, rnd.random() * H * S, (10 + rnd.random() * 40) * S
        if top in NIGHT:
            d.regular_polygon((x, y, rr * 0.35), 5, fill=(255, 243, 176, 220))
        else:
            d.ellipse([x - rr, y - rr, x + rr, y + rr], fill=(255, 255, 255, 50))
    d.rectangle([0, c.floor_y * S, W * S, H * S], fill=(0, 0, 0, 20))
    # sign card
    text = nfc(text).strip()
    if text:
        fnt = font(110 * S, "Black")
        lines = wrap(d, text, fnt, 760 * S)
        while len(lines) > 3 and fnt.size > 60 * S:
            fnt = font(fnt.size - 8 * S, "Black")
            lines = wrap(d, text, fnt, 760 * S)
        lh = int(fnt.size * 1.18)
        box_h = lh * len(lines) + 90 * S
        y0 = (400 * S - box_h // 2) if c.wide else 430 * S
        rot = (rnd.random() - 0.5) * 4
        card = Image.new("RGBA", (900 * S, box_h + 40 * S), (0, 0, 0, 0))
        cd = ImageDraw.Draw(card)
        cd.rounded_rectangle([12 * S, 22 * S, 888 * S, box_h + 28 * S], 50 * S, fill=(0, 0, 0, 45))
        cd.rounded_rectangle([0, 0, 876 * S, box_h], 50 * S, fill=(255, 255, 255), outline=INK, width=10 * S)
        for i, ln in enumerate(lines):
            cd.text((438 * S, 45 * S + i * lh + lh // 2), ln, font=fnt, fill=INK, anchor="mm")
        card = card.rotate(rot, resample=Image.BICUBIC, expand=True)
        sign_x = (W * S - card.width) // 2 if not c.wide else (90 * S if idx % 2 == 0 else W * S - card.width - 90 * S)
        layer.alpha_composite(card, (sign_x, max(0, y0)))
        mascot_y = min(1170 * S, y0 + box_h + 330 * S)
    else:
        mascot_y = 1000 * S
    mascot_x = W * S / 2
    if c.wide:  # sign on one side, mascot on the other, swapping every scene
        mascot_y = 570 * S
        if text:
            mascot_x = (W - 470) * S if idx % 2 == 0 else 470 * S
    draw_mascot(layer, mascot_x, mascot_y, 240 * S, mood, mascot_color)
    layer = layer.resize((W, H), Image.LANCZOS)
    base.alpha_composite(layer)
    return cv2.cvtColor(np.array(base.convert("RGB")), cv2.COLOR_RGB2BGR)


def cover(img: np.ndarray, w: int, h: int) -> np.ndarray:
    ih, iw = img.shape[:2]
    s = max(w / iw, h / ih)
    nw, nh = int(round(iw * s)), int(round(ih * s))
    r = cv2.resize(img, (nw, nh), interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC)
    x0, y0 = (nw - w) // 2, (nh - h) // 2
    return np.ascontiguousarray(r[y0:y0 + h, x0:x0 + w])


def bottom_shade(frame: np.ndarray) -> None:
    """Darken the bottom third in place so subtitles stay readable over photos."""
    H = frame.shape[0]
    y0 = int(H * 0.62)
    ramp = np.linspace(1.0, 0.45, H - y0, dtype=np.float32)[:, None, None]
    frame[y0:] = (frame[y0:].astype(np.float32) * ramp).astype(np.uint8)


def rgba_text_card(text: str, W: int = 1080, size: int = 92) -> np.ndarray:
    """Top banner for image/clip scenes. Premultiplied BGRA."""
    text = nfc(text).strip()
    img = Image.new("RGBA", (W, 300), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    fnt = font(size, "Black")
    while d.textlength(text, font=fnt) > W - 160 and fnt.size > 48:
        fnt = font(fnt.size - 4, "Black")
    tw = d.textlength(text, font=fnt)
    d.rounded_rectangle([(W - tw) / 2 - 46, 70, (W + tw) / 2 + 46, 70 + fnt.size + 64], 40,
                        fill=(255, 255, 255, 242), outline=INK, width=9)
    d.text((W / 2, 70 + (fnt.size + 64) / 2), text, font=fnt, fill=INK, anchor="mm")
    return premul_bgra(img)


def premul_bgra(img: Image.Image) -> np.ndarray:
    a = np.array(img).astype(np.uint16)
    rgb = a[:, :, :3] * a[:, :, 3:4] // 255
    out = np.dstack([rgb[:, :, 2], rgb[:, :, 1], rgb[:, :, 0], a[:, :, 3]]).astype(np.uint8)
    return out


def over(dst: np.ndarray, src: np.ndarray, y: int) -> None:
    h = min(src.shape[0], dst.shape[0] - y)
    roi = dst[y:y + h]
    s = src[:h]
    a = s[:, :, 3:4].astype(np.uint16)
    roi[:] = (s[:, :, :3].astype(np.uint16) + roi.astype(np.uint16) * (255 - a) // 255).astype(np.uint8)


# ---------------- subtitles ----------------
def word_times(narration: str, dur: float, per_line: int = 4) -> tuple[list[str], list[tuple[float, float]], list[list[int]]]:
    words = nfc(narration).split()
    if not words:
        return [], [], []
    weights = [len(w) + 2 + (6 if w[-1] in ".?!…:,;" else 0) for w in words]
    total = sum(weights)
    t, times = 0.0, []
    for w in weights:
        times.append((t, t + dur * w / total))
        t += dur * w / total
    groups, cur = [], []
    for i, w in enumerate(words):
        cur.append(i)
        if len(cur) == per_line or w[-1] in ".?!…:,;" or i == len(words) - 1:
            groups.append(cur)
            cur = []
    return words, times, groups


def subtitle_card(words: list[str], idxs: list[int], hi: int, W: int = 1080) -> np.ndarray:
    img = Image.new("RGBA", (W, 260), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    line = " ".join(words[i] for i in idxs)
    fnt = font(80, "Bold")
    while d.textlength(line, font=fnt) > W - 120 and fnt.size > 40:
        fnt = font(fnt.size - 4, "Bold")
    space = d.textlength(" ", font=fnt)
    x = (W - d.textlength(line, font=fnt)) / 2
    base_y = 130
    for i in idxs:
        w = words[i]
        adv = d.textlength(w, font=fnt)
        if i == hi:
            d.rounded_rectangle([x - 14, base_y - fnt.size * 0.62, x + adv + 14, base_y + fnt.size * 0.5], 18,
                                fill=(255, 209, 102))
            d.text((x, base_y), w, font=fnt, fill=INK, anchor="lm")
        else:
            d.text((x, base_y), w, font=fnt, fill=(255, 255, 255), anchor="lm", stroke_width=7, stroke_fill=INK)
        x += adv + space
    return premul_bgra(img)


# ---------------- audio ----------------
def load_voices(scenes: list[SceneInput]) -> tuple[list[np.ndarray], int]:
    pcm_list, sr = [], None
    for sc in scenes:
        pcm, s = read_wav(sc.audio)
        if sr is None:
            sr = s
        elif s != sr:  # resample to the first scene's rate
            n = int(len(pcm) * sr / s)
            pcm = np.interp(np.linspace(0, len(pcm) - 1, n), np.arange(len(pcm)), pcm).astype(np.int16)
        pcm_list.append(pcm)
    return pcm_list, sr


def build_audio(pcm_list: list[np.ndarray], sr: int, out: Path, music: str, style: str = "",
                events: list[tuple[float, str, float]] = ()) -> tuple[list[float], float]:
    """Voice + effects at their moments + music. `events` are (second in the video, sound, volume)."""
    durs = [len(p) / sr for p in pcm_list]
    voice = np.concatenate(pcm_list).astype(np.float32) / 32768
    mix = voice.copy()
    level = float(np.sqrt(np.mean(voice ** 2))) + 1e-4  # effects and music are set against how loud the voice is
    t0 = 0
    ready: dict[str, np.ndarray] = {}
    for at, name, vol in events:
        if name not in ready:
            ready[name] = sound.sfx(name, sr).astype(np.float32)
        i = max(0, int(at * sr))
        w = ready[name][:max(0, len(mix) - i)]
        mix[i:i + len(w)] += 5.0 * level * vol * w
    for p in pcm_list if not events else []:  # soft "pop" at each cut
        n = int(sr * 0.08)
        tt = np.arange(n) / sr
        mix[t0:t0 + n] += 0.2 * np.sin(2 * np.pi * (600 + 900 * tt / 0.08) * tt) * np.exp(-tt * 40)
        t0 += len(p)
    if music == "synth" and style:
        bed = sound.music(style, len(mix) / sr + 0.01, sr)[:len(mix)]
        mix += bed * (0.21 * level / (float(np.sqrt(np.mean(bed ** 2))) + 1e-6))
    elif music == "synth":
        notes = np.array([261.63, 329.63, 392.0, 523.25, 392.0, 329.63])
        tt = np.arange(int(sr * 0.25 * len(notes))) / sr  # one bar, repeated: cheap even for 20 minutes
        freq = notes[(tt / 0.25).astype(int) % len(notes)]
        env = np.exp(-(tt % 0.25) * 9)
        note_t = tt % 0.25
        bar = 0.04 * env * (np.sin(2 * np.pi * freq * note_t) + 0.4 * np.sin(4 * np.pi * freq * note_t))
        mix += np.resize(bar.astype(np.float32), len(mix))
    if events:  # phone loudness: lift a quiet voice, and round off peaks instead of clipping them
        mix *= min(2.5, max(1.0, 0.13 / level))
        big = np.abs(mix) > 0.7
        mix[big] = np.sign(mix[big]) * (0.7 + 0.27 * np.tanh((np.abs(mix[big]) - 0.7) / 0.27))
    write_wav(out, (np.clip(mix, -1, 1) * 32767).astype(np.int16), sr)
    return durs, sum(durs)


# ---------------- main ----------------
def load_clip_frames(path: Path, c: Canvas, max_frames: int = 30 * 12) -> tuple[list[np.ndarray], float]:
    cap = cv2.VideoCapture(str(path))
    fps = cap.get(cv2.CAP_PROP_FPS) or 24
    frames = []
    while len(frames) < max_frames:
        ok, f = cap.read()
        if not ok:
            break
        frames.append(cover(f, c.w, c.h))
    cap.release()
    if not frames:
        raise RuntimeError(f"Không đọc được clip {path.name}")
    return frames, fps


def _player(sc: SceneInput, idx: int, count: int, pcm: np.ndarray, sr: int, dur: float, opts: RenderOptions) -> ScenePlayer | None:
    """The drama cartoon (or a photo filmed the same way) for one scene; None = the older simple pictures."""
    if sc.stage is None or sc.kind not in ("stage", "image"):
        return None
    voice = voice_envelope(pcm, sr)
    _, times, groups = word_times(sc.narration, max(dur - 0.4, 0.5))
    words = nfc(sc.narration).split()
    pauses = []
    for g in groups:
        if words[g[-1]][-1] in ".?!…:,;":  # move the estimated pause to the quietest moment around it
            at = int((times[g[-1]][1] + 0.1) * FPS)
            lo, hi = max(0, at - 9), min(len(voice), at + 10)
            pauses.append((lo + int(np.argmin(voice[lo:hi]))) / FPS if hi > lo else at / FPS)
    c = opts.canvas
    return ScenePlayer(sc.stage, opts.looks, c.w, c.h, dur, text=nfc(sc.on_screen_text), pauses=sorted(pauses), voice=voice,
                       idx=idx, seed=opts.seed, font_file=str(FONT_DIR / "FiraSans-Black.ttf"),
                       image=sc.visual if sc.kind == "image" else None)


def render(scenes: list[SceneInput], out: Path, opts: RenderOptions, on_progress=None) -> float:
    c = opts.canvas
    W, H = c.w, c.h
    out.parent.mkdir(parents=True, exist_ok=True)
    audio_path = out.with_name("audio.wav")
    music_mode = "synth" if opts.music == "synth" else "none"
    voices, sr = load_voices(scenes)
    durs = [len(p) / sr for p in voices]
    starts = np.cumsum([0.0] + durs)
    players = [_player(sc, si, len(scenes), voices[si], sr, durs[si], opts) for si, sc in enumerate(scenes)]
    events = [(starts[si] + at, name, vol) for si, p in enumerate(players) if p for at, name, vol in p.sounds]
    durs, total = build_audio(voices, sr, audio_path, music_mode, opts.music_style, events)
    del voices
    cmd = [ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}",
           "-r", str(FPS), "-i", "-", "-i", str(audio_path)]
    if opts.music == "file" and opts.music_file:
        cmd += ["-stream_loop", "-1", "-i", str(opts.music_file), "-filter_complex",
                "[2:a]volume=0.12[m];[1:a][m]amix=inputs=2:duration=first:dropout_transition=0[a]",
                "-map", "0:v", "-map", "[a]"]
    cmd += ["-c:v", "libx264", "-preset", opts.preset, "-crf", str(opts.crf), "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", str(out)]
    ff = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    prev_last = None
    try:
        for si, sc in enumerate(scenes):
            n = int(round(starts[si + 1] * FPS)) - int(round(starts[si] * FPS))
            clip_frames, clip_fps, layer, banner = None, 24.0, None, None
            player, players[si] = players[si], None  # free each background once its scene is done
            if player is not None:
                player.open()
            elif sc.kind == "clip" and sc.visual:
                clip_frames, clip_fps = load_clip_frames(sc.visual, c)
            elif sc.kind == "image" and sc.visual:
                layer = cover(cv2.imdecode(np.fromfile(str(sc.visual), np.uint8), cv2.IMREAD_COLOR), W, H)
            else:
                layer = builtin_scene(si, sc.on_screen_text, sc.mood, opts.mascot_color, opts.seed, c)
            photo = player is None and sc.kind in ("image", "clip")
            if photo and sc.on_screen_text:
                banner = rgba_text_card(sc.on_screen_text, W)
            words, times, groups = word_times(sc.narration, max(durs[si] - 0.4, 0.5), 7 if c.wide else 4)
            cache: dict = {}
            last = None
            for k in range(n):
                t = k / FPS
                if player is not None:
                    frame = player.frame(k)
                elif clip_frames is not None:
                    frame = clip_frames[int(t * clip_fps) % len(clip_frames)].copy()
                else:
                    z = 1.02 + 0.06 * (k / max(n - 1, 1))
                    bob = 0 if photo else 6 * math.sin(2 * math.pi * t * 1.2)
                    cx, cy = W / 2, H * 0.45
                    A = np.float32([[z, 0, W / 2 - z * cx], [0, z, H / 2 - z * cy + bob]])
                    frame = cv2.warpAffine(layer, A, (W, H), flags=cv2.INTER_LINEAR,
                                           borderMode=cv2.BORDER_REFLECT)
                if photo:
                    bottom_shade(frame)
                if banner is not None:
                    p = min(1.0, k / 7)
                    bs = 0.75 + 0.25 * (1 - (1 - p) ** 3)
                    b = banner if p >= 1 else cv2.resize(banner, None, fx=bs, fy=bs)
                    pad = np.zeros((300, W, 4), np.uint8)
                    y0, x0 = (300 - b.shape[0]) // 2, (W - b.shape[1]) // 2
                    pad[y0:y0 + b.shape[0], x0:x0 + b.shape[1]] = b
                    over(frame, pad, c.banner_y)
                if words:
                    ts = t - 0.1
                    hi = next((i for i, (a, e) in enumerate(times) if a <= ts < e),
                              len(words) - 1 if ts >= times[-1][1] else 0)
                    g = next((gi for gi, grp in enumerate(groups) if hi in grp), 0)
                    if (g, hi) not in cache:
                        cache[(g, hi)] = subtitle_card(words, groups[g], hi, W)
                    over(frame, cache[(g, hi)], c.subtitle_y)
                if player is not None:
                    if prev_last is not None:
                        frame = transition(prev_last, frame, k, player.entry)
                elif prev_last is not None and k < 6:
                    frame = cv2.addWeighted(prev_last, 1 - (k + 1) / 7, frame, (k + 1) / 7, 0)
                ff.stdin.write(frame.tobytes())
                last = frame
            prev_last = last
            if on_progress:
                on_progress(si + 1, len(scenes))
        ff.stdin.close()
        err = ff.stderr.read().decode(errors="replace")
        if ff.wait() != 0:
            raise RuntimeError(f"ffmpeg lỗi: {err[-400:]}")
    finally:
        if ff.poll() is None:
            ff.kill()
    return total


def make_preview(src: Path, out: Path, duration: float, max_mb: float = 44) -> Path:
    """A smaller copy that fits Telegram's bot upload limit (long videos only)."""
    kbps = max(120, int(max_mb * 8000 / max(duration, 1)) - 72)
    cmd = [ffmpeg_exe(), "-y", "-loglevel", "error", "-i", str(src), "-vf", "scale='if(gt(iw,ih),854,-2)':'if(gt(iw,ih),-2,854)'",
           "-r", "24", "-c:v", "libx264", "-preset", "veryfast", "-b:v", f"{min(kbps, 900)}k",
           "-maxrate", f"{min(kbps, 900)}k", "-bufsize", f"{min(kbps, 900) * 2}k", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "64k", "-ac", "1", "-movflags", "+faststart", str(out)]
    r = subprocess.run(cmd, stderr=subprocess.PIPE)
    if r.returncode != 0:
        raise RuntimeError(f"ffmpeg lỗi khi tạo bản xem trước: {r.stderr.decode(errors='replace')[-300:]}")
    return out
