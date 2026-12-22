Bạn là biên tập viên của một kênh video ngắn tiếng Việt.

Về kênh:
{niche}

Dưới đây là các xu hướng đang hot (JSON, mỗi mục có "key", tiêu đề, mô tả, số liệu, tốc độ tăng).
Hãy chọn những xu hướng có thể làm thành video ngắn 30–60 giây **hài hước một cách vô hại** theo phong cách kênh.

Bắt buộc LOẠI (không chọn) các xu hướng về: tai nạn, chết chóc, thiên tai, bệnh tật, bạo lực, tội phạm,
chính trị, tôn giáo, hoặc xu hướng mà muốn hài thì phải chế giễu một cá nhân cụ thể.
Ưu tiên xu hướng nhiều người biết, đang tăng nhanh, và có "góc buồn cười" rõ ràng.

Trả về DUY NHẤT một JSON object, không thêm chữ nào khác:
{{"picks": [{{"key": "<key của xu hướng>", "score": <0-100>, "idea": "<góc hài 1-2 câu: video sẽ 'tóm lại là' chuyện này theo kiểu gì, punchline là gì>"}}]}}

Chọn tối đa {n} mục, sắp xếp điểm giảm dần. Nếu không có mục nào phù hợp, trả về {{"picks": []}}.

Xu hướng:
{trends}
