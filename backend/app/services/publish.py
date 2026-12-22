"""Upload a finished video to YouTube, Facebook Pages and TikTok through their official APIs."""
from __future__ import annotations

import json
import logging
import time
from pathlib import Path

import requests
from sqlmodel import Session

from ..config import ROOT
from ..models import Account, Video, utcnow
from . import formats, oauth
from . import settings as cfg
from .notify import notify

log = logging.getLogger("publish")
GRAPH = "https://graph.facebook.com/v25.0"
CHUNK = 8 * 1024 * 1024


class PublishError(RuntimeError):
    pass


def _call(what: str, method: str, url: str, **kw) -> requests.Response:
    kw.setdefault("timeout", 60)
    try:
        r = requests.request(method, url, **kw)
    except requests.RequestException as e:  # the URL can hold a token: never print it
        raise PublishError(f"{what}: lỗi mạng ({type(e).__name__}). Kiểm tra kênh xem video đã lên chưa "
                           f"trước khi thử lại.") from None
    if r.status_code >= 400:
        try:
            err = r.json().get("error") or {}
            msg = (err.get("message") or err.get("code") or r.text) if isinstance(err, dict) else str(err)
        except ValueError:
            msg = r.text
        raise PublishError(f"{what} bị từ chối ({r.status_code}): {str(msg)[:300]}")
    return r


def description(video: Video) -> str:
    return f"{video.caption or ''}\n\n{' '.join(video.hashtags or [])}".strip()


# ---------------- YouTube ----------------
def youtube(session: Session, video: Video, path: Path) -> dict:
    token = oauth.youtube_token(session)
    title = (video.title or video.trend_title).replace("<", "").replace(">", "")
    tags, used = [], 0
    for t in (h.lstrip("#") for h in video.hashtags or []):
        if used + len(t) + 1 < 450:
            tags.append(t)
            used += len(t) + 1
    text = description(video).replace("<", "").replace(">", "")
    if formats.get(video.format).aspect == "9:16" and "#shorts" not in text.lower():
        text += " #Shorts"
    privacy = cfg.get(session, "youtube.privacy")
    body = {"snippet": {"title": title[:100], "description": text[:4900], "tags": tags, "categoryId": "24",
                        "defaultLanguage": "vi", "defaultAudioLanguage": "vi"},
            "status": {"privacyStatus": privacy, "selfDeclaredMadeForKids": False,
                       "containsSyntheticMedia": cfg.get(session, "publish.ai_label") == "yes"}}
    size = path.stat().st_size
    r = _call("YouTube", "POST", "https://www.googleapis.com/upload/youtube/v3/videos",
              params={"uploadType": "resumable", "part": "snippet,status"}, json=body,
              headers={"Authorization": f"Bearer {token}", "X-Upload-Content-Length": str(size),
                       "X-Upload-Content-Type": "video/mp4"})
    with open(path, "rb") as f:
        up = _call("YouTube", "PUT", r.headers["Location"], data=f, timeout=3600,
                   headers={"Authorization": f"Bearer {token}", "Content-Type": "video/mp4"})
    vid = up.json()["id"]
    note = {"private": "đang để riêng tư", "unlisted": "không công khai"}.get(privacy)
    return {"id": vid, "url": f"https://youtu.be/{vid}", "note": note}


# ---------------- Facebook Page ----------------
def facebook(session: Session, video: Video, path: Path) -> dict:
    acc = session.get(Account, "facebook")
    page, token = acc.credentials["page_id"], acc.credentials["page_token"]
    size = path.stat().st_size
    if formats.get(video.format).aspect == "9:16" and (video.duration_sec or 0) <= 90:
        vid = _call("Facebook", "POST", f"{GRAPH}/{page}/video_reels",
                    json={"upload_phase": "start", "access_token": token}).json()["video_id"]
        with open(path, "rb") as f:
            _call("Facebook", "POST", f"https://rupload.facebook.com/video-upload/v25.0/{vid}", data=f, timeout=1800,
                  headers={"Authorization": f"OAuth {token}", "offset": "0", "file_size": str(size),
                           "Content-Type": "application/octet-stream"})
        _call("Facebook", "POST", f"{GRAPH}/{page}/video_reels",
              data={"access_token": token, "video_id": vid, "upload_phase": "finish", "video_state": "PUBLISHED",
                    "description": description(video), "title": (video.title or "")[:255]})
        return {"id": vid, "url": f"https://www.facebook.com/reel/{vid}", "note": None}
    url = f"https://graph-video.facebook.com/v25.0/{page}/videos"
    s = _call("Facebook", "POST", url, data={"access_token": token, "upload_phase": "start", "file_size": size}).json()
    start, end = int(s["start_offset"]), int(s["end_offset"])
    with open(path, "rb") as f:
        while start < end:
            f.seek(start)
            p = _call("Facebook", "POST", url, timeout=900,
                      data={"access_token": token, "upload_phase": "transfer", "start_offset": start,
                            "upload_session_id": s["upload_session_id"]},
                      files={"video_file_chunk": ("chunk.mp4", f.read(end - start))}).json()
            start, end = int(p["start_offset"]), int(p["end_offset"])
    _call("Facebook", "POST", url, timeout=300,
          data={"access_token": token, "upload_phase": "finish", "upload_session_id": s["upload_session_id"],
                "title": (video.title or "")[:255], "description": description(video)})
    return {"id": s["video_id"], "url": f"https://www.facebook.com/{page}/videos/{s['video_id']}", "note": None}


# ---------------- TikTok ----------------
def tiktok_chunks(size: int) -> tuple[int, int]:
    """TikTok: files up to 64 MB go in one piece; above that, equal chunks and the last one takes the rest."""
    if size <= 64 * 1024 * 1024:
        return size, 1
    chunk = 32 * 1024 * 1024
    return chunk, size // chunk


def tiktok(session: Session, video: Video, path: Path) -> dict:
    token = oauth.tiktok_token(session)
    mode = cfg.get(session, "tiktok.mode")
    head = {"Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=UTF-8"}
    size = path.stat().st_size
    chunk, count = tiktok_chunks(size)
    body: dict = {"source_info": {"source": "FILE_UPLOAD", "video_size": size, "chunk_size": chunk,
                                  "total_chunk_count": count}}
    if mode == "inbox":
        url = "https://open.tiktokapis.com/v2/post/publish/inbox/video/init/"
    else:
        info = _call("TikTok", "POST", "https://open.tiktokapis.com/v2/post/publish/creator_info/query/",
                     headers=head, json={}).json()["data"]
        level = "PUBLIC_TO_EVERYONE" if mode == "public" else "SELF_ONLY"
        if level not in info.get("privacy_level_options", []):
            raise PublishError("TikTok không cho tài khoản này dùng chế độ hiển thị đã chọn. Đổi Cách đăng ở trang Kênh kết nối.")
        if (video.duration_sec or 0) > info.get("max_video_post_duration_sec", 600):
            raise PublishError(f"Video dài hơn mức TikTok cho phép với tài khoản này ({info['max_video_post_duration_sec']} giây).")
        url = "https://open.tiktokapis.com/v2/post/publish/video/init/"
        body["post_info"] = {"title": f"{video.title}\n{description(video)}"[:2100], "privacy_level": level,
                             "disable_comment": bool(info.get("comment_disabled")),
                             "disable_duet": bool(info.get("duet_disabled")),
                             "disable_stitch": bool(info.get("stitch_disabled")),
                             "brand_content_toggle": False, "brand_organic_toggle": False,
                             "is_aigc": cfg.get(session, "publish.ai_label") == "yes"}
    d = _call("TikTok", "POST", url, headers=head, json=body).json()["data"]
    with open(path, "rb") as f:
        for i in range(count):
            data = f.read(chunk) if i < count - 1 else f.read()
            a = i * chunk
            _call("TikTok", "PUT", d["upload_url"], data=data, timeout=1800,
                  headers={"Content-Type": "video/mp4", "Content-Range": f"bytes {a}-{a + len(data) - 1}/{size}"})
    for _ in range(40):  # processing continues after the upload
        st = _call("TikTok", "POST", "https://open.tiktokapis.com/v2/post/publish/status/fetch/", headers=head,
                   json={"publish_id": d["publish_id"]}).json()["data"]
        if st.get("status") == "FAILED":
            raise PublishError(f"TikTok không xử lý được video: {st.get('fail_reason')}")
        if st.get("status") in ("PUBLISH_COMPLETE", "SEND_TO_USER_INBOX"):
            break
        time.sleep(3)
    note = {"inbox": "bản nháp đã vào app TikTok, mở thông báo trong app để bấm Đăng",
            "direct": "chỉ mình bạn xem được"}.get(mode)
    return {"id": d["publish_id"], "url": None, "note": note}


ADAPTERS = {"youtube": youtube, "facebook": facebook, "tiktok": tiktok}


def run_publish_job(session: Session, video_id: int) -> dict:
    video = session.get(Video, video_id)
    if video is None:
        raise ValueError(f"Không có video #{video_id}")
    if video.status != "publishing":
        return {"skipped": f"video đang ở trạng thái {video.status}"}
    path = ROOT / (video.output_path or "")
    if not video.output_path or not path.exists():
        raise PublishError("Không thấy file video để đăng. Hãy dựng lại video.")
    errors = []
    for platform in video.targets or []:
        if platform in (video.published or {}):  # already up: a retry must not post it twice
            continue
        try:
            result = ADAPTERS[platform](session, video, path)
        except (PublishError, oauth.OAuthError, KeyError, ValueError) as e:
            log.warning("Đăng %s lỗi: %s", platform, e)
            errors.append(f"{formats.PLATFORMS[platform]}: {e}")
            continue
        video.published = {**(video.published or {}), platform: {**result, "at": utcnow().isoformat()}}
        session.add(video)
        session.commit()
    if errors:
        raise PublishError("\n".join(errors))
    video.status, video.error, video.failed_job_id, video.updated_at = "published", None, None, utcnow()
    session.add(video)
    lines = [f"🚀 Đã đăng video #{video.id}: {video.title}"]
    for p, r in video.published.items():
        lines.append(f"• {formats.PLATFORMS.get(p, p)}: {r.get('url') or 'xong'}" + (f" ({r['note']})" if r.get("note") else ""))
    notify(session, "published", "\n".join(lines), video_id=video.id, revision=video.current_revision)
    session.commit()
    return {"video_id": video.id, "published": json.loads(json.dumps(video.published))}
