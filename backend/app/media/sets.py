"""Locations and light for the drama cartoon. Each set is painted once per scene, larger than the frame so the
camera can move, in two layers: things that receive light, and things that give light (windows, neon, lamps)."""
from __future__ import annotations

import math
import random

import cv2
import numpy as np

from .toon import INK, Pen, arc, bez, dark, light, mix, rgb

LOCATIONS = ["office", "street", "rooftop", "bedroom", "living_room", "restaurant", "classroom", "hospital",
             "palace", "stage", "forest", "cyber", "shop", "void"]
LIGHTS = {  # multiply (r, g, b), glow strength, rim colour, how much of it the actors take
    "day": ((1.0, 1.0, 1.0), 0.25, "#ffffff", 0.0),
    "sunset": ((1.0, 0.72, 0.58), 0.6, "#ffb35c", 0.30),
    "night": ((0.33, 0.40, 0.70), 0.9, "#8fc7ff", 0.20),
    "danger": ((0.72, 0.24, 0.26), 0.9, "#ff5a4d", 0.22),
    "cold": ((0.50, 0.70, 0.90), 0.6, "#c9f1ff", 0.22),
    "dream": ((1.0, 0.80, 0.95), 0.7, "#ffd1f0", 0.25),
    "neon": ((0.46, 0.30, 0.74), 1.0, "#ff5fd2", 0.18),
    "dark": ((0.20, 0.20, 0.32), 1.0, "#b7a4ff", 0.20),
}
MARGIN = 0.22  # painted on every side beyond the frame


def light_of(name: str):
    return LIGHTS.get(name, LIGHTS["day"])


def actor_mul(name: str) -> tuple[float, float, float]:
    mul, _, _, k = light_of(name)
    return tuple(1 + (m - 1) * k for m in mul)


def feet_y(w: int, h: int) -> float:
    return h * (0.93 if w > h else 0.86)


def floor_y(w: int, h: int) -> float:
    return h * (0.74 if w > h else 0.72)


class _Solid(Pen):
    """Paints an object that hides whatever glowed behind it."""

    def __init__(self, img, m, emis):
        super().__init__(img, m)
        self.emis = emis

    def poly(self, p, fill, line=INK, w=0.011, closed=True):
        if fill:
            cv2.fillPoly(self.emis, [self.pts(p)], (0, 0, 0), cv2.LINE_AA, 4)
        super().poly(p, fill, line, w, closed)


class _Set:
    """Painter helpers. x and y are frame pixels at zoom 1; `u` is 1 px of a 1080 px wide phone frame."""

    def __init__(self, w, h, seed, buf_scale):
        self.w, self.h, self.k = w, h, buf_scale
        self.mx, self.my = int(w * MARGIN), int(h * MARGIN)
        size = (int((h + 2 * self.my) * buf_scale), int((w + 2 * self.mx) * buf_scale), 3)
        self.diff = np.zeros(size, np.uint8)
        self.emis = np.zeros(size, np.uint8)
        m = np.array([[buf_scale, 0, self.mx * buf_scale], [0, buf_scale, self.my * buf_scale]], float)
        self.d, self.e = _Solid(self.diff, m, self.emis), Pen(self.emis, m)
        self.r = random.Random(seed)
        self.f = floor_y(w, h)
        self.u = min(w, h) / 1080
        self.x0, self.x1, self.y0, self.y1 = -self.mx, w + self.mx, -self.my, h + self.my

    def rect(self, x, y, w, h, c, line=INK, lw=5, pen=None):
        (pen or self.d).poly([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], c, line, lw * self.u)

    def glow(self, x, y, w, h, c):
        self.rect(x, y, w, h, c, None, pen=self.e)

    def grad(self, y0, y1, top, bottom, pen=None):
        img = (pen or self.d).img
        a, b = max(0, int((y0 + self.my) * self.k)), min(img.shape[0], int((y1 + self.my) * self.k) + 1)
        if b <= a:
            return
        r = np.linspace(0, 1, b - a, dtype=np.float32)[:, None]
        col = np.array(rgb(top)[::-1], np.float32) * (1 - r) + np.array(rgb(bottom)[::-1], np.float32) * r
        img[a:b] = col[:, None, :].astype(np.uint8)

    def wall(self, top, bottom, floor, floor2=None, base=None):
        self.grad(self.y0, self.f, top, bottom)
        self.grad(self.f, self.y1, floor, floor2 or dark(floor, 0.35))
        if base:
            self.rect(self.x0, self.f - 26 * self.u, self.x1 - self.x0, 26 * self.u, base)

    def planks(self, c, n=9):
        cx = self.w / 2
        for i in range(-n, n + 1):
            self.d.line([(cx + i * 130 * self.u, self.f), (cx + i * 420 * self.u, self.y1)], c, 4 * self.u)

    def skyline(self, base, c, n=11, lo=180, hi=560, lit="#ffd98a", x0=None, x1=None, density=0.45):
        x, end = (self.x0 if x0 is None else x0), (self.x1 if x1 is None else x1)
        step = (end - x) / n
        for i in range(n):
            bw, bh = step * (0.8 + 0.3 * self.r.random()), (lo + self.r.random() * (hi - lo)) * self.u
            col = mix(c, "#ffffff", 0.12 * self.r.random())
            self.rect(x, base - bh, min(bw, end - x), bh, col, dark(c, 0.3), 3)
            g = 30 * self.u
            for yy in np.arange(base - bh + g, base - g, g * 1.45):
                for xx in np.arange(x + g * 0.6, x + min(bw, end - x) - g, g * 1.2):
                    if self.r.random() < density:
                        self.glow(xx, yy, g * 0.5, g * 0.7, lit)
            x += step

    def lamp(self, x, y, c="#ffe3a3", r=46):
        u = self.u
        self.d.line([(x, self.y0), (x, y)], INK, 6 * u)
        self.d.poly([(x - r * 0.5 * u, y - 26 * u), (x + r * 0.5 * u, y - 26 * u), (x + r * 1.5 * u, y + 32 * u), (x - r * 1.5 * u, y + 32 * u)], "#3a3355", w=5 * u)
        self.e.ell(x, y + 40 * u, r * 0.9 * u, r * 0.45 * u, fill=c, line=None)

    def plant(self, x, y, s=1.0):
        u = self.u * s
        for a in (-0.9, -0.5, -0.15, 0.2, 0.55, 0.95):
            tip = (x + 210 * u * math.sin(a), y - 150 * u - 190 * u * math.cos(a))
            self.d.poly(np.concatenate([bez((x, y - 130 * u), (x + 60 * u * math.sin(a) - 40 * u, y - 260 * u), tip),
                                        bez(tip, (x + 120 * u * math.sin(a) + 40 * u, y - 230 * u), (x, y - 130 * u))]), "#3f9d6a", w=5 * u)
        self.d.poly([(x - 75 * u, y - 140 * u), (x + 75 * u, y - 140 * u), (x + 55 * u, y), (x - 55 * u, y)], "#d9825b", w=5 * u)

    def window(self, x, y, w, h, night, frame="#e9e4f5"):
        u = self.u
        self.rect(x - 16 * u, y - 16 * u, w + 32 * u, h + 32 * u, frame)
        top, bot = ("#1a2456", "#4b4f9c") if night else ("#7cc8ff", "#dff4ff")
        for i in range(12):
            c = mix(top, bot, i / 11)
            self.glow(x, y + h * i / 12, w, h / 12 + 1, c if not night else dark(c, 0.25))
        return x, y, w, h

    def window_bars(self, x, y, w, h, nx=2, ny=2, c="#e9e4f5"):
        for p in (self.d, self.e):
            for i in range(1, nx):
                self.rect(x + w * i / nx - 6 * self.u, y, 12 * self.u, h, c if p is self.d else "#000000", None, pen=p)
            for i in range(1, ny):
                self.rect(x, y + h * i / ny - 6 * self.u, w, 12 * self.u, c if p is self.d else "#000000", None, pen=p)


def _night(l):
    return l in ("night", "neon", "dark", "danger", "cold")


def office(s: _Set, l):
    u, w, f = s.u, s.w, s.f
    s.wall("#c9d3f2", "#e8ecfb", "#8d94bd", "#565a86", "#6f77a8")
    s.planks("#7a81ad")
    top = f - 1010 * u if s.h > s.w else f - 700 * u
    x, y, ww, hh = s.window(w * 0.06, top, w * 0.88, f - top - 190 * u, _night(l))
    for p in (s.d, s.e):  # skyline seen through the glass
        r = s.r.getstate()
        for i in range(9):
            bh = (150 + s.r.random() * 330) * u
            c = "#2b3270" if _night(l) else "#a9c4ec"
            s.rect(x + ww * i / 9, y + hh - bh, ww / 9 + 2, bh, c, None, pen=s.e)
            for q in range(7):
                if _night(l):
                    s.glow(x + ww * (i + 0.2 + 0.5 * (q % 2)) / 9, y + hh - bh + (28 + 40 * (q // 2)) * u, 14 * u, 20 * u, "#ffd98a")
        s.r.setstate(r)
        break
    s.window_bars(x, y, ww, hh, 4, 1)
    s.rect(w * 0.0, f - 250 * u, w * 0.3, 250 * u, "#7b5a4c")
    for i in range(3):
        s.rect(w * 0.02, f - (235 - i * 78) * u, w * 0.26, 66 * u, "#94705f")
        s.d.ell(w * 0.15, f - (202 - i * 78) * u, 9 * u, fill="#ffd98a", w=3 * u)
    s.plant(w * 0.97, f + 10 * u, 1.05)
    s.lamp(w * 0.28, top - 60 * u, r=60)
    s.lamp(w * 0.72, top - 60 * u, r=60)


def street(s, l):
    u, w, f = s.u, s.w, s.f
    n = _night(l)
    s.grad(s.y0, f, "#141a44" if n else "#79c4ff", "#6a4d92" if n else "#e9f6ff")
    s.skyline(f - 60 * u, "#4a4f86" if n else "#a7b4dc", 9, 520, 1050, density=0.35 if n else 0)
    cols = ["#b0526e", "#4f7fae", "#c08a4e", "#5f9a7a"]
    x = s.x0
    for i in range(5):
        bw = (s.x1 - s.x0) / 5
        bh = (520 + 240 * s.r.random()) * u
        s.rect(x, f - bh, bw, bh, cols[i % 4])
        for k in range(2):
            s.rect(x + bw * (0.14 + 0.44 * k), f - bh + 60 * u, bw * 0.3, 130 * u, "#28315e")
            if s.r.random() < 0.75:
                s.glow(x + bw * (0.16 + 0.44 * k), f - bh + 66 * u, bw * 0.26, 118 * u, "#ffd27a" if n else "#cfeaff")
        for q in range(6):
            s.d.poly([(x + bw * q / 6, f - 290 * u), (x + bw * (q + 1) / 6, f - 290 * u), (x + bw * (q + 1) / 6, f - 235 * u), (x + bw * q / 6, f - 235 * u)], "#ffffff" if q % 2 else "#e0485e", w=4 * u)
        s.rect(x + bw * 0.1, f - 225 * u, bw * 0.8, 215 * u, "#39305c")
        s.glow(x + bw * 0.14, f - 215 * u, bw * 0.45, 170 * u, "#ffcf8a" if n else "#bfe3ff")
        s.e.line([(x + bw * 0.12, f - 325 * u), (x + bw * 0.88, f - 325 * u)], ["#ff4fa3", "#3df0ff", "#ffe14d", "#7dff8a"][i % 4], 15 * u)
        x += bw
    s.grad(f, s.y1, "#5c5f86", "#33345a")
    s.rect(s.x0, f, s.x1 - s.x0, 70 * u, "#9296bd")
    for i in range(-3, 6):
        s.d.poly([(w * (0.1 + 0.3 * i), f + 250 * u), (w * (0.25 + 0.3 * i), f + 250 * u), (w * (0.22 + 0.36 * i), f + 300 * u), (w * (0.04 + 0.36 * i), f + 300 * u)], "#e9e4c9", None)
    for x in (w * 0.03, w * 0.98):
        s.d.limb([(x, f + 40 * u), (x, f - 880 * u), (x + (90 if x < w / 2 else -90) * u, f - 930 * u)], "#4a4470", 16 * u, 5 * u)
        s.e.ell(x + (100 if x < w / 2 else -100) * u, f - 912 * u, 46 * u, 24 * u, fill="#fff0bd", line=None)


def rooftop(s, l):
    u, w, f = s.u, s.w, s.f
    n = _night(l) or l == "dream"
    s.grad(s.y0, f, "#0f1440" if n else ("#ff8a5c" if l == "sunset" else "#6bb8ff"), "#7a4f9e" if n else ("#ffd9a0" if l == "sunset" else "#e6f5ff"))
    mx, my = w * 0.74, s.h * 0.2
    s.e.ell(mx, my, 135 * u, fill="#fff3cf", line=None)
    if n:
        s.e.ell(mx - 40 * u, my - 25 * u, 26 * u, fill="#e6d7ae", line=None)
        s.e.ell(mx + 45 * u, my + 40 * u, 18 * u, fill="#e6d7ae", line=None)
        for _ in range(90):
            q = (1.5 + 3 * s.r.random()) * u
            s.e.ell(s.x0 + s.r.random() * (s.x1 - s.x0), s.y0 + s.r.random() * (f - s.y0) * 0.75, q, fill="#ffffff", line=None)
    s.skyline(f + 5, "#5b5fa8" if n else "#b7a7c9", 12, 260, 700, density=0.5 if n else 0.05)
    s.skyline(f + 5, "#34386f" if n else "#8c86b3", 9, 120, 380, density=0.5 if n else 0.05)
    s.grad(f, s.y1, "#8a86a8", "#4c4870")
    s.rect(s.x0, f - 40 * u, s.x1 - s.x0, 62 * u, "#a5a1c4")
    for i in range(16):
        x = s.x0 + (s.x1 - s.x0) * i / 15
        s.d.limb([(x, f - 40 * u), (x, f - 215 * u)], "#d3d0ea", 11 * u, 4 * u)
    s.d.limb([(s.x0, f - 215 * u), (s.x1, f - 215 * u)], "#d3d0ea", 17 * u, 4 * u)


def bedroom(s, l):
    u, w, f = s.u, s.w, s.f
    s.wall("#c7b2e6", "#ecd9f2", "#b98a78", "#7d5a5c", "#f6eefc")
    s.planks("#a47565")
    q = s.window(w * 0.08, f - 900 * u, 360 * u, 460 * u, _night(l))
    if _night(l):
        s.e.ell(w * 0.08 + 250 * u, f - 790 * u, 48 * u, fill="#fff3cf", line=None)
    s.window_bars(*q)
    for k in (-1, 1):
        cx = w * 0.08 + 180 * u + k * 235 * u
        s.d.poly([(cx - 60 * u, f - 950 * u), (cx + 60 * u, f - 950 * u), (cx + 85 * u, f - 380 * u), (cx - 85 * u, f - 380 * u)], "#e76f91", w=5 * u)
    bx = w * 0.52
    s.rect(bx, f - 470 * u, 640 * u, 500 * u, "#8a5a7a")
    s.rect(bx + 30 * u, f - 250 * u, 720 * u, 270 * u, "#ffffff")
    s.d.poly(np.concatenate([bez((bx + 40 * u, f - 330 * u), (bx + 150 * u, f - 380 * u), (bx + 270 * u, f - 330 * u)), [(bx + 270 * u, f - 230 * u), (bx + 40 * u, f - 230 * u)]]), "#fdf0ff", w=5 * u)
    s.rect(bx + 10 * u, f - 190 * u, 760 * u, 230 * u, "#6f8fe0")
    for i in range(3):
        s.rect(bx + (60 + 180 * i) * u, f - 790 * u, 140 * u, 170 * u, ["#ffe0a3", "#a8e6cf", "#ffb3c7"][i])
    s.rect(w * 0.40, f - 210 * u, 150 * u, 215 * u, "#9a6b5a")
    s.e.ell(w * 0.40 + 75 * u, f - 285 * u, 60 * u, 48 * u, fill="#ffd98a", line=None)


def living_room(s, l):
    u, w, f = s.u, s.w, s.f
    s.wall("#f3d9b8", "#fbeedb", "#c08f68", "#80583f", "#fff7ea")
    s.planks("#a87a55")
    q = s.window(w * 0.58, f - 930 * u, 400 * u, 470 * u, _night(l))
    s.window_bars(*q)
    for i, (x, y, a, b) in enumerate(((0.06, 900, 190, 240), (0.27, 850, 150, 150), (0.06, 620, 150, 130))):
        s.rect(w * x, f - y * u, a * u, b * u, "#8a5a3b")
        s.rect(w * x + 16 * u, f - (y - 16) * u, (a - 32) * u, (b - 32) * u, ["#8fd3c7", "#ffb3a0", "#b9c5ff"][i])
    sx = w * 0.12
    s.rect(sx, f - 400 * u, 800 * u, 300 * u, "#e07a5f")
    for i in range(2):
        s.rect(sx + (30 + 375 * i) * u, f - 210 * u, 365 * u, 130 * u, "#ee9277")
    for x in (sx - 50 * u, sx + 760 * u):
        s.rect(x, f - 290 * u, 95 * u, 290 * u, "#d0674d")
    s.plant(w * 1.04, f + 20 * u, 1.2)
    s.lamp(w * 0.5, f - 1010 * u, r=70)


def restaurant(s, l):
    u, w, f = s.u, s.w, s.f
    s.wall("#6b3b4a", "#a55a52", "#5a3a48", "#33233a", "#3b2438")
    s.planks("#4a2f3e")
    for i in range(16):
        s.rect(s.x0 + i * 110 * u, f - 300 * u, 110 * u, 274 * u, "#7d4650" if i % 2 else "#8a4f55", None)
    for i in range(3):
        y = f - (900 - i * 160) * u
        s.rect(w * 0.12, y, w * 0.76, 20 * u, "#4a2b2e")
        for k in range(11):
            c = ["#58c27d", "#ffb35c", "#e0485e", "#7bc8ff"][s.r.randrange(4)]
            bx = w * 0.14 + k * w * 0.067
            s.rect(bx, y - 90 * u, 36 * u, 90 * u, c, lw=4)
            s.rect(bx + 10 * u, y - 122 * u, 16 * u, 34 * u, c, lw=4)
    s.e.line([(w * 0.1, f - 1060 * u), (w * 0.9, f - 1060 * u)], "#ff9d5c", 16 * u)
    for i in range(4):
        s.lamp(w * (0.08 + 0.28 * i), f - (1010 if i % 2 else 940) * u, r=52)
    for x in (w * -0.05, w * 0.98):
        s.d.poly(arc(x, f - 160 * u, 230 * u, 40 * u, 0, 360, 24), "#f6ead8", w=5 * u)
        s.rect(x - 14 * u, f - 140 * u, 28 * u, 170 * u, "#3b2438")
        s.e.ell(x, f - 210 * u, 14 * u, 26 * u, fill="#ffe08a", line=None)


def classroom(s, l):
    u, w, f = s.u, s.w, s.f
    s.wall("#fdf1c7", "#fff9e3", "#c99c6a", "#8a6644", "#7fb99a")
    s.planks("#b08455")
    s.rect(w * 0.1, f - 880 * u, w * 0.8, 520 * u, "#a87247", lw=6)
    s.rect(w * 0.1 + 24 * u, f - 856 * u, w * 0.8 - 48 * u, 472 * u, "#2f6b57")
    for i in range(4):
        s.d.line([(w * 0.17, f - (780 - 85 * i) * u), (w * (0.5 + 0.25 * s.r.random()), f - (780 - 85 * i) * u)], "#cfe8dd", 7 * u)
    s.d.ell(w * 0.78, f - 620 * u, 80 * u, line="#ffe08a", w=8 * u)
    s.d.line([(w * 0.78, f - 700 * u), (w * 0.78, f - 540 * u)], "#ffe08a", 7 * u)
    s.d.ell(w * 0.5, f - 990 * u, 62 * u, fill="#ffffff", w=8 * u)
    s.d.line([(w * 0.5, f - 1030 * u), (w * 0.5, f - 990 * u), (w * 0.5 + 28 * u, f - 975 * u)], INK, 8 * u)
    for x in (-0.12, 0.72):
        s.rect(w * x, f - 200 * u, 430 * u, 40 * u, "#e2a76a")
        for k in (30, 370):
            s.d.limb([(w * x + k * u, f - 160 * u), (w * x + k * u, f + 40 * u)], "#7f88b5", 16 * u, 4 * u)
        s.rect(w * x + 90 * u, f - 236 * u, 130 * u, 34 * u, "#e0485e")
        s.rect(w * x + 100 * u, f - 268 * u, 110 * u, 32 * u, "#4f7fe0")


def hospital(s, l):
    u, w, f = s.u, s.w, s.f
    s.wall("#cfeaea", "#effafa", "#a9cdd1", "#6f9aa3", "#7cc0c0")
    s.planks("#97bcc2")
    s.rect(s.x0, f - 330 * u, s.x1 - s.x0, 36 * u, "#7cc0c0", None)
    q = s.window(w * 0.62, f - 900 * u, 340 * u, 400 * u, _night(l))
    s.window_bars(*q)
    s.rect(w * 0.07, f - 900 * u, 230 * u, 230 * u, "#ffffff")
    s.rect(w * 0.07 + 90 * u, f - 865 * u, 50 * u, 160 * u, "#e0485e", None)
    s.rect(w * 0.07 + 35 * u, f - 810 * u, 160 * u, 50 * u, "#e0485e", None)
    s.rect(w * 0.42, f - 250 * u, 760 * u, 120 * u, "#ffffff")
    s.rect(w * 0.42, f - 190 * u, 760 * u, 130 * u, "#8fc3e8")
    for k in (30, 700):
        s.d.limb([(w * 0.42 + k * u, f - 60 * u), (w * 0.42 + k * u, f + 30 * u)], "#8a96b0", 16 * u, 4 * u)
    s.rect(w * 0.36, f - 560 * u, 230 * u, 170 * u, "#3a4265")
    s.glow(w * 0.36 + 14 * u, f - 546 * u, 202 * u, 142 * u, "#0d2b2b")
    x0, y0 = w * 0.36 + 20 * u, f - 470 * u
    s.e.line([(x0 + a * u, y0 + b * u) for a, b in ((0, 0), (50, 0), (65, -45), (85, 50), (105, 0), (135, 0), (148, -28), (160, 0), (190, 0))], "#4dff9a", 7 * u)
    s.d.limb([(w * 0.36 + 115 * u, f - 390 * u), (w * 0.36 + 115 * u, f + 20 * u)], "#8a96b0", 14 * u, 4 * u)
    for k in range(3):
        s.glow(w * (0.05 + 0.36 * k), f - 1130 * u, 250 * u, 34 * u, "#f3ffff")


def palace(s, l):
    u, w, f = s.u, s.w, s.f
    s.wall("#7a2f45", "#b4505a", "#e9d3b0", "#a77f63", "#ffd27a")
    cx = w / 2
    s.d.poly([(cx - 190 * u, f), (cx + 190 * u, f), (cx + 620 * u, s.y1), (cx - 620 * u, s.y1)], "#c21f3a", w=6 * u)
    for k in (-1, 1):
        s.d.line([(cx + k * 165 * u, f), (cx + k * 560 * u, s.y1)], "#ffd27a", 12 * u)
    for x in (cx - 250 * u, cx + 250 * u):  # tall arched windows
        pts = np.concatenate([arc(x, f - 830 * u, 130 * u, 130 * u, 180, 360), [(x + 130 * u, f - 260 * u), (x - 130 * u, f - 260 * u)]])
        s.d.poly(pts, "#ffd27a", w=16 * u)
        s.e.poly(pts, "#2a2f73" if _night(l) else "#ffeec2", None)
        for p, c in ((s.d, "#ffd27a"), (s.e, "#000000")):
            p.line([(x, f - 950 * u), (x, f - 260 * u)], c, 12 * u)
            p.line([(x - 130 * u, f - 600 * u), (x + 130 * u, f - 600 * u)], c, 12 * u)
    for x in (-0.06, 0.5, 1.06):
        if x == 0.5 and s.h > s.w:
            continue
        s.rect(w * x - 62 * u, s.y0, 124 * u, f - s.y0, "#f6e6cf")
        for k in (-28, 0, 28):
            s.d.line([(w * x + k * u, s.y0), (w * x + k * u, f - 70 * u)], "#d6bd9c", 8 * u)
        s.rect(w * x - 92 * u, f - 70 * u, 184 * u, 74 * u, "#ffd27a")
    y = f - 1130 * u if s.h > s.w else f - 700 * u  # chandelier
    s.d.line([(cx, s.y0), (cx, y)], "#ffd27a", 9 * u)
    s.d.poly(np.concatenate([arc(cx, y, 230 * u, 80 * u, 0, 180), arc(cx, y, 230 * u, 28 * u, 180, 360)]), "#ffc04d", w=5 * u)
    for i in range(7):
        x = cx + (i - 3) * 72 * u
        s.d.line([(x, y - 8 * u), (x, y - 50 * u)], "#fff6e0", 13 * u)
        s.e.ell(x, y - 72 * u, 13 * u, 24 * u, fill="#ffe9a8", line=None)
        s.e.ell(x, y + (62 + 20 * (3 - abs(i - 3))) * u, 9 * u, 15 * u, fill="#ffffff", line=None)


def stage(s, l):
    u, w, f = s.u, s.w, s.f
    s.wall("#2a1a4a", "#4a2468", "#7a4a3a", "#3c2230", "#2a1a4a")
    s.planks("#5e3630")
    for i in range(22):
        x = s.x0 + (s.x1 - s.x0) * i / 21
        s.d.poly([(x, s.y0), (x + 46 * u, s.y0), (x + 34 * u, f), (x + 8 * u, f)], "#a3173a" if i % 2 else "#c0244a", None)
    for i in range(9):
        a = s.x0 + (s.x1 - s.x0) * i / 9
        b = a + (s.x1 - s.x0) / 9
        s.d.poly(np.concatenate([[(a, s.y0)], [(b, s.y0)], bez((b, s.h * 0.04), ((a + b) / 2, s.h * 0.17), (a, s.h * 0.04))]), "#d43358", w=6 * u)
    for i in range(12):
        s.e.ell(s.x0 + (s.x1 - s.x0) * (i + 0.5) / 12, f + 24 * u, 17 * u, fill="#ffe9a8", line=None)
    s.rect(s.x0, f, s.x1 - s.x0, 48 * u, "#5e3630")


def forest(s, l):
    u, w, f = s.u, s.w, s.f
    n = _night(l)
    s.grad(s.y0, f, "#12274a" if n else "#8fd6e8", "#3d6a78" if n else "#e6f7d9")
    if n:
        s.e.ell(w * 0.3, s.h * 0.17, 100 * u, fill="#eef6ff", line=None)
    for layer, (c, k) in enumerate((("#5f9a8a", 0.7), ("#3f7d68", 0.9), ("#2b5c4e", 1.15))):
        for i in range(9 - layer * 2):
            x = s.x0 + (s.x1 - s.x0) * (i + 0.5 * s.r.random()) / (8 - layer * 2)
            tw = (48 + 34 * k) * u * k
            s.d.poly([(x - tw * 0.6, s.y0), (x + tw * 0.5, s.y0), (x + tw * 0.75, f + 20 * u * layer), (x - tw * 0.85, f + 20 * u * layer)], dark(c, 0.3), dark(c, 0.55), 4 * u)
            for q in range(3):
                s.d.ell(x + (s.r.random() - 0.5) * 320 * u, s.h * (0.02 + 0.14 * q * s.r.random()), 210 * u * k, 140 * u * k, fill=mix(c, "#ffffff", 0.05 * q), line=None)
    s.grad(f, s.y1, "#5f8f5a", "#2c4a3c")
    for _ in range(60):
        x, y = s.x0 + s.r.random() * (s.x1 - s.x0), f + s.r.random() * (s.y1 - f)
        g = (24 + 40 * s.r.random()) * u
        s.d.poly([(x - g * 0.4, y), (x - g * 0.5, y - g), (x - g * 0.05, y - g * 0.3), (x + g * 0.1, y - g * 1.4), (x + g * 0.2, y - g * 0.3), (x + g * 0.6, y - g * 0.9), (x + g * 0.4, y)], "#7fb36a", None)
    if n:
        for _ in range(26):
            s.e.ell(s.r.random() * w, f - s.r.random() * 700 * u, 6 * u, fill="#e9ff8a", line=None)


def cyber(s, l):
    u, w, f = s.u, s.w, s.f
    s.grad(s.y0, f, "#060a24", "#1b1f66")
    s.grad(f, s.y1, "#141852", "#050718")
    c = {"danger": "#ff3b52", "neon": "#ff4fd8"}.get(l, "#2fe0ff")
    c2 = dark(c, 0.62)
    cx = w / 2
    for i in range(-12, 13):
        s.e.line([(cx + i * 95 * u, f), (cx + i * 420 * u, s.y1)], c2, 4 * u)
    for i in range(9):
        y = f + (s.y1 - f) * (i / 8) ** 2
        s.e.line([(s.x0, y), (s.x1, y)], c2, 4 * u)
    for x in (-0.12, 0.10, 0.80, 1.02):
        s.rect(w * x, f - 980 * u, 190 * u, 985 * u, "#232a63")
        for k in range(14):
            s.rect(w * x + 16 * u, f - (955 - k * 68) * u, 158 * u, 52 * u, "#151a45", lw=3)
            for q in range(4):
                if s.r.random() < 0.8:
                    s.glow(w * x + (30 + q * 32) * u, f - (936 - k * 68) * u, 18 * u, 11 * u, s.r.choice([c, c, "#ffe14d", "#7dff8a"]))
    for r, a, b, th in ((330, 200, 330, 9), (330, 20, 130, 9), (270, 100, 290, 5), (390, 250, 400, 4), (210, 0, 360, 3)):
        s.e.poly(arc(cx, f - 640 * u, r * u, r * u, a, b, 40), None, c if th > 4 else c2, th * u, closed=False)
    for i in range(24):
        a = i * math.pi / 12
        s.e.line([(cx + 345 * u * math.cos(a), f - 640 * u + 345 * u * math.sin(a)), (cx + 365 * u * math.cos(a), f - 640 * u + 365 * u * math.sin(a))], c, 5 * u)


def shop(s, l):
    u, w, f = s.u, s.w, s.f
    s.wall("#ffe3ec", "#fff5f0", "#e6c9b8", "#a98677", "#ff9fb8")
    s.planks("#d4b09c")
    for i in range(4):
        y = f - (960 - i * 230) * u
        s.rect(s.x0, y, s.x1 - s.x0, 26 * u, "#c98d6b")
        x = s.x0 + 20 * u
        while x < s.x1:
            bw, bh = (60 + 70 * s.r.random()) * u, (90 + 90 * s.r.random()) * u
            c = s.r.choice(["#ff8fa3", "#7bc8ff", "#ffd27a", "#8fe0b0", "#c3a6ff", "#ffb48a"])
            s.rect(x, y - bh, bw, bh, c, lw=4)
            s.rect(x + bw * 0.15, y - bh * 0.62, bw * 0.7, bh * 0.28, "#ffffff", None)
            x += bw + (12 + 30 * s.r.random()) * u
    for i in range(3):
        s.glow(w * (0.05 + 0.36 * i), f - 1230 * u, 250 * u, 30 * u, "#fffbe8")


def void(s, l):
    c0, c1 = {"day": ("#4f8dff", "#1c2f86"), "sunset": ("#ff9a4d", "#8a2348"), "danger": ("#ff4238", "#560a28"),
              "cold": ("#7fe0ff", "#1b3a7a"), "dream": ("#ffa8e0", "#7a4fd0"), "neon": ("#ff4fd8", "#2a1280"),
              "night": ("#5a6cff", "#10123f"), "dark": ("#6a4fb0", "#0c0820")}.get(l, ("#4f8dff", "#1c2f86"))
    h, w = s.diff.shape[:2]
    cx, cy = w / 2, h * 0.5
    yy, xx = np.mgrid[0:h:8, 0:w:8].astype(np.float32)
    d = np.clip(np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2) / (0.6 * h), 0, 1)[:, :, None]
    col = np.array(rgb(c0)[::-1], np.float32) * (1 - d) + np.array(rgb(c1)[::-1], np.float32) * d
    s.emis[:] = cv2.resize(col, (w, h), interpolation=cv2.INTER_LINEAR).astype(np.uint8)
    ray = light(c0, 0.18)
    over = s.emis.copy()
    for i in range(18):
        a = i * math.pi / 9
        p = np.array([(cx, cy), (cx + 2 * h * math.cos(a), cy + 2 * h * math.sin(a)), (cx + 2 * h * math.cos(a + 0.17), cy + 2 * h * math.sin(a + 0.17))])
        cv2.fillPoly(over, [np.round(p * 16).astype(np.int64).clip(-2**30, 2**30).astype(np.int32)], rgb(ray)[::-1], cv2.LINE_AA, 4)
    cv2.addWeighted(over, 0.4, s.emis, 0.6, 0, s.emis)


PAINT = {n: globals()[n] for n in LOCATIONS}


def _blur(img, k, sigma):
    h, w = img.shape[:2]
    small = cv2.resize(img, (max(1, w // k), max(1, h // k)), interpolation=cv2.INTER_AREA)
    return cv2.resize(cv2.GaussianBlur(small, (0, 0), sigma), (w, h), interpolation=cv2.INTER_LINEAR)


def paint_set(location: str, lighting: str, w: int, h: int, seed: int = 0) -> np.ndarray:
    """Finished background (BGR, uint8), MARGIN larger than the frame on every side."""
    s = _Set(w, h, seed, 1.0)
    PAINT.get(location, void)(s, lighting)
    mul, bloom, _, _ = light_of(lighting)
    lut = np.stack([np.clip(np.arange(256) * m, 0, 255) for m in mul[::-1]], 1).astype(np.uint8)[None]
    img = cv2.LUT(s.diff, lut)
    mask = cv2.max(cv2.max(s.emis[:, :, 0], s.emis[:, :, 1]), s.emis[:, :, 2])
    cv2.copyTo(s.emis, cv2.threshold(mask, 14, 255, cv2.THRESH_BINARY)[1], img)
    if location not in ("void",):
        halo = _blur(s.emis, 8, 9 * h / 1920 + 2)
        img = cv2.addWeighted(img, 1.0, halo, 0.55 * bloom, 0)
    return img
