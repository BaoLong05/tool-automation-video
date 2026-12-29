"""User-editable settings (AI providers, API keys, Telegram), stored in the `settings` table.

The web Settings page reads and writes these, so nobody has to edit code or .env.
Lookup order for each key: database value -> environment variable (from .env) -> default.
Secrets are never sent back to the browser in full, only masked ("••••abcd").
"""
from __future__ import annotations

import os
from typing import Any

from sqlmodel import Session

from ..media import delivery
from ..models import Setting

PREFIX = "cfg:"
# From Vbee's public API documentation (Get list voices). Other codes go in "tts.vbee_other".
VBEE_VOICES = [["hn_male_phuthang_stor80dt_48k-fhg", "Nam Bắc - Anh Khôi (kể chuyện)"], ["hn_male_phuthang_news65dt_44k-fhg", "Nam Bắc - Anh Khôi (tin tức)"],
               ["hn_male_manhdung_news_48k-fhg", "Nam Bắc - Mạnh Dũng (tin tức)"], ["hn_male_thanhlong_talk_48k-fhg", "Nam Bắc - Thanh Long (trò chuyện)"],
               ["sg_male_minhhoang_full_48k-fhg", "Nam Nam Bộ - Minh Hoàng"], ["sg_male_trungkien_vdts_48k-fhg", "Nam Nam Bộ - Trung Kiên"],
               ["sg_male_chidat_ebook_48k-phg", "Nam Nam Bộ - Chí Đạt (sách nói)"], ["hue_male_duyphuong_full_48k-fhg", "Nam Huế - Duy Phương"],
               ["hn_female_ngochuyen_full_48k-fhg", "Nữ Bắc - Ngọc Huyền"], ["hn_female_maiphuong_vdts_48k-fhg", "Nữ Bắc - Mai Phương"],
               ["hn_female_hermer_stor_48k-fhg", "Nữ Bắc - Ngọc Lan (kể chuyện)"], ["sg_female_lantrinh_vdts_48k-fhg", "Nữ Nam Bộ - Lan Trinh"],
               ["sg_female_thaotrinh_full_48k-fhg", "Nữ Nam Bộ - Thảo Trinh"], ["hue_female_huonggiang_full_48k-fhg", "Nữ Huế - Hương Giang"]]

# Each field: key, group, label, type (text|secret|select|number|bool|textarea), default, options, env, help
FIELDS: list[dict[str, Any]] = [
    # ---- content (scripts) ----
    {"key": "content.provider", "group": "content", "label": "Nhà cung cấp AI viết content", "type": "select",
     "default": "claude_code", "env": "LLM_PROVIDER:provider",
     "options": [["claude_code", "Claude - gói Pro/Max của bạn (qua Claude Code, không cần API key)"],
                 ["anthropic", "Claude API (cần API key, trả theo lượng dùng)"],
                 ["gemini", "Google Gemini (có gói miễn phí)"], ["openai", "OpenAI"], ["groq", "Groq (có gói miễn phí)"],
                 ["openrouter", "OpenRouter"], ["ollama", "Ollama - chạy trên máy (miễn phí)"]]},
    {"key": "content.model", "group": "content", "label": "Tên model", "type": "text", "default": "",
     "env": "LLM_PROVIDER:model",
     "help": "Để trống = dùng model gợi ý. Ví dụ: claude-sonnet-5-6 (viết hay), claude-haiku-5-5 (rẻ), "
             "gemini-2.5-flash, gpt-4o-mini, "
             "llama-3.3-70b-versatile, qwen2.5:7b (Ollama)."},
    {"key": "content.api_key", "group": "content", "label": "API key", "type": "secret", "default": "",
     "env": "LLM_API_TOKEN", "help": "Không cần với Ollama và gói Claude Pro/Max."},
    {"key": "content.base_url", "group": "content", "label": "Địa chỉ server (chỉ Ollama/tùy chỉnh)",
     "type": "text", "default": "", "help": "Ollama mặc định: http://localhost:11434"},
    {"key": "content.topic_model", "group": "content", "label": "Model chọn chủ đề (nên dùng loại rẻ)",
     "type": "text", "default": "",
     "help": "Để trống = tự chọn model rẻ: claude-haiku-5-5 với Claude; nhà cung cấp khác dùng chung model ở trên."},
    {"key": "content.tone", "group": "content", "label": "Giọng kể chuyện", "type": "select", "default": "drama",
     "options": [["drama", "Kịch tính: xung đột, leo thang, cú lật"], ["suspense", "Hồi hộp, bí ẩn"],
                 ["funny", "Hài, nhẹ nhàng"]],
     "help": "Áp dụng cho kịch bản viết mới hoặc viết lại."},
    {"key": "content.suggest_every_hours", "group": "content", "label": "Tự gợi ý chủ đề mỗi … giờ",
     "type": "number", "default": 12,
     "help": "Mỗi lần gợi ý là một lần gọi AI. 0 = tắt, chỉ gợi ý khi bạn bấm nút hoặc gõ /suggest."},
    # ---- voice ----
    {"key": "tts.provider", "group": "voice", "label": "Giọng đọc", "type": "select", "default": "supertonic",
     "options": [["supertonic", "Supertonic 3 - chạy trên máy (miễn phí, 10 giọng)"],
                 ["gemini", "Google Gemini TTS - diễn cảm nhất (có gói miễn phí)"],
                 ["vbee", "Vbee - giọng Việt chuyên nghiệp (cần gói trả phí của Vbee)"],
                 ["vieneu", "VieNeu-TTS v3 - giọng Việt chạy trên máy (miễn phí, nên có GPU)"],
                 ["elevenlabs", "ElevenLabs (trả phí)"], ["azure", "Azure Speech - Hoài My, Nam Minh"],
                 ["openai", "OpenAI TTS (trả phí)"], ["piper", "Piper - giọng cũ (miễn phí, rất nhẹ)"]]},
    {"key": "tts.character", "group": "voice", "label": "Chất giọng", "type": "select", "default": delivery.DEFAULT,
     "options": [[k, v[0]] for k, v in delivery.CHARACTERS.items()],
     "help": "Biến tấu áp dụng cho mọi giọng. Bấm Nghe thử để so sánh."},
    {"key": "tts.vbee_app_id", "group": "voice", "label": "Vbee App ID", "type": "text", "default": "",
     "help": "Tạo ứng dụng tại studio.vbee.vn/apps để lấy App ID và Token."},
    {"key": "tts.vbee_token", "group": "voice", "label": "Vbee Token", "type": "secret", "default": ""},
    {"key": "tts.vbee_voice", "group": "voice", "label": "Giọng Vbee", "type": "select",
     "default": "hn_male_phuthang_stor80dt_48k-fhg", "options": VBEE_VOICES},
    {"key": "tts.vbee_other", "group": "voice", "label": "Mã giọng Vbee khác (tùy chọn)", "type": "text", "default": "",
     "help": "Dán mã của giọng bất kỳ trong tài khoản Vbee. Để trống = dùng giọng chọn ở trên."},
    {"key": "tts.supertonic_voice", "group": "voice", "label": "Giọng Supertonic", "type": "select", "default": "M2",
     "options": [[f"M{i}", f"Nam {i} ({d})"] for i, d in enumerate(("cao, sáng", "trầm, nhiều cảm xúc", "trầm, đọc nhanh", "trung", "trầm nhất, điềm tĩnh"), 1)]
                + [[f"F{i}", f"Nữ {i}"] for i in range(1, 6)],
     "help": "Bấm Nghe thử để chọn giọng hợp với kênh. Lần đầu tự tải khoảng 130 MB."},
    {"key": "tts.gemini_api_key", "group": "voice", "label": "Gemini API key", "type": "secret", "default": "",
     "help": "Lấy tại aistudio.google.com/apikey. Để trống = dùng key Gemini ở phần viết content (nếu có). "
             "Gói miễn phí giới hạn số lượt gọi, và Google có thể dùng nội dung để cải thiện sản phẩm."},
    {"key": "tts.gemini_model", "group": "voice", "label": "Model Gemini TTS", "type": "select",
     "default": "gemini-3.8-flash-tts",
     "options": [["gemini-3.8-flash-tts", "3.8 Flash TTS"], ["gemini-3.8-flash-lite-tts", "3.8 Flash-Lite TTS (rẻ hơn)"]]},
    {"key": "tts.gemini_voice", "group": "voice", "label": "Giọng Gemini", "type": "select", "default": "Sulafat",
     "options": [["Sulafat", "Sulafat (ấm áp)"], ["Aoede", "Aoede (nhẹ nhàng)"], ["Leda", "Leda (trẻ trung)"],
                 ["Kore", "Kore (chắc chắn)"], ["Achernar", "Achernar (dịu)"], ["Vindemiatrix", "Vindemiatrix (hiền)"],
                 ["Puck", "Puck (vui nhộn)"], ["Charon", "Charon (kể thông tin)"], ["Fenrir", "Fenrir (sôi nổi)"],
                 ["Achird", "Achird (thân thiện)"], ["Algieba", "Algieba (mượt)"], ["Algenib", "Algenib (khàn, trầm)"],
                 ["Gacrux", "Gacrux (chững chạc)"], ["Sadachbia", "Sadachbia (hoạt bát)"],
                 ["Enceladus", "Enceladus (thì thầm)"]]},
    {"key": "tts.gemini_style", "group": "voice", "label": "Phong cách đọc (Gemini)", "type": "textarea",
     "default": "Kể chuyện tiếng Việt tự nhiên, ấm áp, có cảm xúc, nhịp vừa phải",
     "help": "Viết bằng lời thường, ví dụ: hài hước, tinh nghịch; hoặc hồi hộp như phim trinh thám."},
    {"key": "tts.vieneu_voice", "group": "voice", "label": "Giọng VieNeu", "type": "text", "default": "",
     "help": "Ví dụ: Hải Đăng, Quỳnh Anh, Thiện Minh. Để trống = giọng mặc định. "
             "Cần chạy một lần: pip install vieneu (lần đầu tự tải model)."},
    {"key": "tts.elevenlabs_api_key", "group": "voice", "label": "ElevenLabs API key", "type": "secret", "default": ""},
    {"key": "tts.elevenlabs_model", "group": "voice", "label": "Model ElevenLabs", "type": "select",
     "default": "eleven_v4", "options": [["eleven_v4", "Eleven v4"], ["eleven_v3", "Eleven v3"],
                                         ["eleven_flash_v2_5", "Flash v2.5 (nhanh, rẻ)"]]},
    {"key": "tts.elevenlabs_voice", "group": "voice", "label": "Voice ID ElevenLabs", "type": "text",
     "default": "JBFqnCBsd6RMkjVDRZzb", "help": "Copy Voice ID trong thư viện giọng của ElevenLabs."},
    {"key": "tts.azure_api_key", "group": "voice", "label": "Azure Speech key", "type": "secret", "default": ""},
    {"key": "tts.azure_region", "group": "voice", "label": "Vùng Azure", "type": "text", "default": "southeastasia"},
    {"key": "tts.azure_voice", "group": "voice", "label": "Giọng Azure", "type": "select",
     "default": "vi-VN-HoaiMyNeural",
     "options": [["vi-VN-HoaiMyNeural", "Hoài My (nữ)"], ["vi-VN-NamMinhNeural", "Nam Minh (nam)"]]},
    {"key": "tts.piper_voice", "group": "voice", "label": "Giọng Piper", "type": "select",
     "default": "vi_VN-vais1000-medium",
     "options": [["vi_VN-vais1000-medium", "vais1000 (nữ, chất lượng vừa)"],
                 ["vi_VN-25hours_single-low", "25hours (nhẹ)"], ["vi_VN-vivos-x_low", "vivos (rất nhẹ)"]]},
    {"key": "tts.speed", "group": "voice", "label": "Tốc độ đọc", "type": "number", "default": 1.0,
     "help": "1.0 = bình thường, 1.15 = nhanh hơn, 0.9 = chậm hơn."},
    {"key": "tts.openai_api_key", "group": "voice", "label": "OpenAI API key", "type": "secret", "default": "",
     "help": "Để trống = dùng key OpenAI ở phần viết content (nếu có)."},
    {"key": "tts.openai_model", "group": "voice", "label": "Model OpenAI TTS", "type": "text",
     "default": "gpt-4o-mini-tts"},
    {"key": "tts.openai_voice", "group": "voice", "label": "Giọng OpenAI", "type": "text", "default": "nova",
     "help": "Ví dụ: alloy, nova, shimmer, echo, onyx."},
    # ---- images ----
    {"key": "image.provider", "group": "image", "label": "Hình minh họa", "type": "select", "default": "cartoon",
     "options": [["cartoon", "Phim hoạt hình kịch tính: nhân vật diễn, bối cảnh, máy quay (miễn phí, không cần GPU)"],
                 ["builtin", "Linh vật đứng yên + bảng chữ (kiểu cũ, miễn phí)"],
                 ["comfyui", "ComfyUI - AI trên máy (miễn phí, cần cài ComfyUI)"],
                 ["openai", "OpenAI Images (trả phí)"], ["replicate", "Replicate (trả phí, nhiều model)"]]},
    {"key": "image.style", "group": "image", "label": "Phong cách ảnh (thêm vào mọi prompt)", "type": "textarea",
     "default": "cinematic dramatic illustration, strong rim light, deep shadows, dynamic camera angle, "
                "intense emotion, rich colors, no text, vertical composition"},
    {"key": "image.comfyui_url", "group": "image", "label": "Địa chỉ ComfyUI", "type": "text",
     "default": "http://127.0.0.1:8188"},
    {"key": "image.comfyui_checkpoint", "group": "image", "label": "Checkpoint ComfyUI", "type": "text",
     "default": "", "help": "Tên file model trong ComfyUI/models/checkpoints, ví dụ dreamshaper_8.safetensors"},
    {"key": "image.comfyui_workflow", "group": "image", "label": "File workflow ComfyUI (tùy chọn)",
     "type": "text", "default": "",
     "help": "Đường dẫn file workflow dạng API. Dùng %PROMPT%, %NEGATIVE%, %SEED%, %WIDTH%, %HEIGHT%, "
             "%CHECKPOINT% làm chỗ điền. Để trống = workflow có sẵn."},
    {"key": "image.openai_api_key", "group": "image", "label": "OpenAI API key", "type": "secret", "default": "",
     "help": "Để trống = dùng key OpenAI ở phần viết content (nếu có)."},
    {"key": "image.openai_model", "group": "image", "label": "Model OpenAI Images", "type": "text",
     "default": "gpt-image-1"},
    {"key": "image.replicate_api_key", "group": "image", "label": "Replicate API token", "type": "secret",
     "default": ""},
    {"key": "image.replicate_model", "group": "image", "label": "Model Replicate (ảnh)", "type": "text",
     "default": "black-forest-labs/flux-schnell"},
    {"key": "image.max_per_video", "group": "image", "label": "Số hình AI tối đa mỗi video", "type": "number",
     "default": 16, "help": "Video dài có thể tới cả trăm cảnh. Vượt số này thì các cảnh liền nhau dùng chung hình."},
    # ---- AI video clips ----
    {"key": "clip.provider", "group": "clip", "label": "Clip video AI", "type": "select", "default": "none",
     "options": [["none", "Tắt (chỉ dùng ảnh + chuyển động)"], ["replicate", "Replicate (trả phí)"]]},
    {"key": "clip.max_scenes", "group": "clip", "label": "Số cảnh dùng clip AI mỗi video", "type": "number",
     "default": 1, "help": "Cảnh mở đầu được ưu tiên. Clip AI tốn tiền theo giây."},
    {"key": "clip.replicate_api_key", "group": "clip", "label": "Replicate API token", "type": "secret",
     "default": "", "help": "Để trống = dùng token Replicate ở phần hình."},
    {"key": "clip.replicate_model", "group": "clip", "label": "Model Replicate (video)", "type": "text",
     "default": "", "help": "Ví dụ owner/model của một model text-to-video trên replicate.com."},
    {"key": "clip.replicate_input", "group": "clip", "label": "Tham số thêm (JSON)", "type": "textarea",
     "default": "{\"aspect_ratio\": \"9:16\"}"},
    # ---- render ----
    {"key": "render.music", "group": "render", "label": "Nhạc nền", "type": "select", "default": "folder",
     "options": [["folder", "Lấy ngẫu nhiên từ thư mục data/music (nếu có), không có thì nhạc tự tạo theo câu chuyện"],
                 ["synth", "Nhạc tự tạo theo câu chuyện (căng, buồn, bí ẩn…)"], ["none", "Không nhạc"]]},
    {"key": "render.mascot_color", "group": "render", "label": "Màu linh vật", "type": "text", "default": "#ff9f45"},
    # ---- publishing (shown on the Channels page) ----
    {"key": "youtube.client_id", "group": "youtube", "label": "Client ID", "type": "text", "default": ""},
    {"key": "youtube.client_secret", "group": "youtube", "label": "Client secret", "type": "secret", "default": ""},
    {"key": "youtube.privacy", "group": "youtube", "label": "Chế độ hiển thị khi đăng", "type": "select",
     "default": "private", "options": [["private", "Riêng tư (để kiểm tra trước)"],
                                       ["unlisted", "Không công khai (ai có link mới xem được)"],
                                       ["public", "Công khai"]]},
    {"key": "facebook.app_id", "group": "facebook", "label": "App ID", "type": "text", "default": ""},
    {"key": "facebook.app_secret", "group": "facebook", "label": "App secret", "type": "secret", "default": ""},
    {"key": "tiktok.client_key", "group": "tiktok", "label": "Client key", "type": "text", "default": ""},
    {"key": "tiktok.client_secret", "group": "tiktok", "label": "Client secret", "type": "secret", "default": ""},
    {"key": "tiktok.mode", "group": "tiktok", "label": "Cách đăng", "type": "select", "default": "inbox",
     "options": [["inbox", "Gửi bản nháp vào app TikTok, bạn bấm Đăng"],
                 ["direct", "Đăng thẳng (chỉ mình tôi xem, tới khi app được TikTok duyệt)"],
                 ["public", "Đăng thẳng công khai (app đã được TikTok duyệt)"]]},
    {"key": "publish.ai_label", "group": "youtube", "label": "Gắn nhãn nội dung AI (YouTube, TikTok)",
     "type": "select", "default": "yes", "options": [["yes", "Có"], ["no", "Không"]],
     "help": "Các nền tảng yêu cầu khai báo khi nội dung AI trông như thật."},
    # ---- telegram ----
    {"key": "telegram.bot_token", "group": "telegram", "label": "Bot token", "type": "secret", "default": "",
     "env": "TELEGRAM_BOT_TOKEN", "help": "Đổi xong cần khởi động lại bot."},
    {"key": "telegram.chat_id", "group": "telegram", "label": "Chat ID (dãy số)", "type": "text", "default": "",
     "env": "TELEGRAM_CHAT_ID"},
]
CHANNEL_GROUPS = {"youtube", "facebook", "tiktok"}
GROUPS = [
    {"id": "content", "label": "AI viết content", "desc": "Chọn chủ đề và viết kịch bản."},
    {"id": "voice", "label": "Giọng đọc", "desc": "Đọc lời thoại tiếng Việt."},
    {"id": "image", "label": "Hình minh họa", "desc": "Hình cho từng cảnh."},
    {"id": "clip", "label": "Clip video AI", "desc": "Tùy chọn: thay ảnh bằng clip AI cho vài cảnh."},
    {"id": "render", "label": "Dựng video", "desc": "Nhạc nền, màu sắc."},
    {"id": "youtube", "label": "YouTube", "desc": ""},
    {"id": "facebook", "label": "Facebook Page", "desc": ""},
    {"id": "tiktok", "label": "TikTok", "desc": ""},
    {"id": "telegram", "label": "Telegram", "desc": "Bot nhận thông báo và duyệt."},
]
BY_KEY = {f["key"]: f for f in FIELDS}
DEFAULT_MODELS = {"gemini": "gemini-2.5-flash", "openai": "gpt-4o-mini", "anthropic": "claude-sonnet-5-6",
                  "claude_code": "claude-sonnet-5-6",
                  "groq": "llama-3.3-70b-versatile", "openrouter": "google/gemini-2.5-flash",
                  "ollama": "qwen2.5:7b"}


def _env(field: dict) -> Any:
    spec = field.get("env")
    if not spec:
        return None
    name, _, part = spec.partition(":")
    raw = os.getenv(name, "").strip().strip('"').strip("'")
    if not raw:
        return None
    if part:  # "provider/model" split, e.g. LLM_PROVIDER=openai/gpt-4o-mini
        provider, _, model = raw.partition("/")
        if provider not in ("ollama", "claude_code") and not os.getenv("LLM_API_TOKEN", "").strip().strip('"').strip("'"):
            return None  # untouched .env template (provider but no key): use the app's own default
        return provider if part == "provider" else (model or None)
    return raw


def _coerce(field: dict, value: Any) -> Any:
    if value is None:
        return None
    t = field["type"]
    if t == "number":
        try:
            return float(value)
        except (TypeError, ValueError):
            raise ValueError(f"{field['label']}: phải là số")
    if t == "bool":
        return bool(value)
    if t == "select":
        allowed = [o[0] for o in field["options"]]
        if value not in allowed:
            raise ValueError(f"{field['label']}: chọn một trong {allowed}")
    return str(value).strip()


def get(session: Session, key: str) -> Any:
    field = BY_KEY[key]
    row = session.get(Setting, PREFIX + key)
    if row is not None and row.value not in (None, ""):
        return row.value
    env = _env(field)
    return env if env not in (None, "") else field["default"]


def get_all(session: Session) -> dict[str, Any]:
    return {k: get(session, k) for k in BY_KEY}


def source_of(session: Session, key: str) -> str:
    row = session.get(Setting, PREFIX + key)
    if row is not None and row.value not in (None, ""):
        return "db"
    return "env" if _env(BY_KEY[key]) not in (None, "") else "default"


def mask(value: Any) -> str:
    s = str(value or "")
    return "" if not s else ("••••" + s[-4:] if len(s) > 8 else "••••")


def public_view(session: Session) -> dict:
    """What the Settings page shows: every field with its current value (secrets masked)."""
    fields = []
    for f in FIELDS:
        v = get(session, f["key"])
        item = {k: f[k] for k in ("key", "group", "label", "type") if k in f}
        item.update({"help": f.get("help"), "options": f.get("options"), "source": source_of(session, f["key"])})
        if f["type"] == "secret":
            item["value"], item["is_set"] = mask(v), bool(v)
        else:
            item["value"] = v
        fields.append(item)
    return {"groups": GROUPS, "fields": fields, "default_models": DEFAULT_MODELS}


def update(session: Session, values: dict[str, Any]) -> list[str]:
    """Save changed fields. For secrets: a masked value means 'unchanged'; null or "" clears it."""
    changed = []
    for key, value in values.items():
        field = BY_KEY.get(key)
        if field is None:
            raise ValueError(f"Không có cài đặt {key}")
        if field["type"] == "secret" and isinstance(value, str) and value.startswith("••••"):
            continue
        row = session.get(Setting, PREFIX + key)
        if value in (None, ""):
            if row is not None:
                session.delete(row)
                changed.append(key)
            continue
        value = _coerce(field, value)
        if row is None:
            session.add(Setting(key=PREFIX + key, value=value))
        else:
            row.value = value
            session.add(row)
        changed.append(key)
    session.commit()
    return changed


CHEAP_MODELS = {"anthropic": "claude-haiku-5-5", "claude_code": "claude-haiku-5-5"}


def topic_model(session: Session) -> tuple[str, str | None, str | None]:
    """Same provider and key as content_model, but a cheap model: picking topics is an easy task."""
    full, key, base = content_model(session)
    provider = full.split("/", 1)[0]
    model = get(session, "content.topic_model") or CHEAP_MODELS.get(provider)
    return (f"{provider}/{model}" if model else full), key, base


def content_model(session: Session) -> tuple[str, str | None, str | None]:
    """LiteLLM model string, api key, api base for writing content."""
    provider = get(session, "content.provider")
    model = None
    if source_of(session, "content.model") == "db":
        model = get(session, "content.model")
    elif _env(BY_KEY["content.provider"]) == provider:  # .env model only belongs to the .env provider
        model = _env(BY_KEY["content.model"])
    model = model or DEFAULT_MODELS.get(provider, "")
    key = get(session, "content.api_key") or None
    base = get(session, "content.base_url") or None
    if provider == "ollama":
        base = base or "http://localhost:11434"
        key = None
    if provider == "claude_code":  # signed in through the CLI; a saved API key stays saved but is not used
        key = base = None
    return f"{provider}/{model}", key, base


def provider_key(session: Session, specific: str, provider: str) -> str | None:
    """A specific key, or the content key when content uses the same provider."""
    key = get(session, specific)
    if key:
        return key
    if get(session, "content.provider") == provider:
        return get(session, "content.api_key") or None
    return None


def openai_key(session: Session, specific: str) -> str | None:
    return provider_key(session, specific, "openai")


def preview_values(values: dict[str, Any]) -> dict[str, Any]:
    """Voice settings typed on the page but not saved yet, checked like saved ones."""
    out = {}
    for key, value in values.items():
        field = BY_KEY.get(key)
        if field is None or field["group"] != "voice":
            continue
        if value in (None, "") or (field["type"] == "secret" and str(value).startswith("••••")):
            continue
        out[key] = _coerce(field, value)
    return out
