from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import inspect, text
from sqlmodel import Session, SQLModel, create_engine

from .config import DATABASE_URL

engine = create_engine(DATABASE_URL, pool_pre_ping=True)


@contextmanager
def _init_lock():
    """API, worker and bot often start together: let one of them prepare the tables at a time."""
    if engine.dialect.name != "postgresql":
        yield
        return
    with engine.connect() as c:
        c.execute(text("SELECT pg_advisory_lock(748201)"))
        try:
            yield
        finally:
            c.execute(text("SELECT pg_advisory_unlock(748201)"))


def add_missing_columns() -> list[str]:
    """create_all never changes existing tables, so add columns that newer versions introduced.
    Only adds nullable columns; nothing is ever dropped or rewritten."""
    added = []
    insp = inspect(engine)
    existing = set(insp.get_table_names())
    quote = engine.dialect.identifier_preparer.quote
    for table in SQLModel.metadata.sorted_tables:
        if table.name not in existing:
            continue
        have = {c["name"] for c in insp.get_columns(table.name)}
        for col in table.columns:
            if col.name in have:
                continue
            with engine.begin() as c:
                c.execute(text(f"ALTER TABLE {quote(table.name)} ADD COLUMN {quote(col.name)} "
                               f"{col.type.compile(engine.dialect)}"))
            added.append(f"{table.name}.{col.name}")
    return added


def init_db() -> None:
    from . import models  # noqa: F401  (register tables)
    with _init_lock():
        SQLModel.metadata.create_all(engine)
        add_missing_columns()
    from .services.channels import default_channel
    with Session(engine) as s:
        default_channel(s)


def get_session() -> Iterator[Session]:
    with Session(engine) as s:
        yield s
