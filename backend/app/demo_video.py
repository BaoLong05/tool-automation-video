"""Put a ready-made video into the approval queue, so the Telegram bot sends it with Duyệt / Bỏ buttons.

For videos made outside the app:

    python -m backend.app.demo_video --video data/demo/meo_cam.mp4 --script data/demo/meo_cam.json --format youtube_long

A file above Telegram's 50 MB limit gets a smaller copy next to it; the web keeps the original.

The bot process (python -m backend.app.telegram_bot) must be running to send it.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

import cv2
from sqlmodel import Session

from .config import ROOT
from .db import engine, init_db
from .media.renderer import make_preview
from .models import Video, VideoRevision
from .services import formats
from .services.channels import default_channel
from .services.notify import notify
from .services.production import TELEGRAM_LIMIT, clock
from .services.scripts import Script


def media_duration(path: Path) -> float:
    cap = cv2.VideoCapture(str(path))
    fps, frames = cap.get(cv2.CAP_PROP_FPS), cap.get(cv2.CAP_PROP_FRAME_COUNT)
    cap.release()
    if not fps or not frames:
        raise SystemExit(f"Không đọc được video: {path}")
    return frames / fps


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(prog="demo_video")
    p.add_argument("--video", required=True, help="đường dẫn file mp4 (tính từ thư mục gốc dự án)")
    p.add_argument("--script", required=True, help="file JSON kịch bản của video")
    p.add_argument("--duration", type=float, default=None, help="độ dài video (giây), để trống = tự đo")
    p.add_argument("--format", choices=list(formats.FORMATS), default=formats.DEFAULT, help="loại video")
    a = p.parse_args()

    video_path = (ROOT / a.video).resolve() if not Path(a.video).is_absolute() else Path(a.video)
    if not video_path.exists():
        print(f"Không thấy file video: {video_path}")
        return 1
    script = Script.model_validate(json.loads(Path(a.script).read_text(encoding="utf-8")))

    duration = a.duration or media_duration(video_path)
    preview = video_path
    if video_path.stat().st_size > TELEGRAM_LIMIT:
        print("Video lớn hơn 50 MB, đang nén một bản nhỏ cho Telegram…")
        preview = make_preview(video_path, video_path.with_name(f"{video_path.stem}_telegram.mp4"), duration)

    def rel(path: Path) -> str:
        return path.relative_to(ROOT).as_posix() if path.is_relative_to(ROOT) else str(path)

    init_db()
    with Session(engine) as s:
        ch = default_channel(s)
        v = Video(channel_id=ch.id, trend_source="demo", trend_item_id=f"demo:{datetime.now():%Y%m%d%H%M%S}",
                  trend_title=script.title, idea="Video làm sẵn", status="review",
                  current_revision=1, title=script.title, caption=script.caption, hashtags=script.hashtags,
                  output_path=rel(video_path), preview_path=rel(preview), duration_sec=round(duration, 1),
                  format=a.format)
        s.add(v)
        s.flush()
        s.add(VideoRevision(video_id=v.id, revision=1, script=script.model_dump(), source="web",
                            instruction="(video demo)"))
        text = (f"🎬 Video #{v.id} chờ duyệt · {formats.get(a.format).label} · {clock(duration)}\n{script.title}\n\n"
                f"Caption: {script.caption}\n{' '.join(script.hashtags)}\n\n"
                f"Bấm ✅ Duyệt hoặc 🗑 Bỏ.")
        notify(s, "video_ready", text, video_id=v.id, revision=1)
        s.commit()
        print(f"Đã đưa video #{v.id} vào hàng chờ duyệt. Bot đang chạy sẽ gửi nó lên Telegram trong vài giây.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
