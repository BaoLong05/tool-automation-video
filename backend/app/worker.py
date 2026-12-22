"""Background worker: runs queued jobs and schedules periodic crawls.

Two lanes run side by side, each one job at a time:
  - gpu:   produce (voice, images, render) - only one heavy job at a time
  - light: crawl, suggest_topics, script, publish - so a script edit never waits behind a long render

Run from the project root in its own terminal:

    python -m backend.app.worker
"""
from __future__ import annotations

import logging
import sys
import threading
import time
import traceback

from apscheduler.schedulers.background import BackgroundScheduler
from sqlmodel import Session, select

from .config import (AUTO_SUGGEST_AFTER_CRAWL, CRAWL_INTERVAL_HOURS, CRAWL_LIMIT, CRAWL_SOURCES,
                     REGION, SUGGEST_TOPICS_N, WORKER_POLL_SECONDS)
from .db import engine, init_db
from .models import Job, Video, utcnow
from .services.crawl import run_crawl
from .services.notify import notify
from .services.production import run_produce_job
from .services.scripts import run_script_job
from .services.topics import suggest_topics

log = logging.getLogger("worker")
GPU_TYPES = ["produce"]
LANES = ["light", "gpu"]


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


def claim_next_job(lane: str) -> int | None:
    with Session(engine) as s:
        q = select(Job).where(Job.status == "queued")
        q = q.where(Job.type.in_(GPU_TYPES) if lane == "gpu" else Job.type.not_in(GPU_TYPES))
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
        if job.status == "done" and AUTO_SUGGEST_AFTER_CRAWL:
            _enqueue_once("suggest_topics", {"n": SUGGEST_TOPICS_N})
    elif job.type == "suggest_topics":
        job.result = suggest_topics(s, int(p.get("n", SUGGEST_TOPICS_N)))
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
    else:
        raise ValueError(f"Loại job chưa hỗ trợ: {job.type}")


def _record_failure(s: Session, job: Job, err: str) -> None:
    job.status, job.error = "failed", err
    vid = (job.payload or {}).get("video_id")
    video = s.get(Video, vid) if vid else None
    if video is not None:
        video.status, video.error, video.failed_job_id = "failed", err, job.id
        video.updated_at = utcnow()
        s.add(video)
        notify(s, "job_failed", f"⚠️ Video #{video.id} lỗi ở bước \"{job.type}\":\n{err[:500]}",
               video_id=video.id, job_id=job.id)
    elif not (job.payload or {}).get("scheduled"):
        notify(s, "job_failed", f"⚠️ Job #{job.id} ({job.type}) lỗi:\n{err[:500]}", job_id=job.id)


def run_job(job_id: int) -> None:
    with Session(engine) as s:
        job = s.get(Job, job_id)
        log.info("Chạy job #%s (%s)", job.id, job.type)
        try:
            _execute(s, job)
        except Exception as e:
            s.rollback()
            job = s.get(Job, job_id)
            _record_failure(s, job, f"{type(e).__name__}: {e}")
            log.error(traceback.format_exc())
        job.finished_at = utcnow()
        s.add(job)
        s.commit()
        log.info("Job #%s -> %s", job.id, job.status)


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
    sched = None
    if CRAWL_INTERVAL_HOURS > 0:
        sched = BackgroundScheduler()
        sched.add_job(enqueue_scheduled_crawl, "interval", hours=CRAWL_INTERVAL_HOURS,
                      next_run_time=utcnow())
        sched.start()
        log.info("Crawl định kỳ mỗi %s giờ: %s", CRAWL_INTERVAL_HOURS, CRAWL_SOURCES)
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
        if sched:
            sched.shutdown(wait=False)


if __name__ == "__main__":
    main()
