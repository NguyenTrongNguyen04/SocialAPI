from app.fetchers.http import fetch_html


def fetch_instagram(url: str, cookie: str = "") -> tuple[str, str]:
    return fetch_html(url, "instagram", cookie)
