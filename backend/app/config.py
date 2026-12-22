"""Settings read from the .env file at the project root."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")


def _list(name: str, default: str) -> list[str]:
    return [s.strip() for s in os.getenv(name, default).split(",") if s.strip()]


DATABASE_URL = os.getenv("DATABASE_URL", "postgresql+psycopg://tav:tav@localhost:5434/tav")
REGION = os.getenv("REGION", "VN")
CORS_ORIGINS = _list("CORS_ORIGINS", "http://localhost:3000")
# Scheduled crawling (run by the worker). 0 disables it.
CRAWL_INTERVAL_HOURS = float(os.getenv("CRAWL_INTERVAL_HOURS", "3"))
CRAWL_SOURCES = _list("CRAWL_SOURCES", "google_trends,youtube")
CRAWL_LIMIT = int(os.getenv("CRAWL_LIMIT", "50"))
RAW_DIR = ROOT / "data" / "raw"
WORKER_POLL_SECONDS = float(os.getenv("WORKER_POLL_SECONDS", "2"))
