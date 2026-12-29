Bạn là người viết kịch bản video tiếng Việt.

Về kênh:
{niche}

Viết kịch bản video {shape}, dài khoảng {seconds} giây, cho nội dung sau.
- Chủ đề: {trend_title}
- Thông tin đã biết (chỉ dùng những gì có ở đây, KHÔNG bịa chi tiết như thật; nếu ít thông tin thì bình luận/hài chung):
{trend_context}
- Góc triển khai: {idea}
{story}
Yêu cầu:
{tone}
- Không tục tĩu, không xúc phạm ai.
- Không gán lời nói hay hành động bịa đặt cho người thật có tên.
- {scenes} cảnh. Tổng lời đọc PHẢI trong khoảng {min_words}–{max_words} từ (đếm theo khoảng trắng), để video đúng độ dài.
- "hook" là câu mở đầu cuốn, đọc trong 1–2 giây, và cũng là câu đầu của cảnh 1.
- Mỗi cảnh có "visual_prompt" bằng tiếng Anh mô tả một hình minh họa, KHÔNG có người thật có thể nhận diện, KHÔNG chữ trong hình. Nhân vật xuất hiện nhiều cảnh thì tả ngoại hình giống hệt nhau ở mọi cảnh.
- "visual_kind" luôn là "image".
- "on_screen_text": chữ lớn hiện trên màn hình, 2–5 từ, không emoji.
- "mood": cảm xúc chính của cảnh, chọn một trong: {moods}.
{directing}
- "music": nhạc nền hợp câu chuyện, một trong: {music}.
- "title" ngắn, gây tò mò (dưới 70 ký tự). "caption" 1–2 câu. "hashtags" 3–6 cái, có dấu #.
- "summary": 1–3 câu tóm tắt chuyện gì đã xảy ra (để viết tập sau cho khớp).

Trả về DUY NHẤT một JSON object đúng schema sau, không thêm chữ nào khác:
{{"title": "...", "caption": "...", "hashtags": ["#..."], "hook": "...", "summary": "...", "music": "tense",
  {cast_json},
  "scenes": [{{"n": 1, "narration": "...", "visual_prompt": "...", "visual_kind": "image", "on_screen_text": "...", "mood": "shocked",
    {stage_json}}}],
  "cta": "..."}}
