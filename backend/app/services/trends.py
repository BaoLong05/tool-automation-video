"""Latest trends with growth speed (velocity) computed from the two most recent snapshots."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone

from sqlmodel import Session, select

from ..models import TrendSnapshot


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def latest_trends(session: Session, source: str | None = None, region: str | None = None,
                  hours: int = 48, limit: int = 100) -> list[dict]:
    since = datetime.now(timezone.utc) - timedelta(hours=hours)
    q = select(TrendSnapshot).where(TrendSnapshot.scraped_at >= since)
    if source:
        q = q.where(TrendSnapshot.source == source)
    if region:
        q = q.where(TrendSnapshot.region == region)
    q = q.order_by(TrendSnapshot.scraped_at.desc())

    by_item: dict[tuple[str, str], list[TrendSnapshot]] = defaultdict(list)
    for s in session.exec(q):
        key = (s.source, s.item_id)
        if len(by_item[key]) < 2:
            by_item[key].append(s)

    # Only keep items present in each source's most recent crawl.
    newest_per_source: dict[str, datetime] = {}
    for (src, _), snaps in by_item.items():
        t = _aware(snaps[0].scraped_at)
        if src not in newest_per_source or t > newest_per_source[src]:
            newest_per_source[src] = t

    rows = []
    for (src, _), snaps in by_item.items():
        cur = snaps[0]
        if abs((_aware(cur.scraped_at) - newest_per_source[src]).total_seconds()) > 600:
            continue
        prev = snaps[1] if len(snaps) > 1 else None
        velocity = growth_pct = None
        if prev and cur.views is not None and prev.views is not None:
            hrs = (_aware(cur.scraped_at) - _aware(prev.scraped_at)).total_seconds() / 3600
            if hrs > 0:
                velocity = round((cur.views - prev.views) / hrs)
                if prev.views:
                    growth_pct = round((cur.views - prev.views) / prev.views * 100, 1)
        rows.append({
            "source": cur.source, "item_id": cur.item_id, "title": cur.title, "url": cur.url,
            "region": cur.region, "category": cur.category, "rank": cur.rank,
            "views": cur.views, "metric_unit": cur.metric_unit, "hashtags": cur.hashtags,
            "published_at": cur.published_at, "scraped_at": cur.scraped_at,
            "velocity_per_hour": velocity, "growth_pct": growth_pct,
            "snapshots": len(snaps),
            "description": (cur.data or {}).get("description"),
        })

    rows.sort(key=lambda r: (r["velocity_per_hour"] is None, -(r["velocity_per_hour"] or 0),
                             r["rank"] or 10**9))
    return rows[:limit]


def history(session: Session, source: str, item_id: str, limit: int = 50) -> list[dict]:
    q = (select(TrendSnapshot)
         .where(TrendSnapshot.source == source, TrendSnapshot.item_id == item_id)
         .order_by(TrendSnapshot.scraped_at.desc()).limit(limit))
    return [{"scraped_at": s.scraped_at, "views": s.views, "rank": s.rank}
            for s in reversed(list(session.exec(q)))]
