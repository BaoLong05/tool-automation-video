from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlmodel import Session, select

from trend_miner.collect import SOURCES

from ..config import CRAWL_LIMIT, CRAWL_SOURCES, REGION, SUGGEST_TOPICS_N
from ..db import get_session
from ..models import Job, Notification, TrendSnapshot, Video, VideoRevision, utcnow
from ..services.actions import ActionError, apply_action
from ..services.notify import notify
from ..services import settings as cfg
from ..services.diagnostics import test_group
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


class NewVideoRequest(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    idea: Optional[str] = None
    write_now: bool = True


@router.post("/videos", status_code=201)
def create_video(req: NewVideoRequest, session: Session = Depends(get_session)):
    """A video from your own idea, without a trend."""
    ch = default_channel(session)
    v = Video(channel_id=ch.id, trend_source="manual", trend_item_id=f"manual:{utcnow().timestamp()}",
              trend_title=req.title.strip(), idea=(req.idea or "").strip() or None)
    session.add(v)
    session.commit()
    session.refresh(v)
    if req.write_now:
        apply_action(session, v.id, "make", source="web")
        session.refresh(v)
    return v


class MetaRequest(BaseModel):
    title: Optional[str] = None
    caption: Optional[str] = None
    hashtags: Optional[list[str]] = None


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
