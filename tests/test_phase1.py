import json
from datetime import datetime, timezone

import pytest
from sqlmodel import Session, select

from backend.app.db import engine
from backend.app.models import Job, Notification, TrendSnapshot, Video, VideoRevision
from backend.app.services import llm
from backend.app.services.actions import ActionError, apply_action
from backend.app.services.topics import suggest_topics
from backend.app.telegram_bot import Bot, keyboard_for, parse_callback
from backend.app import worker

CHAT = {"id": 1111}


def script_json(title="Tóm lại là trà sữa", hook="Bạn có biết…", n=5):
    return json.dumps({"title": title, "caption": "cap", "hashtags": ["vui", "#trend"], "hook": hook,
                       "scenes": [{"n": 9, "narration": f"câu {i} " + "từ " * 30, "visual_prompt": "a cat",
                                   "visual_kind": "image"} for i in range(n)], "cta": "Follow nha"},
                      ensure_ascii=False)


class FakeLLM:
    def __init__(self):
        self.replies, self.prompts = [], []

    def __call__(self, text, model):
        self.prompts.append(text)
        return self.replies.pop(0)


class FakeAPI:
    def __init__(self):
        self.calls, self.next_id = [], 100

    def call(self, method, http_timeout=30, **params):
        self.calls.append((method, params))
        if method == "sendMessage":
            self.next_id += 1
            return {"message_id": self.next_id}
        return True

    def call_multipart(self, method, files, http_timeout=300, **params):
        self.calls.append((method, {**params, "_files": files}))
        self.next_id += 1
        return {"message_id": self.next_id}

    def last(self, method):
        return [p for m, p in self.calls if m == method][-1]


@pytest.fixture()
def fake_llm(monkeypatch):
    f = FakeLLM()
    monkeypatch.setattr(llm, "_complete", f)
    return f


def add_trends(s):
    now = datetime.now(timezone.utc)
    for i, (title, views) in enumerate([("trà sữa", 1000), ("động đất", 5000), ("mèo béo", 800)], 1):
        s.add(TrendSnapshot(source="google_trends", item_id=f"VN:{title}", title=title, url="u",
                            region="VN", rank=i, views=views, metric_unit="searches",
                            data={"description": f"báo nói về {title}"}, scraped_at=now))
    s.commit()


def run_queued():
    with Session(engine) as s:
        ids = [j.id for j in s.exec(select(Job).where(Job.status == "queued"))]
    for i in ids:
        worker.run_job(i)


def test_extract_json_handles_fences_and_prose():
    assert llm.extract_json('Đây:\n```json\n{"a": 1}\n```') == {"a": 1}
    assert llm.extract_json('ok {"a": {"b": 2}} xong') == {"a": {"b": 2}}


def test_ask_json_retries_then_fails(fake_llm):
    from backend.app.services.scripts import Script
    fake_llm.replies = ["không phải json", script_json()]
    assert llm.ask_json("x", Script, ("m", None, None)).scenes[0].n == 1  # renumbered
    fake_llm.replies = ["sai", "sai", "sai"]
    with pytest.raises(llm.LLMError):
        llm.ask_json("x", Script, ("m", None, None))


def test_full_flow_topic_script_reply_edit(session, fake_llm):
    add_trends(session)
    fake_llm.replies = [json.dumps({"picks": [
        {"key": "google_trends|VN:trà sữa", "score": 90, "idea": "trà sữa là tôn giáo"},
        {"key": "google_trends|VN:không tồn tại", "score": 80, "idea": "x"},
        {"key": "google_trends|VN:mèo béo", "score": 70, "idea": "mèo ăn kiêng"}]})]
    assert suggest_topics(session, n=5) == {"candidates": 3, "suggested": 2}
    # a trend that already has a video is not offered again
    fake_llm.replies = [json.dumps({"picks": []})]
    assert suggest_topics(session, n=5)["candidates"] == 1

    api, bot = FakeAPI(), Bot(FakeAPI(), "1111")
    bot.api = api
    assert bot.send_pending(session) == 2
    topic_msg = api.calls[0][1]
    assert topic_msg["reply_markup"]["inline_keyboard"][0][0]["callback_data"].startswith("a:make:")
    video = session.exec(select(Video).where(Video.trend_title == "trà sữa")).one()
    topic_mid = session.exec(select(Notification.telegram_message_id)
                             .where(Notification.video_id == video.id)).one()

    # press "Làm video này"
    bot.handle(session, {"callback_query": {"id": "c1", "data": f"a:make:{video.id}:0",
                                            "message": {"message_id": topic_mid, "chat": CHAT}}})
    assert api.last("editMessageText")["text"].endswith(f"→ ✍️ Đang viết kịch bản cho video #{video.id}…")
    fake_llm.replies = [script_json()]
    run_queued()
    session.expire_all()
    video = session.get(Video, video.id)
    assert (video.status, video.current_revision, video.hashtags) == ("script_ready", 1, ["#vui", "#trend"])
    assert "báo nói về trà sữa" in fake_llm.prompts[-1]  # trend context reached the prompt

    bot.send_pending(session)
    script_msg = api.last("sendMessage")
    assert "bản 1" in script_msg["text"]
    script_mid = api.next_id

    # reply to the script message -> edit -> revision 2
    bot.handle(session, {"message": {"message_id": 500, "chat": CHAT, "text": "hài hơn nữa",
                                     "reply_to_message": {"message_id": script_mid}}})
    assert "Đang sửa kịch bản" in api.last("sendMessage")["text"]
    fake_llm.replies = [script_json(title="Bản hài hơn")]
    run_queued()
    session.expire_all()
    video = session.get(Video, video.id)
    assert (video.current_revision, video.title) == (2, "Bản hài hơn")
    assert "hài hơn nữa" in fake_llm.prompts[-1] and "Tóm lại là trà sữa" in fake_llm.prompts[-1]
    rev2 = session.exec(select(VideoRevision).where(VideoRevision.revision == 2)).one()
    assert (rev2.instruction, rev2.source) == ("hài hơn nữa", "telegram")

    # an old button (revision 1) is refused with an alert, nothing queued
    bot.handle(session, {"callback_query": {"id": "c2", "data": f"a:rewrite:{video.id}:1",
                                            "message": {"message_id": script_mid, "chat": CHAT}}})
    ans = api.last("answerCallbackQuery")
    assert ans["show_alert"] and "bản 1 đã cũ" in ans["text"]
    # "Dựng video" queues a produce job for the current revision
    bot.handle(session, {"callback_query": {"id": "c3", "data": f"a:build:{video.id}:2",
                                            "message": {"message_id": 999, "chat": CHAT}}})
    assert "Đang dựng video" in api.last("answerCallbackQuery")["text"]
    session.expire_all()
    assert session.get(Video, video.id).status == "producing"
    job = session.exec(select(Job).where(Job.type == "produce")).one()
    assert job.payload == {"video_id": video.id, "revision": 2}


def test_strangers_are_ignored(session):
    api = FakeAPI()
    bot = Bot(api, "1111")
    bot.handle(session, {"message": {"message_id": 1, "chat": {"id": 2222}, "text": "/crawl"}})
    bot.handle(session, {"callback_query": {"id": "x", "data": "a:reject:1:0",
                                            "message": {"message_id": 1, "chat": {"id": 2222}}}})
    assert api.calls == []
    assert session.exec(select(Job)).all() == []


def test_failed_script_job_can_be_retried(session, fake_llm):
    v = Video(trend_source="google_trends", trend_item_id="VN:x", trend_title="x")
    session.add(v)
    session.commit()
    apply_action(session, v.id, "make", source="web")
    fake_llm.replies = ["sai", "sai", "sai"]
    run_queued()
    session.expire_all()
    v = session.get(Video, v.id)
    assert v.status == "failed" and "JSON sai" in v.error
    n = session.exec(select(Notification).where(Notification.kind == "job_failed")).one()
    assert keyboard_for(n)["inline_keyboard"][0][0]["callback_data"] == f"a:retry:{v.id}:0"
    apply_action(session, v.id, "retry")
    fake_llm.replies = [script_json()]
    run_queued()
    session.expire_all()
    assert session.get(Video, v.id).status == "script_ready"


def test_state_rules(session):
    v = Video(trend_source="s", trend_item_id="i", trend_title="t")
    session.add(v)
    session.commit()
    with pytest.raises(ActionError):
        apply_action(session, v.id, "rewrite")  # no script yet
    with pytest.raises(ActionError):
        apply_action(session, v.id, "edit", instruction="  ")
    apply_action(session, v.id, "reject")
    with pytest.raises(ActionError):
        apply_action(session, v.id, "make")
    assert parse_callback("a:make:3:0") == ("make", 3, 0)
    assert parse_callback("bad") is None


def test_unknown_reply_and_plain_text(session):
    api = FakeAPI()
    bot = Bot(api, "1111")
    bot.handle(session, {"message": {"message_id": 1, "chat": CHAT, "text": "sửa đi",
                                     "reply_to_message": {"message_id": 424242}}})
    assert "không gắn với video" in api.last("sendMessage")["text"]
    bot.handle(session, {"message": {"message_id": 2, "chat": CHAT, "text": "/suggest"}})
    assert session.exec(select(Job).where(Job.type == "suggest_topics")).one().payload["manual"]


def test_poll_loop_real_api_signature_and_ping_button(session, monkeypatch):
    """Runs poll_loop against TelegramAPI with the HTTP layer faked, to catch argument bugs."""
    import threading
    from backend.app import telegram_bot as tg

    stop = threading.Event()
    sent = []

    class Resp:
        def __init__(self, result):
            self.headers = {"content-type": "application/json"}
            self._d = {"ok": True, "result": result}
            self.status_code = 200

        def json(self):
            return self._d

    def post(url, json=None, timeout=None):
        method = url.rsplit("/", 1)[1]
        sent.append((method, json, timeout))
        if method == "getUpdates":
            if json.get("offset"):
                stop.set()
                return Resp([])
            return Resp([{"update_id": 7, "callback_query": {
                "id": "q", "data": "a:ping:0:0", "message": {"message_id": 1, "chat": CHAT}}}])
        return Resp(True)

    api = tg.TelegramAPI("123:test")
    monkeypatch.setattr(api.http, "post", post)
    tg.poll_loop(tg.Bot(api, "1111"), stop)
    methods = [m for m, _, _ in sent]
    assert methods == ["getUpdates", "answerCallbackQuery", "getUpdates"]
    assert sent[0][1]["timeout"] == tg.TELEGRAM_POLL_TIMEOUT and sent[0][2] == tg.TELEGRAM_POLL_TIMEOUT + 10
    assert sent[1][1]["text"] == "✅ Nút bấm hoạt động!"
    assert sent[2][1]["offset"] == 8


def test_demo_video_is_sent_as_video_and_approved(session, tmp_path, monkeypatch):
    import sys
    from backend.app import demo_video
    from backend.app.config import ROOT
    clip = ROOT / "tests" / "_demo.mp4"
    clip.write_bytes(b"fake mp4")
    sj = tmp_path / "s.json"
    sj.write_text(script_json(), encoding="utf-8")
    try:
        monkeypatch.setattr(sys, "argv", ["demo_video", "--video", "tests/_demo.mp4", "--script", str(sj)])
        assert demo_video.main() == 0
        api = FakeAPI()
        bot = Bot(api, "1111")
        session.expire_all()
        assert bot.send_pending(session) == 1
        method, params = api.calls[-1]
        assert method == "sendVideo" and params["_files"]["video"].endswith("_demo.mp4")
        assert params["reply_markup"]["inline_keyboard"][0][0]["callback_data"].startswith("a:approve:")
        vid = session.exec(select(Video).where(Video.trend_source == "demo")).one().id
        bot.handle(session, {"callback_query": {"id": "q", "data": f"a:approve:{vid}:1",
                                                "message": {"message_id": api.next_id, "chat": CHAT,
                                                            "video": {}, "caption": "x"}}})
        assert api.calls[-1][0] == "editMessageCaption" and "Đã duyệt" in api.calls[-1][1]["caption"]
        session.expire_all()
        assert session.get(Video, vid).status == "approved"
    finally:
        clip.unlink()
