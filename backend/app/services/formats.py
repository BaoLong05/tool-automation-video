"""Video formats per platform: frame shape and length. The single place these numbers live."""
from __future__ import annotations

from dataclasses import asdict, dataclass

PLATFORMS = {"youtube": "YouTube", "tiktok": "TikTok", "facebook": "Facebook"}


@dataclass(frozen=True)
class Format:
    id: str
    label: str
    platform: str
    width: int
    height: int
    min_sec: int
    max_sec: int
    default_sec: int

    @property
    def long(self) -> bool:
        return self.max_sec > 180

    @property
    def aspect(self) -> str:
        return "9:16" if self.height > self.width else "16:9"

    def clamp(self, sec: float | None) -> int:
        return int(min(max(sec or self.default_sec, self.min_sec), self.max_sec))


FORMATS = {f.id: f for f in [
    Format("tiktok", "TikTok", "tiktok", 1080, 1920, 20, 60, 40),
    Format("youtube_short", "YouTube Shorts", "youtube", 1080, 1920, 20, 45, 30),
    Format("youtube_long", "YouTube dài", "youtube", 1920, 1080, 300, 1200, 480),
    Format("facebook_reel", "Facebook Reels", "facebook", 1080, 1920, 20, 45, 30),
    Format("facebook_long", "Facebook dài", "facebook", 1920, 1080, 300, 1200, 480),
]}
DEFAULT = "tiktok"
# Spoken Vietnamese words per second at speed 1.0 (Piper measured on a real video, pauses included).
WORDS_PER_SEC = {"piper": 4.0, "supertonic": 3.5}  # others: about 3.2


def get(format_id: str | None) -> Format:
    return FORMATS.get(format_id or DEFAULT, FORMATS[DEFAULT])


def words_for(sec: float, tts_provider: str, speed: float = 1.0) -> int:
    return round(sec * WORDS_PER_SEC.get(tts_provider, 3.2) * max(speed, 0.5))


def public() -> list[dict]:
    return [{**asdict(f), "long": f.long, "aspect": f.aspect} for f in FORMATS.values()]
