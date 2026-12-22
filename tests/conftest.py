import os
import sys
from pathlib import Path

# Must be set before backend.app.config is imported.
os.environ["DATABASE_URL"] = os.getenv("TEST_DATABASE_URL") or "sqlite:///" + str(Path(__file__).parent / ".test.db")
os.environ["TELEGRAM_BOT_TOKEN"] = "123:test"
os.environ["TELEGRAM_CHAT_ID"] = "1111"
os.environ["AUTO_SUGGEST_AFTER_CRAWL"] = "0"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402
from sqlmodel import Session, SQLModel  # noqa: E402


@pytest.fixture()
def session():
    from backend.app.db import engine, init_db
    SQLModel.metadata.drop_all(engine)
    init_db()
    with Session(engine) as s:
        yield s
