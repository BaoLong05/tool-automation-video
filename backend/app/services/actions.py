"""What a person can do to a video, from the web or Telegram. The single place that changes video status."""
from __future__ import annotations

from sqlmodel import Session

from ..models import Account, Job, Video, utcnow
from . import formats
from .scripts import REWRITE_ALL as DEFAULT_REWRITE

VIDEO_STATUSES = ["suggested", "scripting", "script_ready", "producing", "rendering", "review",
                  "approved", "scheduled", "publishing", "published", "failed", "rejected"]
FINAL = {"published", "publishing", "rejected"}

ALLOWED = {
    "make": {"suggested"},
    "rewrite": {"script_ready"},
    "edit": {"suggested", "script_ready", "review"},
    "build": {"script_ready"},
    "rebuild": {"review", "approved"},
    "retry": {"failed"},
    "approve": {"review"},
    "reject": set(VIDEO_STATUSES) - FINAL,
    "restore": {"rejected"},
    "publish": {"approved"},
    "unschedule": {"scheduled"},
}
# Actions whose button/reply belongs to one script revision.
REVISION_BOUND = {"rewrite", "edit", "build", "rebuild", "approve"}
STATUS_FOR_JOB = {"script": "scripting", "produce": "producing", "publish": "publishing"}

STATUS_VI = {
    "suggested": "đang chờ chọn", "scripting": "đang viết kịch bản", "script_ready": "kịch bản chờ duyệt",
    "producing": "đang tạo giọng và hình", "rendering": "đang dựng", "review": "video chờ duyệt",
    "approved": "đã duyệt", "scheduled": "đã hẹn giờ đăng", "publishing": "đang đăng",
    "published": "đã đăng", "failed": "bị lỗi", "rejected": "đã bỏ",
}


class ActionError(ValueError):
    """The action is not allowed now; the message is shown to the person as is."""


def enqueue(session: Session, video: Video, job_type: str, **payload) -> Job:
    job = Job(type=job_type, payload={"video_id": video.id, **payload})
    session.add(job)
    video.status = STATUS_FOR_JOB.get(job_type, video.status)
    return job


def targets_of(video: Video) -> list[str]:
    return list(video.targets) if video.targets is not None else [formats.get(video.format).platform]


def schedule_publish(session: Session, video: Video) -> str:
    """Approved: publish at the planned time (or now) on every connected channel, else keep for manual posting."""
    ready = [p for p in targets_of(video) if session.get(Account, p)]
    if not ready:
        video.status = "approved"
        return (f"✅ Đã duyệt video #{video.id}. Chưa có kênh nào được kết nối nên bạn tải video về "
                f"(trên web hoặc Telegram) rồi đăng tay nhé.")
    video.targets = ready
    names = ", ".join(formats.PLATFORMS[p] for p in ready)
    when = video.scheduled_at
    if when is not None and when.tzinfo is None:
        when = when.replace(tzinfo=utcnow().tzinfo)
    if when is None or when <= utcnow():
        enqueue(session, video, "publish")
        return f"🚀 Đã duyệt. Đang đăng video #{video.id} lên {names}…"
    video.status = "scheduled"
    from .autopilot import local
    return f"🗓 Đã duyệt. Video #{video.id} sẽ lên {names} lúc {local(when):%H:%M ngày %d/%m}."


def apply_action(session: Session, video_id: int, action: str, revision: int | None = None,
                 instruction: str | None = None, source: str = "web") -> str:
    video = session.get(Video, video_id)
    if video is None:
        raise ActionError(f"Không tìm thấy video #{video_id}.")
    if action not in ALLOWED:
        raise ActionError(f"Hành động không hợp lệ: {action}")
    if video.status not in ALLOWED[action]:
        raise ActionError(f"Video #{video.id} đang ở trạng thái \"{STATUS_VI.get(video.status, video.status)}\", "
                          f"không làm được thao tác này.")
    if (action in REVISION_BOUND and revision is not None and video.current_revision
            and revision != video.current_revision):
        raise ActionError(f"Đây là bản {revision} đã cũ; bản mới nhất của video #{video.id} "
                          f"là bản {video.current_revision}.")

    instruction = (instruction or "").strip() or None
    if action == "make":
        enqueue(session, video, "script", instruction=instruction, source=source)
        msg = (f"🎬 Đang chỉ đạo hình cho kịch bản của bạn (video #{video.id}), lời đọc giữ nguyên…" if video.trend_source == "import"
               else f"✍️ Đang viết kịch bản cho video #{video.id}…")
    elif action == "rewrite":
        enqueue(session, video, "script", instruction=instruction or DEFAULT_REWRITE, source=source)
        msg = (f"🔄 Đang chỉ đạo lại hình cho video #{video.id}, lời đọc giữ nguyên…" if video.trend_source == "import" and not instruction
               else f"🔄 Đang viết lại kịch bản video #{video.id}…")
    elif action == "edit":
        if not instruction:
            raise ActionError("Bạn chưa ghi cần sửa gì.")
        enqueue(session, video, "script", instruction=instruction, source=source)
        msg = (f"✍️ Đang sửa kịch bản video #{video.id} theo yêu cầu…" if video.current_revision
               else f"✍️ Đang viết kịch bản cho video #{video.id} theo lời dặn…")
    elif action in ("build", "rebuild"):
        enqueue(session, video, "produce", revision=video.current_revision)
        msg = (f"🎬 Đang dựng video #{video.id} (bản {video.current_revision})… "
               f"Xong sẽ gửi video để bạn duyệt.")
    elif action == "retry":
        failed = session.get(Job, video.failed_job_id) if video.failed_job_id else None
        if failed is None:
            raise ActionError("Không tìm thấy bước bị lỗi để chạy lại.")
        enqueue(session, video, failed.type, **{k: v for k, v in (failed.payload or {}).items()
                                                  if k != "video_id"})
        video.error = None
        msg = f"🔁 Đang chạy lại video #{video.id}…"
    elif action == "approve":
        msg = schedule_publish(session, video)
    elif action == "publish":
        video.scheduled_at = None
        msg = schedule_publish(session, video)
        if video.status == "approved":
            raise ActionError("Chưa kết nối kênh nào cho video này. Vào trang Kênh kết nối trước.")
    elif action == "unschedule":
        video.status, video.scheduled_at = "approved", None
        msg = f"⏸ Đã hủy lịch đăng video #{video.id}."
    elif action == "restore":
        has_video = video.output_path and (video.trend_source == "demo"
                                           or f"/r{video.current_revision}/" in video.output_path)
        video.status = "review" if has_video else "script_ready" if video.current_revision else "suggested"
        msg = f"↩️ Đã lấy lại video #{video.id}."
    else:  # reject
        video.status = "rejected"
        msg = f"🗑 Đã bỏ video #{video.id}."

    video.updated_at = utcnow()
    session.add(video)
    session.commit()
    return msg
