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

from .collect import SOURCES, collect
from .storage import write_jsonl


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    load_dotenv()
    p = argparse.ArgumentParser(prog="trend_miner")
    p.add_argument("--sources", default=",".join(SOURCES), help=f"comma list from {SOURCES}")
    p.add_argument("--region", default=os.getenv("REGION", "VN"))
    p.add_argument("--limit", type=int, default=50, help="max YouTube videos")
    p.add_argument("--out", default="data/raw")
    a = p.parse_args()

    failures = 0
    for src in [s.strip() for s in a.sources.split(",") if s.strip()]:
        try:
            items = collect(src, region=a.region, limit=a.limit)
            path = write_jsonl(items, src, a.out)
            print(f"[OK] {src}: {len(items)} mục -> {path}")
        except Exception as e:  # one source failing should not stop the others
            failures += 1
            print(f"[LỖI] {src}: {type(e).__name__}: {e}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
