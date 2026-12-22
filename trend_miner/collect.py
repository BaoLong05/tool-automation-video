"""One entry point to collect TrendItems from a source, shared by the CLI and the backend."""
from __future__ import annotations

import os

from .models import TrendItem

SOURCES = ["youtube", "google_trends", "tiktok"]


def collect(source: str, region: str = "VN", limit: int = 50) -> list[TrendItem]:
    if source == "youtube":
        from .sources import youtube
        return youtube.fetch(os.getenv("YOUTUBE_API_KEY", ""), region=region, limit=limit)
    if source == "google_trends":
        from .sources import google_trends
        return google_trends.fetch(geo=region)
    if source == "tiktok":
        from .sources import tiktok_cc
        return tiktok_cc.fetch(region=region,
                               provider=os.getenv("LLM_PROVIDER", "openai/gpt-4o-mini"),
                               api_token=os.getenv("LLM_API_TOKEN", ""),
                               url=os.getenv("TIKTOK_CC_URL") or None)
    raise ValueError(f"Nguồn không hỗ trợ: {source} (chọn trong {SOURCES})")
