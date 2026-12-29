"""The drama cartoon: forgiving directions, prompts that match the schema, and a real render."""
import json
import re
import wave

import numpy as np
import pytest

from backend.app.media import direction, sets, sound, toon
from backend.app.media.renderer import Canvas, RenderOptions, SceneInput, render
from backend.app.media.stage import ScenePlayer
from backend.app.services import llm
from backend.app.services import settings as cfg
from backend.app.services.scripts import TONES, Script, writing_rules

CAST = [{"id": "tai", "kind": "man", "hair": "slick", "outfit": "suit"}, {"id": "gai", "kind": "woman"}, {"id": "meo", "kind": "cat"}]


def test_bad_directions_never_lose_the_script():
    s = Script.model_validate({
        "title": "t", "hook": "h", "music": "nhạc gì đó", "cast": [CAST[0], {"kind": "man"}, "x", {"id": 7, "kind": None, "hair_color": "đỏ"}],
        "scenes": [{"narration": "a", "visual_prompt": "b", "stage": {"location": "Sao Hỏa", "light": 3, "camera": None, "speaker": 7, "effects": "RAIN",
                                                                    "actors": [{"id": "tai", "mood": "điên", "action": "Hands Up", "prop": None}, "x", None]}},
                   {"narration": "a", "visual_prompt": "b", "stage": "không có"}, {"narration": "a", "visual_prompt": "b"}]})
    st = s.scenes[0].stage
    assert (st.location, st.light, st.camera, st.effects) == ("void", "day", "push_in", ["rain"])
    assert [(a.mood, a.action, a.prop) for a in st.actors] == [("neutral", "hands_up", "none")]
    assert s.scenes[1].stage is None and s.music == "" and [c.id for c in s.cast] == ["tai", "7"]
    assert Script.model_validate(json.loads(s.model_dump_json())) == s  # survives being stored


@pytest.mark.parametrize("name", ["write_script", "write_chapter", "outline_long", "edit_script", "patch_script"])
def test_prompts_are_filled_and_their_json_example_is_valid(session, name):
    class Any(dict):
        def __missing__(self, k):
            return f"<{k}>"
    text = (llm.PROMPTS / f"{name}.md").read_text(encoding="utf-8").format_map(Any(writing_rules(session)))
    assert "crash_zoom" in text and TONES["drama"] in text or name == "patch_script"
    example = json.loads(re.sub(r"\.\.\.(?=\])", "", text[text.rindex('Trả về DUY NHẤT'):].split("\n", 1)[1])) if name in ("write_script", "write_chapter", "outline_long", "patch_script") else {}
    if name == "write_script":
        example["scenes"] *= 3
        assert Script.model_validate(example).scenes[0].stage.location == "office"


def test_tone_setting_changes_the_prompt(session):
    cfg.update(session, {"content.tone": "funny"})
    assert writing_rules(session)["tone"] == TONES["funny"]


def test_old_scripts_get_directed():
    scenes = [{"visual_prompt": "handsome CEO man in a suit and a poor woman in an office at night", "mood": "proud"},
              {"visual_prompt": "round orange mascot", "mood": "shocked"}, {"visual_prompt": "", "mood": "lạ"}]
    st, looks = direction.direct(scenes, [])
    assert st[0].location == "office" and st[0].light == "night"
    assert {looks[a.id].kind for a in st[0].actors} == {"man", "woman"}
    assert all(s.actors for s in st)


def test_every_word_can_be_drawn():
    img = np.zeros((400, 400, 3), np.uint8)
    m = np.array([[300, 0, 200], [0, 300, 380]], float)
    for i, action in enumerate(toon.ACTIONS):
        look = toon.Look(toon.KINDS[i % 10], toon.HAIRS[i % 9], outfit=toon.OUTFITS[i % 8], accessory=toon.ACCESSORIES[i % 7])
        for t in (0.0, 0.4, 1.7):
            toon.draw_actor(toon.Pen(img, m), look, toon.State(action, toon.MOODS[i % 13], t, t, 0.5, 0, toon.PROPS[i % 8], i))
    for i, loc in enumerate(sets.LOCATIONS):
        assert sets.paint_set(loc, list(sets.LIGHTS)[i % 8], 108, 192).std() > 5
    for name in direction.MUSIC:
        assert np.abs(sound.music(name, 2, 8000)).max() < 1.5
    for e in direction.EFFECTS:
        st = direction.Stage(location="void", light="night", effects=[e], actors=[{"id": "tai", "action": "slam", "then_mood": "shocked"}])
        p = ScenePlayer(st, {"tai": toon.Look()}, 216, 384, 3.0)
        p.open()
        assert {name for _, name, _ in p.sounds} and all(sound.sfx(n, 8000).size for _, n, _ in p.sounds)
        assert p.frame(4).shape == p.frame(60).shape == (384, 216, 3)


def test_shots_follow_the_voice():
    st = direction.Stage(actors=[{"id": "tai"}, {"id": "gai"}])
    p = ScenePlayer(st, {"tai": toon.Look(), "gai": toon.Look("woman")}, 216, 384, 8.0, pauses=[2.0, 2.4, 4.6, 7.5])
    starts = [s.start for s in p.shots]
    assert starts == [0.0, 2.0, 4.6] and p.shots[1].kind == "close" and p.turn == 4.6
    assert p.shots[-1].end == 8.0


@pytest.mark.parametrize("canvas", [Canvas(270, 480), Canvas(480, 270)])
def test_real_render(tmp_path, canvas):
    import cv2
    wav = tmp_path / "v.wav"
    with wave.open(str(wav), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(16000)
        w.writeframes((np.sin(np.arange(16000 * 3) * 0.05) * 9000).astype(np.int16).tobytes())
    pic = tmp_path / "ảnh.png"
    pic.write_bytes(cv2.imencode(".png", np.random.default_rng(1).integers(0, 255, (300, 200, 3), np.uint8))[1].tobytes())
    raw = [{"stage": {"location": "palace", "light": "night", "actors": [{"id": c["id"], "action": "point"} for c in CAST], "effects": ["lightning"]}},
           {"stage": {"location": "street", "actors": [{"id": "meo", "action": "enter"}]}}, {"visual_prompt": "a cat", "mood": "sad"}]
    stages, looks = direction.direct(raw, CAST)
    scenes = [SceneInput("Một hai ba, bốn năm sáu bảy.", wav, kind, pic if kind == "image" else None, "Sốc quá trời", stage=s)
              for s, kind in zip(stages, ("stage", "image", "stage"))]
    out = tmp_path / "o.mp4"
    assert abs(render(scenes, out, RenderOptions(canvas=canvas, looks=looks, music_style="tense")) - 9) < 0.1
    cap = cv2.VideoCapture(str(out))
    assert abs(cap.get(cv2.CAP_PROP_FRAME_COUNT) - 270) <= 2
