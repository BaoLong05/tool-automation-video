"""Connect the person's own channels. Tokens stay in the local database and never go to the browser."""
from __future__ import annotations

import hashlib
import secrets
import time
from urllib.parse import urlencode

import requests
from sqlmodel import Session

from ..models import Account, Setting, utcnow
from . import settings as cfg

GRAPH = "https://graph.facebook.com/v25.0"
YT_SCOPES = "https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.readonly"
TT_SCOPES = "user.info.basic,video.upload"


class OAuthError(RuntimeError):
    pass


def _json(what: str, method: str, url: str, **kw) -> dict:
    try:
        r = requests.request(method, url, timeout=30, **kw)
        d = r.json()
    except (requests.RequestException, ValueError) as e:
        raise OAuthError(f"{what}: không kết nối được ({type(e).__name__})") from None
    err = d.get("error")
    if r.status_code >= 400 or (err and not (isinstance(err, dict) and err.get("code") == "ok")):
        msg = (err.get("message") if isinstance(err, dict) else d.get("error_description") or err) or r.status_code
        raise OAuthError(f"{what} từ chối: {msg}")
    return d


def save_account(session: Session, platform: str, name: str, credentials: dict) -> Account:
    acc = session.get(Account, platform) or Account(platform=platform)
    acc.name, acc.credentials, acc.connected_at = name, credentials, utcnow()
    session.add(acc)
    session.commit()
    return acc


def _keys(session: Session, platform: str) -> tuple[str, str]:
    a = cfg.get(session, "youtube.client_id" if platform == "youtube" else "tiktok.client_key")
    b = cfg.get(session, f"{platform}.client_secret")
    if not a or not b:
        raise OAuthError("Hãy nhập và lưu hai mã của ứng dụng trước, rồi bấm Kết nối")
    return a, b


def start(session: Session, platform: str, redirect_uri: str) -> str:
    key, _ = _keys(session, platform)
    state, verifier = secrets.token_urlsafe(24), secrets.token_urlsafe(48)
    session.merge(Setting(key=f"oauth:{platform}", value={"state": state, "verifier": verifier, "t": time.time()}))
    session.commit()
    if platform == "youtube":
        return "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode({
            "client_id": key, "redirect_uri": redirect_uri, "response_type": "code", "scope": YT_SCOPES,
            "access_type": "offline", "prompt": "consent", "state": state})
    scopes = TT_SCOPES if cfg.get(session, "tiktok.mode") == "inbox" else TT_SCOPES + ",video.publish"
    return "https://www.tiktok.com/v2/auth/authorize/?" + urlencode({
        "client_key": key, "redirect_uri": redirect_uri, "response_type": "code", "scope": scopes, "state": state,
        "code_challenge": hashlib.sha256(verifier.encode()).hexdigest(),  # TikTok wants hex, not base64url
        "code_challenge_method": "S256"})


def finish(session: Session, platform: str, code: str, state: str, redirect_uri: str) -> Account:
    row = session.get(Setting, f"oauth:{platform}")
    saved = row.value if row else None
    if not saved or not secrets.compare_digest(saved["state"], state or "") or time.time() - saved["t"] > 900:
        raise OAuthError("Phiên kết nối đã hết hạn. Hãy bấm Kết nối lại.")
    session.delete(row)
    session.commit()
    key, secret = _keys(session, platform)
    if platform == "youtube":
        t = _json("Google", "POST", "https://oauth2.googleapis.com/token", data={
            "code": code, "client_id": key, "client_secret": secret, "redirect_uri": redirect_uri,
            "grant_type": "authorization_code"})
        if "refresh_token" not in t:
            raise OAuthError("Google không cấp quyền dài hạn. Hãy bấm Kết nối lại và đồng ý tất cả quyền.")
        ch = _json("YouTube", "GET", "https://www.googleapis.com/youtube/v3/channels",
                   params={"part": "snippet", "mine": "true"}, headers={"Authorization": f"Bearer {t['access_token']}"})
        if not ch.get("items"):
            raise OAuthError("Tài khoản Google này chưa có kênh YouTube.")
        return save_account(session, platform, ch["items"][0]["snippet"]["title"], _tokens(t))
    t = _json("TikTok", "POST", "https://open.tiktokapis.com/v2/oauth/token/", data={
        "client_key": key, "client_secret": secret, "code": code, "grant_type": "authorization_code",
        "redirect_uri": redirect_uri, "code_verifier": saved["verifier"]})
    me = _json("TikTok", "GET", "https://open.tiktokapis.com/v2/user/info/", params={"fields": "open_id,display_name"},
               headers={"Authorization": f"Bearer {t['access_token']}"})
    return save_account(session, platform, me["data"]["user"].get("display_name") or "TikTok", _tokens(t))


def _tokens(t: dict, old: dict | None = None) -> dict:
    return {**(old or {}), "access_token": t["access_token"], "expires_at": time.time() + int(t.get("expires_in", 3600)) - 120,
            "refresh_token": t.get("refresh_token") or (old or {}).get("refresh_token")}


def _fresh(session: Session, platform: str, url: str, extra: dict) -> str:
    acc = session.get(Account, platform)
    if acc is None:
        raise OAuthError("chưa kết nối kênh")
    if acc.credentials.get("expires_at", 0) > time.time():
        return acc.credentials["access_token"]
    try:
        t = _json(platform, "POST", url, data={**extra, "grant_type": "refresh_token",
                                               "refresh_token": acc.credentials["refresh_token"]})
    except OAuthError as e:
        raise OAuthError(f"quyền đăng đã hết hạn, vào trang Kênh kết nối để kết nối lại ({e})") from None
    acc.credentials = _tokens(t, acc.credentials)
    session.add(acc)
    session.commit()
    return acc.credentials["access_token"]


def youtube_token(session: Session) -> str:
    key, secret = _keys(session, "youtube")
    return _fresh(session, "youtube", "https://oauth2.googleapis.com/token", {"client_id": key, "client_secret": secret})


def tiktok_token(session: Session) -> str:
    key, secret = _keys(session, "tiktok")
    return _fresh(session, "tiktok", "https://open.tiktokapis.com/v2/oauth/token/", {"client_key": key, "client_secret": secret})


def facebook_connect(session: Session, user_token: str, page_id: str | None = None) -> dict:
    """Swap a short user token for a long-lived one and take the Page token from it."""
    app, secret = cfg.get(session, "facebook.app_id"), cfg.get(session, "facebook.app_secret")
    if not app or not secret:
        raise OAuthError("Hãy nhập và lưu App ID, App secret trước")
    long = _json("Facebook", "GET", f"{GRAPH}/oauth/access_token", params={
        "grant_type": "fb_exchange_token", "client_id": app, "client_secret": secret,
        "fb_exchange_token": user_token.strip()})["access_token"]
    pages = _json("Facebook", "GET", f"{GRAPH}/me/accounts",
                  params={"access_token": long, "fields": "id,name,access_token", "limit": 100}).get("data", [])
    if not pages:
        raise OAuthError("Token này không quản lý Page nào. Khi lấy token, hãy chọn Page và cấp đủ quyền.")
    chosen = next((p for p in pages if p["id"] == page_id), None) if page_id else (pages[0] if len(pages) == 1 else None)
    if chosen is None:
        return {"pages": [{"id": p["id"], "name": p["name"]} for p in pages]}
    save_account(session, "facebook", chosen["name"], {"page_id": chosen["id"], "page_token": chosen["access_token"]})
    return {"connected": chosen["name"]}
