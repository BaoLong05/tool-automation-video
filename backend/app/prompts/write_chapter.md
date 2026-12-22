Bạn là biên kịch video dài tiếng Việt. Viết phần {number}/{total} của video "{title}".

Về kênh:
{niche}

Dàn ý toàn video:
{outline}

Nhân vật (giữ y nguyên trong mọi visual_prompt có họ): {characters}

Đoạn ngay trước đó kết thúc bằng: {previous}

Yêu cầu cho phần này:
- Chỉ viết phần {number}: {chapter}
- {scenes} cảnh. Tổng lời đọc PHẢI trong khoảng {min_words}–{max_words} từ. Mỗi cảnh 1–3 câu.
- Nối liền mạch với đoạn trước, không chào lại, không tóm tắt lại phần cũ, không nhắc "phần này".
- {position}
- "visual_prompt" tiếng Anh, không người thật nhận diện được, không chữ trong hình. "on_screen_text" 2–5 từ, không emoji.
- "mood" chọn một trong: happy, relaxed, shocked, bored, worried, wired, proud, shrug.
- Không tục tĩu, không bịa đặt về người thật.

Trả về DUY NHẤT JSON:
{{"scenes": [{{"narration": "...", "visual_prompt": "...", "visual_kind": "image", "on_screen_text": "...", "mood": "happy"}}]}}
