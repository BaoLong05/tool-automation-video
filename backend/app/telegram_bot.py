"""Telegram bot: the second control panel next to the web app.

Run from the project root in its own terminal:

    python -m backend.app.telegram_bot          # run the bot
    python -m backend.app.telegram_bot --ping   # send one test message with a test button, then exit

Only this process talks to Telegram. The worker and the API only write rows to `notifications`;
the bot sends the pending ones, and turns button presses and replies into actions.
It answers only TELEGRAM_CHAT_ID; every other chat is ignored.
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
import threading
import time
import traceback
from typing import Any

import requests
from sqlmodel import Session, func, select

from .config import ROOT, CRAWL_LIMIT, CRAWL_SOURCES, REGION, SUGGEST_TOPICS_N, TELEGRAM_POLL_TIMEOUT
from .db import engine, init_db
from .models import Autopilot, Job, Notification, Video
from .services import formats
from .services import settings as cfg
from .services.actions import STATUS_VI, ActionError, apply_action
from .services.trends import latest_trends

log = logging.getLogger("telegram")

HELP = (
    "🤖 Bot Auto Video\n\n"
    "Bot sẽ tự nhắn khi có chủ đề mới, kịch bản xong hoặc có lỗi. Bấm nút dưới tin nhắn để duyệt.\n"
    "↩️ Muốn sửa: reply vào tin kịch bản bằng lời thường, ví dụ \"hài hơn\", \"bỏ cảnh 3\", \"đổi tiêu đề\".\n\n"
    "Lệnh:\n"
    "/trends - xu hướng mới nhất\n"
    "/status - việc đang chạy và video chờ duyệt\n"
    "/crawl - thu thập xu hướng ngay\n"
    "/suggest - gợi ý chủ đề ngay từ xu hướng đã có\n"
    "/auto - lịch tự động mỗi ngày\n"
    "/auto_off - dừng tất cả lịch tự động\n"
    "/help - hướng dẫn"
)


class TelegramError(RuntimeError):
    def __init__(self, msg: str, status: int | None = None):
        super().__init__(msg)
        self.status = status


class TelegramAPI:
    def __init__(self, token: str):
        self.base = f"https://api.telegram.org/bot{token}"
        self.http = requests.Session()

    def call(self, method: str, http_timeout: float = 30, **params: Any) -> Any:
        try:
            r = self.http.post(f"{self.base}/{method}", json=params, timeout=http_timeout)
        except requests.RequestException as e:  # never print the URL: it contains the token
            raise TelegramError(f"{method}: lỗi mạng {type(e).__name__}") from None
        return self._result(method, r)

    def call_multipart(self, method: str, files: dict, http_timeout: float = 300, **params: Any) -> Any:
        """Upload files (sendVideo, sendDocument). Nested params are sent as JSON strings."""
        data = {k: json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else str(v)
                for k, v in params.items()}
        handles = {k: open(path, "rb") for k, path in files.items()}
        try:
            r = self.http.post(f"{self.base}/{method}", data=data, files=handles, timeout=http_timeout)
        except requests.RequestException as e:
            raise TelegramError(f"{method}: lỗi mạng {type(e).__name__}") from None
        finally:
            for h in handles.values():
                h.close()
        return self._result(method, r)

    @staticmethod
    def _result(method: str, r) -> Any:
        data = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        if not data.get("ok"):
            raise TelegramError(f"{method}: {data.get('description') or r.status_code}", r.status_code)
        return data["result"]


# ---------- buttons ----------
def _btn(text: str, action: str, video_id: int, revision: int = 0) -> dict:
    return {"text": text, "callback_data": f"a:{action}:{video_id}:{revision}"}


def keyboard_for(n: Notification) -> dict | None:
    v, r = n.video_id, n.revision or 0
    if v is None:
        return None
    if n.kind == "topic_suggested":
        rows = [[_btn("✅ Làm video này", "make", v), _btn("🗑 Bỏ", "reject", v)]]
    elif n.kind == "script_ready":
        rows = [[_btn("🎬 Dựng video", "build", v, r)],
                [_btn("🔄 Viết lại", "rewrite", v, r), _btn("🗑 Bỏ", "reject", v, r)]]
    elif n.kind == "video_ready":
        rows = [[_btn("✅ Duyệt", "approve", v, r)],
                [_btn("🔁 Dựng lại", "rebuild", v, r), _btn("🗑 Bỏ", "reject", v, r)]]
    elif n.kind == "job_failed":
        rows = [[_btn("🔁 Thử lại", "retry", v), _btn("🗑 Bỏ", "reject", v)]]
    else:
        return None
    return {"inline_keyboard": rows}


def parse_callback(data: str) -> tuple[str, int, int] | None:
    parts = (data or "").split(":")
    if len(parts) != 4 or parts[0] != "a":
        return None
    try:
        return parts[1], int(parts[2]), int(parts[3])
    except ValueError:
        return None


# ---------- commands ----------
def _num(v) -> str:
    return f"{v:,}".replace(",", ".") if isinstance(v, int) else "?"


def cmd_trends(s: Session) -> str:
    rows = latest_trends(s, hours=48, limit=10)
    if not rows:
        return "Chưa có dữ liệu xu hướng. Gõ /crawl để thu thập."
    lines = ["📈 Xu hướng mới nhất:"]
    for i, r in enumerate(rows, 1):
        speed = f" · +{_num(r['velocity_per_hour'])}/giờ" if r.get("velocity_per_hour") else ""
        lines.append(f"{i}. [{r['source']}] {r['title'][:80]} · {_num(r.get('views'))}{speed}")
    return "\n".join(lines)


def cmd_status(s: Session) -> str:
    jobs = s.exec(select(Job).where(Job.status.in_(["queued", "running"])).order_by(Job.created_at)).all()
    lines = ["⚙️ Việc đang chạy/chờ: " + (", ".join(f"#{j.id} {j.type} ({j.status})" for j in jobs) or "không có")]
    active = ["suggested", "scripting", "script_ready", "producing", "rendering", "review", "scheduled",
              "publishing", "failed"]
    counts = dict(s.exec(select(Video.status, func.count()).where(Video.status.in_(active))
                         .group_by(Video.status)).all())
    lines.append("🎞 Video: " + (", ".join(f"{STATUS_VI[k]}: {counts[k]}" for k in active if counts.get(k))
                                 or "chưa có video nào đang làm"))
    waiting = s.exec(select(Video).where(Video.status == "script_ready")
                     .order_by(Video.updated_at.desc()).limit(5)).all()
    for v in waiting:
        lines.append(f"  • #{v.id} {v.title or v.trend_title} (bản {v.current_revision})")
    return "\n".join(lines)


def cmd_auto(s: Session) -> str:
    plans = s.exec(select(Autopilot).order_by(Autopilot.id)).all()
    if not plans:
        return "Chưa có lịch tự động nào. Tạo ở trang Tự động mỗi ngày trên web."
    lines = ["🤖 Lịch tự động (bấm /auto_on hoặc /auto_off để bật, tắt tất cả):"]
    for p in plans:
        lines.append(f"{'🟢' if p.enabled else '⚪️'} {p.name}: {p.per_day} video/ngày, "
                     f"{formats.get(p.format).label}, {p.start_time}–{p.end_time}, "
                     f"{'tự đăng' if p.auto_publish else 'chờ duyệt'}")
        if p.note:
            lines.append(f"   {p.note}")
    return "\n".join(lines)


def _auto_switch(s: Session, on: bool) -> str:
    plans = s.exec(select(Autopilot)).all()
    for p in plans:
        p.enabled = on
        s.add(p)
    s.commit()
    return cmd_auto(s)


def cmd_crawl(s: Session) -> str:
    s.add(Job(type="crawl", payload={"sources": CRAWL_SOURCES, "region": REGION, "limit": CRAWL_LIMIT}))
    s.commit()
    return f"🕸 Đã xếp job thu thập ({', '.join(CRAWL_SOURCES)}). Xong sẽ tự gợi ý chủ đề."


def cmd_suggest(s: Session) -> str:
    s.add(Job(type="suggest_topics", payload={"n": SUGGEST_TOPICS_N, "manual": True}))
    s.commit()
    return "💡 Đang chọn chủ đề từ xu hướng đã có… (cần worker đang chạy)"


COMMANDS = {"/start": None, "/help": None, "/trends": cmd_trends, "/status": cmd_status,
            "/crawl": cmd_crawl, "/suggest": cmd_suggest, "/auto": cmd_auto,
            "/auto_on": lambda s: _auto_switch(s, True), "/auto_off": lambda s: _auto_switch(s, False)}


# ---------- update handling ----------
class Bot:
    def __init__(self, api: TelegramAPI, chat_id: str):
        self.api = api
        self.chat_id = str(chat_id)

    def _allowed(self, chat: dict | None) -> bool:
        return chat is not None and str(chat.get("id")) == self.chat_id

    def send(self, text: str, reply_to: int | None = None, markup: dict | None = None) -> dict:
        params: dict[str, Any] = {"chat_id": self.chat_id, "text": text,
                                  "link_preview_options": {"is_disabled": True}}
        if reply_to:
            params["reply_parameters"] = {"message_id": reply_to, "allow_sending_without_reply": True}
        if markup:
            params["reply_markup"] = markup
        return self.api.call("sendMessage", **params)

    def handle(self, s: Session, update: dict) -> None:
        if "callback_query" in update:
            self.on_callback(s, update["callback_query"])
        elif "message" in update:
            self.on_message(s, update["message"])

    def on_callback(self, s: Session, cq: dict) -> None:
        msg = cq.get("message") or {}
        if not self._allowed(msg.get("chat")):
            log.warning("Bỏ qua nút bấm từ chat lạ %s", (msg.get("chat") or {}).get("id"))
            return
        parsed = parse_callback(cq.get("data", ""))
        if parsed is None:
            self.api.call("answerCallbackQuery", callback_query_id=cq["id"], text="Nút không hợp lệ.")
            return
        action, video_id, revision = parsed
        if action == "ping":
            self.api.call("answerCallbackQuery", callback_query_id=cq["id"], text="✅ Nút bấm hoạt động!")
            return
        try:
            result = apply_action(s, video_id, action, revision or None, source="telegram")
        except ActionError as e:
            self.api.call("answerCallbackQuery", callback_query_id=cq["id"], text=str(e)[:190],
                          show_alert=True)
            return
        self.api.call("answerCallbackQuery", callback_query_id=cq["id"], text=result[:190])
        original = s.exec(select(Notification.text)
                          .where(Notification.telegram_message_id == msg.get("message_id"))).first()
        text = f"{original or msg.get('text', '')}\n\n→ {result}"
        try:  # replace the buttons with the result so they cannot be pressed twice
            if "video" in msg or "document" in msg or "caption" in msg:
                self.api.call("editMessageCaption", chat_id=self.chat_id, message_id=msg["message_id"],
                              caption=text[:1024])
            else:
                self.api.call("editMessageText", chat_id=self.chat_id, message_id=msg["message_id"],
                              text=text[:4096], link_preview_options={"is_disabled": True})
        except TelegramError as e:
            log.warning("Không sửa được tin nhắn: %s", e)

    def on_message(self, s: Session, m: dict) -> None:
        if not self._allowed(m.get("chat")):
            log.warning("Bỏ qua tin nhắn từ chat lạ %s", (m.get("chat") or {}).get("id"))
            return
        text = (m.get("text") or "").strip()
        if not text:
            return
        replied = m.get("reply_to_message")
        if replied:
            self.send(self.on_reply(s, replied.get("message_id"), text), reply_to=m["message_id"])
            return
        cmd = text.split()[0].split("@")[0].lower()
        if cmd in COMMANDS:
            fn = COMMANDS[cmd]
            self.send(HELP if fn is None else fn(s))
        else:
            self.send("Mình chưa hiểu. Muốn sửa kịch bản thì reply vào đúng tin nhắn kịch bản đó nhé.\n\n"
                      "Gõ /help để xem các lệnh.")

    def on_reply(self, s: Session, message_id: int | None, text: str) -> str:
        n = s.exec(select(Notification).where(Notification.telegram_message_id == message_id)).first()
        if n is None or n.video_id is None:
            return "Tin bạn reply không gắn với video nào. Hãy reply vào tin chủ đề hoặc tin kịch bản."
        if n.kind not in ("topic_suggested", "script_ready", "video_ready"):
            return "Tin này không sửa bằng reply được. Hãy dùng nút bên dưới tin."
        try:
            return apply_action(s, n.video_id, "edit", n.revision, instruction=text, source="telegram")
        except ActionError as e:
            return f"⛔ {e}"

    # ---------- outbound ----------
    def send_notification(self, s: Session, n: Notification) -> dict:
        video = s.get(Video, n.video_id) if n.kind == "video_ready" and n.video_id else None
        path = (ROOT / (video.preview_path or video.output_path)) if video and (
            video.preview_path or video.output_path) else None
        if path is not None and path.exists():
            fmt = formats.get(video.format)
            return self.api.call_multipart(
                "sendVideo", {"video": str(path)}, chat_id=self.chat_id, caption=n.text[:1024],
                supports_streaming="true", width=fmt.width, height=fmt.height,
                **({"duration": int(video.duration_sec)} if video.duration_sec else {}),
                **({"reply_markup": keyboard_for(n)} if keyboard_for(n) else {}))
        return self.send(n.text[:4096], markup=keyboard_for(n))

    def send_pending(self, s: Session, limit: int = 20) -> int:
        pending = s.exec(select(Notification).where(Notification.telegram_status == "pending")
                         .order_by(Notification.id).limit(limit)).all()
        sent = 0
        for n in pending:
            try:
                res = self.send_notification(s, n)
                n.telegram_status, n.telegram_message_id = "sent", res["message_id"]
                sent += 1
            except TelegramError as e:
                log.warning("Gửi thông báo #%s lỗi: %s", n.id, e)
                if e.status not in (400, 403):
                    break  # network or rate limit: keep it pending, try again next round
                n.telegram_status = "failed"  # bad request / bot blocked: retrying will not help
            s.add(n)
            s.commit()
        return sent


def sender_loop(bot: Bot, stop: threading.Event) -> None:
    while not stop.is_set():
        try:
            with Session(engine) as s:
                bot.send_pending(s)
        except Exception:
            log.error("Lỗi gửi thông báo:\n%s", traceback.format_exc())
        stop.wait(2)


def poll_loop(bot: Bot, stop: threading.Event) -> None:
    offset = None
    while not stop.is_set():
        try:
            params: dict[str, Any] = {"timeout": TELEGRAM_POLL_TIMEOUT,
                                      "allowed_updates": ["message", "callback_query"]}
            if offset is not None:
                params["offset"] = offset
            updates = bot.api.call("getUpdates", http_timeout=TELEGRAM_POLL_TIMEOUT + 10, **params)
        except TelegramError as e:
            if e.status == 409:
                log.error("Telegram báo xung đột (409): bot đang có webhook hoặc một chương trình khác "
                          "cũng đang chạy bằng token này. Tắt chương trình kia hoặc gọi deleteWebhook.")
            else:
                log.warning("getUpdates lỗi: %s", e)
            stop.wait(5)
            continue
        except Exception:
            log.error("getUpdates lỗi không mong đợi:\n%s", traceback.format_exc())
            stop.wait(5)
            continue
        for u in updates:
            offset = u["update_id"] + 1
            try:
                with Session(engine) as s:
                    bot.handle(s, u)
            except Exception:
                log.error("Lỗi xử lý update:\n%s", traceback.format_exc())


def _load_config() -> tuple[str, str]:
    """Token and chat id from the Settings page (database), falling back to .env."""
    init_db()
    with Session(engine) as s:
        token = str(cfg.get(s, "telegram.bot_token") or "").strip()
        chat = str(cfg.get(s, "telegram.chat_id") or "").strip().strip('"').strip("'")
    missing = [k for k, v in {"Bot token": token, "Chat ID": chat}.items() if not v]
    if missing:
        sys.exit(f"Thiếu {', '.join(missing)}: nhập ở trang Cài đặt → Telegram (hoặc trong .env)")
    if not chat.lstrip("-").isdigit():
        sys.exit("Chat ID phải là dãy số (lấy từ @userinfobot), không phải @username")
    return token, chat


def ping(bot: Bot) -> None:
    me = bot.api.call("getMe")
    bot.send(f"✅ Kết nối thành công!\nBot @{me['username']} của dự án tool-automation-video đã nhắn được cho bạn.\n\n"
             "Nếu bot đang chạy (python -m backend.app.telegram_bot), bấm nút dưới để thử nút bấm.",
             markup={"inline_keyboard": [[_btn("👆 Bấm thử", "ping", 0)]]})
    print(f"Đã gửi tin nhắn thử qua @{me['username']}. Mở Telegram để xem.")


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    p = argparse.ArgumentParser(prog="telegram_bot")
    p.add_argument("--ping", action="store_true", help="gửi một tin nhắn thử rồi thoát")
    a = p.parse_args()
    token, chat_id = _load_config()
    bot = Bot(TelegramAPI(token), chat_id)
    try:
        if a.ping:
            ping(bot)
            return
        me = bot.api.call("getMe")
    except TelegramError as e:
        sys.exit(f"Không kết nối được Telegram: {e}")
    stop = threading.Event()
    threading.Thread(target=sender_loop, args=(bot, stop), name="tg-sender", daemon=True).start()
    log.info("Bot @%s đang chạy, chỉ trả lời chat %s. Ctrl+C để dừng.", me["username"], chat_id)
    try:
        poll_loop(bot, stop)
    except KeyboardInterrupt:
        log.info("Dừng bot.")
    finally:
        stop.set()


if __name__ == "__main__":
    main()
