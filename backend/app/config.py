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

# --- AI (LiteLLM provider format, shared with trend_miner) ---
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "openai/gpt-4o-mini")
LLM_API_TOKEN = os.getenv("LLM_API_TOKEN", "")
# Optional: a different (stronger) model only for writing scripts
SCRIPT_LLM_PROVIDER = os.getenv("SCRIPT_LLM_PROVIDER") or LLM_PROVIDER
SUGGEST_TOPICS_N = int(os.getenv("SUGGEST_TOPICS_N", "5"))
# Queue a suggest_topics job after every successful crawl (1/0)
AUTO_SUGGEST_AFTER_CRAWL = os.getenv("AUTO_SUGGEST_AFTER_CRAWL", "1") == "1"

# --- Telegram (bot process: python -m backend.app.telegram_bot) ---
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip().strip('"').strip("'")
TELEGRAM_POLL_TIMEOUT = int(os.getenv("TELEGRAM_POLL_TIMEOUT", "25"))
