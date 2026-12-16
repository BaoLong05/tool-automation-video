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
