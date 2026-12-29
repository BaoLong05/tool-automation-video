"""Plays one scene of the drama cartoon: camera shots, acting, effects, slammed-in text and the sounds they make.

A scene is cut into shots of 1.5-3 seconds at the pauses of the narration, so the picture keeps changing:
the directed camera first, then close-ups and reactions. `ScenePlayer.frame(k)` returns finished frames;
`ScenePlayer.sounds` lists (second, effect, volume) for the audio mix.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from . import sets
from .direction import Stage
from .toon import INK, Look, Pen, State, back_out, draw_actor, ease, rgb

FPS = 30


def bgr(c: str) -> tuple:
    return rgb(c)[::-1]


def blend(dst: np.ndarray, src: np.ndarray, x: int, y: int) -> None:
    """Put a premultiplied BGRA picture onto a BGR frame; parts outside the frame are cut off."""
    h, w = src.shape[:2]
    x0, y0, x1, y1 = max(0, x), max(0, y), min(dst.shape[1], x + w), min(dst.shape[0], y + h)
    if x1 <= x0 or y1 <= y0:
        return
    s = src[y0 - y:y1 - y, x0 - x:x1 - x]
    roi = dst[y0:y1, x0:x1]
    inv = cv2.cvtColor(255 - s[:, :, 3], cv2.COLOR_GRAY2BGR)
    dst[y0:y1, x0:x1] = cv2.add(cv2.multiply(roi, inv, scale=1 / 255), cv2.cvtColor(s, cv2.COLOR_BGRA2BGR))


def premul(img: Image.Image) -> np.ndarray:
    a = np.array(img).astype(np.uint16)
    c = (a[:, :, :3] * a[:, :, 3:4] // 255).astype(np.uint8)
    return np.dstack([c[:, :, 2], c[:, :, 1], c[:, :, 0], a[:, :, 3].astype(np.uint8)])


def slam_text(text: str, w: int, accent: str, font_file: str, size: int = 150) -> np.ndarray:
    """Big poster lettering: thick outline, solid side, last line in the accent colour."""
    text = text.upper()
    probe = ImageDraw.Draw(Image.new("L", (8, 8)))
    max_w = w * 0.88
    while True:
        f = ImageFont.truetype(font_file, size)
        lines, cur = [], ""
        for word in text.split():
            trial = f"{cur} {word}".strip()
            if not cur or probe.textlength(trial, font=f) <= max_w:
                cur = trial
            else:
                lines.append(cur)
                cur = word
        lines.append(cur)
        widest = max(probe.textlength(ln, font=f) for ln in lines)
        if (len(lines) <= 2 and widest <= max_w) or size <= 60:
            break
        size -= 6
    if len(lines) == 2:  # balance: avoid one short leftover word
        words = text.split()
        best = min(range(1, len(words)), key=lambda i: abs(probe.textlength(" ".join(words[:i]), font=f) - probe.textlength(" ".join(words[i:]), font=f)))
        lines = [" ".join(words[:best]), " ".join(words[best:])]
        if max(probe.textlength(ln, font=f) for ln in lines) > max_w:
            f = ImageFont.truetype(font_file, int(size * 0.88))
            size = int(size * 0.88)
    lh, pad, o = int(size * 1.2), int(size * 0.42), max(6, int(size * 0.085))
    img = Image.new("RGBA", (w, lh * len(lines) + pad * 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    ink = tuple(rgb(INK))
    for layer in range(3):
        for i, ln in enumerate(lines):
            x, y = w / 2, pad + lh * i + lh / 2
            if layer == 0:
                for k in range(o * 2, 0, -3):
                    d.text((x + k * 0.55, y + k), ln, font=f, fill=ink, anchor="mm", stroke_width=o, stroke_fill=ink)
            elif layer == 1:
                d.text((x, y), ln, font=f, fill=ink, anchor="mm", stroke_width=o, stroke_fill=ink)
            else:
                d.text((x, y), ln, font=f, fill=tuple(rgb(accent if i == len(lines) - 1 else "#ffffff")), anchor="mm")
    return premul(img)


@dataclass
class Shot:
    start: float
    end: float
    kind: str               # wide | close | low
    move: str
    target: int = 0


@dataclass
class Placed:
    cue: object
    look: Look
    x: float
    y: float
    h: float
    face: int               # 1 looks right, -1 looks left


def _shake(t: float, seed: int = 0) -> tuple[float, float]:
    return (math.sin(t * 71 + seed) + 0.6 * math.sin(t * 113 + 2 * seed), math.cos(t * 83 + seed) + 0.6 * math.sin(t * 131))


class ScenePlayer:
    def __init__(self, stage: Stage, looks: dict[str, Look], w: int, h: int, dur: float, *, text: str = "",
                 pauses: list[float] | None = None, voice: np.ndarray | None = None, idx: int = 0, seed: int = 0,
                 font_file: str = "", image=None):
        self.st, self.w, self.h, self.dur, self.idx = stage, w, h, dur, idx
        self.voice = voice if voice is not None else np.zeros(1, np.float32)
        self.rnd = random.Random(seed * 131 + idx)
        self.seed = seed + idx
        self.u = min(w, h) / 1080
        self.photo, self.image, self.set_seed = image is not None, image, seed
        k = 0.07 if self.photo else sets.MARGIN
        self.mx, self.my = int(w * k), int(h * k)
        self.bg = None
        self.soft = None  # out-of-focus copy for close-ups, made when needed
        self.fx = set(stage.effects)
        self.mul = sets.actor_mul(stage.light)
        self.rim = sets.light_of(stage.light)[2]
        self.actors = [] if self.photo else self._place(looks)
        self.speaker = self._speaker()
        self.shots = self._cut(pauses or [])
        self.turn = self._turn()
        accent = "#ff4d5e" if stage.light in ("day", "dream", "sunset") and stage.location != "void" else "#ffd60a"
        self.text = slam_text(text, w, accent, font_file, int((150 if h > w else 118) * self.u)) if text.strip() else None
        has_turn = any(a.cue.then_mood or a.cue.then_action for a in self.actors)
        self.text_at = self.turn if has_turn and idx > 0 else 0.12
        self.text_end = max(self.text_at + 2.4, dur * 0.72)
        self.tilt = math.radians(self.rnd.choice((-4, -3, 3, 4)))
        self.red = None
        self.sounds = self._sounds(has_turn)
        self.entry = "whip" if idx % 3 else ("flash" if self.fx & {"impact", "lightning", "alarm"} or idx % 2 else "black")

    def open(self) -> None:
        """Make the big pictures. Done right before playing, so a long video never holds them all in memory."""
        if self.photo:
            img = cv2.imdecode(np.fromfile(str(self.image), np.uint8), cv2.IMREAD_COLOR)
            if img is None:
                raise RuntimeError(f"Không đọc được ảnh {self.image}")
            w, h = self.w + 2 * self.mx, self.h + 2 * self.my
            s = max(w / img.shape[1], h / img.shape[0])
            img = cv2.resize(img, (max(w, round(img.shape[1] * s)), max(h, round(img.shape[0] * s))), interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC)
            y, x = (img.shape[0] - h) // 2, (img.shape[1] - w) // 2
            self.bg = np.ascontiguousarray(img[y:y + h, x:x + w])
        else:
            self.bg = sets.paint_set(self.st.location, self.st.light, self.w, self.h, seed=self.set_seed)
        self.vig = self._vignette()

    # ---- set-up ----
    def _place(self, looks) -> list[Placed]:
        cues = [a for a in self.st.actors if a.id in looks]
        n, tall = len(cues), self.h > self.w
        if not n:
            return []
        spots = {1: [0.5], 2: [0.27, 0.73], 3: [0.19, 0.5, 0.81]}[n]
        if not tall:
            spots = {1: [0.5], 2: [0.33, 0.67], 3: [0.24, 0.5, 0.76]}[n]
        order = sorted(range(n), key=lambda i: ({"left": 0, "center": 1, "right": 2}.get(cues[i].pos, 1), i))
        size = (({1: 0.60, 2: 0.49, 3: 0.40}[n]) if tall else {1: 0.80, 2: 0.76, 3: 0.68}[n]) * self.h
        out: list = [None] * n
        for slot, i in enumerate(order):
            x = spots[slot]
            if n == 1:
                x = {"left": 0.38, "right": 0.62}.get(cues[i].pos, 0.5)
            face = 1 if x < 0.5 or (x == 0.5 and (self.idx + i) % 2 == 0) else -1
            look = looks[cues[i].id]
            out[i] = Placed(cues[i], look, x * self.w, sets.feet_y(self.w, self.h) + (0.012 * self.h if i == 0 else 0), size * look.height, face)
        return out

    def _speaker(self) -> int:
        if not self.actors:
            return -1
        if self.st.speaker is None:
            return 0
        return next((i for i, a in enumerate(self.actors) if a.cue.id == self.st.speaker), -1)

    def _cut(self, pauses: list[float]) -> list[Shot]:
        """Cut at narration pauses, keeping every shot between about 1.3 and 3.2 seconds."""
        cuts, t = [0.0], 0.0
        for p in [*pauses, self.dur]:
            while p - t > 3.6:
                t += min(2.6, (p - t) / 2)
                cuts.append(t)
            if p - t >= 1.5 and self.dur - p >= 1.2:
                t = p
                cuts.append(t)
        cuts.append(self.dur)
        shots = []
        lead = max(self.speaker, 0)
        n = max(len(self.actors), 1)
        for i in range(len(cuts) - 1):
            if i == 0:
                kind, move, target = "wide", self.st.camera, lead
            elif i % 4 == 1:
                kind, move, target = "close", "push_in", lead
            elif i % 4 == 2:
                kind, move, target = ("close" if n > 1 else "low"), "handheld", (lead + 1) % n
            elif i % 4 == 3:
                kind, move, target = "wide", "dutch", lead
            else:
                kind, move, target = "low", "push_in", lead
            shots.append(Shot(cuts[i], cuts[i + 1], kind, move, target))
        return shots

    def _turn(self) -> float:
        cuts = [s.start for s in self.shots[1:]]
        return min(cuts, key=lambda c: abs(c - self.dur * 0.55)) if cuts else self.dur * 0.5

    def _vignette(self) -> np.ndarray:
        h, w = self.h // 8, self.w // 8
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        r = np.sqrt(((xx - w / 2) / (w * 0.72)) ** 2 + ((yy - h / 2) / (h * 0.66)) ** 2)
        soft = 0.35 if self.st.light in ("day", "dream") else 0.6
        v = 1 - soft * np.clip(r - 0.45, 0, 1) ** 1.4
        low = np.clip((yy / h - 0.66) / 0.3, 0, 1) * (0.42 if self.photo else 0.25)  # keep subtitles readable
        self.edge = cv2.resize(np.clip(r - 0.4, 0, 1), (self.w, self.h))
        v = cv2.resize((np.clip(v * (1 - low), 0, 1) * 255).astype(np.uint8), (self.w, self.h))
        return cv2.cvtColor(v, cv2.COLOR_GRAY2BGR)

    def _sounds(self, has_turn: bool) -> list[tuple[float, str, float]]:
        out: list[tuple[float, str, float]] = []
        fx = self.fx
        if self.idx > 0:
            out.append((0.0, "whoosh", 0.6))
        if self.text is not None:
            strong = bool(fx & {"impact", "lightning", "alarm", "shake"}) or self.idx == 0 or has_turn
            out.append((self.text_at + 0.06, "boom" if strong else "hit", 0.75 if strong else 0.6))
        if has_turn and self.turn > 1.6:
            out.append((self.turn - 1.1, "riser", 0.55))
        for s in self.shots[1:]:
            out.append((s.start, "whoosh", 0.22))
        if "lightning" in fx:
            out += [(0.1, "thunder", 0.6)] + ([(self.turn, "thunder", 0.6)] if self.turn > 2.4 else [])
        if "impact" in fx and self.text is None:
            out.append((0.1, "boom", 0.7))
        for name, sound, step, vol in (("heartbeat", "heartbeat", 0.95, 0.7), ("alarm", "alarm", 1.0, 0.45), ("rain", "rain", 1.5, 0.8),
                                       ("glitch", "glitch", 1.7, 0.6)):
            if name in fx:
                out += [(t, sound, vol) for t in np.arange(0, max(self.dur - 0.4, 0.1), step)]
        if fx & {"sparkles", "hearts", "money", "confetti"}:
            out.append((0.25, "sparkle", 0.8))
        for a in self.actors:
            if a.cue.action == "slam":
                out += [(t, "hit", 0.7) for t in np.arange(0.86, min(self.turn, self.dur), 1.5)]
        return out

    # ---- one moment ----
    def _camera(self, t: float) -> tuple[float, float, float, float, Shot]:
        s = next((q for q in self.shots if t < q.end), self.shots[-1])
        p = max(0.0, min(1.0, (t - s.start) / max(s.end - s.start, 0.1)))
        e = p * p * (3 - 2 * p)
        w, h, u = self.w, self.h, self.u
        cx, cy, z, rot = w / 2, h / 2, 1.0, 0.0
        if self.actors and s.kind != "wide":  # nobody's face is there to film after a faint or an exit
            cue = self.actors[min(s.target, len(self.actors) - 1)].cue
            if (cue.then_action if t >= self.turn and cue.then_action else cue.action) in ("faint", "exit"):
                s = Shot(s.start, s.end, "wide", "push_in", s.target)
        if self.actors and s.kind != "wide":
            a = self.actors[min(s.target, len(self.actors) - 1)]
            head = a.y - a.h * (0.74 if a.look.kind != "mascot" else 0.5)
            if s.kind == "close":
                z = min(2.1, 0.30 * h / (0.4 * a.h)) * (1.0 if h > w else 1.15)
                z = max(1.45, z)
                cx, cy = a.x + a.face * 20 * u, head - 0.035 * h / z
            else:
                z, rot = 1.28, 0.055 * a.face
                cx, cy = a.x * 0.5 + w * 0.25, a.y - a.h * 0.6
        elif s.kind != "wide":  # photographs: look around the picture
            z = 1.4 if s.kind == "close" else 1.22
            cx, cy = w * (0.42 if s.target == 0 and self.idx % 2 else 0.58), h * 0.42
        m = s.move
        if m == "push_in":
            z *= 1 + 0.13 * e
        elif m == "pull_out":
            z *= 1.22 - 0.2 * e
        elif m in ("pan_left", "pan_right"):
            z *= 1.1
            cx += (1 if m == "pan_right" else -1) * (e - 0.5) * 190 * u
        elif m == "tilt_up":
            z *= 1.12
            cy += (0.5 - e) * 230 * u
        elif m == "crash_zoom":
            k = ease((t - s.start - 0.25) / 0.3)
            z *= 1 + (0.3 if len(self.actors) < 2 else 0.13) * k + 0.05 * e
            if self.actors:
                a = self.actors[min(s.target, len(self.actors) - 1)]
                cx += (a.x - cx) * (0.55 if len(self.actors) == 1 else 0.22) * k
                cy += (a.y - a.h * 0.66 - cy) * 0.45 * k
        elif m == "dutch":
            rot += 0.075 * (1 if self.idx % 2 else -1)
            z *= 1.12 + 0.08 * e
        if m in ("handheld", "crash_zoom", "dutch") or s.kind == "close":
            cx += 7 * u * math.sin(t * 2.1 + self.idx)
            cy += 6 * u * math.sin(t * 2.9)
            rot += 0.006 * math.sin(t * 1.7)
        hit = 0.0  # shake after blows
        for name, at, k in self._blows():
            d = t - at
            if 0 <= d < 0.5:
                hit = max(hit, k * (1 - d / 0.5) ** 2)
                z *= 1 + 0.07 * k * (1 - ease(d / 0.3))
        if "shake" in self.fx:
            hit = max(hit, 0.33)
        sx, sy = _shake(t, self.idx)
        return cx + sx * 17 * u * hit, cy + sy * 17 * u * hit, z, rot + 0.012 * hit * sx, s

    def _blows(self):
        if self.text is not None:
            yield "text", self.text_at + 0.1, 1.0 if self.idx == 0 or "impact" in self.fx else 0.6
        if "impact" in self.fx:
            yield "impact", 0.1, 1.2
        if "lightning" in self.fx:
            yield "bolt", 0.12, 0.7
        if any(a.cue.then_mood or a.cue.then_action for a in self.actors):
            yield "turn", self.turn, 0.8
        for a in self.actors:
            if a.cue.action == "slam":
                for at in np.arange(0.86, min(self.turn, self.dur), 1.5):
                    yield "slam", float(at), 0.6

    def _matrix(self, cx, cy, z, rot) -> np.ndarray:
        c, s = math.cos(rot) * z, math.sin(rot) * z
        return np.array([[c, -s, self.w / 2 - c * cx + s * cy], [s, c, self.h / 2 - s * cx - c * cy], [0, 0, 1]], float)

    def _state(self, i: int, a: Placed, t: float) -> tuple[State, float]:
        cue, turned = a.cue, t >= self.turn
        mood = cue.then_mood if turned and cue.then_mood else cue.mood
        action, since = (cue.then_action, t - self.turn) if turned and cue.then_action else (cue.action, t)
        dx, side = 0.0, -1 if a.x < self.w / 2 else 1
        if action == "enter":
            dx = side * (1 - ease(since / 0.8)) * self.w * 0.7
            if since > 0.75:
                action, since = "idle", since - 0.75
        elif action == "exit":
            dx = side * max(0.0, since - 0.3) ** 1.6 * self.w * 0.5
        elif action in ("walk", "run"):
            dx = a.face * (min(since, 4) - 1) * (55 if action == "run" else 28) * self.u
        k = int(t * FPS)
        talk = float(self.voice[min(k, len(self.voice) - 1)]) if i == self.speaker else 0.0
        return State(action, mood, max(since, 0), t, talk, 0.25 * math.sin(t * 0.9 + i), cue.prop, i + self.idx), dx

    def frame(self, k: int) -> np.ndarray:
        t = k / FPS
        w, h, u = self.w, self.h, self.u
        cx, cy, z, rot, shot = self._camera(t)
        # background: moves a little less than the actors, which gives depth
        d = 1.0 if self.photo else 0.8
        bz = 1 + (z - 1) * d
        room_x, room_y = max(0, w / 2 + self.mx - w / (2 * bz) - 8), max(0, h / 2 + self.my - h / (2 * bz) - 8)
        bx = w / 2 + max(-room_x, min(room_x, (cx - w / 2) * d))
        by = h / 2 + max(-room_y, min(room_y, (cy - h / 2) * d))
        bg = self.bg
        if shot.kind == "close" and not self.photo:
            if self.soft is None:
                self.soft = sets._blur(self.bg, 4, 3.2 * u + 0.5)
            bg = self.soft
        m = self._matrix(bx, by, bz, rot)[:2]
        m = m @ np.array([[1, 0, -self.mx], [0, 1, -self.my], [0, 0, 1]], float)
        f = cv2.warpAffine(bg, m, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        cam = self._matrix(cx, cy, z, rot)
        self._behind(f, t, cam)
        for i in sorted(range(len(self.actors)), key=lambda j: j == max(self.speaker, 0)):
            a = self.actors[i]
            st, dx = self._state(i, a, t)
            sx, sy = (cam @ (a.x + dx, a.y, 1))[:2]
            self._shadow(f, sx, sy, a.h * z * 0.2 * (0.6 if st.action == "jump" else 1))
            local = cam @ np.array([[a.h * a.face, 0, a.x + dx], [0, a.h, a.y], [0, 0, 1]], float)
            if self.st.light != "day":
                rim = local.copy()
                rim[0, 2] -= 5 * u * (1 if self.idx % 2 else -1)
                rim[1, 2] -= 5 * u
                draw_actor(Pen(f, rim[:2], rim=self.rim), a.look, st)
            draw_actor(Pen(f, local[:2], self.mul), a.look, st)
            self._emote(f, a, st, t, cam, dx)
        self._front(f, t, cam)
        f = cv2.multiply(f, self.vig, scale=1 / 255)
        f = self._screen(f, t)
        self._draw_text(f, t)
        return f

    @staticmethod
    def _shadow(f, x, y, r) -> None:
        x0, x1, y0, y1 = int(max(0, x - r)), int(min(f.shape[1], x + r)), int(max(0, y - r * 0.25)), int(min(f.shape[0], y + r * 0.25))
        if x1 - x0 < 4 or y1 - y0 < 4:
            return
        roi = f[y0:y1, x0:x1]
        o = roi.copy()
        cv2.ellipse(o, (int(x - x0), int(y - y0)), (int(r * 0.97), int(r * 0.23)), 0, 0, 360, (24, 10, 18), -1, cv2.LINE_AA)
        f[y0:y1, x0:x1] = cv2.addWeighted(o, 0.45, roi, 0.55, 0)

    def _emote(self, f, a: Placed, st: State, t: float, cam, dx) -> None:
        """Comic marks over the head for a moment when a feeling hits."""
        if st.mood not in ("shocked", "angry", "love") or not 0.05 < st.t < 1.3:
            return
        k = back_out((st.t - 0.05) / 0.25)
        p = Pen(f, (cam @ np.array([[a.h * k, 0, a.x + dx + a.face * a.h * 0.25], [0, a.h * k, a.y - a.h * 1.02], [0, 0, 1]], float))[:2])
        if st.mood == "shocked":
            for q in (-0.04, 0.05):
                p.poly([(q - 0.026, -0.17), (q + 0.03, -0.18), (q + 0.012, -0.055), (q - 0.01, -0.055)], "#ffd60a", w=0.012)
                p.ell(q, -0.018, 0.02, fill="#ffd60a", w=0.012)
        elif st.mood == "love":
            _heart(p, 0, -0.08 - 0.03 * math.sin(t * 6), 0.055, "#ff3d68", 0.011)

    # ---- effects ----
    def _behind(self, f, t, cam) -> None:
        w, h, u, fx = self.w, self.h, self.u, self.fx
        if "lightning" in fx:
            for at in (0.1, self.turn):
                if 0 <= t - at < 0.22:
                    r = random.Random(int(at * 100) + self.seed)
                    x, y = w * r.uniform(0.25, 0.75), 0.0
                    pts = [(x, y)]
                    while y < h * 0.62:
                        x, y = x + r.uniform(-95, 95) * u, y + r.uniform(50, 120) * u
                        pts.append((x, y))
                    q = [np.array(pts, np.int32)]
                    cv2.polylines(f, q, False, (255, 190, 170), int(26 * u), cv2.LINE_AA)
                    cv2.polylines(f, q, False, (255, 255, 255), int(11 * u), cv2.LINE_AA)
        if "impact" in fx and t < 0.75:
            k = ease(t / 0.3)
            r = random.Random(self.seed)
            c = (w / 2, h * 0.52)
            pts = []
            for i in range(44):
                a = i * math.pi / 22 + 0.05 * r.random()
                q = (r.uniform(0.75, 1.0) if i % 2 else 0.52) * k * 640 * u
                pts.append((c[0] + q * math.cos(a), c[1] + q * math.sin(a)))
            if t < 0.55:
                p = np.round(np.array(pts) * 16).astype(np.int32)
                cv2.fillPoly(f, [p], bgr("#ffd60a"), cv2.LINE_AA, 4)
                cv2.polylines(f, [p], True, bgr(INK), int(10 * u), cv2.LINE_AA, 4)
        if "smoke" in fx or "fire" in fx:
            tint = "#ff7a2f" if "fire" in fx else "#c9c3dd"
            self._puffs(f, t, tint, 9)

    def _puffs(self, f, t, tint, n) -> None:
        w, h = self.w // 6, self.h // 6
        lay = np.zeros((h, w), np.uint8)
        r = random.Random(self.seed + 5)
        for i in range(n):
            x, v, ph = r.random(), r.uniform(0.1, 0.22), r.random()
            p = (t * v + ph) % 1
            cv2.circle(lay, (int((x + 0.05 * math.sin(t + i)) * w), int(h * (0.98 - 0.45 * p))), int(w * (0.1 + 0.16 * p)), int(150 * (1 - p)), -1)
        a = cv2.resize(cv2.GaussianBlur(lay, (0, 0), w * 0.05), (self.w, self.h), interpolation=cv2.INTER_LINEAR)
        c = np.empty((self.h, self.w, 4), np.uint8)
        for i, v in enumerate(bgr(tint)):
            c[:, :, i] = cv2.convertScaleAbs(a, alpha=v / 255)
        c[:, :, 3] = a
        blend(f, c, 0, 0)

    def _front(self, f, t, cam) -> None:
        w, h, u, fx = self.w, self.h, self.u, self.fx
        r = random.Random(self.seed + 9)
        if "rain" in fx:
            for _ in range(110):
                x, sp, ph = r.uniform(-0.1, 1.1) * w, r.uniform(1.5, 2.4), r.random()
                y = ((t * sp + ph) % 1.15 - 0.1) * h
                ln = r.uniform(50, 120) * u
                cv2.line(f, (int(x - y * 0.12), int(y)), (int(x - (y + ln) * 0.12), int(y + ln)), (235, 205, 180), max(1, int(r.uniform(1.5, 4) * u)), cv2.LINE_AA)
        if "snow" in fx:
            for _ in range(70):
                x, sp, ph, q = r.random(), r.uniform(0.12, 0.3), r.random(), r.uniform(4, 13) * u
                cv2.circle(f, (int((x + 0.03 * math.sin(t * 1.5 + ph * 9)) * w), int(((t * sp + ph) % 1.05) * h)), int(q), (255, 250, 245), -1, cv2.LINE_AA)
        if "fire" in fx:
            for _ in range(45):
                x, sp, ph, q = r.random(), r.uniform(0.25, 0.6), r.random(), r.uniform(3, 10) * u
                p = (t * sp + ph) % 1
                cv2.circle(f, (int((x + 0.04 * math.sin(t * 3 + ph * 9)) * w), int((1.02 - p) * h)), max(1, int(q * (1 - p * 0.7))), bgr("#ffc14d" if ph > 0.5 else "#ff6a2f"), -1, cv2.LINE_AA)
        for name, n in (("sparkles", 22), ("hearts", 13), ("money", 16), ("confetti", 46)):
            if name in fx:
                for i in range(n):
                    self._bit(f, name, r, t, i)
        if fx & {"focus_lines", "speed_lines"}:
            q = random.Random(int(t * 12) + self.seed)
            light = (255, 255, 255) if self.st.light != "day" else bgr(INK)
            polys = []
            if "focus_lines" in fx:
                c = np.array([w / 2, h * 0.46])
                for _ in range(58):
                    a, th = q.uniform(0, 2 * math.pi), q.uniform(0.006, 0.02)
                    far = np.hypot(w, h) * 0.62
                    near = far * q.uniform(0.60, 0.8)
                    polys.append([c + near * np.array([math.cos(a), math.sin(a)]), c + far * np.array([math.cos(a - th), math.sin(a - th)]), c + far * np.array([math.cos(a + th), math.sin(a + th)])])
            else:
                for _ in range(26):
                    y, x, ln, th = q.uniform(0, h), q.uniform(-0.3, 1) * w, q.uniform(0.3, 0.9) * w, q.uniform(2, 9) * u
                    if h * 0.28 < y < h * 0.7 and q.random() < 0.6:
                        continue
                    polys.append([(x, y), (x + ln, y - th), (x + ln, y + th)])
            cv2.fillPoly(f, [np.round(np.array(p) * 16).astype(np.int32) for p in polys], light, cv2.LINE_AA, 4)

    def _bit(self, f, name, r, t, i) -> None:
        w, h, u = self.w, self.h, self.u
        x, sp, ph, q, sw = r.random(), r.uniform(0.1, 0.3), r.random(), r.uniform(0.6, 1.4), r.uniform(1, 3)
        if name in ("money", "confetti"):
            sp *= 1.5
            px, py = (x + 0.05 * math.sin(t * sw + ph * 7)) * w, ((t * sp + ph) % 1.15 - 0.08) * h
            flip = abs(math.cos(t * 4 * sw + ph * 6)) * 0.85 + 0.15
            size = (46, 24) if name == "money" else (15, 11)
            c, s = math.cos(ph * 6 + t), math.sin(ph * 6 + t)
            m = np.array([[c, -s, px], [s, c, py]], float) @ np.diag([q * u, q * u, 1.0])
            p = Pen(f, m)
            a, b = size[0], size[1] * flip
            p.poly([(-a, -b), (a, -b), (a, b), (-a, b)], "#58c27d" if name == "money" else ("#ff4d6d", "#ffd60a", "#3df0ff", "#7dff8a", "#c77dff")[i % 5], INK if name == "money" else None, 4)
            if name == "money":
                p.ell(0, 0, 12, 12 * flip, fill="#d8ffe0", line=None)
        elif name == "hearts":
            k = (t * sp * 1.2 + ph) % 1
            p = Pen(f, np.array([[u, 0, (x + 0.03 * math.sin(t * 2 + ph * 9)) * w], [0, u, (0.95 - 0.95 * k) * h]], float))
            _heart(p, 0, 0, 34 * q * min(1, k * 5) * min(1, (1 - k) * 4), "#ff4d7d" if i % 2 else "#ff9fc0", 4)
        else:
            k = 0.5 + 0.5 * math.sin(t * 5 * sw + ph * 7)
            a = 34 * q * k * u
            px, py = x * w, r.random() * h * 0.8
            cv2.fillPoly(f, [np.round(np.array([(px, py - a), (px + a * 0.2, py - a * 0.2), (px + a, py), (px + a * 0.2, py + a * 0.2), (px, py + a), (px - a * 0.2, py + a * 0.2), (px - a, py), (px - a * 0.2, py - a * 0.2)]) * 16).astype(np.int32)], bgr("#fff3b0"), cv2.LINE_AA, 4)

    def _screen(self, f, t) -> np.ndarray:
        fx, w, h = self.fx, self.w, self.h
        if "spotlight" in fx:
            small = np.full((h // 16, w // 16), 70, np.uint8)
            i = max(self.speaker, 0)
            x = 0.5
            if self.actors:
                c = self._matrix(*self._camera(t)[:4]) @ (self.actors[min(i, len(self.actors) - 1)].x, h * 0.6, 1)
                x = c[0] / w
            sh, sw = small.shape
            cv2.fillPoly(small, [np.array([(int((x - 0.07) * sw), 0), (int((x + 0.07) * sw), 0), (int((x + 0.42) * sw), sh), (int((x - 0.42) * sw), sh)], np.int32)], 255)
            m = cv2.resize(cv2.GaussianBlur(small, (0, 0), 2.2), (w, h), interpolation=cv2.INTER_LINEAR)
            f = cv2.multiply(f, cv2.cvtColor(m, cv2.COLOR_GRAY2BGR), scale=1 / 255)
        amp = 0.0
        if "alarm" in fx:
            amp = 0.75 * (0.5 + 0.5 * math.sin(t * 2 * math.pi - math.pi / 2))
        if "heartbeat" in fx:
            p = (t % 0.95) / 0.95
            amp = max(amp, 0.7 * max(math.exp(-p * 9), 0.8 * math.exp(-(p - 0.27) * 10) if p > 0.27 else 0))
        if amp > 0.02:
            if self.red is None:
                self.red = np.zeros((h, w, 3), np.uint8)
                self.red[:, :, 2] = np.clip(self.edge * 420, 0, 255).astype(np.uint8)
            f = cv2.addWeighted(f, 1, self.red, amp, 0)
        white = 0.0
        if "lightning" in fx:
            for at in (0.1, self.turn):
                d = t - at
                if 0 <= d < 0.4:
                    white = max(white, 0.8 * math.exp(-d * 13), 0.5 * math.exp(-(d - 0.12) * 16) if d > 0.12 else 0)
        for name, at, k in self._blows():
            if name in ("impact", "turn") and 0 <= t - at < 0.12:
                white = max(white, 0.55 * (1 - (t - at) / 0.12))
        if white > 0.02:
            f = cv2.addWeighted(f, 1 - white * 0.6, np.full_like(f, 255), white, 0)
        if "glitch" in fx and (t % 1.7) < 0.3:
            q = random.Random(int(t * 15) + self.seed)
            d = q.randint(8, 26)
            f = np.dstack([np.roll(f[:, :, 0], d, 1), f[:, :, 1], np.roll(f[:, :, 2], -d, 1)])
            for _ in range(5):
                y, hh = q.randint(0, h - 80), q.randint(14, 70)
                f[y:y + hh] = np.roll(f[y:y + hh], q.randint(-90, 90), 1)
        return f

    def _draw_text(self, f, t) -> None:
        if self.text is None or not self.text_at <= t < self.text_end:
            return
        d, left = t - self.text_at, self.text_end - t
        if d < 0.1:  # flies at the viewer, lands, settles
            s = 2.3 - 1.3 * (d / 0.1)
        else:
            s = 1 + 0.09 * math.exp(-(d - 0.1) * 13) * math.cos((d - 0.1) * 38) + 0.012 * d
        if left < 0.15 and self.text_end < self.dur - 0.05:
            s *= max(0.05, left / 0.15)
        th, tw = self.text.shape[:2]
        s = min(s, 2.3)
        c, n = math.cos(self.tilt) * s, math.sin(self.tilt) * s
        ow = self.w
        oh = min(self.h, int((abs(n) * tw + c * th) + 8))
        m = np.float32([[c, -n, ow / 2 - c * tw / 2 + n * th / 2], [n, c, oh / 2 - n * tw / 2 - c * th / 2]])
        img = cv2.warpAffine(self.text, m, (ow, oh), flags=cv2.INTER_LINEAR)
        y = int(self.h * (0.155 if self.h > self.w else 0.16) - oh / 2)
        blend(f, img, 0, max(0, y))


def _heart(p: Pen, x, y, q, c, w) -> None:
    from .toon import bez
    if q > 0.001:
        p.poly(np.concatenate([bez((x, y + q), (x - 1.7 * q, y - 0.2 * q), (x - 0.55 * q, y - 0.95 * q)), [(x, y - 0.5 * q)],
                               bez((x + 0.55 * q, y - 0.95 * q), (x + 1.7 * q, y - 0.2 * q), (x, y + q))]), c, w=w)


def voice_envelope(pcm: np.ndarray, sr: int) -> np.ndarray:
    """How loud the voice is in every video frame, 0..1: drives the lips."""
    n = max(1, sr // FPS)
    x = pcm[:len(pcm) // n * n].astype(np.float32).reshape(-1, n)
    if not len(x):
        return np.zeros(1, np.float32)
    e = np.sqrt((x ** 2).mean(1))
    return np.clip(e / (np.percentile(e, 92) + 1e-3), 0, 1) ** 0.8


def transition(prev: np.ndarray, new: np.ndarray, k: int, kind: str) -> np.ndarray:
    """First frames of a scene: a whip pan or a white flash instead of a slow fade."""
    if kind == "whip":
        n = 7
        if k >= n:
            return new
        p = ease((k + 1) / n)
        x = int(new.shape[1] * p)
        out = np.empty_like(new)
        w = new.shape[1]
        out[:, :w - x] = prev[:, x:]
        out[:, w - x:] = new[:, :x]
        b = int(90 * (1 - p)) | 1
        return cv2.blur(out, (b, 1)) if b > 3 else out
    if kind == "flash" and k < 5:
        return cv2.addWeighted(new, k / 5 * 0.8 + 0.2, np.full_like(new, 255), 1 - (k / 5 * 0.8 + 0.2), 0)
    if kind == "black" and k < 8:
        return cv2.convertScaleAbs(new, alpha=(k + 1) / 9)
    return new
