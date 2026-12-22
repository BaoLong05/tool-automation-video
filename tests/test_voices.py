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
