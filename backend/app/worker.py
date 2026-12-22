"""Background worker: runs queued jobs and schedules periodic crawls.

Run from the project root in its own terminal:

    python -m backend.app.worker
"""
from __future__ import annotations

import logging
import sys
import time
import traceback

from apscheduler.schedulers.background import BackgroundScheduler
from sqlmodel import Session, select

from .config import (CRAWL_INTERVAL_HOURS, CRAWL_LIMIT, CRAWL_SOURCES, REGION,
                     WORKER_POLL_SECONDS)
from .db import engine, init_db
from .models import Job, utcnow
from .services.crawl import run_crawl

log = logging.getLogger("worker")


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


def claim_next_job() -> int | None:
    with Session(engine) as s:
        job = s.exec(select(Job).where(Job.status == "queued").order_by(Job.created_at)
                     .limit(1).with_for_update(skip_locked=True)).first()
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
    else:
        raise ValueError(f"Loại job chưa hỗ trợ: {job.type}")


def run_job(job_id: int) -> None:
    with Session(engine) as s:
        job = s.get(Job, job_id)
        log.info("Chạy job #%s (%s)", job.id, job.type)
        try:
            _execute(s, job)
        except Exception as e:
            s.rollback()
            job = s.get(Job, job_id)
            job.status, job.error = "failed", f"{type(e).__name__}: {e}"
            log.error(traceback.format_exc())
        job.finished_at = utcnow()
        s.add(job)
        s.commit()
        log.info("Job #%s -> %s", job.id, job.status)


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
    log.info("Worker đang chạy. Ctrl+C để dừng.")
    try:
        while True:
            job_id = claim_next_job()
            if job_id is None:
                time.sleep(WORKER_POLL_SECONDS)
            else:
                run_job(job_id)
    except KeyboardInterrupt:
        log.info("Dừng worker.")
    finally:
        if sched:
            sched.shutdown(wait=False)


if __name__ == "__main__":
    main()
