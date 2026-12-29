"""Write or edit a video script with the LLM and store it as a new revision."""
from __future__ import annotations

import json
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator
from sqlmodel import Session, select

from ..media import direction
from ..media.direction import CastMember, Stage
from ..models import Autopilot, Channel, TrendSnapshot, Video, VideoRevision, utcnow
from . import formats, llm
from . import settings as cfg
from .channels import default_channel
from .notify import notify


MOODS = ["happy", "relaxed", "shocked", "bored", "worried", "wired", "proud", "shrug",
         "angry", "sad", "cry", "love", "evil", "laugh"]


TONES = {
    "drama": """- Giọng KỊCH TÍNH như phim ngắn viral, vẫn có duyên:
  + Câu đầu ném người xem vào giữa xung đột hoặc một câu gây sốc, không chào, không dẫn dắt.
  + Có nhân vật MUỐN gì đó, có kẻ hoặc chuyện CẢN TRỞ, có cái giá phải trả. Kể bằng hành động cụ thể, không bình luận chung chung.
  + Mỗi cảnh căng hơn cảnh trước và kết thúc bằng một câu hỏi bỏ lửng khiến người ta phải xem tiếp.
  + Khoảng 2/3 video có cú lật bất ngờ nhưng hợp lý; cảnh cuối là đòn chốt.
  + Câu ngắn, 4–12 từ, động từ mạnh. Xen lời thoại trực tiếp của nhân vật.""",
    "suspense": """- Giọng HỒI HỘP, BÍ ẨN: mở bằng một chi tiết lạ, hé lộ từng manh mối, mỗi cảnh thêm một nghi vấn, gần cuối lật ngược điều người xem đang tin.
  + Câu ngắn, có khoảng lặng, tả âm thanh và bóng tối. Không máu me.""",
    "funny": "- Đơn giản hóa, dí dỏm, gần gũi, có punchline hoặc twist ở cuối. Diễn hình phóng đại cho buồn cười.",
}


def clean_cast(v) -> list:
    """Keep the usable cast members (a dict with an id, or an already checked one), at most six."""
    v = v if isinstance(v, list) else []
    return [c for c in v if isinstance(c, CastMember) or (isinstance(c, dict) and str(c.get("id") or "").strip()
                                                          and len(str(c["id"])) <= 40)][:6]


class Scene(BaseModel):
    n: int = 0
    narration: str = Field(min_length=1)
    visual_prompt: str = Field(min_length=1)
    visual_kind: Literal["image", "video"] = "image"
    on_screen_text: Optional[str] = None
    mood: str = "happy"   # mascot expression for the built-in visuals
    stage: Optional[Stage] = None  # directions for the drama cartoon

    @field_validator("stage", mode="before")
    @classmethod
    def _stage(cls, v):
        return v if isinstance(v, (dict, Stage)) else None  # a bad direction must not cost a whole script

    @field_validator("mood")
    @classmethod
    def _mood(cls, v: str) -> str:
        return v if v in MOODS else "happy"


class Script(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    caption: str = ""
    hashtags: list[str] = Field(default_factory=list)
    hook: str = Field(min_length=1)
    scenes: list[Scene] = Field(min_length=3, max_length=200)
    cta: str = ""
    summary: str = ""
    cast: list[CastMember] = Field(default_factory=list)
    music: str = ""

    @field_validator("cast", mode="before")
    @classmethod
    def _cast(cls, v):
        return clean_cast(v)

    @field_validator("music", mode="before")
    @classmethod
    def _music(cls, v):
        return v if v in direction.MUSIC else ""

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
        extra = [t for t in (self.hook if self.hook not in self.scenes[0].narration else "",
                             self.cta if self.cta not in self.scenes[-1].narration else "") if t]
        return sum(len(s.narration.split()) for s in self.scenes) + sum(len(t.split()) for t in extra)


class OutlineChapter(BaseModel):
    title: str
    points: list[str] = Field(default_factory=list)


class Outline(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    caption: str = ""
    hashtags: list[str] = Field(default_factory=list)
    hook: str = ""
    cta: str = ""
    summary: str = ""
    characters: str = ""
    cast: list[CastMember] = Field(default_factory=list)
    music: str = ""
    chapters: list[OutlineChapter] = Field(min_length=2, max_length=24)

    @field_validator("cast", mode="before")
    @classmethod
    def _cast(cls, v):
        return clean_cast(v)

    @field_validator("music", mode="before")
    @classmethod
    def _music(cls, v):
        return str(v or "")


class Chapter(BaseModel):
    scenes: list[Scene] = Field(min_length=1, max_length=40)


class SceneDirection(BaseModel):
    n: int
    on_screen_text: Optional[str] = None
    mood: str = "happy"
    visual_prompt: str = ""
    stage: Optional[Stage] = None

    @field_validator("stage", mode="before")
    @classmethod
    def _stage(cls, v):
        return v if isinstance(v, (dict, Stage)) else None

    @field_validator("mood", "visual_prompt", mode="before")
    @classmethod
    def _text(cls, v):
        return str(v or "")


class Directions(BaseModel):
    cast: list[CastMember] = Field(default_factory=list)
    music: str = ""
    scenes: list[SceneDirection] = Field(min_length=1)

    @field_validator("cast", mode="before")
    @classmethod
    def _cast(cls, v):
        return clean_cast(v)

    @field_validator("music", mode="before")
    @classmethod
    def _music(cls, v):
        return str(v or "")


class InsertScene(BaseModel):
    after: int
    scene: Scene


class ScriptPatch(BaseModel):
    title: Optional[str] = None
    caption: Optional[str] = None
    hashtags: Optional[list[str]] = None
    hook: Optional[str] = None
    cta: Optional[str] = None
    replace: list[Scene] = Field(default_factory=list)
    insert: list[InsertScene] = Field(default_factory=list)
    remove: list[int] = Field(default_factory=list)


CHAPTER_WORDS = 380
REWRITE_ALL = "Viết lại một phiên bản khác hẳn: hài hơn, hook mạnh hơn, punchline bất ngờ hơn."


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


def story_context(session: Session, video: Video) -> str:
    """For daily plans: what earlier videos of the same plan covered."""
    plan = session.get(Autopilot, video.autopilot_id) if video.autopilot_id else None
    if plan is None:
        return ""
    rows = session.exec(select(Video).where(Video.autopilot_id == plan.id, Video.id != video.id,
                                            Video.status != "rejected", Video.current_revision > 0)
                        .order_by(Video.id.desc()).limit(12)).all()
    if plan.mode == "series":
        lines = [f"- Đây là TẬP {video.episode} của phim nhiều tập \"{plan.name}\". Bối cảnh và nhân vật: {plan.theme}",
                 "- Tiếp nối đúng diễn biến các tập trước, giữ tính cách và ngoại hình nhân vật, có mở và kết riêng cho tập, "
                 "kết tập gợi tò mò cho tập sau."]
        for v in reversed(rows[:8]):
            sc = current_script(session, v)
            if sc:
                lines.append(f"- Tập {v.episode}: {sc.title}. {sc.summary or sc.caption}")
        return "\n".join(lines)
    done = "; ".join(v.title or v.trend_title for v in rows)
    return f"- KHÔNG lặp lại ý của các video đã làm: {done}" if done else ""


def _ask_in_range(text: str, cls, conf, count, lo: int, hi: int):
    """Ask, and if the narration is clearly too short or long, ask once more saying by how much."""
    r = llm.ask_json(text, cls, conf)
    n = count(r)
    if lo * 0.85 <= n <= hi * 1.15:
        return r
    again = llm.ask_json(f"{text}\n\nBản trước có {n} từ lời đọc, trong khi cần {lo}–{hi} từ. "
                         f"Hãy viết {'dài' if n < lo else 'ngắn'} hơn cho đúng.", cls, conf)
    mid = (lo + hi) / 2
    return min((r, again), key=lambda x: abs(count(x) - mid))


def _words(scenes: list[Scene]) -> int:
    return sum(len(s.narration.split()) for s in scenes)


def write_long(base: dict, conf, seconds: int, words: int) -> Script:
    """Outline first, then one call per chapter: a 5-20 minute script does not fit in one good answer."""
    n = max(2, round(words / CHAPTER_WORDS))
    outline = llm.ask_json(llm.prompt("outline_long", **base, minutes=round(seconds / 60, 1), chapters=n), Outline, conf)
    chapters = outline.chapters
    per = words / len(chapters)
    plan = "\n".join(f"{i}. {c.title}: {'; '.join(c.points)}" for i, c in enumerate(chapters, 1))
    cast = json.dumps([m.model_dump() for m in outline.cast], ensure_ascii=False) if outline.cast else "(tự đặt id ngắn, dùng nhất quán)"
    scenes: list[Scene] = []
    for i, c in enumerate(chapters, 1):
        lo, hi = round(per * 0.92), round(per * 1.08)
        where = (f"Đây là phần mở đầu: câu đầu tiên là hook: {outline.hook}" if i == 1 else
                 f"Đây là phần cuối: kết bằng lời kêu gọi: {outline.cta}" if i == len(chapters) else
                 "Đây là phần giữa: đừng kết thúc video ở đây.")
        text = llm.prompt("write_chapter", number=i, total=len(chapters), title=outline.title, niche=base["niche"],
                          outline=plan, characters=outline.characters or "(không có)",
                          previous=scenes[-1].narration if scenes else "(chưa có gì)",
                          chapter=f"{c.title}: {'; '.join(c.points)}", scenes=max(4, round(per / 38)),
                          min_words=lo, max_words=hi, position=where, cast=cast,
                          **{k: base[k] for k in ("tone", "directing", "moods", "stage_json")})
        scenes += _ask_in_range(text, Chapter, conf, lambda r: _words(r.scenes), lo, hi).scenes
    first = scenes[0].narration.split(".")[0].strip() or outline.hook
    return Script(title=outline.title, caption=outline.caption, hashtags=outline.hashtags, hook=first,
                  scenes=scenes, cta="", summary=outline.summary, cast=outline.cast, music=outline.music)


def apply_patch(script: Script, patch: ScriptPatch) -> Script:
    replace = {s.n: s for s in patch.replace}
    after: dict[int, list[Scene]] = {}
    for ins in patch.insert:
        after.setdefault(ins.after, []).append(ins.scene)
    scenes = list(after.get(0, []))
    for s in script.scenes:
        if s.n not in patch.remove:
            scenes.append(replace.get(s.n, s))
        scenes += after.get(s.n, [])
    data = script.model_dump()
    data.update({k: v for k, v in patch.model_dump(include={"title", "caption", "hashtags", "hook", "cta"}).items()
                 if v is not None})
    data["scenes"] = [s.model_dump() for s in scenes]
    return Script.model_validate(data)


DIRECT_BATCH = 14  # scenes directed per AI call


def direct_script(script: Script, conf, rules: dict) -> Script:
    """Stage a script that is already written. Only pictures are added: the words are copied, never sent back by the AI."""
    story = "\n".join(f"{s.n}. {s.narration}" for s in script.scenes)
    cast: list[CastMember] = []
    music, scenes = "", []
    for i in range(0, len(script.scenes), DIRECT_BATCH):
        part = script.scenes[i:i + DIRECT_BATCH]
        task = ("Dàn diễn viên đã chọn, chép lại y nguyên và chỉ dùng các id này: "
                + json.dumps([m.model_dump() for m in cast], ensure_ascii=False) if cast else
                "Hãy chọn dàn diễn viên cho CẢ câu chuyện, tối đa 6 nhân vật.")
        text = llm.prompt("direct_scenes", **{k: v for k, v in rules.items() if k != "tone"}, title=script.title, story=story,
                          cast_task=task, count=len(part), first=part[0].n,
                          scenes=json.dumps([{"n": s.n, "hình": s.visual_prompt} for s in part], ensure_ascii=False))
        got = llm.ask_json(text, Directions, conf)
        cast, music = cast or got.cast, music or got.music
        by_n = {d.n: d for d in got.scenes}
        for s in part:
            d = by_n.get(s.n)
            scenes.append(s if d is None else s.model_copy(update={
                "stage": d.stage or s.stage, "mood": d.mood if d.mood in MOODS else s.mood,
                "on_screen_text": s.on_screen_text or (d.on_screen_text or "").strip()[:60] or None,
                "visual_prompt": s.visual_prompt if s.visual_prompt != "-" else d.visual_prompt or "-"}))
    data = script.model_dump()
    data.update(cast=[m.model_dump() for m in cast] or data["cast"], music=music, scenes=[s.model_dump() for s in scenes])
    return Script.model_validate(data)


def writing_rules(session: Session) -> dict:
    """The parts of the prompts about storytelling and staging, shared by every way of writing."""
    return dict(tone=TONES[cfg.get(session, "content.tone")], directing=direction.rules(), moods=", ".join(MOODS),
                music=" | ".join(direction.MUSIC), cast_json=direction.CAST_JSON, stage_json=direction.STAGE_JSON)


def generate(session: Session, video: Video, instruction: str | None) -> Script:
    channel = session.get(Channel, video.channel_id) if video.channel_id else default_channel(session)
    conf = cfg.content_model(session)
    fmt = formats.get(video.format)
    seconds = fmt.clamp(video.target_sec)
    voice = cfg.get(session, "tts.provider"), float(cfg.get(session, "tts.speed") or 1)
    words = formats.words_for(seconds, *voice)
    lo = max(formats.words_for(fmt.min_sec, *voice), round(words * 0.88))
    hi = min(formats.words_for(fmt.max_sec, *voice), round(words * 1.12))
    rules = writing_rules(session)
    base = current_script(session, video)
    if base is not None and video.trend_source == "import" and instruction in (None, REWRITE_ALL):
        return direct_script(base, conf, rules)  # the person's own words: new pictures only
    if base is not None and instruction and instruction != REWRITE_ALL:
        if len(base.scenes) > 15:
            text = llm.prompt("patch_script", **rules, instruction=instruction,
                              script=json.dumps(base.model_dump(exclude={"summary"}), ensure_ascii=False))
            return apply_patch(base, llm.ask_json(text, ScriptPatch, conf))
        text = llm.prompt("edit_script", **rules, niche=channel.niche, instruction=instruction, min_words=lo, max_words=hi,
                          script=json.dumps(base.model_dump(), ensure_ascii=False, indent=1))
        return llm.ask_json(text, Script, conf)
    idea = video.idea or "tự chọn góc phù hợp"
    if instruction:
        idea += f"\nYêu cầu thêm của người duyệt: {instruction}"
    parts = dict(**rules, niche=channel.niche, trend_title=video.trend_title, trend_context=trend_context(session, video),
                 idea=idea, story=story_context(session, video))
    if fmt.long:
        return write_long(parts, conf, seconds, words)
    text = llm.prompt("write_script", **parts, seconds=seconds, min_words=lo, max_words=hi,
                      shape="dọc 9:16" if fmt.aspect == "9:16" else "ngang 16:9",
                      scenes=f"{max(3, round(seconds / 8))}–{max(4, round(seconds / 5))}")
    return _ask_in_range(text, Script, conf, lambda r: _words(r.scenes), lo, hi)


def format_script(video: Video, script: Script, revision: int) -> str:
    fmt = formats.get(video.format)
    lines = [f"📝 Kịch bản #{video.id} · bản {revision} · {fmt.label}", f"🎬 {script.title}", "",
             f"Hook: {script.hook}", ""]
    for s in script.scenes:
        lines.append(f"{s.n}. {s.narration}")
    if script.cta:
        lines += ["", f"Kết: {script.cta}"]
    lines += ["", f"Caption: {script.caption}", " ".join(script.hashtags),
              f"(~{script.word_count()} từ, khoảng {round(script.word_count() / 3.9)} giây)",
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
    if video.autopilot_id:  # daily plan: go straight on to building
        from .actions import enqueue
        enqueue(session, video, "produce", revision=rev)
    else:
        notify(session, "script_ready", format_script(video, script, rev), video_id=video.id, revision=rev)
    session.commit()
    return {"video_id": video.id, "revision": rev, "scenes": len(script.scenes)}
