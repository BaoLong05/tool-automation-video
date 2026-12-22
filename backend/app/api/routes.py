from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlmodel import Session, select

from trend_miner.collect import SOURCES

from ..config import CRAWL_LIMIT, CRAWL_SOURCES, REGION
from ..db import get_session
from ..models import Job, TrendSnapshot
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
