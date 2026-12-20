from app.attempts import current_job_attempt
from app.fetchers.http import fetch_html

IMPERSONATIONS = ("chrome", "safari", "edge")


def fetch_linkedin(url: str, cookie: str = "") -> tuple[str, str]:
    impersonate = IMPERSONATIONS[(current_job_attempt() - 1) % len(IMPERSONATIONS)]
    return fetch_html(url, "linkedin", cookie, impersonate=impersonate, timeout=30)
