import time

from app.errors import ApiError
from app.fetchers.http import fetch_html


def fetch_linkedin(url: str, cookie: str = "") -> tuple[str, str]:
    last_error = None
    for attempt in range(4):
        for impersonate in ("chrome", "safari", "edge"):
            try:
                return fetch_html(url, "linkedin", cookie, impersonate=impersonate, timeout=30)
            except ApiError as exc:
                last_error = exc
                if exc.code != "UPSTREAM_ERROR":
                    raise
                time.sleep(1.5 + attempt)
    if last_error:
        raise last_error
    raise ApiError("UPSTREAM_ERROR", "Không tải được trang LinkedIn")
