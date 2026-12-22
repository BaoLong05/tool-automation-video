"""Run trend_miner for a list of sources and store the results (DB + JSONL backup)."""
from __future__ import annotations

from sqlmodel import Session

from trend_miner.collect import collect
from trend_miner.storage import write_jsonl

from ..config import RAW_DIR
from ..models import TrendSnapshot


def run_crawl(session: Session, sources: list[str], region: str, limit: int,
              job_id: int | None = None) -> dict:
    summary: dict[str, dict] = {}
    for src in sources:
        try:
            items = collect(src, region=region, limit=limit)
            write_jsonl(items, src, RAW_DIR)
            for it in items:
                session.add(TrendSnapshot(
                    source=it.source, item_id=it.item_id, title=it.title, url=it.url,
                    region=it.region, category=it.category, rank=it.rank,
                    views=it.metrics.views, metric_unit=it.metrics.unit,
                    hashtags=it.hashtags, data=it.model_dump(mode="json"),
                    published_at=it.published_at, scraped_at=it.scraped_at, job_id=job_id,
                ))
            session.commit()
            summary[src] = {"ok": True, "count": len(items)}
        except Exception as e:  # keep going with the other sources
            session.rollback()
            summary[src] = {"ok": False, "error": f"{type(e).__name__}: {e}"}
    return summary
