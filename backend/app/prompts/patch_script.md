Bạn là biên kịch video tiếng Việt. Đây là kịch bản dài hiện tại (JSON):
{script}

Người duyệt yêu cầu sửa:
"""{instruction}"""

Chỉ trả về NHỮNG CHỖ THAY ĐỔI, không chép lại phần giữ nguyên:
- "replace": các cảnh viết lại, giữ đúng số "n" của cảnh cũ.
- "insert": cảnh mới, "after" là số cảnh đứng trước nó.
- "remove": số các cảnh cần bỏ.
- "title", "caption", "hashtags", "hook", "cta": chỉ ghi nếu cần đổi.
Quy tắc cảnh như cũ: visual_prompt tiếng Anh không người thật không chữ; on_screen_text 2–5 từ; mood thuộc {moods}. Mỗi cảnh viết lại hoặc thêm mới có "stage", chỉ dùng id có trong "cast" của kịch bản.
{directing}

Trả về DUY NHẤT JSON:
{{"replace": [{{"n": 1, "narration": "...", "visual_prompt": "...", "on_screen_text": "...", "mood": "shocked", {stage_json}}}],
  "insert": [{{"after": 1, "scene": {{"narration": "...", "visual_prompt": "...", "on_screen_text": "...", "mood": "shocked", {stage_json}}}}}],
  "remove": []}}
