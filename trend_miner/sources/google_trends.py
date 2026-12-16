"""Google Trends "Trending now" search terms via the public RSS feed (no login, no browser needed)."""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from urllib.parse import quote

import requests

from ..models import Metrics, TrendItem
from ..storage import now_local

RSS = "https://trends.google.com/trending/rss?geo={geo}"
NS = {"ht": "https://trends.google.com/trending/rss"}
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"


def parse_traffic(text: str | None) -> int | None:
    """'200+' -> 200, '2K+' -> 2000, '1M+' -> 1000000, '10.000+' -> 10000."""
    if not text:
        return None
    t = text.strip().rstrip("+").replace(",", "").upper()
    mult = 1
    if t.endswith("K"):
        mult, t = 1_000, t[:-1]
    elif t.endswith("M"):
        mult, t = 1_000_000, t[:-1]
    t = re.sub(r"[.\s](?=\d{3}\b)", "", t)  # 10.000 -> 10000
    try:
        return int(float(t) * mult)
    except ValueError:
        return None


def parse_rss(xml_text: str, geo: str) -> list[TrendItem]:
    root = ET.fromstring(xml_text)
    scraped_at = now_local()
    items: list[TrendItem] = []
    for i, it in enumerate(root.iter("item"), start=1):
        title = (it.findtext("title") or "").strip()
        if not title:
            continue
        news = it.findall("ht:news_item", NS)
        news_titles = [n.findtext("ht:news_item_title", default="", namespaces=NS).strip() for n in news]
        news_urls = [n.findtext("ht:news_item_url", default="", namespaces=NS).strip() for n in news]
        pub = it.findtext("pubDate")
        items.append(TrendItem(
            source="google_trends",
            item_id=f"{geo}:{title.lower()}",
            url=f"https://trends.google.com/trends/explore?geo={geo}&q={quote(title)}",
            title=title,
            description=" | ".join(t for t in news_titles if t) or None,
            region=geo,
            rank=i,
            published_at=parsedate_to_datetime(pub) if pub else None,
            metrics=Metrics(unit="searches",
                            views=parse_traffic(it.findtext("ht:approx_traffic", namespaces=NS))),
            related_urls=[u for u in news_urls if u],
            scraped_at=scraped_at,
        ))
    return items


def fetch(geo: str = "VN") -> list[TrendItem]:
    r = requests.get(RSS.format(geo=geo), headers={"User-Agent": UA}, timeout=20)
    r.raise_for_status()
    return parse_rss(r.text, geo)
