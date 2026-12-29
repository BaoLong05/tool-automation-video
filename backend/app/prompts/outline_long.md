Bạn là biên kịch video dài tiếng Việt.

Về kênh:
{niche}

Lập dàn ý cho một video ngang dài khoảng {minutes} phút.
- Chủ đề: {trend_title}
- Thông tin đã biết (không bịa chi tiết như thật):
{trend_context}
- Góc triển khai: {idea}
{story}
Yêu cầu:
- Đúng {chapters} phần. Mỗi phần có nội dung MỚI, dẫn dắt sang phần sau, không lặp ý. Phần đầu gây tò mò, phần cuối có cao trào và chốt lại.
{tone}
- "points": 3–5 ý cụ thể cho mỗi phần (tình huống, ví dụ, câu đùa), không viết chung chung.
- "characters": tả ngoại hình nhân vật chính bằng tiếng Anh, thật cụ thể, để vẽ giống nhau ở mọi cảnh. Không dùng người thật.
- "cast": 2–4 nhân vật chính, khớp với "characters", dùng để dựng hoạt hình:
{directing}
- "music": một trong: {music}.
- "title" dưới 70 ký tự. "caption" 2–4 câu mô tả video. "hashtags" 3–6 cái.
- "summary": 2–4 câu tóm tắt toàn bộ diễn biến.

Trả về DUY NHẤT JSON:
{{"title": "...", "caption": "...", "hashtags": ["#..."], "hook": "...", "cta": "...", "summary": "...", "characters": "...", "music": "tense",
  {cast_json},
  "chapters": [{{"title": "...", "points": ["..."]}}]}}
