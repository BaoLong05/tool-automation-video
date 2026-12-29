"""'Kiểm tra' buttons on the Settings page: a cheap call that proves a provider and key work."""
from __future__ import annotations

import tempfile
from pathlib import Path

import requests
from pydantic import BaseModel
from sqlmodel import Session

from ..media import tts
from . import claude_code, llm
from . import settings as cfg
from .production import resolved_conf


class Ping(BaseModel):
    ok: str


def _get(url: str, headers: dict) -> requests.Response:
    try:
        return requests.get(url, headers=headers, timeout=20)
    except requests.RequestException as e:
        raise RuntimeError(f"Không kết nối được: {type(e).__name__}") from None


PREVIEW_TEXT = ("Đêm hôm đó, cả khu chợ bỗng tối om. Ai đã lấy mất chiếc bánh trung thu khổng lồ? "
                "Mèo Cam ngáp một cái, đội mũ lên, rồi bắt đầu phá án!")


def voice_sample(session: Session, values: dict, text: str | None = None) -> bytes:
    """A short WAV with the voice on the Settings page, saved or not."""
    conf = {**resolved_conf(session), **cfg.preview_values(values)}
    for p in ("gemini", "openai"):
        conf[f"_{p}_tts_key"] = conf.get(f"tts.{p}_api_key") or conf[f"_{p}_tts_key"]
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "sample.wav"
        tts.synthesize((text or PREVIEW_TEXT)[:300], out, conf)
        return out.read_bytes()


def test_group(session: Session, group: str) -> str:
    conf = resolved_conf(session)
    if group == "content":
        model = cfg.content_model(session)
        by_plan = model[0].startswith("claude_code/")
        plan = claude_code.check_plan(refresh=True) if by_plan else ""
        llm.ask_json('Trả về đúng JSON {"ok": "xin chào"} và không gì khác.', Ping, model, attempts=1)
        if by_plan:
            return f"Claude hoạt động bằng gói {plan} ({model[0].split('/')[1]}), không dùng API key."
        return f"AI viết content hoạt động ({model[0]})."
    if group == "voice":
        with tempfile.TemporaryDirectory() as d:
            dur = tts.synthesize("Xin chào, đây là giọng đọc thử.", Path(d) / "t.wav", conf)
        return f"Giọng đọc hoạt động ({conf['tts.provider']}, {dur:.1f} giây)."
    if group == "image":
        p = conf["image.provider"]
        if p in ("builtin", "cartoon"):
            return "Hoạt hình vẽ ngay trên máy, không cần kiểm tra."
        if p == "comfyui":
            r = _get(conf["image.comfyui_url"].rstrip("/") + "/system_stats", {})
            if r.status_code != 200:
                raise RuntimeError(f"ComfyUI trả về {r.status_code}")
            dev = (r.json().get("devices") or [{}])[0]
            vram = dev.get("vram_total")
            return "ComfyUI đang chạy" + (f" ({dev.get('name')}, {vram / 2**30:.1f} GB VRAM)." if vram else ".")
        if p == "openai":
            key = conf["_openai_image_key"]
            if not key:
                raise RuntimeError("Chưa có OpenAI API key")
            r = _get("https://api.openai.com/v1/models", {"Authorization": f"Bearer {key}"})
            if r.status_code != 200:
                raise RuntimeError(f"OpenAI từ chối key ({r.status_code})")
            return "OpenAI key hợp lệ (chưa tạo ảnh để không tốn tiền)."
        return _replicate(conf["image.replicate_api_key"])
    if group == "clip":
        if conf["clip.provider"] == "none":
            return "Clip AI đang tắt."
        if not conf["clip.replicate_model"]:
            raise RuntimeError("Chưa nhập tên model Replicate (video)")
        return _replicate(conf["_replicate_clip_key"])
    if group == "telegram":
        token = conf["telegram.bot_token"]
        if not token:
            raise RuntimeError("Chưa có bot token")
        r = _get(f"https://api.telegram.org/bot{token}/getMe", {})
        if r.status_code != 200:
            raise RuntimeError("Telegram từ chối token")
        return f"Token hợp lệ: @{r.json()['result']['username']}. Khởi động lại bot nếu vừa đổi."
    if group == "render":
        return "Không có gì cần kiểm tra."
    raise ValueError(f"Nhóm không hợp lệ: {group}")


def _replicate(token: str) -> str:
    if not token:
        raise RuntimeError("Chưa có Replicate API token")
    r = _get("https://api.replicate.com/v1/account", {"Authorization": f"Bearer {token}"})
    if r.status_code != 200:
        raise RuntimeError(f"Replicate từ chối token ({r.status_code})")
    return f"Replicate token hợp lệ (tài khoản {r.json().get('username')})."
