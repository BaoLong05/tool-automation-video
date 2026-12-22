"""Formats, long scripts, publishing and daily plans. HTTP and the LLM are faked; rendering is real."""
import json
import os
from datetime import datetime, timedelta, timezone

import pytest
from sqlmodel import select

from backend.app import worker
from backend.app.media import tts
from backend.app.models import Account, Autopilot, Job, Notification, Video, VideoRevision
from backend.app.services import autopilot, formats, llm, oauth, production, publish
from backend.app.services import settings as cfg
from backend.app.services.actions import apply_action
from backend.app.services.scripts import Script, ScriptPatch, apply_patch, run_script_job
from test_phase2 import fake_tts


def scene(words=30, tag="x"):
    return {"narration": (f"{tag} " + "từ " * (words - 1)).strip(), "visual_prompt": "cat", "on_screen_text": "Hai chữ"}


def script(n=5, words=30, **k):
    return {"title": "Tiêu đề", "caption": "cap", "hashtags": ["#a", "#b"], "hook": "h", "scenes": [scene(words)] * n, **k}


def test_requested_lengths():
    f = formats.FORMATS
    assert (f["tiktok"].min_sec, f["tiktok"].max_sec) == (20, 60)
    assert f["youtube_short"].default_sec == f["facebook_reel"].default_sec == 30
    for k in ("youtube_long", "facebook_long"):
        assert (f[k].min_sec, f[k].max_sec, f[k].aspect) == (300, 1200, "16:9")
    assert f["youtube_long"].clamp(99999) == 1200 and f["tiktok"].clamp(5) == 20


def test_long_script_is_written_chapter_by_chapter(session, monkeypatch):
    calls = []

    def fake(text, conf):
        calls.append(text)
        if "Lập dàn ý" in text:
            n = int(text.split("Đúng ")[1].split(" phần")[0])
            return json.dumps({"title": "Phim dài", "hook": "Mở", "cta": "Theo dõi", "summary": "tóm", "characters": "a red fox",
                               "chapters": [{"title": f"P{i}", "points": ["a"]} for i in range(n)]})
        lo, hi = (int(x) for x in text.split("trong khoảng ")[1].split(" từ")[0].split("–"))
        return json.dumps({"scenes": [scene((lo + hi) // 2 // 10)] * 10})
    monkeypatch.setattr(llm, "_complete", fake)
    v = Video(trend_source="manual", trend_item_id="l", trend_title="Dài", format="youtube_long", target_sec=600)
    session.add(v)
    session.commit()
    run_script_job(session, v.id)
    s = Script.model_validate(session.exec(select(VideoRevision)).one().script)
    assert abs(s.word_count() - 600 * 3.5) < 250  # 10 minutes of speech
    assert len(calls) == 1 + len(s.scenes) // 10 and "a red fox" in calls[-1]
    assert [x.n for x in s.scenes] == list(range(1, len(s.scenes) + 1))


def test_wrong_length_is_asked_again(session, monkeypatch):
    replies = [script(5, 8), script(5, 32)]
    monkeypatch.setattr(llm, "_complete", lambda t, c: json.dumps(replies.pop(0)))
    v = Video(trend_source="manual", trend_item_id="s", trend_title="Ngắn")
    session.add(v)
    session.commit()
    run_script_job(session, v.id)
    assert replies == [] and len(session.exec(select(VideoRevision)).one().script["scenes"][0]["narration"].split()) == 32


def test_patch_changes_only_what_was_asked():
    base = Script.model_validate({**script(), "scenes": [scene(5, f"s{i}") for i in range(1, 6)]})
    out = apply_patch(base, ScriptPatch.model_validate({
        "title": "Mới", "remove": [2], "replace": [{**scene(5, "R"), "n": 3}], "insert": [{"after": 5, "scene": scene(5, "I")}]}))
    assert [x.narration.split()[0] for x in out.scenes] == ["s1", "R", "s4", "s5", "I"] and out.title == "Mới"
    assert [x.n for x in out.scenes] == [1, 2, 3, 4, 5] and out.caption == "cap"


def make_ready(session, **k):
    v = Video(trend_source="manual", trend_item_id="x", trend_title="t", title="Tiêu đề <b>", caption="Chú thích",
              hashtags=["#a", "#b"], status="script_ready", current_revision=1, **k)
    session.add(v)
    session.commit()
    session.add(VideoRevision(video_id=v.id, revision=1, script=script(4, 6)))
    session.commit()
    return v


def test_horizontal_render_and_shared_pictures(session, monkeypatch, tmp_path):
    import cv2
    import numpy as np
    made = []

    def fake_image(prompt, out, *a, **k):
        made.append((prompt, a))
        cv2.imwrite(str(out), np.full((720, 1280, 3), 90, np.uint8))
        return out
    monkeypatch.setattr(production.tts, "synthesize", fake_tts)
    monkeypatch.setattr(production.visuals, "openai_image", fake_image)
    monkeypatch.setattr(production, "MEDIA_DIR", tmp_path)
    monkeypatch.setattr(production, "ROOT", tmp_path)
    cfg.update(session, {"image.provider": "openai", "image.max_per_video": 2, "render.music": "synth"})
    v = make_ready(session, format="youtube_long")
    production.run_produce_job(session, v.id, 1)
    cap = cv2.VideoCapture(str(tmp_path / v.output_path))
    assert (int(cap.get(3)), int(cap.get(4))) == (1920, 1080)
    assert len(made) == 2 and made[0][1][-1] is True and "wide horizontal" in made[0][0]  # 4 scenes, 2 pictures
    n = session.exec(select(Notification).where(Notification.kind == "video_ready")).one()
    assert "ngoài khoảng 300–1200 giây" in n.text  # the test video is only seconds long, so it warns
    small = production.make_preview(tmp_path / v.output_path, tmp_path / "p.mp4", 5)
    assert int(cv2.VideoCapture(str(small)).get(3)) == 854


# ---------------- publishing ----------------
class Resp:
    def __init__(self, data=None, status=200, headers=None):
        self.data, self.status_code, self.headers, self.text = data or {}, status, headers or {}, json.dumps(data or {})

    def json(self):
        return self.data


class FakeWeb:
    def __init__(self):
        self.calls, self.fail = [], set()

    def request(self, method, url, **kw):
        if hasattr(kw.get("data"), "read"):
            kw["data"] = kw["data"].read()
        self.calls.append((method, url, kw))
        for f in self.fail:
            if f in url:
                return Resp({"error": {"message": "không được"}}, 400)
        if "upload/youtube" in url:
            return Resp(headers={"Location": "https://up.example/yt"})
        if url == "https://up.example/yt":
            return Resp({"id": "YT1"})
        if "video_reels" in url:
            return Resp({"video_id": "FB1", "success": True})
        if "graph-video" in url:
            phase = kw["data"]["upload_phase"]
            size = kw["data"].get("file_size") or 0
            return Resp({"start": {"video_id": "FBL", "upload_session_id": "S", "start_offset": "0", "end_offset": str(size)},
                         "transfer": {"start_offset": "9", "end_offset": "9"}, "finish": {"success": True}}[phase])
        if "inbox/video/init" in url or "publish/video/init" in url:
            return Resp({"data": {"publish_id": "TT1", "upload_url": "https://up.example/tt"}, "error": {"code": "ok"}})
        if "creator_info" in url:
            return Resp({"data": {"privacy_level_options": ["SELF_ONLY"], "max_video_post_duration_sec": 300}})
        if "status/fetch" in url:
            return Resp({"data": {"status": "SEND_TO_USER_INBOX"}})
        return Resp()

    def sent(self, part):
        return [c for c in self.calls if part in c[1]]


@pytest.fixture()
def web(monkeypatch, tmp_path):
    w = FakeWeb()
    monkeypatch.setattr(publish.requests, "request", w.request)
    monkeypatch.setattr(publish, "ROOT", tmp_path)
    (tmp_path / "v.mp4").write_bytes(b"123456789")
    return w


def connect(session, *platforms):
    far = datetime.now().timestamp() + 9999
    cfg.update(session, {"youtube.client_id": "id", "youtube.client_secret": "sec", "tiktok.client_key": "k", "tiktok.client_secret": "s"})
    for p in platforms:
        session.add(Account(platform=p, name=p, credentials={"access_token": f"T-{p}", "expires_at": far, "refresh_token": "r",
                                                             "page_id": "PG", "page_token": "PT"}))
    session.commit()


def in_review(session, **k):
    v = make_ready(session, **k)
    v.status, v.output_path, v.duration_sec = "review", "v.mp4", 30
    session.add(v)
    session.commit()
    return v


def run_all(lane):
    n = 0
    while (j := worker.claim_next_job(lane)) is not None:
        worker.run_job(j)
        n += 1
    return n


def test_approve_publishes_everywhere_once(session, web):
    connect(session, "youtube", "facebook", "tiktok")
    v = in_review(session, targets=["youtube", "facebook", "tiktok"])
    web.fail = {"video_reels"}
    assert "Đang đăng" in apply_action(session, v.id, "approve", revision=1)
    assert worker.claim_next_job("light") is None
    run_all("publish")
    session.expire_all()
    v = session.get(Video, v.id)
    assert v.status == "failed" and "Facebook" in v.error and set(v.published) == {"youtube", "tiktok"}
    web.fail = set()
    apply_action(session, v.id, "retry")
    run_all("publish")
    session.expire_all()
    v = session.get(Video, v.id)
    assert v.status == "published" and set(v.published) == {"youtube", "tiktok", "facebook"}
    assert len(web.sent("upload/youtube")) == 1 and len(web.sent("inbox/video/init")) == 1  # the retry only did Facebook
    body = web.sent("upload/youtube")[0][2]["json"]
    assert body["status"] == {"privacyStatus": "private", "selfDeclaredMadeForKids": False, "containsSyntheticMedia": True}
    assert "<" not in body["snippet"]["title"] and "#Shorts" in body["snippet"]["description"]
    assert web.sent("up.example/tt")[0][2]["headers"]["Content-Range"] == "bytes 0-8/9"
    assert web.sent("up.example/tt")[0][2]["data"] == b"123456789"
    text = session.exec(select(Notification.text).where(Notification.kind == "published")).one()
    assert "youtu.be/YT1" in text and "bản nháp" in text


def test_long_facebook_video_and_tiktok_chunks(session, web):
    connect(session, "facebook")
    v = in_review(session, format="facebook_long")
    apply_action(session, v.id, "approve", revision=1)
    run_all("publish")
    session.expire_all()
    assert session.get(Video, v.id).published["facebook"]["id"] == "FBL"
    mb = 1024 * 1024
    assert publish.tiktok_chunks(10 * mb) == (10 * mb, 1) and publish.tiktok_chunks(100 * mb) == (32 * mb, 3)


def test_without_channels_nothing_is_uploaded(session, web):
    v = in_review(session)
    assert "đăng tay" in apply_action(session, v.id, "approve", revision=1)
    assert session.get(Video, v.id).status == "approved" and web.calls == []


def test_interrupted_upload_is_never_repeated_alone(session, web):
    connect(session, "youtube")
    v = in_review(session, format="youtube_short")
    apply_action(session, v.id, "approve", revision=1)
    worker.claim_next_job("publish")  # worker dies here
    worker.requeue_interrupted()
    assert worker.claim_next_job("publish") is None and web.calls == []
    session.expire_all()
    assert session.get(Video, v.id).status == "failed"


def test_expired_token_is_refreshed(session, web, monkeypatch):
    connect(session, "youtube")
    a = session.get(Account, "youtube")
    a.credentials = {"access_token": "old", "expires_at": 0, "refresh_token": "R"}
    session.add(a)
    session.commit()
    monkeypatch.setattr(oauth, "_json", lambda *a, **k: {"access_token": "new", "expires_in": 3600})
    assert oauth.youtube_token(session) == "new"
    session.expire_all()
    assert session.get(Account, "youtube").credentials["refresh_token"] == "R"


def test_oauth_flow_checks_state(session, monkeypatch):
    import hashlib
    from urllib.parse import parse_qs, urlparse
    from fastapi.testclient import TestClient
    from backend.app.main import app
    cfg.update(session, {"tiktok.client_key": "k", "tiktok.client_secret": "s"})
    monkeypatch.setattr(oauth, "_json", lambda what, m, url, **k: {"data": {"user": {"display_name": "Kênh tôi"}}}
                        if "user/info" in url else {"access_token": "A", "refresh_token": "B", "expires_in": 10})
    with TestClient(app, base_url="http://localhost:8000") as c:
        r = c.get("/api/oauth/tiktok/start", follow_redirects=False)
        q = {k: x[0] for k, x in parse_qs(urlparse(r.headers["location"]).query).items()}
        assert q["redirect_uri"] == "http://localhost:8000/api/oauth/tiktok/callback"
        from backend.app.models import Setting
        assert q["code_challenge"] == hashlib.sha256(session.get(Setting, "oauth:tiktok").value["verifier"].encode()).hexdigest()
        assert c.get("/api/oauth/tiktok/callback?code=x&state=sai").status_code == 400
        ok = c.get(f"/api/oauth/tiktok/callback?code=x&state={q['state']}", follow_redirects=False)
        assert ok.headers["location"].endswith("/accounts?ok=tiktok")
        rows = c.get("/api/accounts").json()
        assert [x["name"] for x in rows if x["connected"]] == ["Kênh tôi"] and "credentials" not in json.dumps(rows)
        assert "s" != {f["key"]: f for f in c.get("/api/settings").json()["fields"]}["tiktok.client_secret"]["value"]


# ---------------- daily plans ----------------
def plan(session, **k):
    p = Autopilot(**{"name": "Phim mèo", "enabled": True, "mode": "series", "theme": "Mèo cam làm thám tử",
                     "per_day": 4, "start_time": "09:00", "end_time": "21:00", "targets": ["youtube"], **k})
    session.add(p)
    session.commit()
    return p


def at(h, m=0):
    return datetime(2026, 12, 23, h, m, tzinfo=autopilot.TZ).astimezone(timezone.utc)


def test_four_videos_a_day_series(session, monkeypatch):
    p = plan(session)
    assert [f"{s:%H:%M}" for s in autopilot.slots_on(p, at(9).date())] == ["09:00", "13:00", "17:00", "21:00"]
    prompts = []
    monkeypatch.setattr(llm, "_complete", lambda t, c: prompts.append(t) or json.dumps(script(5, 32, summary=f"chuyện {len(prompts)}")))
    made = 0
    t = at(0)
    while t < at(23, 59):  # a whole day, ticking every 10 minutes
        made += autopilot.tick(session, t)
        run_all("light")
        session.expire_all()
        for v in session.exec(select(Video).where(Video.status == "producing")).all():
            v.status = "approved"  # rendering is tested elsewhere
            session.add(v)
        session.commit()
        t += timedelta(minutes=10)
    assert made == 4
    vids = session.exec(select(Video).order_by(Video.id)).all()
    assert [v.episode for v in vids] == [1, 2, 3, 4] and vids[2].trend_title == "Phim mèo - Tập 3"
    assert "TẬP 3" in prompts[2] and "chuyện 1" in prompts[2] and "chuyện 2" in prompts[2]
    assert session.exec(select(Notification).where(Notification.kind == "script_ready")).all() == []


def test_missed_slots_are_skipped_and_plan_pauses_when_you_are_behind(session):
    p = plan(session, per_day=2)
    assert autopilot.tick(session, at(20)) == 1  # 09:00 is gone; only 21:00 is made
    for i in range(4):
        session.add(Video(trend_source="autopilot", trend_item_id=str(i), autopilot_id=p.id, status="review"))
    session.commit()
    assert autopilot.tick(session, at(8) + timedelta(days=1)) == 0
    assert "Tạm dừng" in session.get(Autopilot, p.id).note
    p.enabled = False
    session.add(p)
    session.commit()
    assert autopilot.tick(session, at(8) + timedelta(days=2)) == 0


def test_auto_publish_waits_for_its_time(session, web, monkeypatch, tmp_path):
    connect(session, "youtube")
    monkeypatch.setattr(production.tts, "synthesize", fake_tts)
    monkeypatch.setattr(production, "MEDIA_DIR", tmp_path)
    monkeypatch.setattr(production, "ROOT", tmp_path)
    monkeypatch.setattr(llm, "_complete", lambda t, c: json.dumps(script(4, 40)))
    plan(session, auto_publish=True, mode="theme", per_day=1, start_time="09:00", format="youtube_short")
    real_now = datetime.now(timezone.utc)
    slot = autopilot.upcoming(session.exec(select(Autopilot)).one(), real_now)[0]
    autopilot.tick(session, slot - timedelta(hours=1))
    run_all("light"), run_all("gpu")
    session.expire_all()
    v = session.exec(select(Video)).one()
    assert v.status == "scheduled" and web.calls == []
    assert autopilot.publish_due(session, slot - timedelta(minutes=1)) == 0
    assert autopilot.publish_due(session, slot) == 1 and autopilot.publish_due(session, slot) == 0
    run_all("publish")
    session.expire_all()
    assert session.exec(select(Video)).one().status == "published" and len(web.sent("upload/youtube")) == 1


def test_plan_job_retries_once_by_itself(session, monkeypatch):
    monkeypatch.setattr(llm, "_complete", lambda t, c: "hỏng")
    p = plan(session)
    v = autopilot.create_video(session, p, None, "k")
    assert run_all("light") == 2
    session.expire_all()
    assert session.get(Video, v.id).status == "failed"
    assert len(session.exec(select(Notification).where(Notification.kind == "job_failed")).all()) == 1


def test_plan_api(session):
    from fastapi.testclient import TestClient
    from backend.app.main import app
    with TestClient(app) as c:
        body = {"name": "Mỗi ngày", "mode": "series", "theme": "", "per_day": 4}
        assert c.post("/api/autopilots", json=body).status_code == 400  # a series needs a premise
        assert c.post("/api/autopilots", json={**body, "per_day": 99, "theme": "x" * 20}).status_code == 422
        p = c.post("/api/autopilots", json={**body, "theme": "Mèo cam làm thám tử", "auto_publish": True}).json()
        assert p["enabled"] is False and len(p["next_slots"]) == 6
        v = c.post(f"/api/autopilots/{p['id']}/run").json()
        assert v["auto_publish"] is False and v["episode"] == 1
        assert c.delete(f"/api/autopilots/{p['id']}").json()["ok"] and c.get(f"/api/videos/{v['id']}").status_code == 200
        n = c.post("/api/videos", json={"title": "Bài dài", "format": "youtube_long", "target_sec": 600, "write_now": False}).json()
        assert n["format"] == "youtube_long"
        assert c.patch(f"/api/videos/{n['id']}", json={"scheduled_at": "2026-12-24T09:00:00"}).status_code == 400
        assert c.patch(f"/api/videos/{n['id']}", json={"format": "tiktok"}).json()["target_sec"] is None


def test_old_database_gets_new_columns():
    """Set TEST_POSTGRES_URL to also run this on Postgres."""
    from sqlalchemy import create_engine, inspect, text
    from sqlmodel import SQLModel
    from backend.app import db
    url = os.getenv("TEST_POSTGRES_URL", "sqlite://")
    eng = create_engine(url, **({} if url != "sqlite://" else {"poolclass": __import__("sqlalchemy").pool.StaticPool}))
    old, db.engine = db.engine, eng
    try:
        SQLModel.metadata.drop_all(eng)
        SQLModel.metadata.create_all(eng)
        new = ["format", "target_sec", "targets", "auto_publish", "autopilot_id", "episode", "slot_key"]
        with eng.begin() as c:
            for i in inspect(eng).get_indexes("videos"):
                if set(i["column_names"]) & set(new):
                    c.execute(text(f'DROP INDEX {i["name"]}'))
            for col in new:
                c.execute(text(f"ALTER TABLE videos DROP COLUMN {col}"))
            c.execute(text("INSERT INTO videos (trend_source, trend_item_id, trend_title, status, current_revision, hashtags, "
                           "published, created_at, updated_at) VALUES ('m','1','cũ','review',1,'[]','{}',"
                           "CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)"))
        db.init_db()
        db.init_db()  # harmless the second time
        from sqlmodel import Session
        with Session(eng) as s:
            v = s.exec(select(Video)).one()
            assert v.trend_title == "cũ" and v.format is None and formats.get(v.format).id == "tiktok"
    finally:
        db.engine = old
