# tool-automation-video
Tự động tìm topic thịnh hành → viết kịch bản → dựng video → duyệt → đăng (YouTube, Facebook Page, TikTok).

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

Mở 4 terminal trong VS Code, tất cả đứng ở thư mục gốc dự án:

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

# 4) Frontend  (terminal 4)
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
