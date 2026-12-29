Bạn là đạo diễn hình ảnh. Kịch bản dưới đây ĐÃ CHỐT: bạn KHÔNG viết lại, không trả về lời đọc, chỉ chỉ đạo hình cho từng cảnh.

Tên video: {title}

Toàn bộ lời đọc, để hiểu câu chuyện:
{story}

{cast_task}

{directing}
- Trang phục, đạo cụ, địa điểm nào không có trong danh sách thì chọn thứ gần nhất.
- "on_screen_text": 2–5 từ tiếng Việt chốt ý của cảnh, không emoji.
- "mood": cảm xúc chính của cảnh, chọn một trong: {moods}.
- "visual_prompt": chỉ viết (tiếng Anh, không người thật, không chữ trong hình) cho cảnh có hình = "-"; cảnh khác để "".
- "music": một trong: {music}.

Chỉ đạo ĐỦ {count} cảnh sau, giữ đúng số "n":
{scenes}

Trả về DUY NHẤT JSON:
{{{cast_json},
  "music": "tense",
  "scenes": [{{"n": {first}, "on_screen_text": "...", "mood": "shocked", "visual_prompt": "",
    {stage_json}}}]}}
