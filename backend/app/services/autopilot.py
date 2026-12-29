"""Daily plans: decide when the next videos are due, create them ahead of time, and hand them to the pipeline."""
from __future__ import annotations

import logging
import os
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlmodel import Session, func, select

from ..models import Autopilot, Video, utcnow
from . import formats
from .actions import enqueue
from .channels import default_channel

log = logging.getLogger("autopilot")
TZ = ZoneInfo(os.getenv("TZ_NAME", "Asia/Ho_Chi_Minh"))
MODES = {"trend": "Theo xu hướng", "theme": "Theo chủ đề", "series": "Phim nhiều tập"}
MAX_PER_DAY = 12


def local(dt: datetime) -> datetime:
    return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).astimezone(TZ)


def _hm(text: str) -> time:
    h, m = text.split(":")
    return time(int(h), int(m))


def slots_on(plan: Autopilot, day) -> list[datetime]:
    """`per_day` moments spread evenly from start_time to end_time (local time)."""
    a = datetime.combine(day, _hm(plan.start_time), TZ)
    b = datetime.combine(day, _hm(plan.end_time), TZ)
    if plan.per_day <= 1 or b <= a:
        return [a + timedelta(minutes=5 * i) for i in range(plan.per_day)]
    step = (b - a) / (plan.per_day - 1)
    return [(a + step * i).replace(second=0, microsecond=0) for i in range(plan.per_day)]


def lead(plan: Autopilot) -> timedelta:
    """Start early enough that writing and rendering finish before the publishing time."""
    return timedelta(hours=5 if formats.get(plan.format).long else 2)


def upcoming(plan: Autopilot, now: datetime, count: int = 6) -> list[datetime]:
    today = local(now).date()
    days = (s for d in range(0, 8) for s in slots_on(plan, today + timedelta(days=d)))
    return [s for s in days if s > now][:count]


def backlog(session: Session, plan: Autopilot) -> int:
    return session.exec(select(func.count()).select_from(Video)
                        .where(Video.autopilot_id == plan.id, Video.status.in_(["review", "failed"]))).one()


def create_video(session: Session, plan: Autopilot, slot: datetime | None, key: str) -> Video:
    ch = default_channel(session)
    video = None
    if plan.mode == "trend":  # take the best topic the AI already picked and nobody has used
        video = session.exec(select(Video).where(Video.status == "suggested", Video.autopilot_id.is_(None),
                                                 Video.trend_source.not_in(["manual", "import"]))
                             .order_by(Video.score.desc(), Video.id.desc()).limit(1)).first()
    if video is None:
        video = Video(channel_id=ch.id, trend_source="autopilot", trend_item_id=key, trend_title=plan.name)
    if plan.mode == "series":
        last = session.exec(select(func.max(Video.episode)).where(Video.autopilot_id == plan.id,
                                                                  Video.status != "rejected")).one()
        video.episode = (last or 0) + 1
        video.trend_title = f"{plan.name} - Tập {video.episode}"
        video.idea = "Viết tập tiếp theo của phim."
    elif video.trend_source == "autopilot":
        video.idea = (f"Tự nghĩ một ý tưởng mới, cụ thể, thuộc chủ đề: {plan.theme}" if plan.theme else
                      "Tự nghĩ một ý tưởng mới, cụ thể, hợp với kênh.")
    elif plan.theme:
        video.idea = f"{video.idea or ''}\nLưu ý chung: {plan.theme}".strip()
    video.autopilot_id, video.slot_key, video.scheduled_at = (
        plan.id, key, slot.astimezone(timezone.utc) if slot else None)
    video.format, video.target_sec, video.targets = plan.format, plan.target_sec, list(plan.targets or [])
    video.auto_publish, video.updated_at = plan.auto_publish, utcnow()
    session.add(video)
    session.flush()
    enqueue(session, video, "script", source="auto")
    session.commit()
    return video


def tick(session: Session, now: datetime | None = None) -> int:
    """Called every half minute by the worker. Returns how many videos were created."""
    now = now or utcnow()
    made = 0
    for plan in session.exec(select(Autopilot).where(Autopilot.enabled == True)).all():  # noqa: E712
        note = None
        limit = max(4, plan.per_day * 2)
        if backlog(session, plan) >= limit:
            note = f"Tạm dừng: đang có {limit} video chờ bạn duyệt hoặc bị lỗi. Xử lý bớt rồi lịch tự chạy tiếp."
        else:
            for slot in upcoming(plan, now, plan.per_day * 2):
                if slot - lead(plan) > now:
                    break
                key = f"{plan.id}:{slot.astimezone(timezone.utc):%Y%m%dT%H%M}"
                if session.exec(select(Video.id).where(Video.slot_key == key)).first() is None:
                    v = create_video(session, plan, slot, key)
                    log.info("Lịch %s: tạo video #%s cho %s", plan.name, v.id, slot)
                    made += 1
        if plan.note != note:
            plan.note = note
            session.add(plan)
            session.commit()
    return made


def publish_due(session: Session, now: datetime | None = None) -> int:
    now = now or utcnow()
    due = [v for v in session.exec(select(Video).where(Video.status == "scheduled")).all()
           if v.scheduled_at is None or local(v.scheduled_at) <= now]
    for v in due:
        enqueue(session, v, "publish")
        session.add(v)
    session.commit()
    return len(due)
