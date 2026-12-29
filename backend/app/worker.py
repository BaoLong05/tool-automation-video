"""Background worker: runs queued jobs and schedules periodic crawls.

Three lanes run side by side, each one job at a time:
  - gpu:   produce (voice, images, render) - only one heavy job at a time
  - publish: uploads, which can take minutes for long videos
  - light: crawl, suggest_topics, script - so a script edit never waits behind a long render

Run from the project root in its own terminal:

    python -m backend.app.worker
"""
from __future__ import annotations

import logging
import sys
import threading
import time
import traceback
from datetime import timedelta, timezone

from apscheduler.schedulers.background import BackgroundScheduler
from sqlmodel import Session, or_, select

from .config import (AUTO_SUGGEST_AFTER_CRAWL, CRAWL_INTERVAL_HOURS, CRAWL_LIMIT, CRAWL_SOURCES,
                     REGION, SUGGEST_TOPICS_N, WORKER_POLL_SECONDS)
from .db import engine, init_db
from .models import Job, Video, utcnow
from .services.crawl import run_crawl
from .services.llm import LLMLimitError
from .services import settings as cfg
from .services.notify import notify
from .services.actions import enqueue
from .services.publish import run_publish_job
from .services.production import run_produce_job
from .services import autopilot
from .services.scripts import run_script_job
from .services.topics import suggest_topics

log = logging.getLogger("worker")
LANE_TYPES = {"gpu": ["produce"], "publish": ["publish"]}  # everything else runs in "light"
LANES = ["light", "gpu", "publish"]
LIMIT_WAIT = timedelta(minutes=30)     # Claude plan used up: try again this often...
LIMIT_GIVE_UP = timedelta(hours=24)    # ...for this long, then report the job as failed


def _enqueue_once(job_type: str, payload: dict) -> Job | None:
    with Session(engine) as s:
        busy = s.exec(select(Job).where(Job.type == job_type,
                                        Job.status.in_(["queued", "running"]))).first()
        if busy:
            log.info("Bỏ qua %s: job #%s đang chờ/chạy", job_type, busy.id)
            return None
        job = Job(type=job_type, payload=payload)
        s.add(job)
        s.commit()
        s.refresh(job)
        return job


def enqueue_scheduled_crawl() -> None:
    if _enqueue_once("crawl", {"sources": CRAWL_SOURCES, "region": REGION,
                               "limit": CRAWL_LIMIT, "scheduled": True}):
        log.info("Đã xếp lịch crawl: %s", CRAWL_SOURCES)


def suggest_due(s: Session) -> bool:
    """Suggesting topics costs AI tokens, so it runs at most once per `content.suggest_every_hours`."""
    hours = float(cfg.get(s, "content.suggest_every_hours") or 0)
    if not AUTO_SUGGEST_AFTER_CRAWL or hours <= 0:
        return False
    last = s.exec(select(Job).where(Job.type == "suggest_topics").order_by(Job.created_at.desc())).first()
    if last is None:
        return True
    t = last.created_at if last.created_at.tzinfo else last.created_at.replace(tzinfo=timezone.utc)
    return utcnow() - t >= timedelta(hours=hours) - timedelta(minutes=10)


def requeue_interrupted() -> int:
    """Jobs left 'running' by a worker that was closed would otherwise stay stuck forever."""
    with Session(engine) as s:
        jobs = s.exec(select(Job).where(Job.status == "running")).all()
        for j in jobs:
            if j.type == "publish":  # it may already be online: never upload twice on our own
                _record_failure(s, j, "Bị ngắt khi đang đăng. Kiểm tra kênh xem video đã lên chưa, rồi mới bấm Thử lại.")
                j.finished_at = utcnow()
            else:
                j.status, j.started_at = "queued", None
            s.add(j)
        s.commit()
        return len(jobs)


def claim_next_job(lane: str) -> int | None:
    with Session(engine) as s:
        q = select(Job).where(Job.status == "queued")
        special = [t for types in LANE_TYPES.values() for t in types]
        q = q.where(Job.type.in_(LANE_TYPES[lane]) if lane in LANE_TYPES else Job.type.not_in(special))
        q = q.where(or_(Job.run_after.is_(None), Job.run_after <= utcnow()))
        job = s.exec(q.order_by(Job.created_at).limit(1).with_for_update(skip_locked=True)).first()
        if not job:
            return None
        job.status, job.started_at = "running", utcnow()
        s.add(job)
        s.commit()
        return job.id


def _execute(s: Session, job: Job) -> None:
    p = job.payload or {}
    if job.type == "crawl":
        result = run_crawl(s, p.get("sources", CRAWL_SOURCES), p.get("region", REGION),
                           int(p.get("limit", CRAWL_LIMIT)), job_id=job.id)
        job.result = result
        failed = [k for k, v in result.items() if not v.get("ok")]
        job.status = "failed" if failed and len(failed) == len(result) else "done"
        if failed:
            job.error = "; ".join(f"{k}: {result[k]['error']}" for k in failed)
        if job.status == "done" and suggest_due(s):
            _enqueue_once("suggest_topics", {"n": SUGGEST_TOPICS_N})
    elif job.type == "suggest_topics":
        job.result = suggest_topics(s, int(p.get("n", SUGGEST_TOPICS_N)), include_seen=bool(p.get("manual")))
        job.status = "done"
        if p.get("manual") and not job.result.get("suggested"):
            notify(s, "info", "🤷 Chưa có chủ đề mới phù hợp (đã loại trend nhạy cảm và trend đã làm). "
                              "Thử /crawl để lấy trend mới.", job_id=job.id)
    elif job.type == "script":
        job.result = run_script_job(s, int(p["video_id"]), p.get("instruction"), p.get("source", "auto"))
        job.status = "done"
    elif job.type == "produce":
        job.result = run_produce_job(s, int(p["video_id"]), p.get("revision"))
        job.status = "done"
    elif job.type == "publish":
        job.result = run_publish_job(s, int(p["video_id"]))
        job.status = "done"
    else:
        raise ValueError(f"Loại job chưa hỗ trợ: {job.type}")


def _record_failure(s: Session, job: Job, err: str) -> None:
    job.status, job.error = "failed", err
    vid = (job.payload or {}).get("video_id")
    video = s.get(Video, vid) if vid else None
    if (video is not None and video.autopilot_id and job.type in ("script", "produce")
            and not (job.payload or {}).get("retried")):  # nobody is watching a daily plan: try once more by itself
        enqueue(s, video, job.type, **{**{k: v for k, v in job.payload.items() if k != "video_id"}, "retried": True})
        s.add(video)
    elif video is not None:
        video.status, video.error, video.failed_job_id = "failed", err, job.id
        video.updated_at = utcnow()
        s.add(video)
        notify(s, "job_failed", f"⚠️ Video #{video.id} lỗi ở bước \"{job.type}\":\n{err[:500]}",
               video_id=video.id, job_id=job.id)
    elif not (job.payload or {}).get("scheduled"):
        notify(s, "job_failed", f"⚠️ Job #{job.id} ({job.type}) lỗi:\n{err[:500]}", job_id=job.id)


def _wait_for_limit(s: Session, job: Job, err: str) -> bool:
    """Put the job back in the queue for later. False when it has already waited too long."""
    now = utcnow()
    since = (job.payload or {}).get("limit_since") or now.timestamp()
    if now.timestamp() - since >= LIMIT_GIVE_UP.total_seconds():
        return False
    others = s.exec(select(Job.id).where(Job.status == "queued", Job.run_after.is_not(None))).first()
    if others is None and "limit_since" not in (job.payload or {}):  # one message, not one per job or per try
        notify(s, "info", f"⏳ {err}\nTool tự thử lại mỗi {LIMIT_WAIT.seconds // 60} phút, bạn không cần làm gì.",
               job_id=job.id)
    job.payload = {**(job.payload or {}), "limit_since": since}
    job.status, job.started_at, job.error, job.run_after = "queued", None, err, now + LIMIT_WAIT
    s.add(job)
    s.commit()
    return True


def run_job(job_id: int) -> None:
    with Session(engine) as s:
        job = s.get(Job, job_id)
        log.info("Chạy job #%s (%s)", job.id, job.type)
        try:
            _execute(s, job)
            if job.run_after is not None and job.status == "done":
                job.error = None  # the "waiting for the limit" note
        except Exception as e:
            s.rollback()
            job = s.get(Job, job_id)
            if isinstance(e, LLMLimitError) and _wait_for_limit(s, job, str(e)):
                log.info("Job #%s chờ hạn mức: %s", job_id, e)
                return
            _record_failure(s, job, f"{type(e).__name__}: {e}")
            log.error(traceback.format_exc())
        job.finished_at = utcnow()
        s.add(job)
        s.commit()
        log.info("Job #%s -> %s", job.id, job.status)


def plan_tick() -> None:
    try:
        with Session(engine) as s:
            autopilot.tick(s)
            autopilot.publish_due(s)
    except Exception:
        log.error("Lịch tự động lỗi:\n%s", traceback.format_exc())


def lane_loop(lane: str, stop: threading.Event) -> None:
    while not stop.is_set():
        try:
            job_id = claim_next_job(lane)
        except Exception:
            log.error("Làn %s không lấy được job:\n%s", lane, traceback.format_exc())
            job_id = None
        if job_id is None:
            stop.wait(WORKER_POLL_SECONDS)
        else:
            run_job(job_id)


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    init_db()
    if n := requeue_interrupted():
        log.info("Chạy lại %s job bị ngắt giữa chừng lần trước", n)
    sched = BackgroundScheduler()
    sched.add_job(plan_tick, "interval", seconds=30, next_run_time=utcnow(), max_instances=1, coalesce=True)
    if CRAWL_INTERVAL_HOURS > 0:
        sched.add_job(enqueue_scheduled_crawl, "interval", hours=CRAWL_INTERVAL_HOURS,
                      next_run_time=utcnow())
        log.info("Crawl định kỳ mỗi %s giờ: %s", CRAWL_INTERVAL_HOURS, CRAWL_SOURCES)
    sched.start()
    stop = threading.Event()
    threads = [threading.Thread(target=lane_loop, args=(lane, stop), name=f"lane-{lane}", daemon=True)
               for lane in LANES]
    for t in threads:
        t.start()
    log.info("Worker đang chạy (làn: %s). Ctrl+C để dừng.", ", ".join(LANES))
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        log.info("Dừng worker.")
    finally:
        stop.set()
        sched.shutdown(wait=False)


if __name__ == "__main__":
    main()
