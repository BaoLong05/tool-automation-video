"""Write notifications. The web app reads them; the Telegram bot sends the pending ones."""
from __future__ import annotations

from sqlmodel import Session

from ..models import Notification, Setting

KINDS = ["topic_suggested", "script_ready", "video_ready", "published", "job_failed", "info"]


def telegram_enabled(session: Session, kind: str) -> bool:
    s = session.get(Setting, "telegram_kinds")
    return kind in s.value if s and isinstance(s.value, list) else True


def notify(session: Session, kind: str, text: str, video_id: int | None = None,
           revision: int | None = None, job_id: int | None = None) -> Notification:
    n = Notification(kind=kind, text=text, video_id=video_id, revision=revision, job_id=job_id,
                     telegram_status="pending" if telegram_enabled(session, kind) else "skipped")
    session.add(n)
    return n
