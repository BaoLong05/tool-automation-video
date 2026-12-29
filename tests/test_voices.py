"""Voice providers: request shapes (fake network), settings and the preview endpoint."""
import base64
import io
import wave

import numpy as np
import pytest

from backend.app.media import tts
from backend.app.services import settings as cfg


@pytest.fixture()
def client(session):
    from fastapi.testclient import TestClient
    from backend.app.main import app
    with TestClient(app) as c:
        yield c


def wav_bytes(sec=1.0, sr=24000):
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(sr)
        w.writeframes((np.sin(np.arange(int(sec * sr)) / 20) * 9000).astype(np.int16).tobytes())
    return b.getvalue()


class Reply:
    def __init__(self, status=200, content=b"", data=None):
        self.status_code, self.content, self._data, self.text = status, content, data, "lỗi"

    def json(self):
        return self._data


def conf(provider, **extra):
    base = {f["key"]: f["default"] for f in cfg.FIELDS}
    return {**base, "tts.provider": provider, **extra}


def test_gemini_request_and_retry(monkeypatch, tmp_path):
    calls, waits = [], []
    data = base64.b64encode(wav_bytes()).decode()
    replies = [Reply(429), Reply(data={"steps": [{"type": "model_output", "content": [
        {"type": "audio", "mime_type": "audio/wav", "data": data}]}]})]
    monkeypatch.setattr(tts.requests, "post", lambda url, **kw: (calls.append((url, kw)), replies.pop(0))[1])
    monkeypatch.setattr(tts.time, "sleep", waits.append)
    dur = tts.synthesize("Xin chào 😀", tmp_path / "a.wav", conf("gemini", _gemini_tts_key="k", **{"tts.speed": 2}))
    url, kw = calls[-1]
    assert len(calls) == 2 and waits == [15]
    assert "k" == kw["headers"]["x-goog-api-key"] and "key=" not in url
    assert kw["json"]["model"] == "gemini-3.8-flash-tts"
    assert kw["json"]["input"][0]["content"][0]["text"] == "Xin chào"
    assert 0.55 < dur < 0.75  # twice as fast, plus the short pause


def test_elevenlabs_and_azure(monkeypatch, tmp_path):
    calls = []
    pcm = np.zeros(24000, np.int16).tobytes()
    monkeypatch.setattr(tts.requests, "post", lambda url, **kw: (calls.append((url, kw)), Reply(
        content=pcm if "elevenlabs" in url else wav_bytes()))[1])
    assert tts.synthesize("Chào", tmp_path / "e.wav", conf("elevenlabs", **{"tts.elevenlabs_api_key": "k"})) > 1
    assert calls[0][1]["params"]["output_format"] == "pcm_24000" and calls[0][1]["json"]["model_id"] == "eleven_v4"
    c = conf("azure", **{"tts.azure_api_key": "k", "tts.speed": 1.1})
    assert tts.synthesize("Mèo - Chuột", tmp_path / "z.wav", c) > 1
    assert calls[1][0] == "https://southeastasia.tts.speech.microsoft.com/cognitiveservices/v1"
    assert b"vi-VN-HoaiMyNeural" in calls[1][1]["data"] and b"rate='+10%'" in calls[1][1]["data"]
    with pytest.raises(tts.TTSError, match="Vùng Azure"):
        tts.synthesize("a", tmp_path / "x.wav", {**c, "tts.azure_region": "evil.com/"})


@pytest.mark.parametrize("provider", ["gemini", "elevenlabs", "azure", "openai"])
def test_missing_key_is_explained(provider, tmp_path):
    with pytest.raises(tts.TTSError, match="Chưa nhập"):
        tts.synthesize("a", tmp_path / "a.wav", conf(provider))


def test_bad_key_is_explained(monkeypatch, tmp_path):
    monkeypatch.setattr(tts.requests, "post", lambda *a, **k: Reply(401))
    with pytest.raises(tts.TTSError, match="key không đúng"):
        tts.synthesize("a", tmp_path / "a.wav", conf("gemini", _gemini_tts_key="k"))


def test_preview_uses_unsaved_values(client, monkeypatch):
    seen = {}

    def fake(text, out, c):
        seen.update(c, text=text)
        return tts.write_wav(out, np.zeros(2400, np.int16), 24000)

    monkeypatch.setattr(tts, "synthesize", fake)
    r = client.post("/api/settings/voice/preview", json={"values": {
        "tts.provider": "gemini", "tts.gemini_api_key": "new-key", "tts.gemini_voice": "Puck", "telegram.chat_id": "9"}})
    assert r.status_code == 200 and r.headers["content-type"] == "audio/wav" and r.content[:4] == b"RIFF"
    assert seen["tts.gemini_voice"] == "Puck" and seen["_gemini_tts_key"] == "new-key"
    assert seen["telegram.chat_id"] != "9"
    f = {x["key"]: x for x in client.get("/api/settings").json()["fields"]}
    assert f["tts.provider"]["value"] == "supertonic"  # nothing was saved
    assert client.post("/api/settings/voice/preview", json={"values": {"tts.provider": "nope"}}).status_code == 400


def test_vbee_waits_for_the_audio(monkeypatch, tmp_path):
    posts, gets = [], []
    states = [{"status": "PROCESSING"}, {"status": "COMPLETED", "audioLink": "https://cdn.vbee.vn/a.wav"}]
    r = Reply(201, data={"requestId": "r 1", "status": "PROCESSING"})
    monkeypatch.setattr(tts.requests, "post", lambda url, **kw: (posts.append((url, kw)), r)[1])

    def get(url, **kw):
        gets.append((url, kw))
        return Reply(content=wav_bytes(sr=48000)) if url.endswith(".wav") else Reply(data=states.pop(0))
    monkeypatch.setattr(tts.requests, "get", get)
    monkeypatch.setattr(tts.time, "sleep", lambda s: None)
    c = conf("vbee", **{"tts.vbee_app_id": "app", "tts.vbee_token": "tok"})
    assert tts.synthesize("Xin chào", tmp_path / "v.wav", c) > 1
    body = posts[0][1]["json"]
    assert body["voiceCode"].startswith("hn_male") and body["mode"] == "async" and body["outputFormat"] == "wav"
    assert gets[0][0].endswith("/requests/r%201") and gets[0][1]["headers"]["App-Id"] == "app"
    assert "headers" not in gets[-1][1]  # the token never goes to the file server
    states[:] = [{"status": "FAILED", "error": {"message": "hết ký tự"}}]
    with pytest.raises(tts.TTSError, match="hết ký tự"):
        tts.synthesize("a", tmp_path / "v.wav", {**c, "tts.vbee_other": "ma_khac"})
    assert posts[-1][1]["json"]["voiceCode"] == "ma_khac"
    with pytest.raises(tts.TTSError, match="App ID"):
        tts.synthesize("a", tmp_path / "v.wav", conf("vbee"))


def test_phrases_keep_every_word():
    text = "Tích. Tắc. \"Con ăn gì chưa?\" Nam nhìn ổ bánh mì... Rồi anh dừng lại! Ừ."
    got = tts.delivery.phrases(text)
    assert " ".join(got) == text.replace("...", "…") and all(len(p.split()) >= 3 for p in got)
    assert tts.delivery.phrases("Một câu") == ["Một câu"]


@pytest.mark.parametrize("name", list(tts.delivery.CHARACTERS))
def test_characters_keep_the_length(name):
    import imageio_ffmpeg
    sr = 24000
    x = (np.sin(np.arange(sr * 2) * 2 * np.pi * 120 / sr) * 6000).astype(np.int16)
    y = tts.delivery.colour(x, sr, name, imageio_ffmpeg.get_ffmpeg_exe())
    assert len(y) == len(x) and np.abs(y.astype(int)).max() < 32000
    peak = np.argmax(np.abs(np.fft.rfft(y[sr // 2:sr // 2 + sr])))  # 1 Hz per bin
    assert abs(peak - 120 * 2 ** (tts.delivery.CHARACTERS[name][1] / 12)) <= 2


def test_vbee_login_problems_are_explained(monkeypatch, tmp_path):
    def jwt(exp):
        return "eyJhbGciOiJIUzI1NiJ9." + base64.urlsafe_b64encode(f'{{"exp": {exp}}}'.encode()).decode().rstrip("=") + ".chuky"
    good = jwt(4102444800)
    assert tts.vbee_login(" app-1 ", f"Bearer {good}\n") == ("app-1", good)
    assert tts.vbee_login(good, "app-1") == ("app-1", good)  # swapped boxes
    for app, token, why in (("a", jwt(1000000000), "hết hạn"), ("a", good.rsplit(".", 1)[0], "bị thiếu"), ("a", "eyJ", "bị thiếu"),
                            ("a", "abc***", "bị che"), ("a", "a", "giống nhau"), ("", good, "Chưa nhập")):
        with pytest.raises(tts.TTSError, match=why):
            tts.vbee_login(app, token)
    page = Reply(401)
    page.text = "<html>401 nginx</html>"
    monkeypatch.setattr(tts.requests, "post", lambda *a, **k: page)
    with pytest.raises(tts.TTSError, match="cùng một ứng dụng") as e:
        tts.synthesize("a", tmp_path / "v.wav", conf("vbee", **{"tts.vbee_app_id": "a", "tts.vbee_token": good}))
    assert "html" not in str(e.value) and good not in str(e.value)
