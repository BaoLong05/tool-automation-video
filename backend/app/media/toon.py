"""Cartoon actors with joints and faces, drawn as vectors straight onto the video frame.

Everything is plain OpenCV, so it needs no GPU, browser or extra package. An actor lives in its own space:
feet at (0, 0), y grows downwards, the whole figure is 1.0 tall and looks to the right.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from functools import lru_cache

import cv2
import numpy as np

INK = "#1b1830"
KINDS = ["man", "woman", "boy", "girl", "old_man", "old_woman", "robot", "cat", "dog", "mascot"]
HAIRS = ["short", "slick", "spiky", "curly", "long", "bun", "ponytail", "bob", "bald"]
OUTFITS = ["suit", "dress", "shirt", "hoodie", "uniform", "ao_dai", "apron", "royal"]
ACCESSORIES = ["none", "glasses", "sunglasses", "crown", "cap", "headset", "bow"]
MOODS = ["neutral", "happy", "laugh", "love", "proud", "evil", "angry", "sad", "cry", "worried", "shocked", "bored",
         "crazy"]
ACTIONS = ["idle", "enter", "exit", "walk", "run", "jump", "point", "shout", "slam", "cross_arms", "hands_up",
           "shrug", "think", "hold", "give", "phone", "cry", "laugh", "tremble", "faint", "kneel", "fly", "dance"]
PROPS = ["none", "phone", "coffee", "flower", "ring", "money", "paper", "mic"]
# Expressions used by the older mascot scripts.
OLD_MOODS = {"relaxed": "happy", "wired": "crazy", "shrug": "worried"}


@lru_cache(maxsize=2048)
def rgb(h: str) -> tuple[float, float, float]:
    h = h.lstrip("#")
    h = "".join(c * 2 for c in h) if len(h) == 3 else h
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def mix(a: str, b: str, k: float) -> str:
    x, y = rgb(a), rgb(b)
    return "#%02x%02x%02x" % tuple(int(max(0, min(255, p + (q - p) * k))) for p, q in zip(x, y))


def dark(c: str, k: float = 0.22) -> str:
    return mix(c, "#120a2a", k)


def light(c: str, k: float = 0.25) -> str:
    return mix(c, "#ffffff", k)


_T = np.linspace(0, 2 * math.pi, 49)[:-1]
_CIRCLE = np.stack([np.cos(_T), np.sin(_T)], 1)


def arc(cx, cy, rx, ry, a0, a1, n=12) -> np.ndarray:
    n = max(n, int(abs(a1 - a0) / 7)) if max(rx, ry) > 0.9 else n  # big curves need more points to look round
    t = np.radians(np.linspace(a0, a1, n))
    return np.stack([cx + rx * np.cos(t), cy + ry * np.sin(t)], 1)


def bez(p0, p1, p2, n=14) -> np.ndarray:
    t = np.linspace(0, 1, n)[:, None]
    return (1 - t) ** 2 * np.array(p0, float) + 2 * t * (1 - t) * np.array(p1, float) + t ** 2 * np.array(p2, float)


class Pen:
    """Draws shapes given in local units through a 2x3 matrix, tinting every colour with the scene's light."""

    def __init__(self, img: np.ndarray, m: np.ndarray, mul=(1.0, 1.0, 1.0), rim: str | None = None):
        self.img, self.m, self.mul, self.rim = img, m, mul, rim
        self.s = math.sqrt(abs(np.linalg.det(m[:, :2])))

    def at(self, x=0.0, y=0.0, rot=0.0, sx=1.0, sy=None) -> "Pen":
        sy = sx if sy is None else sy
        c, s = math.cos(rot), math.sin(rot)
        k = np.array([[c * sx, -s * sy, x], [s * sx, c * sy, y], [0, 0, 1]], float)
        return Pen(self.img, self.m @ k, self.mul, self.rim)

    def color(self, c: str) -> tuple:
        r, g, b = rgb(c)
        out = (min(255, b * self.mul[2]), min(255, g * self.mul[1]), min(255, r * self.mul[0]))
        return out if self.img.shape[2] == 3 else (*out, 255)

    def pts(self, p) -> np.ndarray:
        p = np.asarray(p, float)
        return np.round((p @ self.m[:, :2].T + self.m[:, 2]) * 16).astype(np.int32)

    def poly(self, p, fill: str | None, line: str | None = INK, w: float = 0.011, closed=True) -> None:
        q = self.pts(p)
        if self.rim:  # light-from-behind pass: only a fat outline
            if fill:
                cv2.polylines(self.img, [q], True, self.color(self.rim), max(2, int(self.s * w * 2.2)) + 6, cv2.LINE_AA, 4)
            return
        if fill:
            cv2.fillPoly(self.img, [q], self.color(fill), cv2.LINE_AA, 4)
        if line:
            cv2.polylines(self.img, [q], closed, self.color(line), max(1, round(self.s * w)), cv2.LINE_AA, 4)

    def line(self, p, color: str, w: float) -> None:
        if not self.rim:
            cv2.polylines(self.img, [self.pts(p)], False, self.color(color), max(1, round(self.s * w)), cv2.LINE_AA, 4)

    def ell(self, cx, cy, rx, ry=None, fill=None, line=INK, w=0.011, rot=0.0) -> None:
        p = _CIRCLE * (rx, ry if ry is not None else rx)
        if rot:
            c, s = math.cos(rot), math.sin(rot)
            p = p @ np.array([[c, s], [-s, c]])
        self.poly(p + (cx, cy), fill, line, w)

    def limb(self, p, color: str, w: float, o: float = 0.011) -> None:
        q, a, b = [self.pts(p)], max(1, round(self.s * w)), max(1, round(self.s * o))
        if self.rim:
            cv2.polylines(self.img, q, False, self.color(self.rim), a + 2 * b + 7, cv2.LINE_AA, 4)
            return
        cv2.polylines(self.img, q, False, self.color(INK), a + 2 * b, cv2.LINE_AA, 4)
        cv2.polylines(self.img, q, False, self.color(color), a, cv2.LINE_AA, 4)


@dataclass
class Look:
    kind: str = "man"
    hair: str = "short"
    hair_color: str = "#2b2233"
    outfit: str = "shirt"
    outfit_color: str = "#3d6df2"
    skin: str = "#ffd9b8"
    accessory: str = "none"

    @property
    def animal(self) -> bool:
        return self.kind in ("cat", "dog")

    @property
    def body_tone(self) -> str:
        if self.kind == "robot":
            return "#c9d3e6"
        return self.hair_color if self.animal or self.kind == "mascot" else self.skin

    @property
    def height(self) -> float:
        return {"boy": 0.8, "girl": 0.8, "cat": 0.72, "dog": 0.76, "mascot": 0.75, "old_man": 0.95,
                "old_woman": 0.9, "woman": 0.96}.get(self.kind, 1.0)


@dataclass
class State:
    """What an actor does at one moment."""
    action: str = "idle"
    mood: str = "neutral"
    t: float = 0.0            # seconds since this action started
    clock: float = 0.0        # seconds since the scene started (blinking, breathing)
    talk: float = 0.0         # 0..1 how open the mouth is
    gaze: float = 0.0         # -1..1, where the eyes look
    prop: str = "none"
    seed: int = 0
    extra: dict = field(default_factory=dict)


def ease(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return 1 - (1 - x) ** 3


def back_out(x: float) -> float:
    x = max(0.0, min(1.0, x)) - 1
    return 1 + 2.7 * x ** 3 + 1.7 * x ** 2


# upper and lower arm angle for the back arm and the front arm; 0 = hanging down, + = outwards, - = across the body
IDLE = (0.28, 0.12, 0.28, 0.12)
ARMS = {"idle": IDLE, "cross_arms": (0.42, -1.75, 0.42, -1.45), "point": (0.55, -0.75, 1.5, 1.58),
        "hands_up": (2.45, 2.85, 2.45, 2.85), "shrug": (0.75, 2.0, 0.75, 2.0), "phone": (0.35, -0.3, 0.45, -2.25),
        "think": (0.35, -1.55, 0.42, -2.62), "cry": (0.6, -2.72, 0.6, -2.72), "shout": (1.0, 1.75, 1.25, 1.95),
        "hold": (0.28, 0.1, 0.5, -1.95), "give": (0.3, 0.1, 1.15, 1.75), "laugh": (0.45, -1.35, 0.5, -1.6),
        "tremble": (0.5, -2.1, 0.5, -2.1), "kneel": (0.35, -0.2, 1.1, 1.85), "fly": (2.7, 2.9, 1.0, 0.6),
        "faint": (1.5, 1.9, 1.7, 2.1), "jump": (2.2, 2.6, 2.2, 2.6)}


def _pose(st: State) -> dict:
    """Joint angles and body offsets for the current moment."""
    t, a = st.t, st.action
    breathe = math.sin(st.clock * 2.3 + st.seed)
    p = {"arms": list(IDLE), "legs": [(0.05, 0.05), (0.05, 0.05)], "dy": 0.0, "dx": 0.0, "rot": 0.0,
         "head": 0.02 * math.sin(st.clock * 1.3 + st.seed), "sq": 1 + 0.008 * breathe}
    k = back_out(t / 0.35)
    target = ARMS.get(a, IDLE)
    p["arms"] = [i + (j - i) * k for i, j in zip(IDLE, target)]
    p["arms"][0] += 0.04 * breathe
    p["arms"][2] += 0.04 * breathe
    if a in ("walk", "run", "enter", "exit"):
        f, amp = (13.0, 0.75) if a == "run" else (9.0, 0.42)
        s = math.sin(st.clock * f)
        p["legs"] = [(s * amp, s * amp - max(0, -s) * amp), (-s * amp, -s * amp - max(0, s) * amp)]
        lift = 1.4 if a == "run" else 0.35
        p["arms"] = [-s * amp, -s * amp - lift * 0.6, s * amp, s * amp + lift * 0.6]
        p["dy"], p["rot"] = -abs(math.cos(st.clock * f)) * 0.03, 0.12 if a == "run" else 0.03
    elif a == "jump":
        ph = (t % 0.75) / 0.75
        p["dy"] = -0.11 * 4 * ph * (1 - ph)
        p["sq"] = 1 + 0.1 * math.sin(math.pi * ph) - (0.09 if ph < 0.1 or ph > 0.92 else 0)
    elif a == "point":
        p["rot"] = 0.05 * k
        p["arms"][3] += 0.03 * math.sin(t * 9)
    elif a == "shout":
        p["rot"], p["dx"] = 0.09 * k, 0.006 * math.sin(t * 55)
        p["head"] = 0.05 * math.sin(t * 17)
    elif a == "slam":
        x = (t % 1.5) / 1.5
        up = ease(x / 0.45) if x < 0.45 else 1 - ease((x - 0.45) / 0.12)
        p["arms"] = [0.5, -0.6, 0.9 + 1.6 * up, 0.9 + 1.9 * up]
        p["rot"] = -0.05 * up + 0.13 * (1 - up)
    elif a == "laugh":
        p["dy"], p["head"] = -0.014 * abs(math.sin(t * 11)), -0.13 + 0.03 * math.sin(t * 11)
        p["rot"] = -0.05
    elif a == "cry":
        p["dy"], p["head"], p["rot"] = 0.008 * math.sin(t * 13), 0.14, 0.05
    elif a == "tremble":
        p["dx"], p["head"], p["sq"] = 0.007 * math.sin(t * 60), 0.05, 0.965
    elif a == "faint":
        x = ease((t - 0.25) / 0.55)
        p["rot"], p["dy"], p["dx"] = -1.42 * x, -0.05 * x, 0.12 * x
        p["dx"] += 0.01 * math.sin(t * 25) * (t < 0.25)
    elif a == "kneel":
        p["dy"], p["legs"] = 0.115 * k, [(-0.15 * k, -1.5 * k), (1.35 * k, 0.0)]
    elif a == "fly":
        p["dy"], p["rot"] = -0.2 + 0.03 * math.sin(t * 3), 0.25
        p["legs"] = [(-0.5, -0.8), (-0.3, -0.7)]
    elif a == "dance":
        s = math.sin(t * 8)
        p["arms"], p["rot"] = [1.6 + s, 2.6 + s * 0.5, 1.6 - s, 2.6 - s * 0.5], 0.09 * s
        p["dy"], p["legs"] = -0.03 * abs(s), [(0.15 + 0.12 * s, 0.1), (0.15 - 0.12 * s, 0.1)]
    elif a == "think":
        p["head"] = 0.09
    elif a == "shrug":
        p["dy"], p["head"] = -0.006 * k, 0.1 * k
    return p


ARM_U, ARM_L, LEG_U, LEG_L = 0.145, 0.135, 0.14, 0.13


def _joint(x, y, side, a, b, lu, ll):
    e = (x + side * lu * math.sin(a), y + lu * math.cos(a))
    return e, (e[0] + side * ll * math.sin(b), e[1] + ll * math.cos(b))


def draw_actor(pen: Pen, look: Look, st: State) -> None:
    p = _pose(st)
    pen = pen.at(p["dx"], p["dy"], p["rot"], 2 - p["sq"], p["sq"])
    if look.kind == "mascot":
        return _blob(pen, look, st, p)
    female = look.kind in ("woman", "girl", "old_woman")
    tone, cloth = look.body_tone, look.outfit_color
    robe = look.outfit in ("dress", "ao_dai", "royal")
    pants = {"suit": dark(cloth, 0.18), "uniform": "#2a3a68", "hoodie": "#39415f", "apron": "#4a4e69",
             "ao_dai": "#f6f2ff"}.get(look.outfit, "#33406b")
    sleeve = {"uniform": "#fbfbff", "apron": "#f3ead8"}.get(look.outfit, cloth)
    if look.kind == "robot":
        pants, sleeve, tone = "#8e9bb8", "#aab6cf", "#e4ebf7"
    shoulder, hip = (0.105 if female else 0.13), 0.062
    if look.outfit == "royal":
        sway = 0.03 * math.sin(st.clock * 3)
        pen.poly([(-0.12, -0.55), (0.12, -0.55), (0.2 + sway, -0.03), (-0.24 + sway, -0.03)], dark(cloth, 0.45))
    if look.animal:
        w = 0.06 * math.sin(st.clock * 6)
        pen.limb(bez((-0.05, -0.26), (-0.3, -0.2), (-0.27 + w, -0.45)), tone, 0.045)
    _hair_back(pen.at(0, -0.76, p["head"], 0.2), look, st)
    (a0, b0, a1, b1) = p["arms"]
    front_over_face = st.action in ("cry", "think", "phone", "tremble")

    def arm(side, a, b, prop="none"):
        x, y = side * shoulder, -0.525
        e, h = _joint(x, y, side, a, b, ARM_U, ARM_L)
        cut = (e[0] + (h[0] - e[0]) * 0.72, e[1] + (h[1] - e[1]) * 0.72)
        pen.limb([e, h], tone, 0.045)
        pen.limb([(x, y), e, cut], sleeve, 0.062)
        pen.ell(h[0], h[1], 0.036, fill=tone)
        if prop != "none" and not pen.rim:
            _prop(pen.at(h[0], h[1]), prop, st)

    if not front_over_face and st.action != "cross_arms":
        arm(-1, a0, b0)
    for side, (u, l) in zip((-1, 1), p["legs"]):
        k, f = _joint(side * hip, -0.29, 1, u if st.action in ("walk", "run", "enter", "exit", "kneel", "fly")
                      else side * u, l if st.action in ("walk", "run", "enter", "exit", "kneel", "fly") else side * l,
                      LEG_U, LEG_L)
        bare = look.outfit == "dress"
        pen.limb([(side * hip, -0.29), k, f], tone if bare else pants, 0.05 if bare else 0.066)
        pen.ell(f[0] + 0.018, f[1] + 0.0, 0.052, 0.026, fill="#f4f4fb" if look.outfit in ("hoodie", "shirt") else "#2a2338")
    _torso(pen, look, st, shoulder, tone, cloth, robe)
    if st.action == "cross_arms":
        arm(-1, a0, b0)
    if not front_over_face:
        arm(1, a1, b1, st.prop)
    head = pen.at(0.008, -0.76, p["head"], 0.2)
    pen.limb([(0, -0.6), (0, -0.55)], tone, 0.055)
    _head(head, look, st)
    if front_over_face:
        arm(-1, a0, b0)
        arm(1, a1, b1, st.prop if st.prop != "none" else ("phone" if st.action == "phone" else "none"))


def _torso(pen, look, st, sh, tone, cloth, robe) -> None:
    b = 0.105 if sh < 0.12 else 0.115
    top, hip = -0.575, -0.27
    body = np.concatenate([bez((-0.05, top), (-sh - 0.03, top + 0.005), (-sh - 0.012, top + 0.075), 6),
                           [(-b, hip)], [(b, hip)],
                           bez((sh + 0.012, top + 0.075), (sh + 0.03, top + 0.005), (0.05, top), 6)])
    o = look.outfit
    if look.kind == "robot":
        pen.poly(body, "#d5deee")
        glow = "#46e6ff" if st.mood not in ("angry", "evil") else "#ff4b5c"
        pen.ell(0, -0.44, 0.045, fill=glow)
        pen.ell(0, -0.44, 0.02, fill="#ffffff", line=None)
        return
    if robe:
        sway = 0.012 * math.sin(st.clock * 3)
        low = -0.13 if o == "dress" else -0.055
        flare = 0.19 if o == "dress" else (0.13 if o == "ao_dai" else 0.17)
        skirt = np.concatenate([bez((-0.085, -0.4), (-0.1, -0.25), (-flare + sway, low)),
                                bez((-flare + sway, low), (0, low + 0.03), (flare + sway, low), 7),
                                bez((flare + sway, low), (0.1, -0.25), (0.085, -0.4))])
        pen.poly(skirt, cloth)
        pen.line([(-0.03, -0.3), (-0.06 + sway, low)], dark(cloth), 0.009)
        pen.line([(0.04, -0.3), (0.08 + sway, low)], dark(cloth), 0.009)
        body[(body[:, 1] > -0.3)] *= (0.82, 1.28)
        pen.poly(body, cloth)
        if o == "ao_dai":
            pen.poly([(-0.045, -0.6), (0.045, -0.6), (0.05, -0.565), (-0.05, -0.565)], cloth)
        elif o == "royal":
            pen.poly([(-0.1, -0.585), (0.1, -0.585), (0.13, -0.52), (0, -0.49), (-0.13, -0.52)], "#fff6e0")
            pen.poly([(-0.1, -0.37), (0.1, -0.37), (0.1, -0.34), (-0.1, -0.34)], "#ffc93c")
        else:
            pen.poly([(-0.05, -0.578), (0.05, -0.578), (0, -0.52)], tone)
            pen.poly([(-0.085, -0.405), (0.085, -0.405), (0.09, -0.375), (-0.09, -0.375)], dark(cloth, 0.35))
        return
    base = {"uniform": "#fbfbff", "apron": "#f3ead8"}.get(o, cloth)
    pen.poly(body, base)
    # soft shadow on the side away from the light
    pen.poly([(-sh, top + 0.09), (-sh * 0.55, top + 0.1), (-b * 0.6, hip + 0.005), (-b * 0.97, hip + 0.005)], dark(base, 0.18), None)
    if o == "suit":
        pen.poly([(-0.052, top - 0.004), (0.052, top - 0.004), (0.0, -0.37)], "#ffffff")
        pen.poly([(-0.016, -0.565), (0.016, -0.565), (0.022, -0.44), (0, -0.405), (-0.022, -0.44)], "#d7263d")
        for s in (-1, 1):
            pen.poly([(s * 0.05, top - 0.006), (s * 0.096, top + 0.045), (s * 0.06, top + 0.085), (0, -0.365)], light(cloth, 0.1))
        pen.ell(0.006, -0.325, 0.008, fill="#ffe08a", line=None)
        pen.poly([(0.066, -0.475), (0.1, -0.482), (0.094, -0.458), (0.068, -0.455)], "#ffffff", None)
    elif o == "hoodie":
        pen.poly(np.concatenate([arc(0, -0.565, 0.1, 0.045, 180, 0), arc(0, -0.555, 0.062, 0.02, 0, 180)]), light(cloth, 0.15))
        for s in (-1, 1):
            pen.line([(s * 0.025, -0.53), (s * 0.03, -0.45)], "#ffffff", 0.008)
        pen.poly([(-0.06, -0.37), (0.06, -0.37), (0.08, -0.29), (-0.08, -0.29)], dark(cloth, 0.12))
    elif o == "uniform":
        pen.line([(0, -0.55), (0, -0.28)], "#c9cbe0", 0.007)
        pen.poly([(-0.06, -0.58), (0.06, -0.58), (0.015, -0.525), (-0.015, -0.525)], "#e63946")
        pen.poly([(-0.012, -0.53), (0.012, -0.53), (0.045, -0.43), (0.0, -0.46), (-0.045, -0.43)], "#e63946")
    elif o == "apron":
        pen.poly([(-0.065, -0.5), (0.065, -0.5), (0.1, -0.25), (-0.1, -0.25)], cloth)
        pen.poly([(-0.04, -0.37), (0.04, -0.37), (0.035, -0.32), (-0.035, -0.32)], dark(cloth, 0.15))
    else:
        pen.poly([(-0.045, -0.578), (0.045, -0.578), (0.0, -0.53)], tone)
        pen.line([(0, -0.53), (0, -0.28)], dark(base), 0.007)


# ---------------- hair (head space: the head is a circle of radius 1) ----------------
def _hair_back(h: Pen, look: Look, st: State) -> None:
    if look.kind == "robot" or look.animal:
        return
    c, s = dark("#dcdce6" if look.kind.startswith("old") else look.hair_color, 0.12), 0.06 * math.sin(st.clock * 2.6)
    if look.hair == "long":
        h.poly(np.concatenate([arc(0, -0.1, 1.17, 1.1, 180, 360), bez((1.17, 0), (1.3, 1.0), (0.95 + s, 1.75)),
                               bez((0.95 + s, 1.75), (0, 1.5), (-1.0 + s, 1.75)), bez((-1.0 + s, 1.75), (-1.35, 1.0), (-1.17, 0))]), c, w=0.055)
    elif look.hair == "bob":
        h.poly(np.concatenate([arc(0, -0.05, 1.17, 1.1, 180, 360), bez((1.17, 0), (1.3, 0.7), (0.9, 0.95)),
                               bez((-0.9, 0.95), (-1.3, 0.7), (-1.17, 0))]), c, w=0.055)
    elif look.hair == "ponytail":
        h.poly(np.concatenate([bez((-0.7, -0.75), (-2.1, -0.7), (-1.75 + s * 2, 1.0)),
                               bez((-1.75 + s * 2, 1.0), (-1.2, 0.3), (-0.8, 0.1))]), c, w=0.055)
    elif look.hair == "bun":
        h.ell(-0.25, -1.15, 0.45, fill=c, w=0.055)


def _hair_front(h: Pen, look: Look) -> None:
    c, st = look.hair_color, look.hair
    if st == "bald":
        h.poly(arc(-0.35, -0.55, 0.28, 0.16, 200, 330), None, "#ffffff", 0.06, closed=False)
        return
    r = 1.09
    outer = arc(0, -0.03, r, r + 0.02, 172, 368, 18)
    if st == "slick":  # swept back, one loose strand: the drama CEO
        outer = np.concatenate([bez((-1.07, 0.15), (-1.35, -0.9), (-0.35, -1.25)), bez((-0.35, -1.25), (0.9, -1.5), (1.08, -0.1))])
        inner = [(0.98, -0.3), (0.75, -0.62), (0.3, -0.72), (-0.45, -0.5), (-0.85, -0.2), (-0.93, 0.15)]
    elif st == "spiky":
        outer = np.array([(-1.08, 0.12), (-1.4, -0.35), (-1.12, -0.5), (-1.3, -1.0), (-0.8, -0.98), (-0.6, -1.5), (-0.2, -1.12),
                          (0.25, -1.6), (0.45, -1.1), (0.98, -1.25), (0.95, -0.7), (1.35, -0.55), (1.07, 0.1)])
        inner = [(0.92, -0.15), (0.7, -0.5), (0.45, -0.25), (0.2, -0.58), (-0.1, -0.25), (-0.4, -0.55), (-0.65, -0.2), (-0.92, 0.1)]
    elif st == "curly":
        for x, y, q in ((-0.95, -0.25, .34), (-0.8, -0.75, .4), (-0.35, -1.05, .42), (0.2, -1.1, .42), (0.68, -0.85, .4), (0.97, -0.35, .33)):
            h.ell(x, y, q, fill=c, w=0.055)
        inner = [(0.85, -0.35), (0.4, -0.55), (0, -0.45), (-0.45, -0.55), (-0.88, -0.2)]
        h.poly(np.concatenate([arc(0, -0.1, 1.0, 1.0, 190, 350), inner]), c, None)
        return
    elif st in ("long", "ponytail", "bun"):
        inner = [(1.0, 0.35), (0.86, -0.25), (0.5, -0.62), (0.1, -0.78), (-0.25, -0.5), (-0.7, -0.28), (-0.88, 0.05), (-1.0, 0.45)]
    elif st == "bob":
        inner = [(1.0, 0.5), (0.88, -0.2), (0.6, -0.28), (0.3, -0.22), (0, -0.28), (-0.3, -0.22), (-0.6, -0.28), (-0.88, -0.2), (-1.0, 0.5)]
    else:
        inner = [(0.93, -0.1), (0.78, -0.48), (0.35, -0.3), (0.28, -0.52), (-0.25, -0.28), (-0.3, -0.5), (-0.75, -0.25), (-0.93, 0.05)]
    h.poly(np.concatenate([outer, inner]), c, w=0.055)
    h.line(bez((-0.6, -0.85), (-0.2, -1.05), (0.3, -0.98)), light(c, 0.35), 0.09)
    if st == "slick":
        h.line(bez((0.2, -0.75), (0.5, -0.65), (0.42, -0.3)), c, 0.09)


# ---------------- head and face ----------------
def _head(h: Pen, look: Look, st: State) -> None:
    tone, mood = look.body_tone, OLD_MOODS.get(st.mood, st.mood)
    old = look.kind.startswith("old")
    if look.kind == "robot":
        h.line([(0, -1), (0, -1.45)], INK, 0.09)
        h.ell(0, -1.5, 0.15, fill="#ff4b5c" if math.sin(st.clock * 9) > 0 else "#ffb3ba", w=0.05)
        h.poly(np.concatenate([arc(0.75, -0.65, .3, .3, 270, 360, 5), arc(0.75, 0.6, .3, .3, 0, 90, 5),
                               arc(-0.75, 0.6, .3, .3, 90, 180, 5), arc(-0.75, -0.65, .3, .3, 180, 270, 5)]), "#d5deee", w=0.06)
        h.poly(np.concatenate([arc(0.62, -0.4, .2, .2, 270, 360, 4), arc(0.62, 0.45, .2, .2, 0, 90, 4),
                               arc(-0.62, 0.45, .2, .2, 90, 180, 4), arc(-0.62, -0.4, .2, .2, 180, 270, 4)]), "#141a33", w=0.05)
        return _robot_face(h, st, mood)
    if look.animal:
        for s in (-1, 1):
            if look.kind == "cat":
                h.poly([(s * 0.95, -0.45), (s * 0.85, -1.4), (s * 0.25, -0.92)], tone, w=0.055)
                h.poly([(s * 0.82, -0.68), (s * 0.77, -1.15), (s * 0.45, -0.9)], "#ff9fb0", None)
    else:
        for s in (-1, 1):
            h.ell(s * 0.99, 0.12, 0.17, 0.21, fill=tone, w=0.05)
    if old:
        look = Look(look.kind, look.hair, "#dcdce6", look.outfit, look.outfit_color, look.skin, look.accessory)
    h.poly(np.concatenate([arc(0, -0.05, 1.0, 0.97, 180, 360, 16), bez((1.0, 0), (0.98, 0.72), (0.35, 0.95), 7),
                           bez((0.35, 0.95), (0, 1.04), (-0.35, 0.95), 4), bez((-0.35, 0.95), (-0.98, 0.72), (-1.0, 0), 7)]), tone, w=0.055)
    if mood in ("shocked", "worried", "cry") and not h.rim and not look.animal:  # blue shade on the forehead
        h.poly(np.concatenate([arc(0, -0.05, 0.96, 0.93, 200, 340), [(0.8, -0.2), (-0.8, -0.2)]]), mix(tone, "#7f8fe0", 0.35), None)
    if look.kind == "dog":
        for s in (-1, 1):
            h.poly(np.concatenate([bez((s * 0.6, -0.85), (s * 1.5, -0.9), (s * 1.3, 0.4)), bez((s * 1.3, 0.4), (s * 0.95, 0.3), (s * 0.85, -0.3))]), dark(tone, 0.35), w=0.055)
    _face(h, look, st, mood)
    if not look.animal:
        _hair_front(h, look)
    if old:
        for s in (-1, 1):
            h.line(bez((s * 0.62, 0.42), (s * 0.7, 0.55), (s * 0.6, 0.68)), dark(tone, 0.3), 0.04)
        if look.kind == "old_man":
            h.poly(np.concatenate([bez((0, 0.4), (0.4, 0.32), (0.55, 0.62)), bez((0.55, 0.62), (0.2, 0.56), (0, 0.55)),
                                   bez((0, 0.55), (-0.2, 0.56), (-0.55, 0.62)), bez((-0.55, 0.62), (-0.4, 0.32), (0, 0.4))]), "#f0f0f6", w=0.04)
    _accessory(h, look)


def _face(h: Pen, look: Look, st: State, mood: str) -> None:
    if h.rim:
        return
    gx = 0.13 + 0.1 * st.gaze
    tone = look.body_tone
    blink = (st.clock + st.seed * 0.7) % 3.1 < 0.12 and mood not in ("shocked", "crazy")
    ex, ey = 0.4, 0.1
    big = {"shocked": 1.3, "love": 1.12, "crazy": 1.2, "angry": 0.92, "evil": 0.85, "bored": 0.95}.get(mood, 1.0)
    rx, ry = 0.185 * big, 0.25 * big
    red = {"love": 0.9, "angry": 0.6, "laugh": 0.5, "cry": 0.6, "happy": 0.45}.get(mood, 0.25)
    for s in (-1, 1):
        h.ell(s * 0.62 + gx, 0.46, 0.17, 0.095, fill=mix(tone, "#ff5d73", red), line=None)
    for s in (-1, 1):
        x = s * ex + gx
        if mood in ("happy", "laugh") and (mood == "laugh" or st.talk < 0.02) or blink:
            up = -1 if not blink else 0.4
            h.line(bez((x - rx, ey + 0.04), (x, ey + 0.28 * up), (x + rx, ey + 0.04)), INK, 0.085)
        elif mood == "love":
            q = 0.25 * (1 + 0.12 * math.sin(st.clock * 9))
            h.poly(np.concatenate([bez((x, ey + q), (x - 1.7 * q, ey - 0.2 * q), (x - 0.55 * q, ey - 0.95 * q)), [(x, ey - 0.5 * q)],
                                   bez((x + 0.55 * q, ey - 0.95 * q), (x + 1.7 * q, ey - 0.2 * q), (x, ey + q))]), "#ff3d68", w=0.045)
        else:
            h.ell(x, ey, rx, ry, fill="#ffffff", w=0.05)
            px, py = x + 0.06 * (0.6 + st.gaze), ey + (0.07 if mood in ("sad", "cry", "bored") else 0.02)
            k = {"shocked": 0.38, "crazy": 0.3}.get(mood, 0.72)
            iris = {"evil": "#d7263d", "angry": "#7a1f2b"}.get(mood, "#4a2c2a" if not look.animal else "#2f6b4f")
            h.ell(px, py, rx * k, ry * k, fill=iris, line=INK, w=0.04)
            h.ell(px, py, rx * k * 0.5, ry * k * 0.5, fill=INK, line=None)
            h.ell(px - rx * 0.2, py - ry * 0.28, rx * 0.2, fill="#ffffff", line=None)
            if mood in ("bored", "evil", "proud"):
                h.poly([(x - rx * 1.25, ey - ry * 1.25), (x + rx * 1.25, ey - ry * 1.25), (x + rx * 1.2, ey - ry * 0.12), (x - rx * 1.2, ey - ry * 0.12)], tone, None)
                h.line([(x - rx * 1.1, ey - ry * 0.12), (x + rx * 1.1, ey - ry * 0.12)], INK, 0.07)
            if look.kind in ("woman", "girl") and mood != "shocked":
                h.line([(x + s * rx * 0.75, ey - ry * 0.7), (x + s * rx * 1.55, ey - ry * 1.05)], INK, 0.055)
        # brows: inner end down = angry, inner end up = sad
        tilt = {"angry": 0.2, "evil": 0.17, "sad": -0.16, "cry": -0.18, "worried": -0.15, "proud": 0.05, "crazy": 0.1 * s}.get(mood, 0.0)
        lift = {"shocked": -0.17, "angry": 0.09, "evil": 0.06, "love": -0.05, "crazy": -0.08}.get(mood, 0)
        if mood == "proud" and s > 0:
            lift -= 0.1
        by = ey - 0.42 + lift
        bc = dark(look.hair_color if not look.kind.startswith("old") else "#b9b9c8", 0.25) if not look.animal else INK
        h.line(bez((x + s * 0.23, by - tilt), (x, by - 0.07), (x - s * 0.2, by + tilt)), bc, 0.1)
    if look.animal:
        h.poly([(gx - 0.09, 0.34), (gx + 0.09, 0.34), (gx, 0.44)], "#ff7d92" if look.kind == "cat" else INK, w=0.03)
        for s in (-1, 1):
            for q in (-0.05, 0.08):
                h.line([(gx + s * 0.5, 0.5 + q), (gx + s * 1.05, 0.46 + q * 2.4)], INK, 0.025)
    else:
        h.line(bez((gx + 0.05, 0.28), (gx + 0.13, 0.4), (gx + 0.02, 0.4)), dark(tone, 0.35), 0.045)
    _mouth(h, gx, 0.62, mood, st.talk)
    if mood in ("cry", "sad"):
        for s in (-1, 1):
            for q in range(2 if mood == "cry" else 1):
                f = (st.clock * 1.5 + q * 0.5 + (s > 0) * 0.25) % 1
                x, y = s * ex + gx + s * 0.1, ey + 0.22 + f * 0.75
                h.poly(np.concatenate([[(x, y - 0.17)], arc(x, y, 0.085, 0.1, -20, 200, 8)]), "#6fd3ff", w=0.03)
    if mood in ("worried", "shocked"):
        y = -0.35 + 0.2 * ((st.clock * 0.8) % 1)
        h.poly(np.concatenate([[(0.82, y - 0.26)], arc(0.82, y, 0.12, 0.13, -20, 200, 8)]), "#8fe0ff", w=0.035)
    if mood == "angry":
        k = 1 + 0.15 * math.sin(st.clock * 12)
        for a in range(4):
            t = a * math.pi / 2 + math.pi / 4
            c, s = math.cos(t), math.sin(t)
            q = np.array([(0.05, 0.15), (0.06, 0.06), (0.15, 0.05)]) * k * 1.3
            h.line(q @ np.array([[c, s], [-s, c]]) + (-0.55, -0.62), "#e0142f", 0.06)


def _mouth(h: Pen, x: float, y: float, mood: str, talk: float) -> None:
    inside, tongue = "#7a1230", "#ff6b81"
    if mood == "shocked":
        k = 0.8 + 0.5 * talk
        h.ell(x, y + 0.05, 0.15, 0.2 * k, fill=inside, w=0.05)
        return
    if mood == "laugh" or (mood in ("happy", "love", "crazy") and talk > 0.12):
        o = 0.32 if mood == "laugh" else 0.12 + 0.24 * talk
        h.poly(np.concatenate([[(x - 0.3, y - 0.1)], [(x + 0.3, y - 0.1)], arc(x, y - 0.1, 0.3, o, 0, 180)]), inside, w=0.05)
        h.poly(arc(x, y - 0.1 + o * 0.78, 0.17, o * 0.3, 0, 360), tongue, None)
        h.poly([(x - 0.24, y - 0.085), (x + 0.24, y - 0.085), (x + 0.2, y - 0.02), (x - 0.2, y - 0.02)], "#ffffff", None)
        return
    if talk > 0.12:
        o = 0.05 + 0.2 * talk
        if mood == "angry":
            h.poly([(x - 0.26, y - o * 0.8), (x + 0.26, y - o * 0.8), (x + 0.32, y + o), (x - 0.32, y + o)], inside, w=0.05)
            h.poly([(x - 0.22, y - o * 0.72), (x + 0.22, y - o * 0.72), (x + 0.22, y - o * 0.3), (x - 0.22, y - o * 0.3)], "#ffffff", None)
        else:
            h.ell(x, y, 0.17 + 0.03 * talk, o, fill=inside, w=0.05)
            h.ell(x, y + o * 0.5, 0.1, o * 0.35, fill=tongue, line=None)
        return
    shape = {"happy": (0.24, 0.17), "love": (0.24, 0.17), "sad": (0.2, -0.15), "cry": (0.26, -0.2), "worried": (0.17, -0.07),
             "angry": (0.22, -0.12), "bored": (0.15, 0.0), "neutral": (0.14, 0.05), "crazy": (0.3, 0.2)}.get(mood)
    if shape:
        w, k = shape
        h.line(bez((x - w, y - k * 0.4), (x, y + k), (x + w, y - k * 0.4)), INK, 0.075)
    else:  # proud, evil: one-sided smirk
        h.line(bez((x - 0.2, y + 0.04), (x + 0.1, y + 0.1), (x + 0.28, y - 0.12)), INK, 0.075)
        if mood == "evil":
            h.poly([(x + 0.02, y + 0.05), (x + 0.12, y + 0.02), (x + 0.09, y + 0.14)], "#ffffff", w=0.025)


def _robot_face(h: Pen, st: State, mood: str) -> None:
    if h.rim:
        return
    c = "#ff4b5c" if mood in ("angry", "evil") else ("#ff7eb6" if mood == "love" else "#46e6ff")
    gx = 0.1 + 0.08 * st.gaze
    for s in (-1, 1):
        x = s * 0.33 + gx
        if mood in ("angry", "evil"):
            h.poly([(x - s * 0.17, 0.05), (x + s * 0.2, -0.2), (x + s * 0.17, 0.12)], c, None)
        elif mood in ("happy", "laugh", "proud"):
            h.line(bez((x - 0.16, 0.05), (x, -0.25), (x + 0.16, 0.05)), c, 0.1)
        elif mood in ("sad", "cry", "worried"):
            h.line([(x - s * 0.14, -0.15), (x + s * 0.16, 0.03)], c, 0.11)
        else:
            h.ell(x, -0.05, 0.13, 0.19 if (st.clock % 2.9) > 0.12 else 0.03, fill=c, line=None)
    n = 9
    for i in range(n):  # voice bars instead of a mouth
        a = 0.03 + 0.17 * st.talk * abs(math.sin(i * 1.9 + st.clock * 21))
        h.line([(gx - 0.32 + i * 0.08, 0.36 - a), (gx - 0.32 + i * 0.08, 0.36 + a)], c, 0.045)


def _accessory(h: Pen, look: Look) -> None:
    a = look.accessory
    if a in ("glasses", "sunglasses"):
        for s in (-1, 1):
            if a == "glasses":
                h.ell(s * 0.4 + 0.13, 0.1, 0.29, 0.3, line="#22223b", w=0.055)
            else:
                h.poly([(s * 0.4 - 0.18, -0.12), (s * 0.4 + 0.44, -0.12), (s * 0.4 + 0.37, 0.27), (s * 0.4 - 0.07, 0.29)], "#17172b", w=0.045)
                h.line([(s * 0.4 - 0.03, -0.02), (s * 0.4 + 0.07, 0.16)], "#8a8fd6", 0.06)
        h.line([(-0.02, 0.05), (0.27, 0.05)], "#22223b", 0.055)
    elif a == "crown":
        h.poly([(-0.6, -0.85), (-0.72, -1.5), (-0.33, -1.17), (0, -1.68), (0.33, -1.17), (0.72, -1.5), (0.6, -0.85)], "#ffc93c", w=0.055)
        h.ell(0, -1.05, 0.1, fill="#e0142f", w=0.035)
    elif a == "cap":
        h.poly(arc(0, -0.38, 1.1, 0.9, 180, 360), look.outfit_color, w=0.055)
        h.poly(np.concatenate([bez((0.3, -0.42), (1.3, -0.6), (1.65, -0.25)), bez((1.65, -0.25), (1.0, -0.3), (0.3, -0.32))]), dark(look.outfit_color), w=0.05)
    elif a == "headset":
        h.line(arc(0, -0.1, 1.14, 1.14, 185, 355), "#22223b", 0.12)
        h.ell(-1.03, 0.12, 0.22, 0.3, fill="#ff4b5c", w=0.05)
        h.ell(1.03, 0.12, 0.22, 0.3, fill="#ff4b5c", w=0.05)
    elif a == "bow":
        for s in (-1, 1):
            h.poly([(-0.5, -0.98), (-0.5 + s * 0.45, -1.28), (-0.5 + s * 0.45, -0.7)], "#ff3d68", w=0.045)
        h.ell(-0.5, -0.98, 0.12, fill="#ff3d68", w=0.045)


def _prop(p: Pen, kind: str, st: State) -> None:
    if kind == "phone":
        q = p.at(0.01, -0.02, -0.2)
        q.poly([(-0.033, -0.065), (0.033, -0.065), (0.033, 0.055), (-0.033, 0.055)], "#17172b", w=0.008)
        q.poly([(-0.025, -0.056), (0.025, -0.056), (0.025, 0.045), (-0.025, 0.045)], "#7be8ff", None)
    elif kind == "coffee":
        p.poly([(-0.04, -0.09), (0.04, -0.09), (0.03, 0.03), (-0.03, 0.03)], "#fff4e0")
        p.poly([(-0.038, -0.06), (0.038, -0.06), (0.033, -0.01), (-0.033, -0.01)], "#8a5a3b")
        p.poly([(-0.045, -0.105), (0.045, -0.105), (0.045, -0.088), (-0.045, -0.088)], "#4a2c2a")
    elif kind == "flower":
        p.poly([(-0.05, -0.1), (0.05, -0.1), (0, 0.05)], "#f7e3ff")
        for i, (x, y) in enumerate(((-0.05, -0.12), (0.05, -0.12), (0, -0.16), (0, -0.1))):
            p.ell(x, y, 0.036, fill=("#ff3d68", "#ff7eb6", "#e0142f", "#ff9fb0")[i])
    elif kind == "ring":
        p.ell(0, -0.055, 0.03, line="#ffc93c", w=0.014)
        p.poly([(-0.024, -0.1), (0.024, -0.1), (0.036, -0.12), (0, -0.075), (-0.036, -0.12)], "#b8f3ff", w=0.007)
        for a in range(4):
            t = st.clock * 2 + a * math.pi / 2
            p.line([(0.05 * math.cos(t), -0.11 + 0.05 * math.sin(t)), (0.08 * math.cos(t), -0.11 + 0.08 * math.sin(t))], "#ffffff", 0.009)
    elif kind == "money":
        for i in range(3):
            q = p.at(0, -0.02, -0.35 + i * 0.3)
            q.poly([(-0.035, -0.11), (0.035, -0.11), (0.035, 0.02), (-0.035, 0.02)], "#58c27d", w=0.008)
            q.ell(0, -0.05, 0.018, fill="#d8ffe0", line=None)
    elif kind == "paper":
        p.poly([(-0.05, -0.12), (0.05, -0.12), (0.05, 0.02), (-0.05, 0.02)], "#ffffff", w=0.008)
        for i in range(4):
            p.line([(-0.033, -0.095 + i * 0.026), (0.033 - 0.012 * (i % 2), -0.095 + i * 0.026)], "#9aa3c7", 0.007)
    elif kind == "mic":
        p.limb([(0, 0.02), (0, -0.05)], "#2a2338", 0.022, 0.006)
        p.ell(0, -0.075, 0.03, fill="#b9c0d8")


def _blob(pen: Pen, look: Look, st: State, p: dict) -> None:
    """The channel's round mascot, now with the same acting as everyone else."""
    c = look.body_tone
    for side, (a, b) in zip((-1, 1), (p["arms"][:2], p["arms"][2:])):
        e, h = _joint(side * 0.3, -0.42, side, a, b, 0.12, 0.12)
        pen.limb([(side * 0.3, -0.42), e, h], c, 0.05)
        pen.ell(h[0], h[1], 0.04, fill=c)
        if side > 0 and st.prop != "none" and not pen.rim:
            _prop(pen.at(h[0], h[1], 0, 1.3), st.prop, st)
    for side, (u, _) in zip((-1, 1), p["legs"]):
        pen.ell(side * 0.15 + 0.1 * u, -0.03 - max(0, u) * 0.06, 0.09, 0.045, fill=dark(c, 0.15))
    body = pen.at(0, -0.44, p["head"], 0.38)
    body.ell(0, 0, 1, 1, fill=c, w=0.035)
    if not pen.rim:
        body.ell(-0.42, -0.55, 0.22, 0.12, fill=light(c, 0.5), line=None, rot=-0.5)
    _face(body.at(0, -0.08, 0, 0.85), look, st, OLD_MOODS.get(st.mood, st.mood))
    _accessory(body, look)
