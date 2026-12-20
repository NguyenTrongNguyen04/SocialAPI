from app.fetchers.facebook import fetch_facebook
from app.fetchers.instagram import fetch_instagram
from app.fetchers.linkedin import fetch_linkedin
from app.fetchers.threads import fetch_threads
from app.fetchers.tiktok import fetch_tiktok

FETCHERS = {
    "facebook": fetch_facebook,
    "tiktok": fetch_tiktok,
    "instagram": fetch_instagram,
    "threads": fetch_threads,
    "linkedin": fetch_linkedin,
}


def fetch_for_platform(platform: str, url: str, cookies: dict[str, str] | None = None) -> tuple[str, str]:
    cookies = cookies or {}
    fetcher = FETCHERS[platform]
    return fetcher(url, cookies.get(platform, ""))
