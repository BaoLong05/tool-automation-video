"""TikTok trending hashtags from the public TikTok Creative Center page, using Crawl4AI.

No login. The page is rendered in a headless browser, then an LLM turns the page text into
structured rows, so the scraper keeps working when TikTok changes its CSS class names.
Experimental: TikTok may change the page URL or show fewer rows to visitors who are not logged in.
"""
from __future__ import annotations

import asyncio
import json
import re

from ..models import Metrics, TrendItem
from ..storage import now_local

DEFAULT_URL = ("https://ads.tiktok.com/business/creativecenter/inspiration/popular/hashtag/pc/en"
               "?countryCode={region}&period=7")

ROW_SCHEMA = {
    "type": "object",
    "properties": {
        "rank": {"type": "integer"},
        "hashtag": {"type": "string", "description": "Hashtag text without the # sign"},
        "posts": {"type": "string", "description": "Number of posts as shown, e.g. '12K'"},
        "views": {"type": "string", "description": "Number of views as shown, e.g. '3.4M'"},
        "industry": {"type": "string"},
    },
    "required": ["hashtag"],
}

INSTRUCTION = (
    "This page lists trending TikTok hashtags. Extract every hashtag row in order. "
    "For each row return rank, hashtag (without #), posts, views and industry if shown. "
    "Ignore navigation, ads and footer text."
)

# Click "View more" a few times so more rows load, if the button exists.
LOAD_MORE_JS = """
for (let i = 0; i < 3; i++) {
  const btn = [...document.querySelectorAll('div,button,span')]
    .find(e => /^(view more|xem thêm)$/i.test((e.innerText || '').trim()));
  if (!btn) break;
  btn.click();
  await new Promise(r => setTimeout(r, 2000));
}
"""


def parse_count(text) -> int | None:
    if text is None:
        return None
    t = str(text).strip().replace(",", "").upper()
    m = re.match(r"([\d.]+)\s*([KMB]?)", t)
    if not m:
        return None
    mult = {"": 1, "K": 1_000, "M": 1_000_000, "B": 1_000_000_000}[m.group(2)]
    try:
        return int(float(m.group(1)) * mult)
    except ValueError:
        return None


async def _crawl(url: str, provider: str, api_token: str) -> list[dict]:
    from crawl4ai import AsyncWebCrawler, BrowserConfig, CacheMode, CrawlerRunConfig, LLMConfig
    from crawl4ai.extraction_strategy import LLMExtractionStrategy

    strategy = LLMExtractionStrategy(
        llm_config=LLMConfig(provider=provider, api_token=api_token),
        schema=ROW_SCHEMA,
        extraction_type="schema",
        instruction=INSTRUCTION,
        input_format="markdown",
        apply_chunking=False,
    )
    run = CrawlerRunConfig(
        extraction_strategy=strategy,
        cache_mode=CacheMode.BYPASS,
        js_code=LOAD_MORE_JS,
        delay_before_return_html=4,
        remove_overlay_elements=True,
        magic=True,
        page_timeout=60_000,
    )
    async with AsyncWebCrawler(config=BrowserConfig(headless=True, verbose=False)) as crawler:
        result = await crawler.arun(url=url, config=run)
    if not result.success:
        raise RuntimeError(f"Crawl thất bại: {result.error_message}")
    rows = json.loads(result.extracted_content or "[]")
    return [r for r in rows if isinstance(r, dict) and r.get("hashtag") and not r.get("error")]


def fetch(region: str = "VN", provider: str = "openai/gpt-4o-mini", api_token: str = "",
          url: str | None = None) -> list[TrendItem]:
    if not api_token:
        raise ValueError("Thiếu LLM_API_TOKEN trong file .env (cần để bóc dữ liệu TikTok)")
    page = (url or DEFAULT_URL).format(region=region)
    rows = asyncio.run(_crawl(page, provider, api_token))
    scraped_at = now_local()
    items, seen = [], set()
    for i, r in enumerate(rows, start=1):
        tag = str(r["hashtag"]).lstrip("#").strip()
        if not tag or tag.lower() in seen:
            continue
        seen.add(tag.lower())
        items.append(TrendItem(
            source="tiktok",
            item_id=f"{region}:#{tag.lower()}",
            url=f"https://www.tiktok.com/tag/{tag}",
            title=f"#{tag}",
            hashtags=[tag],
            category=r.get("industry") or None,
            region=region,
            rank=r.get("rank") or i,
            metrics=Metrics(unit="hashtag_views", views=parse_count(r.get("views")),
                            posts=parse_count(r.get("posts"))),
            scraped_at=scraped_at,
        ))
    return items
