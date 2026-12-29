"""A finished script pasted by the person: words kept exactly, only the pictures are directed by the AI."""
import json
import re

import pytest
from fastapi.testclient import TestClient
from sqlmodel import select

from backend.app import worker
from backend.app.main import app
from backend.app.models import Job, Video, VideoRevision
from backend.app.services import llm, script_import

SAID = ["\"Đừng mở hộp. Dù nghe thấy gì, cũng đừng mở.\" Đó là ghi chú lúc không giờ. Nam chưa biết cảnh sau sẽ ra sao.",
        "Mẹ gọi. \"Con ăn gì chưa?\" Nam nhìn ổ bánh mì nguội. \"Con ăn rồi. Ăn ngon lắm.\"",
        "Năm triệu. Đúng bằng số tiền anh đang thiếu. Anh bấm hủy. Rồi dừng lại.",
        "Rồi anh gọi một tiếng, nhỏ thôi. \"Bố.\""]
SHOW = ["Extreme close-up of an old wooden box strapped to a motorbike seat in heavy rain, slow push in",
        "Hoa, frail 50-year-old Vietnamese woman, holds a phone by a rainy window, close-up",
        "Close-up of a thumb hovering between two glowing buttons on a phone, handheld camera",
        "Son kneels beside the hospital stretcher holding Hoa's hand, soft golden dawn light"]


def document(gap="\n\n"):
    out = ["# Đơn hàng lúc 0 giờ", "Phim gồm 4 cảnh, mỗi cảnh 15 giây.", "## Phần 1: Đơn hàng lạ (0:00–2:00)"]
    for i, (a, b) in enumerate(zip(SAID, SHOW)):
        out += [f"### Cảnh {i + 1} · 0:{i * 15:02d}–0:{i * 15 + 15:02d}", f"**Lời đọc:** {a}", f"```text\n{b}\n```", "**Âm thanh:** mưa lớn, tiếng tích tắc."]
    out += ["## Thông tin đăng video", "- **Tiêu đề:** Chiếc hộp lúc nửa đêm", "- **Mô tả:** Một đơn hàng lạ.", "- **Hashtag:** #phimngan #kichtinh"]
    return gap.join(out)


def flat():
    """What is left when a copy loses its line breaks and markdown."""
    return re.sub(r"\s+", " ", re.sub(r"```(text)?|\*\*|#+ ", "", document(" ")).replace(" - ", " • "))


@pytest.mark.parametrize("text", [document(), flat(), document().replace("```text\n", "**Prompt hình:** ").replace("\n```", "")])
def test_words_are_kept_exactly(text):
    s = script_import.parse(text)
    assert [x.narration for x in s.scenes] == SAID
    assert [x.visual_prompt for x in s.scenes] == SHOW
    assert s.title == "Chiếc hộp lúc nửa đêm" and s.hashtags == ["#phimngan", "#kichtinh"]
    assert s.hook in s.scenes[0].narration


def test_other_shapes():
    s = script_import.parse("Cảnh 1: Phòng khách\nLời thoại: Anh đi đâu?\nCảnh 2: Bếp\nLời thoại: Em hỏi làm gì.\nCảnh 3: Cửa\nLời thoại: Tạm biệt.")
    assert [x.narration for x in s.scenes] == ["Anh đi đâu?", "Em hỏi làm gì.", "Tạm biệt."] and s.scenes[0].visual_prompt == "-"
    prose = " ".join(f"Đây là câu số {i} của một câu chuyện rất dài và kịch tính." for i in range(40))
    s = script_import.parse(prose)
    assert " ".join(x.narration for x in s.scenes) == prose and 8 < len(s.scenes) <= 20
    again = script_import.parse(s.model_dump_json())
    assert again.scenes == s.scenes
    for bad in ("Xin chào", "{\"a\": 1}", "Cảnh 1\nCảnh 2\nCảnh 3"):
        with pytest.raises(script_import.ImportProblem):
            script_import.parse(bad)


def test_import_flow(session, monkeypatch):
    prompts = []

    def fake(text, conf):
        prompts.append(text)
        ns = [int(n) for n in re.findall(r'"n": (\d+), "hình"', text)]
        return json.dumps({"cast": [{"id": "nam", "kind": "man"}] if len(prompts) % 2 else [{"id": "khac", "kind": "cat"}], "music": "sad", "scenes": [
            {"n": n, "narration": "AI CHEN LỜI", "on_screen_text": f"Chữ {n}", "mood": "sad", "visual_prompt": "x",
             "stage": {"location": "street", "light": "night", "actors": [{"id": "nam", "action": "cry"}]}} for n in ns if n != 3]})
    monkeypatch.setattr(llm, "_complete", fake)
    text = "\n".join(f"Cảnh {i}\nLời đọc: Câu thứ {i} của tôi, giữ nguyên nhé." for i in range(1, 21))
    with TestClient(app) as c:
        p = c.post("/api/scripts/preview", json={"text": text}).json()
        assert len(p["scenes"]) == 20 and p["words"] == 160 and 35 < p["seconds"] < 70
        assert c.post("/api/scripts/preview", json={"text": "ngắn"}).status_code == 400
        v = c.post("/api/videos/import", json={"text": text, "title": "Phim của tôi", "format": "youtube_long"}).json()
        assert v["status"] == "scripting" and v["title"] == "Phim của tôi"
        worker.run_job(worker.claim_next_job("light"))
        session.expire_all()
        video = session.get(Video, v["id"])
        assert video.status == "script_ready", video.error
        rev = session.exec(select(VideoRevision).where(VideoRevision.revision == 2)).one().script
        want = [f"Câu thứ {i} của tôi, giữ nguyên nhé." for i in range(1, 21)]
        assert [s["narration"] for s in rev["scenes"]] == want and len(prompts) == 2
        assert [m["id"] for m in rev["cast"]] == ["nam"] and "nam" in prompts[1]  # one cast for the whole film
        assert rev["scenes"][0]["stage"]["location"] == "street" and rev["scenes"][2]["stage"] is None and rev["music"] == "sad"
        # new pictures, same words
        c.post(f"/api/videos/{v['id']}/actions", json={"action": "rewrite", "revision": 2})
        worker.run_job(worker.claim_next_job("light"))
        session.expire_all()
        rev = session.exec(select(VideoRevision).where(VideoRevision.revision == 3)).one().script
        assert [s["narration"] for s in rev["scenes"]] == want
        assert c.post(f"/api/videos/{v['id']}/actions", json={"action": "build", "revision": 3}).status_code == 200
        assert session.exec(select(Job).where(Job.type == "produce")).one()


def test_failed_import_can_be_retried(session, monkeypatch):
    monkeypatch.setattr(llm, "_complete", lambda t, c: "hỏng")
    with TestClient(app) as c:
        v = c.post("/api/videos/import", json={"text": document()}).json()
        worker.run_job(worker.claim_next_job("light"))
        assert c.get(f"/api/videos/{v['id']}").json()["video"]["status"] == "failed"
        monkeypatch.setattr(llm, "_complete", lambda t, c: json.dumps({"scenes": [{"n": 1}]}))
        c.post(f"/api/videos/{v['id']}/actions", json={"action": "retry"})
        worker.run_job(worker.claim_next_job("light"))
        r = c.get(f"/api/videos/{v['id']}").json()
        assert r["video"]["status"] == "script_ready" and r["revisions"][0]["script"]["scenes"][3]["narration"] == SAID[3]
