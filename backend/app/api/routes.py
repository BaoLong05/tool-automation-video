from __future__ import annotations

import html
from datetime import datetime, timezone
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlmodel import Session, select

from trend_miner.collect import SOURCES

from ..config import CORS_ORIGINS, CRAWL_LIMIT, CRAWL_SOURCES, REGION, SUGGEST_TOPICS_N
from ..db import get_session
from ..models import Account, Autopilot, Job, Notification, TrendSnapshot, Video, VideoRevision, utcnow
from ..services.actions import ActionError, apply_action
from ..services.notify import notify
from ..services import autopilot, formats, oauth, script_import
from ..services import settings as cfg
from ..services.diagnostics import test_group, voice_sample
from ..services.channels import default_channel
from ..services.scripts import Script, format_script
from ..services.trends import history, latest_trends

router = APIRouter(prefix="/api")


@router.get("/health")
def health():
    return {"ok": True}


# ---------- Trends ----------
@router.get("/trends")
def list_trends(source: Optional[str] = None, region: Optional[str] = None,
                hours: int = 48, limit: int = 100, session: Session = Depends(get_session)):
    return latest_trends(session, source=source, region=region, hours=hours, limit=limit)


@router.get("/trends/history")
def trend_history(source: str, item_id: str, session: Session = Depends(get_session)):
    return history(session, source, item_id)


@router.get("/trends/stats")
def trend_stats(session: Session = Depends(get_session)):
    rows = session.exec(
        select(TrendSnapshot.source, func.count(), func.max(TrendSnapshot.scraped_at))
        .group_by(TrendSnapshot.source)).all()
    return [{"source": s, "snapshots": n, "last_scraped_at": t} for s, n, t in rows]


# ---------- Jobs ----------
class CrawlRequest(BaseModel):
    sources: list[str] = Field(default_factory=lambda: list(CRAWL_SOURCES))
    region: str = REGION
    limit: int = CRAWL_LIMIT


@router.post("/jobs/crawl", status_code=201)
def create_crawl_job(req: CrawlRequest, session: Session = Depends(get_session)):
    bad = [s for s in req.sources if s not in SOURCES]
    if bad or not req.sources:
        raise HTTPException(400, f"Nguồn không hợp lệ: {bad or 'trống'}; chọn trong {SOURCES}")
    job = Job(type="crawl", payload=req.model_dump())
    session.add(job)
    session.commit()
    session.refresh(job)
    return job


@router.get("/jobs")
def list_jobs(limit: int = 50, session: Session = Depends(get_session)):
    return session.exec(select(Job).order_by(Job.created_at.desc()).limit(limit)).all()


@router.get("/jobs/{job_id}")
def get_job(job_id: int, session: Session = Depends(get_session)):
    job = session.get(Job, job_id)
    if not job:
        raise HTTPException(404, "Không tìm thấy job")
    return job


@router.get("/sources")
def list_sources():
    return {"sources": SOURCES, "default": CRAWL_SOURCES, "region": REGION}


class SuggestRequest(BaseModel):
    n: int = SUGGEST_TOPICS_N


@router.post("/jobs/suggest", status_code=201)
def create_suggest_job(req: SuggestRequest, session: Session = Depends(get_session)):
    job = Job(type="suggest_topics", payload={"n": req.n, "manual": True})
    session.add(job)
    session.commit()
    session.refresh(job)
    return job


# ---------- Videos ----------
@router.get("/videos")
def list_videos(status: Optional[str] = None, limit: int = 100, session: Session = Depends(get_session)):
    q = select(Video)
    if status:
        q = q.where(Video.status.in_(status.split(",")))
    videos = session.exec(q.order_by(Video.updated_at.desc()).limit(limit)).all()
    ids = [v.failed_job_id for v in videos if v.status == "failed" and v.failed_job_id]
    steps = dict(session.exec(select(Job.id, Job.type).where(Job.id.in_(ids))).all()) if ids else {}
    return [{**v.model_dump(), "failed_step": steps.get(v.failed_job_id) if v.status == "failed" else None}
            for v in videos]


@router.get("/videos/{video_id}")
def get_video(video_id: int, session: Session = Depends(get_session)):
    video = session.get(Video, video_id)
    if not video:
        raise HTTPException(404, "Không tìm thấy video")
    revs = session.exec(select(VideoRevision).where(VideoRevision.video_id == video_id)
                        .order_by(VideoRevision.revision.desc())).all()
    return {"video": video, "revisions": revs}


class ActionRequest(BaseModel):
    action: str
    revision: Optional[int] = None
    instruction: Optional[str] = None


@router.post("/videos/{video_id}/actions")
def video_action(video_id: int, req: ActionRequest, session: Session = Depends(get_session)):
    try:
        msg = apply_action(session, video_id, req.action, req.revision, req.instruction, source="web")
    except ActionError as e:
        raise HTTPException(409, str(e))
    return {"ok": True, "message": msg}


@router.patch("/videos/{video_id}/script")
def edit_script(video_id: int, script: Script, session: Session = Depends(get_session)):
    """Hand edit on the web: saved as a new revision, no AI call."""
    video = session.get(Video, video_id)
    if not video:
        raise HTTPException(404, "Không tìm thấy video")
    if video.status != "script_ready":
        raise HTTPException(409, "Chỉ sửa tay được khi kịch bản đang chờ duyệt")
    rev = video.current_revision + 1
    session.add(VideoRevision(video_id=video_id, revision=rev, script=script.model_dump(),
                              instruction="(sửa tay trên web)", source="web"))
    video.current_revision = rev
    video.title, video.caption, video.hashtags = script.title, script.caption, script.hashtags
    video.updated_at = utcnow()
    session.add(video)
    notify(session, "script_ready", format_script(video, script, rev), video_id=video_id, revision=rev)
    session.commit()
    return {"ok": True, "revision": rev}


# ---------- Notifications ----------
@router.get("/notifications")
def list_notifications(unread: bool = False, limit: int = 50, session: Session = Depends(get_session)):
    q = select(Notification)
    if unread:
        q = q.where(Notification.read_at.is_(None))
    items = session.exec(q.order_by(Notification.created_at.desc()).limit(limit)).all()
    unread_count = session.exec(select(func.count()).select_from(Notification)
                                .where(Notification.read_at.is_(None))).one()
    return {"items": items, "unread": unread_count}


class ReadRequest(BaseModel):
    ids: Optional[list[int]] = None   # None = mark all as read


@router.post("/notifications/read")
def mark_read(req: ReadRequest, session: Session = Depends(get_session)):
    q = select(Notification).where(Notification.read_at.is_(None))
    if req.ids:
        q = q.where(Notification.id.in_(req.ids))
    now = utcnow()
    n = 0
    for item in session.exec(q):
        item.read_at = now
        session.add(item)
        n += 1
    session.commit()
    return {"ok": True, "marked": n}


def _format(value: str) -> str:
    if value not in formats.FORMATS:
        raise HTTPException(400, f"Định dạng không hợp lệ: {value}")
    return value


def _targets(value: Optional[list[str]]) -> Optional[list[str]]:
    if value is not None and any(p not in formats.PLATFORMS for p in value):
        raise HTTPException(400, "Nền tảng không hợp lệ")
    return value


@router.get("/formats")
def list_formats():
    return {"formats": formats.public(), "platforms": formats.PLATFORMS}


class NewVideoRequest(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    idea: Optional[str] = None
    write_now: bool = True
    format: str = formats.DEFAULT
    target_sec: Optional[int] = None
    targets: Optional[list[str]] = None


@router.post("/videos", status_code=201)
def create_video(req: NewVideoRequest, session: Session = Depends(get_session)):
    """A video from your own idea, without a trend."""
    ch = default_channel(session)
    v = Video(channel_id=ch.id, trend_source="manual", trend_item_id=f"manual:{utcnow().timestamp()}",
              trend_title=req.title.strip(), idea=(req.idea or "").strip() or None,
              format=_format(req.format), target_sec=req.target_sec, targets=_targets(req.targets))
    session.add(v)
    session.commit()
    session.refresh(v)
    if req.write_now:
        apply_action(session, v.id, "make", source="web")
        session.refresh(v)
    return v


class ImportRequest(BaseModel):
    text: str = Field(min_length=1, max_length=400_000)
    title: str = Field(default="", max_length=110)
    format: str = formats.DEFAULT
    targets: Optional[list[str]] = None


def _parse_import(req: ImportRequest) -> Script:
    try:
        return script_import.parse(req.text, req.title.strip())
    except ValueError as e:
        raise HTTPException(400, str(e).splitlines()[0][:300])


@router.post("/scripts/preview")
def preview_import(req: ImportRequest, session: Session = Depends(get_session)):
    """What the app understood from a pasted script, before anything is created."""
    s = _parse_import(req)
    words = sum(len(x.narration.split()) for x in s.scenes)
    per_sec = formats.words_for(1000, cfg.get(session, "tts.provider"), float(cfg.get(session, "tts.speed") or 1)) / 1000
    return {"title": s.title, "words": words, "seconds": round(words / per_sec),
            "scenes": [{"n": x.n, "narration": x.narration, "has_visual": x.visual_prompt != "-"} for x in s.scenes]}


@router.post("/videos/import", status_code=201)
def import_video(req: ImportRequest, session: Session = Depends(get_session)):
    """A video from a finished script: the words stay as they are, the AI only directs the pictures."""
    s = _parse_import(req)
    v = Video(channel_id=default_channel(session).id, trend_source="import", trend_item_id=f"import:{utcnow().timestamp()}",
              trend_title=s.title, title=s.title, caption=s.caption, hashtags=s.hashtags, format=_format(req.format),
              targets=_targets(req.targets), current_revision=1)
    session.add(v)
    session.flush()
    session.add(VideoRevision(video_id=v.id, revision=1, script=s.model_dump(), source="import"))
    session.commit()
    apply_action(session, v.id, "make", source="web")
    session.refresh(v)
    return v


class MetaRequest(BaseModel):
    title: Optional[str] = None
    caption: Optional[str] = None
    hashtags: Optional[list[str]] = None
    format: Optional[str] = None
    target_sec: Optional[int] = None
    targets: Optional[list[str]] = None
    scheduled_at: Optional[datetime] = None


@router.patch("/videos/{video_id}")
def edit_meta(video_id: int, req: MetaRequest, session: Session = Depends(get_session)):
    """Change title / caption / hashtags without rebuilding the video."""
    video = session.get(Video, video_id)
    if not video:
        raise HTTPException(404, "Không tìm thấy video")
    if req.title is not None:
        video.title = req.title.strip()
    if req.caption is not None:
        video.caption = req.caption.strip()
    if req.hashtags is not None:
        video.hashtags = [t if t.startswith("#") else f"#{t}" for t in (h.strip() for h in req.hashtags) if t]
    sent = req.model_fields_set
    if "format" in sent and req.format != video.format:
        if video.status not in ("suggested", "script_ready"):
            raise HTTPException(409, "Chỉ đổi định dạng được trước khi dựng video")
        video.format, video.target_sec, video.targets = _format(req.format or ""), None, None
    if "target_sec" in sent:
        video.target_sec = req.target_sec
    if "targets" in sent:
        if video.status in ("publishing", "published"):
            raise HTTPException(409, "Video đã hoặc đang được đăng")
        video.targets = _targets(req.targets)
    if "scheduled_at" in sent:
        if req.scheduled_at and req.scheduled_at.tzinfo is None:
            raise HTTPException(400, "Giờ đăng phải kèm múi giờ")
        video.scheduled_at = req.scheduled_at.astimezone(timezone.utc) if req.scheduled_at else None
    video.updated_at = utcnow()
    session.add(video)
    session.commit()
    session.refresh(video)
    return video


# ---------- Settings ----------
@router.get("/settings")
def get_settings(session: Session = Depends(get_session)):
    return cfg.public_view(session)


@router.put("/settings")
def put_settings(values: dict, session: Session = Depends(get_session)):
    try:
        changed = cfg.update(session, values)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"ok": True, "changed": changed, **cfg.public_view(session)}


@router.post("/settings/test/{group}")
def test_settings(group: str, session: Session = Depends(get_session)):
    try:
        return {"ok": True, "message": test_group(session, group)}
    except Exception as e:  # shown to the person as is
        return {"ok": False, "message": str(e)[:400]}


class VoicePreview(BaseModel):
    values: dict = {}
    text: Optional[str] = Field(default=None, max_length=300)


@router.post("/settings/voice/preview")
def preview_voice(req: VoicePreview, session: Session = Depends(get_session)):
    try:
        return Response(voice_sample(session, req.values, req.text), media_type="audio/wav")
    except Exception as e:  # shown to the person as is
        raise HTTPException(400, str(e)[:400])


# ---------- Channels ----------
@router.get("/accounts")
def list_accounts(session: Session = Depends(get_session)):
    rows = {a.platform: a for a in session.exec(select(Account)).all()}
    return [{"platform": p, "label": label, "connected": p in rows, "name": rows[p].name if p in rows else None,
             "connected_at": rows[p].connected_at if p in rows else None} for p, label in formats.PLATFORMS.items()]


@router.delete("/accounts/{platform}")
def disconnect(platform: str, session: Session = Depends(get_session)):
    acc = session.get(Account, platform)
    if acc:
        session.delete(acc)
        session.commit()
    return {"ok": True}


class FacebookToken(BaseModel):
    token: str = Field(min_length=20)
    page_id: Optional[str] = None


@router.post("/accounts/facebook")
def connect_facebook(req: FacebookToken, session: Session = Depends(get_session)):
    try:
        return oauth.facebook_connect(session, req.token, req.page_id)
    except oauth.OAuthError as e:
        raise HTTPException(400, str(e))


def _callback_url(request: Request, platform: str) -> str:
    return f"{str(request.base_url).rstrip('/')}/api/oauth/{platform}/callback"


def _oauth_error(msg: str) -> HTMLResponse:
    return HTMLResponse(f"<meta charset=utf-8><body style='font:18px sans-serif;margin:3rem'><h2>Chưa kết nối được</h2>"
                        f"<p>{html.escape(msg)}</p><p><a href='{CORS_ORIGINS[0]}/accounts'>Quay lại trang Kênh kết nối</a>", 400)


@router.get("/oauth/{platform}/start")
def oauth_start(platform: Literal["youtube", "tiktok"], request: Request, session: Session = Depends(get_session)):
    try:
        return RedirectResponse(oauth.start(session, platform, _callback_url(request, platform)))
    except oauth.OAuthError as e:
        return _oauth_error(str(e))


@router.get("/oauth/{platform}/callback")
def oauth_callback(platform: Literal["youtube", "tiktok"], request: Request, code: str = "", state: str = "",
                   error: str = "", session: Session = Depends(get_session)):
    if error or not code:
        return _oauth_error(f"Bạn đã từ chối hoặc nền tảng báo lỗi: {error or 'không có mã'}")
    try:
        oauth.finish(session, platform, code, state, _callback_url(request, platform))
    except oauth.OAuthError as e:
        return _oauth_error(str(e))
    return RedirectResponse(f"{CORS_ORIGINS[0]}/accounts?ok={platform}")


# ---------- Daily plans ----------
class PlanRequest(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    enabled: bool = False
    format: str = formats.DEFAULT
    target_sec: Optional[int] = None
    mode: Literal["trend", "theme", "series"] = "trend"
    theme: str = Field(default="", max_length=4000)
    per_day: int = Field(default=1, ge=1, le=autopilot.MAX_PER_DAY)
    start_time: str = Field(default="09:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    end_time: str = Field(default="21:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    targets: list[str] = Field(default_factory=list)
    auto_publish: bool = False


def _plan_view(session: Session, p: Autopilot) -> dict:
    counts = dict(session.exec(select(Video.status, func.count()).where(Video.autopilot_id == p.id)
                               .group_by(Video.status)).all())
    return {**p.model_dump(), "counts": counts, "next_slots": autopilot.upcoming(p, utcnow(), 6)}


def _fill_plan(p: Autopilot, req: PlanRequest) -> Autopilot:
    _format(req.format), _targets(req.targets)
    if req.mode != "trend" and len(req.theme.strip()) < 10:
        raise HTTPException(400, "Hãy mô tả chủ đề hoặc bối cảnh phim (ít nhất 10 ký tự)")
    if req.per_day > 1 and req.end_time <= req.start_time:
        raise HTTPException(400, "Giờ cuối phải sau giờ đầu")
    for k, v in req.model_dump().items():
        setattr(p, k, v)
    p.theme = p.theme.strip()
    return p


@router.get("/autopilots")
def list_plans(session: Session = Depends(get_session)):
    return [_plan_view(session, p) for p in session.exec(select(Autopilot).order_by(Autopilot.id)).all()]


@router.post("/autopilots", status_code=201)
def create_plan(req: PlanRequest, session: Session = Depends(get_session)):
    p = _fill_plan(Autopilot(name=req.name), req)
    session.add(p)
    session.commit()
    session.refresh(p)
    return _plan_view(session, p)


def _plan(session: Session, plan_id: int) -> Autopilot:
    p = session.get(Autopilot, plan_id)
    if not p:
        raise HTTPException(404, "Không tìm thấy lịch")
    return p


@router.put("/autopilots/{plan_id}")
def update_plan(plan_id: int, req: PlanRequest, session: Session = Depends(get_session)):
    p = _fill_plan(_plan(session, plan_id), req)
    session.add(p)
    session.commit()
    session.refresh(p)
    return _plan_view(session, p)


@router.delete("/autopilots/{plan_id}")
def delete_plan(plan_id: int, session: Session = Depends(get_session)):
    """Videos already made stay; only the schedule goes away."""
    session.delete(_plan(session, plan_id))
    session.commit()
    return {"ok": True}


@router.post("/autopilots/{plan_id}/run", status_code=201)
def run_plan_now(plan_id: int, session: Session = Depends(get_session)):
    """One extra video right now, always waiting for approval: a safe way to see what the plan makes."""
    p = _plan(session, plan_id)
    v = autopilot.create_video(session, p, None, f"{p.id}:thu:{utcnow():%Y%m%dT%H%M%S%f}")
    v.auto_publish = False
    session.add(v)
    session.commit()
    session.refresh(v)
    return v
