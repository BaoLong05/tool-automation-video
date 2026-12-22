"""Write or edit a video script with the LLM and store it as a new revision."""
from __future__ import annotations

import json
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator
from sqlmodel import Session, select

from ..models import Channel, TrendSnapshot, Video, VideoRevision, utcnow
from . import llm
from . import settings as cfg
from .channels import default_channel
from .notify import notify


MOODS = ["happy", "relaxed", "shocked", "bored", "worried", "wired", "proud", "shrug"]


class Scene(BaseModel):
    n: int = 0
    narration: str = Field(min_length=1)
    visual_prompt: str = Field(min_length=1)
    visual_kind: Literal["image", "video"] = "image"
    on_screen_text: Optional[str] = None
    mood: str = "happy"   # mascot expression for the built-in visuals

    @field_validator("mood")
    @classmethod
    def _mood(cls, v: str) -> str:
        return v if v in MOODS else "happy"


class Script(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    caption: str = ""
    hashtags: list[str] = Field(default_factory=list)
    hook: str = Field(min_length=1)
    scenes: list[Scene] = Field(min_length=3, max_length=10)
    cta: str = ""

    @field_validator("scenes")
    @classmethod
    def _renumber(cls, v: list[Scene]) -> list[Scene]:
        for i, s in enumerate(v, start=1):
            s.n = i
        return v

    @field_validator("hashtags")
    @classmethod
    def _tags(cls, v: list[str]) -> list[str]:
        out = []
        for t in v:
            t = t.strip().replace(" ", "")
            if t:
                out.append(t if t.startswith("#") else f"#{t}")
        return out[:8]

    def word_count(self) -> int:
        return sum(len(s.narration.split()) for s in self.scenes) + len(self.hook.split())


def trend_context(session: Session, video: Video) -> str:
    snap = session.exec(select(TrendSnapshot)
                        .where(TrendSnapshot.source == video.trend_source,
                               TrendSnapshot.item_id == video.trend_item_id)
                        .order_by(TrendSnapshot.scraped_at.desc())).first()
    if not snap:
        return "(không có thêm thông tin)"
    d = snap.data or {}
    parts = [f"Nguồn: {snap.source}", f"Tiêu đề: {snap.title}"]
    if d.get("description"):
        label = "Các bài báo liên quan" if snap.source == "google_trends" else "Mô tả"
        parts.append(f"{label}: {d['description']}")
    if snap.category:
        parts.append(f"Danh mục: {snap.category}")
    if snap.hashtags:
        parts.append("Hashtag: " + " ".join(snap.hashtags[:10]))
    if snap.views is not None:
        parts.append(f"Số liệu: {snap.views:,} {snap.metric_unit}")
    return "\n".join(parts)


def current_script(session: Session, video: Video) -> Optional[Script]:
    if not video.current_revision:
        return None
    rev = session.exec(select(VideoRevision).where(VideoRevision.video_id == video.id,
                                                   VideoRevision.revision == video.current_revision)).first()
    return Script.model_validate(rev.script) if rev else None


def generate(session: Session, video: Video, instruction: str | None) -> Script:
    channel = session.get(Channel, video.channel_id) if video.channel_id else default_channel(session)
    base = current_script(session, video)
    if base is not None and instruction:
        text = llm.prompt("edit_script", niche=channel.niche, instruction=instruction,
                          script=json.dumps(base.model_dump(), ensure_ascii=False, indent=1))
    else:
        idea = video.idea or "tự chọn góc hài phù hợp"
        if instruction:
            idea += f"\nYêu cầu thêm của người duyệt: {instruction}"
        text = llm.prompt("write_script", niche=channel.niche, trend_title=video.trend_title,
                          trend_context=trend_context(session, video), idea=idea)
    return llm.ask_json(text, Script, cfg.content_model(session))


def format_script(video: Video, script: Script, revision: int) -> str:
    lines = [f"📝 Kịch bản #{video.id} · bản {revision}", f"🎬 {script.title}", "",
             f"Hook: {script.hook}", ""]
    for s in script.scenes:
        lines.append(f"{s.n}. {s.narration}")
    if script.cta:
        lines += ["", f"Kết: {script.cta}"]
    lines += ["", f"Caption: {script.caption}", " ".join(script.hashtags),
              f"(~{script.word_count()} từ, ~{round(script.word_count() / 2.6)} giây)",
              "", "↩️ Reply tin này để yêu cầu sửa (vd: \"hài hơn\", \"bỏ cảnh 3\", \"đổi tiêu đề\")."]
    text = "\n".join(lines)
    return text if len(text) < 3900 else text[:3890] + "…"


def run_script_job(session: Session, video_id: int, instruction: str | None = None,
                   source: str = "auto") -> dict:
    video = session.get(Video, video_id)
    if video is None:
        raise ValueError(f"Không có video #{video_id}")
    if video.status == "rejected":
        return {"skipped": "video đã bị bỏ"}
    script = generate(session, video, instruction)
    session.refresh(video)
    if video.status == "rejected":  # dropped while the AI was writing
        return {"skipped": "video đã bị bỏ"}
    rev = video.current_revision + 1
    session.add(VideoRevision(video_id=video.id, revision=rev, script=script.model_dump(),
                              instruction=instruction, source=source))
    video.current_revision = rev
    video.title, video.caption, video.hashtags = script.title, script.caption, script.hashtags
    video.status, video.error, video.failed_job_id = "script_ready", None, None
    video.updated_at = utcnow()
    session.add(video)
    notify(session, "script_ready", format_script(video, script, rev), video_id=video.id, revision=rev)
    session.commit()
    return {"video_id": video.id, "revision": rev, "scenes": len(script.scenes)}
