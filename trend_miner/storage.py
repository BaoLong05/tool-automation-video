"""Write TrendItems to data/raw/{source}_{YYYYMMDD_HHmm}.jsonl."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Iterable

from .models import TrendItem


def now_local() -> datetime:
    return datetime.now().astimezone().replace(microsecond=0)


def write_jsonl(items: Iterable[TrendItem], source: str, out_dir: str | Path = "data/raw") -> Path | None:
    items = list(items)
    if not items:
        return None
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{source}_{now_local():%Y%m%d_%H%M}.jsonl"
    with path.open("w", encoding="utf-8") as f:
        for it in items:
            f.write(it.model_dump_json(exclude_none=False) + "\n")
    return path
