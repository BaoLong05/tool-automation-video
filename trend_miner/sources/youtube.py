"""YouTube trending videos via the official YouTube Data API v3 (chart=mostPopular).

Quota: each videos.list call costs 1 unit (default quota is 10,000 units/day).
"""
from __future__ import annotations

import re
from datetime import datetime

import requests

from ..models import Author, Metrics, TrendItem
from ..storage import now_local

API = "https://www.googleapis.com/youtube/v3"
_DUR = re.compile(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?")
_TAG_IN_TEXT = re.compile(r"#[\wÀ-ỹ]+")


def _duration(iso: str | None) -> int | None:
    if not iso:
        return None
    m = _DUR.fullmatch(iso)
    if not m:
        return None
    d, h, mi, s = (int(x) if x else 0 for x in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + s


def _int(v) -> int | None:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _categories(api_key: str, region: str, hl: str) -> dict[str, str]:
    r = requests.get(f"{API}/videoCategories", params={
        "part": "snippet", "regionCode": region, "hl": hl, "key": api_key}, timeout=20)
    r.raise_for_status()
    return {c["id"]: c["snippet"]["title"] for c in r.json().get("items", [])}


def fetch(api_key: str, region: str = "VN", limit: int = 50, category_id: str | None = None,
          hl: str = "vi") -> list[TrendItem]:
    if not api_key:
        raise ValueError("Thiếu YOUTUBE_API_KEY trong file .env")
    cats = _categories(api_key, region, hl)
    scraped_at = now_local()
    items: list[TrendItem] = []
    page_token = None
    while len(items) < limit:
        params = {
            "part": "snippet,statistics,contentDetails",
            "chart": "mostPopular",
            "regionCode": region,
            "hl": hl,
            "maxResults": min(50, limit - len(items)),
            "key": api_key,
        }
        if category_id:
            params["videoCategoryId"] = category_id
        if page_token:
            params["pageToken"] = page_token
        r = requests.get(f"{API}/videos", params=params, timeout=20)
        r.raise_for_status()
        data = r.json()
        for v in data.get("items", []):
            sn, st = v.get("snippet", {}), v.get("statistics", {})
            desc = sn.get("description") or ""
            tags = list(sn.get("tags") or []) + _TAG_IN_TEXT.findall(desc)
            items.append(TrendItem(
                source="youtube",
                item_id=v["id"],
                url=f"https://www.youtube.com/watch?v={v['id']}",
                title=sn.get("title", ""),
                description=desc,
                hashtags=tags[:30],
                category=cats.get(sn.get("categoryId", "")),
                language=sn.get("defaultAudioLanguage") or sn.get("defaultLanguage"),
                region=region,
                rank=len(items) + 1,
                author=Author(name=sn.get("channelTitle")),
                published_at=datetime.fromisoformat(sn["publishedAt"].replace("Z", "+00:00"))
                if sn.get("publishedAt") else None,
                duration_sec=_duration(v.get("contentDetails", {}).get("duration")),
                metrics=Metrics(unit="views", views=_int(st.get("viewCount")),
                                likes=_int(st.get("likeCount")),
                                comments=_int(st.get("commentCount"))),
                scraped_at=scraped_at,
            ))
        page_token = data.get("nextPageToken")
        if not page_token:
            break
    return items
