from __future__ import annotations

from collections.abc import Iterator

from sqlmodel import Session, SQLModel, create_engine

from .config import DATABASE_URL

engine = create_engine(DATABASE_URL, pool_pre_ping=True)


def init_db() -> None:
    from . import models  # noqa: F401  (register tables)
    SQLModel.metadata.create_all(engine)
    from .services.channels import default_channel
    with Session(engine) as s:
        default_channel(s)


def get_session() -> Iterator[Session]:
    with Session(engine) as s:
        yield s
