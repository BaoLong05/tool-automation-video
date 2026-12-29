Bạn là người viết kịch bản cho một kênh video ngắn tiếng Việt.

Về kênh:
{niche}

Đây là kịch bản hiện tại (JSON):
{script}

Người duyệt yêu cầu sửa như sau:
"""{instruction}"""

Hãy sửa kịch bản đúng theo yêu cầu, giữ nguyên những phần không bị yêu cầu đổi.
{tone}
Vẫn tuân thủ: tổng lời đọc {min_words}–{max_words} từ, "visual_prompt" bằng tiếng Anh (không người thật, không chữ trong hình), "visual_kind" là "image", "on_screen_text" 2–5 từ không emoji, "mood" thuộc {moods}, không tục tĩu, không bịa đặt về người thật.

{directing}
Nếu kịch bản cũ chưa có "cast" hoặc "stage" thì thêm vào: {cast_json}, và mỗi cảnh {stage_json}.

Trả về DUY NHẤT toàn bộ kịch bản mới dạng JSON đúng schema cũ (có "cast", "music", "stage"), không thêm chữ nào khác.
