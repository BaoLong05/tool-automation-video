"""The default channel. Phase 1 has one channel; edit its niche in the database (or here before first run)."""
from __future__ import annotations

from sqlmodel import Session, select

from ..models import Channel

DEFAULT_NICHE = (
    "Kênh video ngắn vui nhộn tiếng Việt kiểu 'tóm lại là…' (lấy cảm hứng tinh thần từ các kênh bình luận hài, "
    "KHÔNG sao chép tên, nhân vật hay câu cửa miệng của kênh nào). Lấy một chuyện đang hot, đơn giản hóa nó, "
    "bình luận dí dỏm và kết bằng một punchline. Hình minh họa hoạt hình 2D phẳng, đơn giản. "
    "Khán giả: người trẻ Việt Nam lướt Shorts/Reels/TikTok."
)
DEFAULT_STYLE = {
    "image_style": "flat 2D cartoon illustration, simple shapes, bold outlines, bright pastel colors, "
                   "clean background, no text",
}


def default_channel(session: Session) -> Channel:
    ch = session.exec(select(Channel).order_by(Channel.id)).first()
    if ch is None:
        ch = Channel(name="Kênh chính", niche=DEFAULT_NICHE, style=DEFAULT_STYLE)
        session.add(ch)
        session.commit()
        session.refresh(ch)
    return ch
