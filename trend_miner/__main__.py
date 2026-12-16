"""Collect trends from every source and save them as TrendItem JSONL.

Usage:
    python -m trend_miner                       # all sources, region VN
    python -m trend_miner --sources youtube,google_trends --region VN --limit 50
"""
from __future__ import annotations

import argparse
import os
import sys

from dotenv import load_dotenv

from .storage import write_jsonl

ALL = ["youtube", "google_trends", "tiktok"]


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    load_dotenv()
    p = argparse.ArgumentParser(prog="trend_miner")
    p.add_argument("--sources", default=",".join(ALL), help=f"comma list from {ALL}")
    p.add_argument("--region", default=os.getenv("REGION", "VN"))
    p.add_argument("--limit", type=int, default=50, help="max YouTube videos")
    p.add_argument("--out", default="data/raw")
    a = p.parse_args()

    failures = 0
    for src in [s.strip() for s in a.sources.split(",") if s.strip()]:
        try:
            if src == "youtube":
                from .sources import youtube
                items = youtube.fetch(os.getenv("YOUTUBE_API_KEY", ""), region=a.region, limit=a.limit)
            elif src == "google_trends":
                from .sources import google_trends
                items = google_trends.fetch(geo=a.region)
            elif src == "tiktok":
                from .sources import tiktok_cc
                items = tiktok_cc.fetch(region=a.region,
                                        provider=os.getenv("LLM_PROVIDER", "openai/gpt-4o-mini"),
                                        api_token=os.getenv("LLM_API_TOKEN", ""),
                                        url=os.getenv("TIKTOK_CC_URL") or None)
            else:
                print(f"[?] Bỏ qua nguồn không rõ: {src}")
                continue
            path = write_jsonl(items, src, a.out)
            print(f"[OK] {src}: {len(items)} mục -> {path}")
        except Exception as e:  # one source failing should not stop the others
            failures += 1
            print(f"[LỖI] {src}: {type(e).__name__}: {e}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
