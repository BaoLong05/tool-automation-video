"""Database tables.

TrendSnapshot: one row per item per crawl. Keeping every snapshot lets us measure how fast
views/searches grow between crawls (velocity).
Job: background work done by the worker (crawl now; render video, publish later).
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import JSON, Column, DateTime, Index
from sqlmodel import Field, SQLModel


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _ts(index: bool = False, nullable: bool = True) -> Column:
    return Column(DateTime(timezone=True), index=index, nullable=nullable)


class TrendSnapshot(SQLModel, table=True):
    __tablename__ = "trend_snapshots"
    __table_args__ = (Index("ix_trend_item_time", "source", "item_id", "scraped_at"),)

    id: Optional[int] = Field(default=None, primary_key=True)
    source: str = Field(index=True)
    item_id: str
    title: str
    url: str
    region: Optional[str] = Field(default=None, index=True)
    category: Optional[str] = None
    rank: Optional[int] = None
    views: Optional[int] = None
    metric_unit: str = "views"
    hashtags: list[str] = Field(default_factory=list, sa_column=Column(JSON))
    data: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))  # full TrendItem
    published_at: Optional[datetime] = Field(default=None, sa_column=_ts())
    scraped_at: datetime = Field(sa_column=_ts(index=True, nullable=False))
    job_id: Optional[int] = Field(default=None, foreign_key="jobs.id")


class Job(SQLModel, table=True):
    __tablename__ = "jobs"

    id: Optional[int] = Field(default=None, primary_key=True)
    type: str = Field(index=True)            # "crawl"
    status: str = Field(default="queued", index=True)  # queued | running | done | failed
    payload: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    result: Optional[dict[str, Any]] = Field(default=None, sa_column=Column(JSON))
    error: Optional[str] = None
    created_at: datetime = Field(default_factory=utcnow, sa_column=_ts(index=True, nullable=False))
    started_at: Optional[datetime] = Field(default=None, sa_column=_ts())
    finished_at: Optional[datetime] = Field(default=None, sa_column=_ts())


# ---------- Phase 1: topics, scripts, notifications ----------

class Channel(SQLModel, table=True):
    """A channel we produce videos for. Phase 1 uses one channel; channel_id exists so more can be added."""
    __tablename__ = "channels"

    id: Optional[int] = Field(default=None, primary_key=True)
    name: str
    niche: str = ""                      # what the channel is about; goes into the prompts
    style: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    platforms: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    created_at: datetime = Field(default_factory=utcnow, sa_column=_ts(nullable=False))


class Video(SQLModel, table=True):
    """One video from suggestion to publishing. See VIDEO_STATUSES in services/actions.py."""
    __tablename__ = "videos"
    __table_args__ = (Index("ix_video_trend", "trend_source", "trend_item_id"),)

    id: Optional[int] = Field(default=None, primary_key=True)
    channel_id: Optional[int] = Field(default=None, foreign_key="channels.id", index=True)
    trend_source: str
    trend_item_id: str
    trend_title: str = ""
    idea: Optional[str] = None           # the funny angle suggested for this trend
    score: Optional[float] = None
    status: str = Field(default="suggested", index=True)
    current_revision: int = 0
    title: Optional[str] = None
    caption: Optional[str] = None
    hashtags: list[str] = Field(default_factory=list, sa_column=Column(JSON))
    output_path: Optional[str] = None
    preview_path: Optional[str] = None
    duration_sec: Optional[float] = None
    scheduled_at: Optional[datetime] = Field(default=None, sa_column=_ts())
    published: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    error: Optional[str] = None
    failed_job_id: Optional[int] = Field(default=None, foreign_key="jobs.id")
    created_at: datetime = Field(default_factory=utcnow, sa_column=_ts(index=True, nullable=False))
    updated_at: datetime = Field(default_factory=utcnow, sa_column=_ts(nullable=False))


class VideoRevision(SQLModel, table=True):
    __tablename__ = "video_revisions"
    __table_args__ = (Index("ix_revision_video", "video_id", "revision", unique=True),)

    id: Optional[int] = Field(default=None, primary_key=True)
    video_id: int = Field(foreign_key="videos.id")
    revision: int
    script: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    instruction: Optional[str] = None    # what the person asked to change (None for the first draft)
    source: str = "auto"                 # auto | web | telegram
    created_at: datetime = Field(default_factory=utcnow, sa_column=_ts(nullable=False))


class Notification(SQLModel, table=True):
    """Shown in the web app and sent to Telegram by the bot process (the only one that talks to Telegram)."""
    __tablename__ = "notifications"

    id: Optional[int] = Field(default=None, primary_key=True)
    kind: str = Field(index=True)        # topic_suggested | script_ready | video_ready | published | job_failed | info
    video_id: Optional[int] = Field(default=None, foreign_key="videos.id", index=True)
    job_id: Optional[int] = Field(default=None, foreign_key="jobs.id")
    revision: Optional[int] = None
    text: str
    read_at: Optional[datetime] = Field(default=None, sa_column=_ts())
    telegram_status: str = Field(default="pending", index=True)  # pending | sent | skipped | failed
    telegram_message_id: Optional[int] = Field(default=None, index=True)
    created_at: datetime = Field(default_factory=utcnow, sa_column=_ts(index=True, nullable=False))


class Setting(SQLModel, table=True):
    __tablename__ = "settings"

    key: str = Field(primary_key=True)
    value: Any = Field(default=None, sa_column=Column(JSON))
