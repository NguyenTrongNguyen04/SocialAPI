from app.fetchers.http import fetch_html


def fetch_threads(url: str, cookie: str = "") -> tuple[str, str]:
    return fetch_html(url, "threads", cookie)
