"""Put a ready-made video into the approval queue, so the Telegram bot sends it with Duyệt / Bỏ buttons.

Used for the demo video until phase 2 (automatic video building) exists:

    python -m backend.app.demo_video --video data/demo/tom_lai_la_deadline.mp4 --script data/demo/script.json

The bot process (python -m backend.app.telegram_bot) must be running to send it.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

from sqlmodel import Session

from .config import ROOT
from .db import engine, init_db
from .models import Video, VideoRevision
from .services.channels import default_channel
from .services.notify import notify
from .services.scripts import Script


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(prog="demo_video")
    p.add_argument("--video", required=True, help="đường dẫn file mp4 (tính từ thư mục gốc dự án)")
    p.add_argument("--script", required=True, help="file JSON kịch bản của video")
    p.add_argument("--duration", type=float, default=None, help="độ dài video (giây), không bắt buộc")
    a = p.parse_args()

    video_path = (ROOT / a.video).resolve() if not Path(a.video).is_absolute() else Path(a.video)
    if not video_path.exists():
        print(f"Không thấy file video: {video_path}")
        return 1
    size_mb = video_path.stat().st_size / 1e6
    if size_mb > 49:
        print(f"Video {size_mb:.0f} MB, vượt giới hạn ~50 MB của bot Telegram.")
        return 1
    script = Script.model_validate(json.loads(Path(a.script).read_text(encoding="utf-8")))

    init_db()
    with Session(engine) as s:
        ch = default_channel(s)
        rel = video_path.relative_to(ROOT).as_posix() if video_path.is_relative_to(ROOT) else str(video_path)
        v = Video(channel_id=ch.id, trend_source="demo", trend_item_id=f"demo:{datetime.now():%Y%m%d%H%M%S}",
                  trend_title=script.title, idea="Video demo do Claude viết tay", status="review",
                  current_revision=1, title=script.title, caption=script.caption, hashtags=script.hashtags,
                  output_path=rel, duration_sec=a.duration)
        s.add(v)
        s.flush()
        s.add(VideoRevision(video_id=v.id, revision=1, script=script.model_dump(), source="web",
                            instruction="(video demo)"))
        text = (f"🎬 Video #{v.id} chờ duyệt (bản demo)\n{script.title}\n\n"
                f"Caption: {script.caption}\n{' '.join(script.hashtags)}\n\n"
                f"Bấm ✅ Duyệt hoặc 🗑 Bỏ.")
        notify(s, "video_ready", text, video_id=v.id, revision=1)
        s.commit()
        print(f"Đã đưa video #{v.id} vào hàng chờ duyệt. Bot đang chạy sẽ gửi nó lên Telegram trong vài giây.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
