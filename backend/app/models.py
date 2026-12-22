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
