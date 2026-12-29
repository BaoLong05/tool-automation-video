# tool-automation-video
Tự động tìm topic thịnh hành → viết kịch bản → dựng video → duyệt → đăng (YouTube, Facebook Page, TikTok).

## Giao diện

**Bảng sản xuất:** kéo thẻ sang cột kế tiếp để viết kịch bản, dựng video, duyệt.

![Bảng sản xuất kéo thả](docs/images/bang-san-xuat.png)

**Chủ đề & kịch bản:** nhập ý tưởng, chọn loại video và độ dài, AI viết kịch bản.

![Trang chủ đề và kịch bản](docs/images/chu-de-kich-ban.png)

**Xu hướng:** chủ đề đang lên từ YouTube và Google Trends, xếp theo tốc độ tăng.

![Trang xu hướng](docs/images/xu-huong.png)

## Module 1: Thu thập xu hướng (`trend_miner`)

| Nguồn | Cách lấy | Cần gì |
|---|---|---|
| `youtube` | YouTube Data API v3 (`chart=mostPopular`) | `YOUTUBE_API_KEY` |
| `google_trends` | RSS công khai của Google Trends | Không cần gì |
| `tiktok` | Trang công khai TikTok Creative Center, render bằng Crawl4AI, bóc bằng LLM | `LLM_PROVIDER`, `LLM_API_TOKEN` |

Chỉ cào trang công khai, không đăng nhập.

### Chạy

```powershell
.\.venv\Scripts\Activate.ps1
pip install -e .\skill          # một lần: cài Crawl4AI
copy .env.example .env          # rồi điền key vào .env
python -m trend_miner                                   # tất cả nguồn
python -m trend_miner --sources google_trends           # chỉ Google Trends
python -m trend_miner --sources youtube --limit 100 --region VN
```

Kết quả: `data/raw/{source}_{YYYYMMDD_HHmm}.jsonl`, mỗi dòng là một `TrendItem` (schema: `schemas/trend_item.json`).
Chạy định kỳ (vài giờ một lần) để tính được tốc độ tăng view/tìm kiếm.

## Ứng dụng web (backend + frontend)

```
docker-compose.yml   Postgres 16 (cổng 5434 trên máy, đổi bằng TAV_DB_PORT)
backend/             FastAPI + SQLModel + worker (APScheduler)
frontend/            Next.js + Tailwind + TanStack Query
```

### Chạy lần đầu

Mở 5 terminal trong VS Code, tất cả đứng ở thư mục gốc dự án:

```powershell
# 1) Database
docker compose up -d

# 2) Backend API  (terminal 2)
.\.venv\Scripts\Activate.ps1
pip install -r backend\requirements.txt      # một lần
uvicorn backend.app.main:app --reload --port 8000

# 3) Worker: chạy job + thu thập định kỳ  (terminal 3)
.\.venv\Scripts\Activate.ps1
python -m backend.app.worker

# 4) Bot Telegram  (terminal 4, xem mục "Bot Telegram" bên dưới)
.\.venv\Scripts\Activate.ps1
python -m backend.app.telegram_bot

# 5) Frontend  (terminal 5)
cd frontend
npm install                                   # một lần
copy .env.local.example .env.local
npm run dev
```

- Giao diện: http://localhost:3000
- Tài liệu API (Swagger): http://localhost:8000/docs
- Thêm các biến backend trong `.env.example` (`DATABASE_URL`, `CRAWL_INTERVAL_HOURS`, `CRAWL_SOURCES`…) vào file `.env` của bạn.

### API hiện có

| Method | Đường dẫn | Mô tả |
|---|---|---|
| GET | `/api/trends?source=&hours=48` | Trend mới nhất + tốc độ tăng/giờ |
| GET | `/api/trends/history?source=&item_id=` | Lịch sử một trend qua các lần thu thập |
| GET | `/api/trends/stats` | Số bản ghi và lần thu thập cuối theo nguồn |
| POST | `/api/jobs/crawl` | Tạo job thu thập `{ "sources": ["google_trends"] }` |
| GET | `/api/jobs`, `/api/jobs/{id}` | Danh sách / chi tiết job |
| POST | `/api/jobs/suggest` | Gợi ý chủ đề ngay `{ "n": 5 }` |
| GET | `/api/videos?status=` | Danh sách video |
| GET | `/api/videos/{id}` | Chi tiết video + các bản kịch bản |
| POST | `/api/videos/{id}/actions` | `{ "action": "make" \| "rewrite" \| "edit" \| "reject" \| "retry", "revision": 1, "instruction": "..." }` |
| PATCH | `/api/videos/{id}/script` | Sửa tay kịch bản (tạo bản mới) |
| GET | `/api/notifications?unread=true` | Thông báo + số chưa đọc |
| POST | `/api/notifications/read` | Đánh dấu đã đọc `{ "ids": [1,2] }` hoặc `{}` = tất cả |

## Module 2: Chủ đề → Kịch bản → Telegram (giai đoạn 1)

Thiết kế: `docs/superpowers/specs/2026-12-21-video-pipeline-design.md` · Kế hoạch: `docs/superpowers/plans/2026-12-21-phase1-plan.md`

Luồng: crawl xong → AI chọn chủ đề có thể làm hài (loại trend nhạy cảm) → bot nhắn từng chủ đề → bấm **Làm video này** → AI viết kịch bản → bot nhắn kịch bản → **reply bằng lời** để sửa, hoặc bấm **Viết lại / Bỏ**. Nút **Dựng video** sẽ hoạt động ở giai đoạn 2.

Cần trong `.env`: `LLM_PROVIDER`, `LLM_API_TOKEN` (AI viết kịch bản), `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` (dãy số, lấy từ @userinfobot). Prompt nằm ở `backend/app/prompts/`, sửa thoải mái. Mô tả kênh (niche) lưu trong bảng `channels`.

### Bot Telegram

```powershell
pip install -r backend\requirements.txt          # thêm litellm
python -m backend.app.telegram_bot --ping          # gửi 1 tin nhắn thử rồi thoát
python -m backend.app.telegram_bot                 # chạy bot (cần worker chạy song song)
```

Lệnh trong Telegram: `/trends`, `/status`, `/crawl`, `/suggest`, `/help`. Bot chỉ trả lời đúng `TELEGRAM_CHAT_ID`.
Nếu log báo lỗi **409**: token đang được một chương trình khác dùng (hoặc bot có webhook), tắt chương trình đó trước.

## Module 3: Dựng video tự động + Cài đặt AI (giai đoạn 2)

Luồng đầy đủ: **chủ đề** (từ trend hoặc ý tưởng của bạn) → **AI viết kịch bản** → bạn sửa/duyệt → **Dựng video** (giọng đọc → hình từng cảnh → ghép 1080×1920 có phụ đề chạy chữ) → **duyệt** trên web hoặc Telegram.

### Cài đặt AI ngay trên giao diện

Vào **Cài đặt AI & key** (http://localhost:3000/settings). Chọn nhà cung cấp, dán API key, bấm **Lưu** rồi **Kiểm tra**. Không cần sửa code hay `.env` (giá trị trong `.env` vẫn được dùng nếu trang Cài đặt để trống).

| Phần | Miễn phí | Trả phí (cần API key) |
|---|---|---|
| Viết content | Gemini / Groq (gói free, cần key miễn phí), Ollama chạy trên máy | Gói Claude Pro/Max (mặc định, không cần key), Claude API, OpenAI, OpenRouter… |
| Giọng đọc | Supertonic 3 chạy trên máy (10 giọng, tự tải ~130 MB lần đầu), VieNeu-TTS v3 (`pip install vieneu`, nên có GPU), Gemini TTS (gói free, cần key), Piper | Gemini TTS, ElevenLabs, Azure Speech, OpenAI TTS |
| Hình ảnh | Phim hoạt hình kịch tính vẽ trên máy (mặc định, không cần GPU), linh vật kiểu cũ, ComfyUI trên máy | OpenAI Images, Replicate |
| Clip video AI | (tắt) | Replicate (model text-to-video tùy chọn) |

- **ComfyUI:** mở ComfyUI trước, nhập tên checkpoint (vd `dreamshaper_8.safetensors`). Muốn dùng workflow riêng: Export (API) trong ComfyUI rồi nhập đường dẫn file, dùng `%PROMPT%`, `%NEGATIVE%`, `%SEED%`, `%WIDTH%`, `%HEIGHT%`, `%CHECKPOINT%` làm chỗ điền.
- **Nhạc nền:** bỏ file mp3/wav vào `data/music/` (nhạc bạn có quyền dùng), mỗi video chọn ngẫu nhiên một bài; không có thì dùng nhạc nhẹ tự tạo.
- Video lưu ở `data/videos/{id}/r{bản}/final.mp4`, xem trên trang **Video** / **Hàng chờ duyệt**, hoặc nhận qua Telegram.

### Dùng gói Claude Pro/Max (không cần API key)

Tool gọi Claude Code đã đăng nhập trên máy bạn. Cài một lần trong PowerShell:

```powershell
irm https://claude.ai/install.ps1 | iex
claude auth login          # mở terminal mới, đăng nhập bằng tài khoản có gói Pro
```

Khởi động lại backend và worker, vào **Cài đặt AI & key** → **AI viết content**, chọn **Claude - gói Pro/Max của bạn**, bấm **Lưu** rồi **Kiểm tra**.

- Dùng chung hạn mức với lúc bạn chat Claude. Hết hạn mức thì tool báo Telegram một lần, tự thử lại mỗi 30 phút trong 24 giờ.
- API key đã lưu vẫn được giữ. Muốn dùng lại thì chọn **Claude API** trong cùng ô đó.
- Đăng nhập có thời hạn: xem bằng `claude auth status --text`, hết hạn thì chạy lại `claude auth login`.
- Chỉ dành cho bạn tự dùng. Nếu bán hoặc cho người khác dùng tool, phải chuyển sang API key.
- Nguồn trend `tiktok` (mặc định tắt) vẫn cần `LLM_API_TOKEN`.

### Tiết kiệm tiền AI

- Thu thập trend (YouTube, Google Trends) không dùng AI. Nguồn TikTok có dùng AI để đọc trang.
- **Chọn chủ đề** dùng model rẻ (mặc định `claude-haiku-5-5` với Claude), tối đa 12 giờ một lần, mỗi trend chỉ gửi một lần. Chỉnh ở Cài đặt → AI viết content; đặt 0 để tắt tự động.
- **Viết / sửa kịch bản** dùng `claude-sonnet-5-6`, chỉ chạy khi bạn yêu cầu.

### Phim hoạt hình kịch tính

Claude viết kịch bản như đạo diễn: khai báo **dàn nhân vật** (`cast`) và chỉ đạo từng cảnh (`stage`): bối cảnh, ánh sáng, máy quay, ai làm gì, cảm xúc đổi ra sao khi có cú lật, hiệu ứng. Máy của bạn dựng thành phim, không cần GPU, không tốn API:

- Mỗi cảnh tự cắt thành nhiều cú máy 1,5–3 giây theo chỗ ngắt của giọng đọc (toàn cảnh, cận mặt, phản ứng).
- Nhân vật cử động, chớp mắt, nhép miệng theo giọng đọc. Chữ đập vào màn hình đúng lúc cao trào.
- Tiếng động và nhạc nền tự tạo theo câu chuyện. Có file trong `data/music/` thì dùng file đó.

Chỉnh ở **Cài đặt**: *Giọng kể chuyện* (kịch tính, hồi hộp, hài) và *Hình minh họa*. Ở trang **Chủ đề & kịch bản** sửa được bối cảnh, ánh sáng, máy quay từng cảnh. Kịch bản cũ vẫn dựng được (tool tự đoán bối cảnh), nhưng nên bấm **Viết lại** để có chỉ đạo đầy đủ.

Thêm bối cảnh: `backend/app/media/sets.py`; nhân vật, động tác: `toon.py`; từ vựng cho Claude: `direction.py`.

### Dùng kịch bản có sẵn

**Chủ đề & kịch bản** → **Kịch bản có sẵn**: dán cả kịch bản, xem tool hiểu thành mấy cảnh, dài bao lâu, rồi bấm **Dùng kịch bản này**. Lời đọc giữ nguyên từng chữ; Claude chỉ chọn nhân vật, bối cảnh, máy quay (khoảng 14 cảnh mỗi lượt gọi).

- Kịch bản chia cảnh: mỗi cảnh bắt đầu bằng `Cảnh 1`, có `Lời đọc:`, không bắt buộc `Prompt:`, `Âm thanh:`, `Chữ trên màn hình:`. Tool tự tạo tiếng động nên bỏ qua phần `Âm thanh:`.
- Văn bản thường: tool tự chia cảnh theo đoạn và câu.
- Nút **Chỉ đạo lại hình** đổi hình, không đổi lời. Muốn sửa lời thì sửa tay từng cảnh hoặc nhờ AI sửa bằng lời.

### Giọng đọc và chất giọng

**Cài đặt** → **Giọng đọc**: chọn giọng, rồi chọn **Chất giọng** (kể chuyện, trailer phim, hồi hộp, phát thanh viên, trẻ trung). Bấm **Nghe thử** để so sánh. Chất giọng áp dụng cho mọi nhà cung cấp; giọng Supertonic còn được đọc từng câu, có khoảng nghỉ và nhịp riêng.

**Vbee:** chọn *Vbee* ở ô Giọng đọc, tạo ứng dụng tại https://studio.vbee.vn/apps rồi dán App ID và Token. API cần gói trả phí của Vbee. Giọng khác trong tài khoản: dán mã giọng vào ô *Mã giọng Vbee khác*.

### Các trang

- **Bảng sản xuất** (`/board`): kéo thẻ sang cột kế tiếp để chạy bước đó (viết kịch bản, dựng, duyệt), kéo vào ô dưới cùng để bỏ (có nút Lấy lại). Mỗi thẻ cũng có nút bấm nếu không muốn kéo.
- **Sáng / tối / theo máy** và 6 bộ màu: chọn ở cuối thanh bên, trình duyệt tự nhớ.

- **Chủ đề & kịch bản:** nhập ý tưởng của bạn hoặc lấy gợi ý từ trend; kéo thả đổi thứ tự cảnh, thêm/xóa cảnh; sửa từng cảnh (lời đọc, chữ trên màn hình, biểu cảm linh vật, mô tả hình); nhờ AI sửa bằng lời; bấm **Dựng video**.
- **Video:** tiến độ từng video, dựng lại, tải về.
- **Hàng chờ duyệt:** xem video, sửa tiêu đề/caption/hashtag, **Duyệt / Dựng lại / Bỏ**, hoặc yêu cầu AI sửa nội dung.
- **🔔 Thông báo** ở thanh bên.

Worker phải chạy (`python -m backend.app.worker`) thì mới viết kịch bản và dựng video được.

## Module 4: Định dạng, đăng bài và lịch tự động

| Loại video | Khung | Độ dài |
|---|---|---|
| TikTok | dọc 9:16 | 20–60 giây |
| YouTube Shorts, Facebook Reels | dọc 9:16 | 20–45 giây, mặc định 30 |
| YouTube dài, Facebook dài | ngang 16:9 | 5–20 phút, mặc định 8 |

Số liệu nằm ở `backend/app/services/formats.py`. Video dài được viết theo dàn ý rồi từng phần; sai độ dài thì AI được yêu cầu viết lại một lần. Dựng mất gần bằng độ dài video.

- **Kênh kết nối** (`/accounts`): hướng dẫn lấy mã và kết nối YouTube, Facebook Page, TikTok. Token lưu trong bảng `platform_accounts` trên máy.
- **Tự động mỗi ngày** (`/autopilot`): số video/ngày, khung giờ, loại video, nội dung (xu hướng, chủ đề, phim nhiều tập), kênh đăng, chờ duyệt hoặc tự đăng. Worker phải chạy liên tục. Lịch tự tạm dừng khi tồn quá nhiều video chưa duyệt hoặc lỗi.
- Telegram: `/auto` xem lịch, `/auto_on`, `/auto_off` bật, tắt tất cả.
- Múi giờ của lịch: `TZ_NAME` trong `.env` (mặc định `Asia/Ho_Chi_Minh`).
- Đăng lỗi thì không tự đăng lại, để tránh đăng trùng. Kiểm tra kênh rồi bấm **Thử lại**; kênh nào đã lên thì được bỏ qua.
- Database cũ tự được thêm cột mới khi khởi động (`add_missing_columns` trong `db.py`).

### Đưa video làm sẵn vào hàng chờ duyệt

```powershell
python -m backend.app.demo_video --video data/demo/meo_cam.mp4 --script data/demo/meo_cam.json --format youtube_long
```
Bot đang chạy sẽ gửi video lên Telegram với nút **✅ Duyệt / 🗑 Bỏ**.

### Test

```powershell
pip install pytest
python -m pytest tests
```
