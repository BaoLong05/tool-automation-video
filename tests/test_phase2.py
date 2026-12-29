"""Settings and the video pipeline (builtin visuals + a fake voice, real render)."""
import json
import wave

import numpy as np
import pytest
from sqlmodel import select

from backend.app.media import tts
from backend.app.models import Job, Notification, Video, VideoRevision
from backend.app.services import settings as cfg
from backend.app.services.actions import apply_action
from backend.app import worker


def test_settings_mask_env_fallback_and_clear(session, monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "openai/gpt-4o-mini")
    monkeypatch.setenv("LLM_API_TOKEN", "sk-env-123456789")
    assert cfg.content_model(session) == ("openai/gpt-4o-mini", "sk-env-123456789", None)
    view = {f["key"]: f for f in cfg.public_view(session)["fields"]}
    assert view["content.api_key"]["value"] == "••••6789" and view["content.api_key"]["source"] == "env"
    cfg.update(session, {"content.provider": "gemini", "content.model": "", "content.api_key": "AIza-db-key-0000"})
    assert cfg.content_model(session) == ("gemini/gemini-2.5-flash", "AIza-db-key-0000", None)
    cfg.update(session, {"content.api_key": "••••0000"})  # masked value = unchanged
    assert cfg.get(session, "content.api_key") == "AIza-db-key-0000"
    cfg.update(session, {"content.api_key": None})  # cleared -> back to .env
    assert cfg.get(session, "content.api_key") == "sk-env-123456789"
    cfg.update(session, {"content.provider": "ollama"})
    assert cfg.content_model(session) == ("ollama/qwen2.5:7b", None, "http://localhost:11434")
    with pytest.raises(ValueError):
        cfg.update(session, {"tts.provider": "khong-co"})
    # the OpenAI content key is reused for images when no image key is set
    cfg.update(session, {"content.provider": "openai", "content.api_key": "sk-shared-99999999"})
    assert cfg.openai_key(session, "image.openai_api_key") == "sk-shared-99999999"


def fake_tts(text, out, conf):
    sr = 22050
    n = int(sr * (0.6 + 0.04 * len(text.split())))
    pcm = (np.sin(np.arange(n) * 2 * np.pi * 220 / sr) * 3000).astype(np.int16)
    return tts.write_wav(out, pcm, sr)


def test_build_renders_video_and_notifies(session, monkeypatch, tmp_path):
    from backend.app.services import production
    monkeypatch.setattr(production.tts, "synthesize", fake_tts)
    monkeypatch.setattr(production, "MEDIA_DIR", tmp_path)
    monkeypatch.setattr(production, "ROOT", tmp_path)
    cfg.update(session, {"render.music": "synth"})
    v = Video(trend_source="manual", trend_item_id="m:1", trend_title="Deadline", status="script_ready",
              current_revision=1)
    session.add(v)
    session.commit()
    script = {"title": "Tóm lại là deadline", "caption": "cap", "hashtags": ["#a"], "hook": "Deadline là gì?",
              "cta": "Follow nha", "scenes": [
                  {"n": 1, "narration": "Câu một ngắn thôi.", "visual_prompt": "x", "on_screen_text": "Còn 14 ngày",
                   "mood": "relaxed"},
                  {"n": 2, "narration": "Câu hai cũng ngắn.", "visual_prompt": "y", "on_screen_text": "3:00 sáng",
                   "mood": "nonsense"},
                  {"n": 3, "narration": "Câu ba là hết.", "visual_prompt": "z"}]}
    session.add(VideoRevision(video_id=v.id, revision=1, script=script))
    session.commit()
    apply_action(session, v.id, "build", revision=1)
    job = session.exec(select(Job).where(Job.type == "produce")).one()
    assert worker.claim_next_job("light") is None  # produce runs in the gpu lane only
    assert worker.claim_next_job("gpu") == job.id
    worker.run_job(job.id)
    session.expire_all()
    v = session.get(Video, v.id)
    assert v.status == "review", v.error
    out = tmp_path / v.output_path
    assert out.exists() and out.stat().st_size > 10_000 and v.duration_sec > 2
    n = session.exec(select(Notification).where(Notification.kind == "video_ready")).one()
    assert "bản 1" in n.text and "hình cartoon" in n.text
    # stale produce job for an old revision is skipped
    from backend.app.services.production import run_produce_job
    assert "skipped" in run_produce_job(session, v.id, revision=0 + 99)
    # rebuild + approve follow the state rules
    assert "Đang dựng" in apply_action(session, v.id, "rebuild", revision=1)
    session.get(Video, v.id).status = "review"
    session.commit()
    assert "Đã duyệt" in apply_action(session, v.id, "approve", revision=1)


def test_api_settings_and_manual_video(session):
    from fastapi.testclient import TestClient
    from backend.app.main import app
    with TestClient(app) as c:
        s = c.get("/api/settings").json()
        assert {g["id"] for g in s["groups"]} >= {"content", "voice", "image", "clip", "telegram"}
        r = c.put("/api/settings", json={"tts.speed": "1.1", "content.api_key": "secret-abcdef123"})
        assert r.status_code == 200
        f = {x["key"]: x for x in r.json()["fields"]}
        assert f["tts.speed"]["value"] == 1.1 and f["content.api_key"]["value"] == "••••f123"
        assert c.put("/api/settings", json={"nope": 1}).status_code == 400
        assert c.post("/api/settings/test/render").json()["ok"]
        v = c.post("/api/videos", json={"title": "Vì sao mèo thích hộp", "write_now": False}).json()
        assert v["status"] == "suggested" and v["trend_source"] == "manual"
        m = c.patch(f"/api/videos/{v['id']}", json={"caption": "mới", "hashtags": ["meo", "#hop"]}).json()
        assert m["hashtags"] == ["#meo", "#hop"]


def test_claude_plan_is_default_and_api_key_is_kept(session, monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "openai/gpt-4o-mini")  # what .env.example ships with
    monkeypatch.setenv("LLM_API_TOKEN", "")
    cfg.update(session, {"content.api_key": "sk-ant-test-0000"})
    assert cfg.content_model(session) == ("claude_code/claude-sonnet-5-6", None, None)
    assert cfg.topic_model(session) == ("claude_code/claude-haiku-5-5", None, None)
    cfg.update(session, {"content.provider": "anthropic"})  # switching back needs no new key
    assert cfg.content_model(session) == ("anthropic/claude-sonnet-5-6", "sk-ant-test-0000", None)


def test_claude_request_is_accepted_by_current_models(session):
    """Send a real HTTP request to a stand-in for the Claude API that enforces its rules."""
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from pydantic import BaseModel
    from backend.app.services import llm
    seen = {}

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["content-length"])))
            seen.update(path=self.path, body=body, key=self.headers.get("x-api-key"))
            bad = [k for k in ("temperature", "top_p", "top_k") if k in body]
            out = ({"type": "error", "error": {"type": "invalid_request_error", "message": f"{bad} not supported"}}
                   if bad else
                   {"id": "msg_1", "type": "message", "role": "assistant", "model": body["model"],
                    "stop_reason": "end_turn", "stop_sequence": None,
                    "usage": {"input_tokens": 5, "output_tokens": 5},
                    "content": [{"type": "thinking", "thinking": "hmm {not json}", "signature": "x"},
                                {"type": "text", "text": '{"ok": "xin chào"}'}]})
            raw = json.dumps(out).encode()
            self.send_response(400 if bad else 200)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    class Ping(BaseModel):
        ok: str
    try:
        for model in ("claude-sonnet-5-6", "claude-haiku-5-5"):
            r = llm.ask_json("hi", Ping, (f"anthropic/{model}", "sk-ant-x", f"http://127.0.0.1:{srv.server_port}"),
                             attempts=1)
            assert r.ok == "xin chào" and seen["body"]["model"] == model
            assert seen["path"] == "/v1/messages" and seen["body"]["max_tokens"] == 16000
    finally:
        srv.shutdown()


def _trend(s, title):
    from datetime import datetime, timezone
    from backend.app.models import TrendSnapshot
    s.add(TrendSnapshot(source="google_trends", item_id=title, title=title, url="u", metric_unit="searches",
                        views=1, scraped_at=datetime.now(timezone.utc)))
    s.commit()


def test_topic_suggestion_is_cheap(session, monkeypatch):
    from datetime import timedelta
    from backend.app.models import utcnow
    from backend.app.services import llm
    from backend.app.services.topics import suggest_topics
    calls = []
    monkeypatch.setattr(llm, "_complete", lambda text, c: calls.append((c[0], text)) or '{"picks": []}')
    monkeypatch.setattr(worker, "AUTO_SUGGEST_AFTER_CRAWL", True)
    cfg.update(session, {"content.provider": "anthropic", "content.api_key": "k"})
    _trend(session, "mot")
    suggest_topics(session, 5, include_seen=False)
    assert calls[-1][0] == "anthropic/claude-haiku-5-5"  # cheap model, scripts stay on sonnet
    assert suggest_topics(session, 5, include_seen=False)["candidates"] == 0 and len(calls) == 1  # no second call
    _trend(session, "hai")
    suggest_topics(session, 5, include_seen=False)
    assert "|hai" in calls[-1][1] and "|mot" not in calls[-1][1]
    assert suggest_topics(session, 5)["candidates"] == 2  # asked by hand: everything is looked at again
    # at most once every 12 hours, and 0 turns it off
    assert worker.suggest_due(session)
    j = Job(type="suggest_topics", status="done")
    session.add(j)
    session.commit()
    assert not worker.suggest_due(session)
    j.created_at = utcnow() - timedelta(hours=12)
    session.add(j)
    session.commit()
    assert worker.suggest_due(session)
    cfg.update(session, {"content.suggest_every_hours": 0})
    assert not worker.suggest_due(session)


def test_rejected_video_stays_rejected_and_can_be_restored(session, monkeypatch):
    from backend.app.services import llm
    v = Video(trend_source="manual", trend_item_id="r", trend_title="t")
    session.add(v)
    session.commit()
    apply_action(session, v.id, "make")

    def reject_meanwhile(text, c):
        from sqlmodel import Session
        from backend.app.db import engine
        with Session(engine) as other:
            apply_action(other, v.id, "reject")
        return json.dumps({"title": "t", "hook": "h", "scenes": [{"narration": "a " * 50, "visual_prompt": "b"}] * 3})
    monkeypatch.setattr(llm, "_complete", reject_meanwhile)
    worker.run_job(session.exec(select(Job.id).where(Job.type == "script")).one())
    session.expire_all()
    assert session.get(Video, v.id).status == "rejected"
    apply_action(session, v.id, "restore")
    assert session.get(Video, v.id).status == "suggested"


def test_interrupted_job_runs_again(session):
    session.add(Job(type="produce", status="running", payload={"video_id": 1}))
    session.commit()
    assert worker.requeue_interrupted() == 1 and worker.claim_next_job("gpu")
