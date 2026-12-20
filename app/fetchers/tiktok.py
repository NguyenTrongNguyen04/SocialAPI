import re

from app.attempts import current_job_attempt
from app.errors import ApiError
from app.fetchers.http import fetch_html

PHOTO_PATH_RE = re.compile(r"/photo/(\d+)", re.I)
BARE_VIDEO_RE = re.compile(r"^(https://(?:www\.)?tiktok\.com)/video/(\d+)", re.I)
IMPERSONATIONS = ("safari17_0", "edge", "safari")


def tiktok_fetch_url(url: str) -> str:
    rewritten = PHOTO_PATH_RE.sub(r"/video/\1", url, count=1)
    match = BARE_VIDEO_RE.match(rewritten)
    if match:
        return f"{match.group(1)}/@/video/{match.group(2)}"
    return rewritten


def fetch_tiktok(url: str, cookie: str = "") -> tuple[str, str]:
    impersonate = IMPERSONATIONS[(current_job_attempt() - 1) % len(IMPERSONATIONS)]
    html, canonical = fetch_html(tiktok_fetch_url(url), "tiktok", cookie, impersonate=impersonate)
    rewritten = tiktok_fetch_url(canonical)
    if rewritten != canonical and ("/photo/" in canonical or "/video/" in canonical):
        html, canonical = fetch_html(rewritten, "tiktok", cookie, impersonate=impersonate)
    return html, canonical
