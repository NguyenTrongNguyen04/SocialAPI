import re
import time

from app.errors import ApiError
from app.fetchers.http import fetch_html

PHOTO_PATH_RE = re.compile(r"/photo/(\d+)", re.I)
BARE_VIDEO_RE = re.compile(r"^(https://(?:www\.)?tiktok\.com)/video/(\d+)", re.I)


def tiktok_fetch_url(url: str) -> str:
    rewritten = PHOTO_PATH_RE.sub(r"/video/\1", url, count=1)
    match = BARE_VIDEO_RE.match(rewritten)
    if match:
        return f"{match.group(1)}/@/video/{match.group(2)}"
    return rewritten


def _fetch_once(url: str, cookie: str, impersonate: str) -> tuple[str, str]:
    html, canonical = fetch_html(tiktok_fetch_url(url), "tiktok", cookie, impersonate=impersonate)
    rewritten = tiktok_fetch_url(canonical)
    if rewritten != canonical and ("/photo/" in canonical or "/video/" in canonical):
        html, canonical = fetch_html(rewritten, "tiktok", cookie, impersonate=impersonate)
    return html, canonical


def fetch_tiktok(url: str, cookie: str = "") -> tuple[str, str]:
    last_error = None
    for impersonate in ("safari17_0", "edge", "safari"):
        for attempt in range(2):
            try:
                return _fetch_once(url, cookie, impersonate)
            except ApiError as exc:
                last_error = exc
                if exc.code != "UPSTREAM_ERROR":
                    raise
                time.sleep(1.5 + attempt)
    raise last_error or ApiError("UPSTREAM_ERROR", "Không tải được trang TikTok")
