"""What the script writer (Claude) can ask of the drama cartoon: a small stage language.

Everything is forgiving: an unknown word falls back to a sensible default, and `invent` directs scenes that
came without directions (older scripts, scenes added by hand), using the words of their picture description.
"""
from __future__ import annotations

import re
from typing import Any, Optional

from pydantic import BaseModel, Field, field_validator

from .sets import LIGHTS, LOCATIONS
from .toon import ACCESSORIES, ACTIONS, HAIRS, KINDS, MOODS, OLD_MOODS, OUTFITS, PROPS, Look

CAMERAS = ["push_in", "pull_out", "pan_left", "pan_right", "tilt_up", "crash_zoom", "dutch", "handheld", "static"]
EFFECTS = ["lightning", "rain", "snow", "focus_lines", "speed_lines", "impact", "shake", "alarm", "heartbeat", "spotlight",
           "fire", "smoke", "sparkles", "hearts", "money", "confetti", "glitch"]
MUSIC = ["tense", "epic", "mystery", "sad", "funny"]
MAX_ACTORS = 3


def _pick(v: Any, allowed, default: str) -> str:
    v = str(v or "").strip().lower().replace(" ", "_").replace("-", "_")
    return v if v in allowed else default


def _color(v: Any, default: str) -> str:
    v = str(v or "").strip()
    return v if re.fullmatch(r"#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})", v) else default


class CastMember(BaseModel):
    """One character. Its look is stated once, so it stays the same in every scene."""
    id: str = Field(min_length=1, max_length=40)
    kind: str = "man"
    hair: str = ""
    hair_color: str = ""
    outfit: str = ""
    outfit_color: str = ""
    skin: str = ""
    accessory: str = "none"

    @field_validator("*", mode="before")
    @classmethod
    def _text(cls, v):
        return "" if v is None else str(v)

    def look(self) -> Look:
        kind = _pick(self.kind, KINDS, "man")
        female = kind in ("woman", "girl", "old_woman")
        fur = {"cat": "#ff9f45", "dog": "#c98d55", "mascot": "#ff9f45"}.get(kind, "#2b2233")
        return Look(kind, _pick(self.hair, HAIRS, "long" if female else "short"), _color(self.hair_color, fur),
                    _pick(self.outfit, OUTFITS, "dress" if female else "shirt"),
                    _color(self.outfit_color, "#ff6f91" if female else "#3d6df2"), _color(self.skin, "#ffd9b8"),
                    _pick(self.accessory, ACCESSORIES, "none"))


class ActorCue(BaseModel):
    id: str = ""
    pos: str = ""            # left | center | right
    mood: str = "neutral"
    action: str = "idle"
    then_mood: str = ""      # the turn: what it changes to in the second half of the scene
    then_action: str = ""
    prop: str = "none"

    @field_validator("*", mode="before")
    @classmethod
    def _text(cls, v):
        return "" if v is None else str(v)

    @field_validator("mood", "then_mood")
    @classmethod
    def _mood(cls, v, info):
        v = OLD_MOODS.get(v, v)
        return _pick(v, MOODS, "neutral" if info.field_name == "mood" else "")

    @field_validator("action", "then_action")
    @classmethod
    def _action(cls, v, info):
        return _pick(v, ACTIONS, "idle" if info.field_name == "action" else "")

    @field_validator("prop")
    @classmethod
    def _prop(cls, v):
        return _pick(v, PROPS, "none")

    @field_validator("pos")
    @classmethod
    def _pos(cls, v):
        return _pick(v, ("left", "center", "right"), "")


class Stage(BaseModel):
    location: str = "void"
    light: str = "day"
    camera: str = "push_in"
    actors: list[ActorCue] = Field(default_factory=list)
    speaker: Optional[str] = None      # id of the actor whose lips follow the voice; "" = only a narrator
    effects: list[str] = Field(default_factory=list)

    @field_validator("speaker", mode="before")
    @classmethod
    def _speaker(cls, v):
        return None if v is None else str(v)

    @field_validator("location", mode="before")
    @classmethod
    def _loc(cls, v):
        return _pick(v, LOCATIONS, "void")

    @field_validator("light", mode="before")
    @classmethod
    def _light(cls, v):
        return _pick(v, LIGHTS, "day")

    @field_validator("camera", mode="before")
    @classmethod
    def _camera(cls, v):
        return _pick(v, CAMERAS, "push_in")

    @field_validator("actors", mode="before")
    @classmethod
    def _actors(cls, v):
        return [a for a in v if isinstance(a, (dict, ActorCue))][:MAX_ACTORS] if isinstance(v, list) else []

    @field_validator("effects", mode="before")
    @classmethod
    def _effects(cls, v):
        v = [v] if isinstance(v, str) else v if isinstance(v, list) else []
        out = [e for e in (_pick(x, EFFECTS, "") for x in v) if e]
        return list(dict.fromkeys(out))[:3]


def rules() -> str:
    """The stage language, written into the script prompts."""
    j = " | ".join
    return f"""ĐẠO DIỄN HÌNH ẢNH: video là phim hoạt hình, máy dựng cảnh từ "cast" và "stage" của bạn.
- "cast": mọi nhân vật (1–4), khai báo MỘT lần, "id" ngắn không dấu. Chọn ngoại hình tương phản để nhìn là phân biệt được.
  kind: {j(KINDS)}
  hair: {j(HAIRS)}; outfit: {j(OUTFITS)}; accessory: {j(ACCESSORIES)}; hair_color, outfit_color: mã màu #rrggbb (với cat, dog, mascot thì hair_color là màu lông/màu thân)
- "stage" của mỗi cảnh:
  location: {j(LOCATIONS)} (void = nền trừu tượng cho khoảnh khắc sốc)
  light: {j(LIGHTS)}
  camera: {j(CAMERAS)}
  actors: 1–{MAX_ACTORS} nhân vật trong cảnh, mỗi người gồm "id" (đúng id trong cast), "pos" (left | center | right), "mood", "action", "prop", và khi có cú lật thì thêm "then_mood", "then_action" (đổi ở nửa sau cảnh)
    mood: {j(MOODS)}
    action: {j(ACTIONS)}
    prop: {j(PROPS)}
  speaker: id nhân vật đang nói câu trong cảnh, hoặc "" nếu là người dẫn chuyện
  effects: 0–2 hiệu ứng: {j(EFFECTS)}
- Hình phải DIỄN đúng điều lời đọc đang kể: ai làm gì, với ai, ở đâu. Không để nhân vật đứng idle quá một cảnh.
- Đổi location, light hoặc camera giữa các cảnh liền nhau. Cảnh căng dùng night, danger, dark, neon; để dành lightning, impact, alarm cho cú sốc, tránh cảnh nào cũng dùng."""


CAST_JSON = ('"cast": [{"id": "minh", "kind": "man", "hair": "slick", "hair_color": "#1d1a26", "outfit": "suit", '
             '"outfit_color": "#27315c", "accessory": "none"}]')
STAGE_JSON = ('"stage": {"location": "office", "light": "night", "camera": "crash_zoom", "actors": [{"id": "minh", '
              '"pos": "left", "mood": "proud", "action": "cross_arms", "prop": "none", "then_mood": "shocked", '
              '"then_action": "tremble"}], "speaker": "minh", "effects": ["impact"]}')

# ---------------- scenes without directions ----------------
_WORDS = {
    "location": [("office|desk|company|boss|ceo|meeting", "office"), ("rooftop|skyline|balcony|moon", "rooftop"),
                 ("bed|bedroom|pillow|sleep|3 ?am|phone in the dark", "bedroom"), ("sofa|living room|couch|tv|home", "living_room"),
                 ("restaurant|cafe|coffee|bar|food|eat|kitchen", "restaurant"), ("class|school|teacher|student|exam", "classroom"),
                 ("hospital|doctor|nurse|sick", "hospital"), ("palace|castle|mansion|king|queen|wedding|luxury|luxurious", "palace"),
                 ("stage|audience|concert|singer|spotlight|show", "stage"), ("forest|tree|jungle|mountain|garden", "forest"),
                 ("robot|computer|server|cyber|hacker|digital|hologram|chip|data|artificial", "cyber"),
                 ("shop|store|market|supermarket|shelf|sale|shopping", "shop"), ("street|city|road|car|alley|traffic", "street")],
    "light": [("night|dark|midnight|moon|3 ?am", "night"), ("sunset|dusk|golden", "sunset"), ("neon|cyber|hacker|robot", "neon"),
              ("fire|danger|angry|evil|explosion", "danger"), ("love|romantic|heart|dream|wedding", "dream"), ("rain|cold|snow|hospital", "cold")],
    "kind": [("robot|android|artificial", "robot"), (r"cat|kitten", "cat"), ("dog|puppy", "dog"), ("girl", "girl"), ("boy", "boy"),
             ("grandma|grandmother|old woman|old lady", "old_woman"), ("grandpa|grandfather|old man", "old_man"), ("woman|lady|female|wife|mother|bride", "woman"),
             ("man|male|guy|husband|ceo|boss|father|groom", "man")],
    "effect": [("rain|storm", "rain"), ("lightning|thunder|storm", "lightning"), ("heart|love|romantic", "hearts"), ("money|cash|rich|coin", "money"),
               ("fire|flame|burn", "fire"), ("snow", "snow"), ("party|celebrating|celebration|win|winner", "confetti"), ("glitch|hacker|error", "glitch"), ("smoke|dust|explosion|exploding", "smoke")],
}
_BY_MOOD = {  # mood of the scene -> (mood, action, effect, light)
    "happy": ("happy", "dance", "sparkles", "day"), "relaxed": ("happy", "hold", "", "sunset"), "shocked": ("shocked", "hands_up", "impact", "danger"),
    "bored": ("bored", "think", "", "cold"), "worried": ("worried", "tremble", "heartbeat", "night"), "wired": ("crazy", "run", "speed_lines", "neon"),
    "proud": ("proud", "cross_arms", "focus_lines", "sunset"), "shrug": ("worried", "shrug", "", "dream"), "angry": ("angry", "slam", "shake", "danger"),
    "sad": ("sad", "cry", "rain", "cold"), "cry": ("cry", "cry", "rain", "cold"), "love": ("love", "hold", "hearts", "dream"),
    "evil": ("evil", "laugh", "lightning", "danger"), "laugh": ("laugh", "laugh", "confetti", "day"),
}


def _match(group: str, text: str) -> list[str]:
    return [name for words, name in _WORDS[group] if re.search(rf"\b(?:{words})s?\b", text)]


def invent(text: str, mood: str, idx: int, cast: list[CastMember]) -> tuple[Stage, list[CastMember]]:
    """Direct a scene from its English picture description. Returns extra cast members when it names somebody new."""
    t = (text or "").lower()
    m, action, effect, lit = _BY_MOOD.get(mood, _BY_MOOD["happy"])
    loc = (_match("location", t) or [("street", "office", "rooftop", "living_room", "void")[idx % 5]])[0]
    lit = (_match("light", t) or [lit])[0]
    kinds = list(dict.fromkeys(_match("kind", re.sub(r"\bwoman|\bfemale", " lady ", t))))[:2]
    extra: list[CastMember] = []
    ids = []
    if kinds:
        for k in kinds:
            hit = next((c for c in cast if c.kind == k), None)
            if hit is None:
                hit = CastMember(id=k, kind=k, **({"hair": "slick", "outfit": "suit", "outfit_color": "#27315c"} if k == "man" and re.search("ceo|boss|suit|rich", t) else {}))
                extra.append(hit)
            ids.append(hit.id)
    elif cast:
        ids = [cast[idx % len(cast)].id]
    else:
        extra, ids = [CastMember(id="mascot", kind="mascot")], ["mascot"]
    other = {"proud": ("love", "tremble"), "angry": ("worried", "tremble"), "love": ("love", "hold"), "shocked": ("evil", "point")}.get(m, ("shocked", "hands_up"))
    actors = [ActorCue(id=ids[0], mood=m, action=action)]
    if len(ids) > 1:
        actors.append(ActorCue(id=ids[1], mood=other[0], action=other[1]))
    fx = (_match("effect", t) or ([effect] if effect else []))[:2]
    cam = ("crash_zoom", "push_in", "dutch", "pan_right", "pull_out", "handheld")[idx % 6]
    return Stage(location=loc, light=lit, camera=cam, actors=actors, effects=fx), extra


def direct(scenes: list[dict], cast: list[dict], mascot_color: str = "") -> tuple[list[Stage], dict[str, Look]]:
    """Stage directions for every scene, plus how each character looks."""
    members = [CastMember.model_validate(c) for c in cast]
    out = []
    for i, sc in enumerate(scenes):
        st = Stage.model_validate(sc["stage"]) if sc.get("stage") else None
        if st is None or (not st.actors and st.location == "void"):
            st, extra = invent(sc.get("visual_prompt", ""), sc.get("mood", "happy"), i, members)
            members += extra
        out.append(st)
    looks = {m.id: m.look() for m in members}
    for m in members:
        if m.kind == "mascot" and not m.hair_color and mascot_color:
            looks[m.id].hair_color = _color(mascot_color, "#ff9f45")
    for st in out:  # a scene may name somebody the cast forgot
        for a in st.actors:
            looks.setdefault(a.id, CastMember(id=a.id or "ai", kind="man" if len(looks) % 2 else "woman").look())
    return out, looks
