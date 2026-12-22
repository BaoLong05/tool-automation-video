# Thiết kế: Dây chuyền Trend → Kịch bản → Video → Duyệt → Đăng (điều khiển qua Web + Telegram)

Ngày: 2026-12-21 · Trạng thái: chờ chủ dự án duyệt

## 1. Ý định và lý do

Repo `tool-automation-video` đã thu thập được xu hướng (YouTube, Google Trends, TikTok Creative Center) vào Postgres, có worker chạy job và giao diện web. Bước tiếp theo là biến xu hướng thành video ngắn đăng lên các nền tảng, với mục đích **kiếm tiền từ việc sản xuất video đều đặn** mà chủ dự án chỉ cần **chọn và duyệt**.

Chủ dự án không phải lúc nào cũng mở trang web, nên **Telegram là kênh điều khiển thứ hai ngang hàng với web**: nhận thông báo, bấm duyệt, và **sửa nội dung bằng cách reply tin nhắn bằng lời thường** (AI hiểu và sửa).

## 2. Mục tiêu / Không làm / Phản mục tiêu

**Mục tiêu**
- Từ trend đã thu thập → gợi ý chủ đề → kịch bản → video dọc hoàn chỉnh → duyệt → đăng.
- Mọi bước cần quyết định của người đều làm được trên **cả web lẫn Telegram**, trạng thái luôn đồng bộ.
- Sửa kịch bản/tiêu đề/caption bằng cách **reply tin nhắn Telegram bằng ngôn ngữ tự nhiên**; bot gửi lại bản mới để duyệt.
- Phần hình do **AI tạo, chạy local trên GPU của chủ dự án** (không thuê dịch vụ dựng video, không trả tiền theo video cho phần hình).
- Thông báo trong phần mềm (chuông + danh sách) và qua Telegram.

**Không làm (ở bản này)**
- Video dài ngang, video có người thật lộ mặt.
- Đăng Facebook/TikTok tự động (để giai đoạn sau, vì quy trình duyệt app của hai nền tảng lâu).
- Nhiều người dùng, phân quyền.
- Triển khai lên server/cloud (vẫn chạy trên máy cá nhân như hiện tại).

**Phản mục tiêu (dù chạy được vẫn là thất bại)**
- Video được đăng mà chủ dự án **chưa bấm duyệt** bản cuối cùng.
- Dùng lại clip, hình, nhạc của video trend (trend chỉ là **nguồn ý tưởng**; nội dung phải tự tạo).
- Bot phản hồi hoặc gửi dữ liệu cho bất kỳ chat nào ngoài `TELEGRAM_CHAT_ID` của chủ dự án.
- Sản xuất hàng loạt nội dung gần giống nhau (rủi ro bị nền tảng tắt kiếm tiền); mỗi video phải có kịch bản riêng.

## 3. Ràng buộc

- **Máy chạy:** Windows, Python venv (PowerShell), Postgres 16 trong Docker (cổng 5434), Next.js chạy `npm run dev`. Không có địa chỉ public → Telegram dùng **long polling**, không dùng webhook.
- **GPU:** NVIDIA GeForce RTX 2060 **6 GB VRAM** (card AMD tích hợp 486 MB không dùng). Với 6 GB, tạo clip video AI local không thực tế (chậm, độ phân giải thấp, dễ tràn bộ nhớ) → **phần hình dùng ảnh AI local**; tạo ảnh chạy ở chế độ tiết kiệm VRAM. Chỉ một GPU → các tác vụ GPU (tạo ảnh, tạo video, Whisper) chạy **tuần tự**, không song song.
- **Stack có sẵn, phải dùng tiếp:** FastAPI + SQLModel + APScheduler worker (`backend/app`), bảng `jobs` làm hàng đợi (`claim_next_job` với `SKIP LOCKED`), `trend_miner` + `TrendSnapshot`, Next.js 16.5 + Tailwind 4 + TanStack Query (`frontend/`). `frontend/AGENTS.md`: phải đọc docs Next.js đi kèm trong `node_modules/next/dist/docs/` trước khi viết code frontend.
- **AI văn bản:** dùng chung cấu hình LiteLLM sẵn có (`LLM_PROVIDER`, `LLM_API_TOKEN`).
- **Ngôn ngữ nội dung:** tiếng Việt, region mặc định VN.
- **Không tạo hình người thật có thể nhận diện** (người nổi tiếng, chính trị gia…). Prompt tạo hình luôn mô tả nhân vật chung chung; LLM viết kịch bản được dặn không gán lời nói hay hành động bịa đặt cho người thật.
- **Remotion:** miễn phí cho cá nhân và công ty nhỏ; nếu sau này quy mô vượt ngưỡng giấy phép của Remotion thì cần mua license. Làm theo skill `.agents/skills/remotion-best-practices` (chỉ render khi được yêu cầu rõ trong lúc phát triển; mở Studio để xem trước).
- Giới hạn Telegram Bot API: file gửi qua bot tối đa khoảng 50 MB → video xem trước phải nằm dưới mức này (nếu vượt, gửi bản nén nhẹ hoặc ảnh thumbnail + link web).

## 4. Các hướng đã cân nhắc

| Hướng | Mô tả | Đánh đổi | Kết quả |
|---|---|---|---|
| **1. Mở rộng worker sẵn có + Remotion ghép + AI local tạo hình** | Thêm loại job mới vào worker; bot Telegram là một tiến trình Python; Remotion ghép video | Không thêm hệ thống mới, tận dụng code/skill có sẵn, không phí theo video; phải tự code phần ghép, render tốn tài nguyên máy | **Được chọn** |
| 2. Thêm n8n làm bộ điều phối | n8n gọi API FastAPI từng bước, dùng node Telegram của n8n | Trực quan; nhưng hai bộ điều phối song song (n8n + bảng `jobs`) dễ lệch trạng thái, sửa-bằng-reply khó viết trong n8n | Loại |
| 3. Thuê dịch vụ dựng video (Creatomate, Shotstack…) | Gửi JSON, nhận MP4 | Nhanh có video; trả tiền theo video, template bị giới hạn | Chủ dự án loại: muốn AI tự dựng |

Trong hướng 1, phần hình có 3 lựa chọn: ảnh AI + chuyển động Remotion, clip video AI qua API trả phí, **mô hình video mã nguồn mở chạy local**. Chủ dự án chọn chạy local; sau khi biết card là RTX 2060 6 GB, chủ dự án chốt **(A) chỉ ảnh AI local + chuyển động Remotion**, clip AI local là tùy chọn thử nghiệm mặc định tắt, bật khi nâng cấp card (≥16 GB) chỉ bằng đổi workflow ComfyUI.

## 5. Thiết kế

### 5.0 Chủ đề kênh và phong cách

Chủ dự án muốn **video vui nhộn**, lấy cảm hứng từ kênh YouTube **Vui Vẻ (@VuiVe)**. Theo những gì tìm được, đó là kênh tiếng Việt kiểu "tóm lại là…": đơn giản hóa và bình luận một chủ đề bằng giọng hài hước.

- **Cách biến trend thành video:** lấy một trend đang hot rồi "tóm lại là…" chuyện đó theo kiểu hài: giải thích vì sao nó hot, bình luận dí dỏm, có một cú twist hoặc punchline ở cuối.
- **Hình ảnh:** phong cách hoạt hình 2D phẳng, đơn giản, đồng nhất giữa các video (một "style prompt" cố định cho cả kênh, lưu trong `channels.style`). Có thể có **một nhân vật linh vật riêng** của kênh, thiết kế mới hoàn toàn, để người xem nhận ra kênh. Phong cách này hợp với ảnh tạo trên 6 GB VRAM.
- **Không sao chép kênh Vui Vẻ:** không dùng tên, nhân vật, câu cửa miệng đặc trưng hay hình ảnh nhận diện của họ. Chỉ học tinh thần chung (đơn giản, hài, dễ hiểu).
- **Chấm chủ đề (`suggest_topics`):** ưu tiên trend **có thể làm hài một cách vô hại**. Loại các trend về tai nạn, chết chóc, thiên tai, bệnh tật, chính trị, tôn giáo, và các trend chế giễu một cá nhân cụ thể.
- **Ngữ cảnh cho kịch bản:** để AI không chỉ dựa vào tiêu đề, bước `script` đưa vào mọi thông tin đã có của trend (mô tả, hashtag, danh mục; với Google Trends là các bài báo liên quan có trong RSS). Nếu ngữ cảnh quá ít, AI phải viết theo hướng bình luận hoặc hài chung, không bịa chi tiết như thật.

### 5.1 Định dạng video (mặc định, chủ dự án không phản đối)
- Dọc 9:16, 1080×1920, 30 fps, dài 30–60 giây.
- Giọng AI đọc tiếng Việt, mỗi cảnh có ảnh do AI tạo kèm chuyển động (zoom/lướt, chữ động), **phụ đề chạy theo từng chữ**, nhạc nền nhẹ (từ thư viện nhạc chủ dự án tự cung cấp trong `renderer/assets/music/`, không lấy từ trend).

### 5.2 Vòng đời một video (state machine)

```
suggested ──(chọn "Làm video này")──► scripting ──► script_ready
script_ready ──(reply sửa / "Viết lại")──► scripting ──► script_ready   (tạo revision mới)
script_ready ──("Dựng")──► producing (TTS → hình/clip → phụ đề) ──► rendering ──► review
review ──(reply sửa kịch bản)──► scripting … (phải dựng lại)
review ──(reply sửa tiêu đề/caption/hashtag)──► review                 (không cần dựng lại)
review ──("Đăng ngay" | "Hẹn giờ")──► approved/scheduled ──► publishing ──► published
bất kỳ ──(lỗi)──► failed  (nút "Thử lại" chạy lại đúng bước lỗi)
bất kỳ chưa đăng ──("Bỏ")──► rejected
```

Chỉ đúng hành động ở đúng trạng thái mới được chấp nhận (ví dụ bấm "Dựng" trên một revision cũ → từ chối và báo). Mỗi nút gắn với **video_id + revision**, nên nút trên tin nhắn cũ không làm hỏng bản mới.

### 5.3 Dữ liệu (bảng mới, thêm vào `backend/app/models.py`)

- **`videos`**: `id`, `channel_id`, `trend_source`, `trend_item_id` (trỏ về trend gốc), `status`, `current_revision`, `title`, `caption`, `hashtags` (JSON), `output_path`, `preview_path`, `duration_sec`, `scheduled_at`, `published` (JSON: nền tảng → id/URL), `error`, `created_at`, `updated_at`.
- **`video_revisions`**: `id`, `video_id`, `revision` (1, 2, 3…), `script` (JSON theo schema ở 5.4), `instruction` (yêu cầu sửa của người, null với bản đầu), `source` (`web` | `telegram` | `auto`), `created_at`.
- **`notifications`**: `id`, `kind` (`topics_suggested` | `script_ready` | `video_ready` | `published` | `job_failed`), `video_id` (nullable), `job_id` (nullable), `revision` (nullable), `text`, `read_at`, `telegram_message_id` (nullable), `created_at`. `telegram_message_id` là chìa khóa để biết người dùng **reply vào tin nhắn nào**.
- **`channels`**: `id`, `name`, `niche` (mô tả chủ đề kênh, đưa vào prompt chấm chủ đề và viết kịch bản), `style` (JSON: giọng đọc, template Remotion, màu), `platforms` (JSON, dùng ở giai đoạn 3). Bản đầu chỉ có **một kênh**, nhưng `videos.channel_id` có từ đầu để sau thêm kênh không phải đổi bảng.
- **`settings`** (key/value): bật/tắt từng loại thông báo, số chủ đề gợi ý mỗi lần, v.v.
- `jobs` giữ nguyên, thêm các giá trị `type` mới (5.5).

Bảng mới tạo bằng `SQLModel.metadata.create_all` như hiện tại (không đổi cột bảng cũ).

### 5.4 Schema kịch bản (LLM bắt buộc trả JSON này, validate bằng Pydantic; sai thì gọi lại tối đa 2 lần rồi báo lỗi)

```json
{
  "title": "…", "caption": "…", "hashtags": ["#…"],
  "hook": "câu mở đầu 1–2 giây",
  "scenes": [
    {"n": 1, "narration": "lời đọc tiếng Việt", "visual_prompt": "mô tả hình bằng tiếng Anh cho mô hình tạo hình",
     "visual_kind": "image" | "video", "on_screen_text": "chữ lớn trên màn hình (tùy chọn)"}
  ],
  "cta": "câu kêu gọi cuối video"
}
```

Mặc định 5–8 cảnh; tổng lời đọc nhắm 30–60 giây. Mặc định mọi cảnh là `visual_kind: "image"` (ảnh + chuyển động Remotion). `"video"` chỉ được dùng khi bật `VIDEO_MAX_SCENES_AS_CLIP > 0` (mặc định 0).

### 5.5 Các loại job mới trong worker

| `type` | Làm gì | Ghi chú |
|---|---|---|
| `suggest_topics` | Sau mỗi lần crawl, LLM chấm điểm các trend mới (độ hợp làm video ngắn, tốc độ tăng, chưa làm trước đó) → tạo `videos` trạng thái `suggested` cho top N (mặc định 5) → thông báo | Tự xếp sau mỗi job `crawl` thành công |
| `script` | Tạo kịch bản mới hoặc sửa theo `instruction` (đưa LLM kịch bản hiện tại + yêu cầu, nhận lại **toàn bộ** JSON mới) → revision mới → `script_ready` → thông báo | Dùng cho cả "Viết lại" lẫn reply sửa |
| `produce` | TTS từng cảnh → tạo ảnh/clip qua ComfyUI → Whisper lấy mốc thời gian từng chữ → ghi `props.json` cho Remotion | Dùng GPU, chạy tuần tự |
| `render` | Chạy Remotion render → `output.mp4` + bản xem trước nhẹ cho Telegram → `review` → thông báo kèm video | |
| `publish` | Upload lên nền tảng → `published` → thông báo kèm link | Giai đoạn 3 |

Worker chạy **hai làn**, mỗi làn xử lý một job một lúc: làn **gpu** (`produce`, `render`) và làn **light** (`crawl`, `suggest_topics`, `script`, `publish`). Mỗi loại job gắn với một làn; `claim_next_job` lọc theo làn. Nhờ vậy reply sửa kịch bản trên Telegram không phải chờ một lần render dài 10–40 phút, còn GPU vẫn chỉ chạy một việc tại một thời điểm.

Trong làn gpu: trước khi chạy Whisper, worker gọi endpoint giải phóng bộ nhớ của ComfyUI (`/free`) để tránh tràn VRAM. Lỗi hết VRAM hoặc ComfyUI không phản hồi được coi là lỗi tạm thời: thử lại tối đa 3 lần, cách nhau vài phút, rồi mới chuyển sang `failed`. Worker kiểm tra ComfyUI còn sống trước mỗi job gpu; nếu không thì báo qua thông báo `job_failed` kèm hướng dẫn mở ComfyUI. Thư mục làm việc mỗi video: `data/videos/{id}/r{revision}/` (audio, ảnh, clip, `props.json`, `output.mp4`).

### 5.6 Nhà cung cấp AI (đổi bằng cấu hình, mỗi loại một interface nhỏ trong `backend/app/services/ai/`)

- **Văn bản:** LiteLLM với `LLM_PROVIDER`/`LLM_API_TOKEN` sẵn có (có thể đặt riêng `SCRIPT_LLM_PROVIDER` nếu muốn dùng mô hình khác cho kịch bản).
- **Hình và clip:** **ComfyUI** chạy local (`http://127.0.0.1:8188`) làm lớp chạy mô hình. Worker gửi workflow JSON (lưu trong `backend/app/services/ai/comfy_workflows/`: một cho tạo ảnh, một cho tạo clip ngắn), điền prompt + kích thước 1080×1920 (hoặc tạo nhỏ rồi upscale), rồi chờ kết quả. Lý do chọn ComfyUI: chạy được hầu hết mô hình ảnh và video mã nguồn mở, đổi mô hình chỉ cần đổi workflow/model file, không đổi code. Mô hình cụ thể chọn theo VRAM của card.
- **Giọng đọc (TTS):** chủ dự án chọn **chạy local** (miễn phí). Interface `synthesize(text, voice) -> wav`, chọn bằng `TTS_PROVIDER`; bản đầu cài một mô hình TTS tiếng Việt mã nguồn mở chạy trên GPU (người làm chọn mô hình nghe tốt nhất và vừa 6 GB, cho phép chạy CPU nếu chậm chấp nhận được). Vẫn giữ interface để sau đổi sang dịch vụ trả phí chỉ bằng cấu hình. Trong làn gpu, các bước chạy **lần lượt và giải phóng VRAM giữa các bước**: TTS → giải phóng → tạo ảnh (ComfyUI) → `/free` → Whisper.
- **Phụ đề:** `faster-whisper` chạy trên GPU để lấy mốc thời gian từng chữ từ chính file giọng đọc.

### 5.7 Ghép video: `renderer/` (dự án Remotion mới ở gốc repo)

- Một composition `ShortVideo` (1080×1920, 30 fps) nhận `props.json`: danh sách cảnh (đường dẫn hình/clip, thời lượng = độ dài audio của cảnh), audio từng cảnh, mốc thời gian từng chữ, `on_screen_text`, nhạc nền.
- Ảnh: hiệu ứng zoom/lướt chậm (Ken Burns). Clip: phát nguyên, cắt hoặc lặp cho khớp thời lượng. Chuyển cảnh nhẹ. Phụ đề kiểu "karaoke", chữ đang đọc được tô sáng.
- Worker gọi `npx remotion render ShortVideo <out> --props=<props.json>` như một tiến trình con.
- Làm theo skill `remotion-best-practices` (các phần create, captions, render).

### 5.8 Bot Telegram: tiến trình riêng `python -m backend.app.telegram_bot`

Tách khỏi worker vì worker có thể bận render nhiều phút, còn bot phải phản hồi ngay. Bot **không tự chạy việc nặng**: nó chỉ đọc/ghi DB qua cùng các hàm service mà API web dùng (tạo job, đổi trạng thái).

- **Bảo mật:** chỉ xử lý update từ đúng `TELEGRAM_CHAT_ID`; mọi chat khác bị bỏ qua và không phản hồi.
- **Gửi đi:** một vòng lặp trong bot đọc các `notifications` chưa gửi Telegram → gửi → lưu `telegram_message_id`. (Worker và API chỉ ghi `notifications`; bot là nơi duy nhất nói chuyện với Telegram.)
- **Nút bấm (inline keyboard):** `callback_data` dạng `act:<video_id>:<revision>`. Các nút: "Làm video này", "Bỏ" (chủ đề); "Dựng", "Viết lại", "Bỏ" (kịch bản); "Đăng ngay", "Hẹn giờ", "Bỏ" (video); "Thử lại" (lỗi). Bấm xong, bot sửa tin nhắn gốc để hiện kết quả ("Đã chuyển sang dựng…"), tránh bấm hai lần.
- **Reply để sửa (đã chốt hướng A):** khi người dùng reply một tin nhắn, bot tra `notifications.telegram_message_id` → ra video + revision + loại tin:
  - Reply vào **kịch bản** → job `script` với `instruction` = nội dung reply.
  - Reply vào **video** → LLM phân loại yêu cầu: chỉ sửa tiêu đề/caption/hashtag (sửa ngay, giữ `review`, gửi lại caption mới) hoặc sửa nội dung (job `script`; khi có kịch bản mới, người dùng bấm "Dựng" để dựng lại).
  - Reply vào tin không gắn video, hoặc revision đã cũ → bot trả lời giải thích ngắn.
  - Bot luôn gửi lại bản mới kèm nút duyệt; không có gì đi tiếp nếu chưa bấm.
- **Lệnh:** `/trends` (top xu hướng mới nhất, từ `latest_trends`), `/status` (job đang chạy, video chờ duyệt), `/crawl` (tạo job crawl ngay).
- **Hẹn giờ:** "Hẹn giờ" đưa ra vài lựa chọn nhanh (tối nay 20:00, mai 11:30, mai 20:00 giờ VN) và chấp nhận reply giờ bằng lời ("mai 7h tối").

### 5.9 Web

- **API mới** (`backend/app/api/`): `GET /api/videos`, `GET /api/videos/{id}` (kèm các revision), `POST /api/videos/{id}/actions` (cùng tập hành động như nút Telegram), `PATCH /api/videos/{id}/script` (sửa tay trên web, tạo revision mới), `GET /api/notifications`, `POST /api/notifications/read`, file tĩnh `GET /media/videos/{id}/…` để xem trước.
- **Trang Topic & kịch bản:** danh sách chủ đề gợi ý + chọn từ bảng trend; xem/sửa kịch bản theo từng cảnh; lịch sử revision.
- **Trang Video:** tiến độ từng bước (TTS, hình, phụ đề, render), nút "Dựng lại".
- **Trang Hàng chờ duyệt:** xem video, sửa caption/hashtag, chọn giờ đăng, bấm Duyệt.
- **Chuông thông báo** ở `Sidebar` với số tin chưa đọc.

### 5.10 Cấu hình mới trong `.env.example`

`TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `SCRIPT_LLM_PROVIDER` (tùy chọn), `TTS_PROVIDER` (+ key nếu dùng API), `COMFYUI_URL`, `WHISPER_MODEL`, `SUGGEST_TOPICS_N`, `VIDEO_MAX_SCENES_AS_CLIP`, `MEDIA_DIR` (mặc định `data/videos`), các biến YouTube OAuth (giai đoạn 3).

### 5.11 Đăng (giai đoạn 3)

YouTube Data API `videos.insert` với OAuth của kênh chủ dự án. Cần lưu ý: quota theo ngày (mỗi lần upload tốn nhiều quota) và project Google Cloud chưa qua audit có thể chỉ được đăng ở chế độ private. Trang **Kênh kết nối** để kết nối OAuth và xem quota. Facebook Page và TikTok để giai đoạn 4.

## 6. Giai đoạn

1. **Kịch bản + Telegram:** bảng mới, `suggest_topics`, `script` (kèm sửa bằng reply), bot Telegram (thông báo, nút, reply, lệnh), API videos/notifications, trang Topic & kịch bản, chuông thông báo. *Xong khi:* nhận chủ đề trên Telegram → bấm làm → nhận kịch bản → reply "viết hài hơn" → nhận bản mới.
2. **Dựng video:** ComfyUI (ảnh + clip), TTS, Whisper, `renderer/` Remotion, job `produce`/`render`, trang Video và Hàng chờ duyệt, gửi video xem trước qua Telegram. *Xong khi:* bấm "Dựng" → nhận video dọc hoàn chỉnh trên Telegram.
3. **Đăng YouTube + hẹn giờ + trang Kênh kết nối.**
4. Facebook Page, TikTok.

## 7. Để lại cho người làm

- Thư viện Telegram (gọi Bot API bằng `requests` hay dùng `python-telegram-bot`), miễn là long polling và lọc chat id.
- Nội dung prompt cho chấm chủ đề, viết kịch bản, phân loại yêu cầu sửa (prompt để thành file riêng, dễ chỉnh).
- Chi tiết workflow ComfyUI và mô hình cụ thể theo VRAM; cách upscale.
- Giao diện template Remotion (font, màu, hiệu ứng), miễn đúng 5.1 và 5.7.
- Cách dọn file media cũ.
- Hướng dẫn cài ComfyUI + tải mô hình trong README.
- Test: viết test cho state machine, parse/validate kịch bản và việc ánh xạ reply → video/revision.

## 8. Các quyết định do Claude đưa ra (chủ dự án chưa xác nhận riêng)

- Worker chạy hai làn (gpu / light) để việc sửa kịch bản không chờ render.
- Bảng `channels` và cột `videos.channel_id` có từ đầu, bản đầu chỉ dùng một kênh.
- Gọi `/free` của ComfyUI trước Whisper; lỗi VRAM/ComfyUI thử lại 3 lần.
- Cài đặt ComfyUI và tải mô hình được viết thành hướng dẫn trong README (thuộc phạm vi giai đoạn 2), worker không tự khởi động ComfyUI.
- Không tạo hình người thật có thể nhận diện.

- Bot là tiến trình riêng, chỉ bot nói chuyện với Telegram; worker/API chỉ ghi bảng `notifications`.
- ComfyUI làm lớp chạy mô hình ảnh/video local.
- Nhạc nền lấy từ thư mục nhạc chủ dự án tự cung cấp.
- Reply vào video: LLM tự phân loại sửa caption hay sửa nội dung.
- Đăng tự động bắt đầu từ YouTube.
- Giữ video ngắn dọc 30–60 giây dù kênh tham khảo có thể làm video dài hơn: nhanh ra video, nhẹ cho 6 GB; template Remotion để sẵn khả năng thêm composition 16:9 sau.
- Phong cách hoạt hình 2D phẳng + linh vật riêng; danh sách loại trend nhạy cảm.
- Ngữ cảnh cho kịch bản lấy từ dữ liệu trend đã thu thập (không cào thêm web ở bản đầu).

## 9. Cập nhật 2026-12-22 (theo yêu cầu chủ dự án)

- **Hai chế độ trong cùng hệ thống, chọn trên trang Cài đặt:** miễn phí (Piper, linh vật vẽ sẵn hoặc ComfyUI, Gemini/Groq free hoặc Ollama) và trả phí (OpenAI TTS, OpenAI Images, Replicate cho ảnh và clip video AI, mọi LLM qua LiteLLM).
- **API key và nhà cung cấp lưu trong bảng `settings`**, nhập/đổi/xóa/kiểm tra trên trang **Cài đặt AI & key**; secret luôn hiển thị ẩn; `.env` chỉ là giá trị dự phòng. Token và chat ID Telegram cũng đặt được ở đây (khởi động lại bot sau khi đổi).
- **Ghép video bằng Python** (Pillow + OpenCV + ffmpeg từ `imageio-ffmpeg`) thay cho Remotion: chạy thẳng trên Windows, không cần trình duyệt, nhanh. Mục 5.7 về Remotion không còn áp dụng.
- Phụ đề dùng mốc thời gian ước lượng theo độ dài chữ (chưa dùng Whisper).
- Video "từ ý tưởng của tôi" (không cần trend): `POST /api/videos`.
- n8n: hoãn tích hợp; khi làm sẽ đứng ở rìa (webhook sự kiện, chỉ gửi Telegram, nhận trend qua API), không đổi trạng thái video.
- Chưa làm: đăng tự động (giai đoạn 3).

## 10. Cập nhật 2026-12-22: đa nền tảng và tự động (theo yêu cầu chủ dự án)

- Năm định dạng (TikTok, YouTube Shorts, YouTube dài, Facebook Reels, Facebook dài); video ngang và video dài không còn nằm trong "Không làm".
- Đăng qua API chính thức: YouTube, Facebook Page, TikTok (mặc định gửi bản nháp vì app chưa kiểm duyệt chỉ đăng được riêng tư).
- Lịch mỗi ngày. Nguyên tắc "không đăng khi chưa duyệt" vẫn là mặc định; chủ dự án có thể bật "tự đăng" cho từng lịch.
- Không bao giờ tự đăng lại một lần tải lên bị ngắt.
