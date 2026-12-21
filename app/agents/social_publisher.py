"""Agent 6: Social Media Distribution.

Input : an APPROVED post (status 'approved', approved with the exact phrase POST IT, no blockers) and its asset folder.
Output: one `publications` row per platform with the platform's post id and link, or a clear error.

Hard rules enforced in code:
- Nothing is published unless the post is approved. Approval needs the exact phrase "POST IT" and zero blockers.
- (post_id, platform) is unique, and an already-published row is returned as-is: no duplicate posts on retry.
- A post is marked published only when the platform API returns a media/video id.
- `publish_due()` (the scheduled job) does nothing unless AUTO_PUBLISH_ENABLED=true, which the owner must set.

Adapters: Instagram Reels and Facebook Reels (Meta Graph API v25.0), YouTube Shorts (YouTube Data API v3),
Pinterest (API v5, image pin from the cover). Alternative route: the Windsor.ai connector, which Claude can use in
the project thread after the owner writes POST IT.
"""
import os
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx

from app.config import APPROVAL_PHRASE, AUTO_PUBLISH_ENABLED
from app.models import Post, Publication
from app.security.audit import audit
from app.security.secrets import available

GRAPH = "https://graph.facebook.com/v25.0"
RUPLOAD = "https://rupload.facebook.com/video-upload/v25.0"


class PublishBlocked(RuntimeError):
    pass


class NotConfigured(RuntimeError):
    pass


def approve(session, post: Post, phrase: str, approver: str = "owner") -> Post:
    if phrase.strip() != APPROVAL_PHRASE:
        raise PublishBlocked(f'Approval requires the exact phrase "{APPROVAL_PHRASE}".')
    if post.blockers:
        raise PublishBlocked("Post has unresolved blockers: " + "; ".join(post.blockers))
    if post.status != "pending_approval":
        raise PublishBlocked(f"Post is {post.status}, not pending approval.")
    post.status, post.approved_by, post.approved_at = "approved", approver, datetime.now(UTC)
    audit(session, approver, "approved", f"post:{post.id}", revision=post.revision)
    return post


ADAPTER_ENV = {"instagram": ["META_PAGE_ACCESS_TOKEN", "META_IG_USER_ID", "MEDIA_PUBLIC_BASE_URL"],
               "facebook": ["META_PAGE_ACCESS_TOKEN", "META_FB_PAGE_ID"],
               "youtube": ["YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET", "YOUTUBE_REFRESH_TOKEN"],
               "pinterest": ["PINTEREST_ACCESS_TOKEN", "PINTEREST_BOARD_ID", "MEDIA_PUBLIC_BASE_URL"]}


def public_url(asset: Path) -> str:
    """Files must be reachable by Meta/Pinterest. Sync Content/ to a bucket (R2/S3) served at MEDIA_PUBLIC_BASE_URL."""
    base = os.environ["MEDIA_PUBLIC_BASE_URL"].rstrip("/")
    parts = asset.resolve().parts
    rel = "/".join(parts[parts.index("Content") + 1:]) if "Content" in parts else asset.name
    return f"{base}/{rel}"


def platform_caption(post: Post, platform: str) -> dict:
    tags = " ".join(post.hashtags)
    if platform == "youtube":
        title = (post.title[:90] + " #Shorts")[:100]
        return {"title": title, "description": f"{post.caption}\n\n{tags}"[:4900]}
    if platform == "pinterest":
        return {"title": post.title[:100], "description": post.caption[:480]}
    return {"caption": f"{post.caption}\n\n{tags}"[:2150]}


# ---- adapters ---------------------------------------------------------------
def _ok(r: httpx.Response) -> dict:
    if r.status_code >= 400:
        raise RuntimeError(f"{r.request.method} {r.request.url.path} -> {r.status_code}: {r.text[:400]}")
    return r.json() if r.content else {}


def publish_instagram(post: Post, http: httpx.Client, poll_seconds: float = 30, max_polls: int = 10) -> tuple[str, str]:
    token, ig = os.environ["META_PAGE_ACCESS_TOKEN"], os.environ["META_IG_USER_ID"]
    folder = Path(post.asset_dir)
    body = {"media_type": "REELS", "video_url": public_url(folder / "video.mp4"),
            "caption": platform_caption(post, "instagram")["caption"], "share_to_feed": "true",
            "cover_url": public_url(folder / "thumbnail.png"), "access_token": token}
    container = _ok(http.post(f"{GRAPH}/{ig}/media", data=body))["id"]
    for _ in range(max_polls):
        status = _ok(http.get(f"{GRAPH}/{container}", params={"fields": "status_code", "access_token": token}))["status_code"]
        if status == "FINISHED":
            break
        if status in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram container {container} {status}")
        time.sleep(poll_seconds)
    else:
        raise RuntimeError("Instagram container not ready after polling")
    media_id = _ok(http.post(f"{GRAPH}/{ig}/media_publish", data={"creation_id": container, "access_token": token}))["id"]
    link = _ok(http.get(f"{GRAPH}/{media_id}", params={"fields": "permalink", "access_token": token})).get("permalink", "")
    return media_id, link


def publish_facebook(post: Post, http: httpx.Client) -> tuple[str, str]:
    token, page = os.environ["META_PAGE_ACCESS_TOKEN"], os.environ["META_FB_PAGE_ID"]
    video = Path(post.asset_dir) / "video.mp4"
    start = _ok(http.post(f"{GRAPH}/{page}/video_reels", json={"upload_phase": "start", "access_token": token}))
    vid = start["video_id"]
    data = video.read_bytes()
    up = _ok(http.post(f"{RUPLOAD}/{vid}", content=data, headers={
        "Authorization": f"OAuth {token}", "offset": "0", "file_size": str(len(data)), "Content-Type": "application/octet-stream"}))
    if not up.get("success"):
        raise RuntimeError(f"Facebook upload failed: {up}")
    fin = _ok(http.post(f"{GRAPH}/{page}/video_reels", params={
        "access_token": token, "video_id": vid, "upload_phase": "finish", "video_state": "PUBLISHED",
        "description": platform_caption(post, "facebook")["caption"]}))
    if not fin.get("success"):
        raise RuntimeError(f"Facebook publish failed: {fin}")
    return vid, f"https://www.facebook.com/reel/{vid}"


def _youtube_token(http: httpx.Client) -> str:
    r = _ok(http.post("https://oauth2.googleapis.com/token", data={
        "client_id": os.environ["YOUTUBE_CLIENT_ID"], "client_secret": os.environ["YOUTUBE_CLIENT_SECRET"],
        "refresh_token": os.environ["YOUTUBE_REFRESH_TOKEN"], "grant_type": "refresh_token"}))
    return r["access_token"]


def publish_youtube(post: Post, http: httpx.Client) -> tuple[str, str]:
    token = _youtube_token(http)
    meta = platform_caption(post, "youtube")
    video = Path(post.asset_dir) / "video.mp4"
    init = http.post("https://www.googleapis.com/upload/youtube/v3/videos",
                     params={"uploadType": "resumable", "part": "snippet,status"},
                     headers={"Authorization": f"Bearer {token}", "X-Upload-Content-Type": "video/mp4"},
                     json={"snippet": {"title": meta["title"], "description": meta["description"],
                                       "tags": [h.lstrip("#") for h in post.hashtags][:15], "categoryId": "26"},
                           "status": {"privacyStatus": "public", "selfDeclaredMadeForKids": False}})
    _ok(init)
    upload_url = init.headers["Location"]
    vid = _ok(http.put(upload_url, content=video.read_bytes(), headers={"Content-Type": "video/mp4"}))["id"]
    return vid, f"https://www.youtube.com/shorts/{vid}"


def publish_pinterest(post: Post, http: httpx.Client) -> tuple[str, str]:
    meta = platform_caption(post, "pinterest")
    r = _ok(http.post("https://api.pinterest.com/v5/pins",
                      headers={"Authorization": f"Bearer {os.environ['PINTEREST_ACCESS_TOKEN']}"},
                      json={"board_id": os.environ["PINTEREST_BOARD_ID"], "title": meta["title"],
                            "description": meta["description"], "link": (post.content or {}).get("product_url") or None,
                            "media_source": {"source_type": "image_url",
                                             "url": public_url(Path(post.asset_dir) / "thumbnail.png")}}))
    return r["id"], f"https://www.pinterest.com/pin/{r['id']}/"


ADAPTERS = {"instagram": publish_instagram, "facebook": publish_facebook,
            "youtube": publish_youtube, "pinterest": publish_pinterest}


def publish(session, post: Post, platform: str, http: httpx.Client | None = None) -> Publication:
    if post.status not in ("approved", "published"):
        raise PublishBlocked("Only approved posts can be published.")
    if not (Path(post.asset_dir or "") / "video.mp4").exists() and platform != "pinterest":
        raise PublishBlocked("No video.mp4 for this post yet.")
    existing = session.query(Publication).filter_by(post_id=post.id, platform=platform).one_or_none()
    if existing and existing.status == "published":
        return existing  # duplicate prevention
    pub = existing or Publication(post_id=post.id, platform=platform, status="queued")
    session.add(pub)
    missing = [v for v in ADAPTER_ENV.get(platform, ["UNKNOWN_PLATFORM"]) if not available(v)]
    if missing:
        pub.status, pub.error = "failed", f"Not configured: set {', '.join(missing)}"
        audit(session, "social_publisher", "publish_not_configured", f"post:{post.id}/{platform}", missing=missing)
        return pub
    pub.attempted_at = datetime.now(UTC)
    try:
        with (http or httpx.Client(timeout=300)) as client:
            pid, link = ADAPTERS[platform](post, client)
        pub.status, pub.platform_post_id, pub.permalink, pub.error = "published", pid, link, None
        audit(session, "social_publisher", "published", f"post:{post.id}/{platform}", id=pid, link=link)
    except Exception as e:  # noqa: BLE001
        pub.status, pub.error = "failed", str(e)[:1000]
        audit(session, "social_publisher", "publish_failed", f"post:{post.id}/{platform}", error=str(e)[:300])
    if all(p.status == "published" for p in session.query(Publication).filter_by(post_id=post.id)) and \
            len(post.platforms) == session.query(Publication).filter_by(post_id=post.id, status="published").count():
        post.status = "published"
    return pub


def publish_due(session, now_hhmm: str, today) -> list[Publication]:
    """Called by the scheduler at the slot time. Does nothing until the owner enables routine publishing."""
    if not AUTO_PUBLISH_ENABLED:
        return []
    out = []
    for post in session.query(Post).filter_by(post_date=today, status="approved").all():
        if post.scheduled_time <= now_hhmm:
            for platform in post.platforms:
                try:
                    out.append(publish(session, post, platform))
                except PublishBlocked as e:
                    audit(session, "social_publisher", "publish_blocked", f"post:{post.id}/{platform}", error=str(e))
    return out
