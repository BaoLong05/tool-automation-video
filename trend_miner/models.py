"""Data model for one trending item (video, hashtag or search term), shared by every source."""
from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator

Source = Literal["youtube", "tiktok", "facebook", "google_trends"]


class Author(BaseModel):
    name: Optional[str] = None
    followers: Optional[int] = None


class Metrics(BaseModel):
    # What `views` counts: video views, search volume (Google Trends) or hashtag views (TikTok).
    unit: Literal["views", "searches", "hashtag_views"] = "views"
    views: Optional[int] = None
    likes: Optional[int] = None
    comments: Optional[int] = None
    shares: Optional[int] = None
    posts: Optional[int] = None  # number of posts using a hashtag (TikTok)


class TrendItem(BaseModel):
    source: Source
    item_id: str
    url: str
    title: str
    description: Optional[str] = None
    hashtags: list[str] = Field(default_factory=list)
    category: Optional[str] = None
    language: Optional[str] = None
    region: Optional[str] = None
    rank: Optional[int] = None
    author: Optional[Author] = None
    published_at: Optional[datetime] = None
    duration_sec: Optional[int] = None
    metrics: Metrics = Field(default_factory=Metrics)
    sound: Optional[str] = None
    transcript: Optional[str] = None
    related_urls: list[str] = Field(default_factory=list)
    scraped_at: datetime

    @field_validator("description")
    @classmethod
    def _truncate(cls, v: Optional[str]) -> Optional[str]:
        return v[:500] if v else v

    @field_validator("hashtags")
    @classmethod
    def _normalize_tags(cls, v: list[str]) -> list[str]:
        seen, out = set(), []
        for t in v:
            t = t.strip()
            if not t:
                continue
            t = t if t.startswith("#") else f"#{t}"
            key = t.lower()
            if key not in seen:
                seen.add(key)
                out.append(t)
        return out
