"""Pick trends worth a funny short video and create suggested videos for them."""
from __future__ import annotations

import json

from pydantic import BaseModel, Field
from sqlmodel import Session, select

from ..models import Setting, Video
from . import llm
from . import settings as cfg
from .channels import default_channel
from .notify import notify
from .trends import latest_trends


class Pick(BaseModel):
    key: str
    score: float = Field(ge=0, le=100)
    idea: str = ""


class Picks(BaseModel):
    picks: list[Pick] = Field(default_factory=list)


def _fmt_num(v) -> str:
    return f"{v:,}".replace(",", ".") if isinstance(v, int) else "?"


def format_topic(video: Video, row: dict) -> str:
    unit = {"views": "lượt xem", "searches": "lượt tìm", "hashtag_views": "lượt xem hashtag"}.get(
        row.get("metric_unit"), "")
    lines = [f"💡 Chủ đề gợi ý #{video.id}: {video.trend_title}",
             f"Nguồn: {row['source']} · {_fmt_num(row.get('views'))} {unit}"]
    if row.get("velocity_per_hour"):
        lines[-1] += f" · tăng {_fmt_num(row['velocity_per_hour'])}/giờ"
    lines += [f"Điểm: {round(video.score or 0)}/100", f"Góc hài: {video.idea}", "",
              "↩️ Reply tin này nếu muốn dặn thêm khi viết kịch bản."]
    return "\n".join(lines)


SEEN_KEY = "topics_seen"   # trends the AI already judged; not sent (and paid for) again
MAX_TRENDS = 30
MAX_DESC = 140


def suggest_topics(session: Session, n: int, hours: int = 24, include_seen: bool = True) -> dict:
    channel = default_channel(session)
    done = {(s, i) for s, i in session.exec(select(Video.trend_source, Video.trend_item_id))}
    rows = [r for r in latest_trends(session, hours=hours, limit=80)
            if (r["source"], r["item_id"]) not in done]
    memo = session.get(Setting, SEEN_KEY)
    seen = list(memo.value) if memo and isinstance(memo.value, list) else []
    if not include_seen:
        rows = [r for r in rows if f"{r['source']}|{r['item_id']}" not in set(seen)]
    if not rows:
        return {"candidates": 0, "suggested": 0}
    by_key = {f"{r['source']}|{r['item_id']}": r for r in rows[:MAX_TRENDS]}
    judged = list(by_key)
    trends = [{"key": k, "title": r["title"], "description": (r.get("description") or "")[:MAX_DESC],
               "category": r.get("category"), "views": r.get("views"), "unit": r.get("metric_unit"),
               "velocity_per_hour": r.get("velocity_per_hour")} for k, r in by_key.items()]
    picks = llm.ask_json(llm.prompt("suggest_topics", niche=channel.niche, n=n,
                                    trends=json.dumps(trends, ensure_ascii=False, default=str)), Picks,
                         cfg.topic_model(session))
    created = 0
    for p in sorted(picks.picks, key=lambda p: -p.score):
        row = by_key.get(p.key)
        if row is None or created >= n:
            continue
        v = Video(channel_id=channel.id, trend_source=row["source"], trend_item_id=row["item_id"],
                  trend_title=row["title"], idea=p.idea, score=p.score)
        session.add(v)
        session.flush()
        notify(session, "topic_suggested", format_topic(v, row), video_id=v.id)
        by_key.pop(p.key)
        created += 1
    memo = memo or Setting(key=SEEN_KEY)
    memo.value = (seen + [k for k in judged if k not in set(seen)])[-1000:]
    session.add(memo)
    session.commit()
    return {"candidates": len(trends), "suggested": created}
