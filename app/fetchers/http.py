from urllib.parse import urljoin

from app.detector import assert_same_platform
from app.errors import ApiError

MAX_BYTES = 8 * 1024 * 1024
TIMEOUT = 20


def fetch_html(
    url: str,
    platform: str,
    cookie: str = "",
    impersonate: str = "chrome",
    timeout: int = TIMEOUT,
) -> tuple[str, str]:
    try:
        from curl_cffi import requests
    except ImportError as exc:
        raise ApiError("UPSTREAM_ERROR", "Can cai thu vien curl_cffi") from exc

    session = requests.Session()
    current = url
    headers = {
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.8",
    }
    if cookie:
        headers["Cookie"] = cookie

    try:
        for _ in range(10):
            try:
                response = session.get(
                    current,
                    headers=headers,
                    impersonate=impersonate,
                    allow_redirects=False,
                    timeout=timeout,
                )
            except Exception as exc:
                raise ApiError("UPSTREAM_ERROR", "Khong tai duoc trang nen tang") from exc

            status = response.status_code
            location = response.headers.get("Location")
            if status in (301, 302, 303, 307, 308) and location:
                nxt = urljoin(current, location)
                current = assert_same_platform(nxt, platform)
                continue
            if status == 404:
                raise ApiError("POST_NOT_FOUND", "Khong tim thay bai viet")
            if status in (401, 403):
                raise ApiError("LOGIN_REQUIRED", "Nen tang yeu cau dang nhap hoac cookie hop le")
            if status >= 400:
                raise ApiError("UPSTREAM_ERROR", f"Nen tang tra HTTP {status}")
            body = response.content or b""
            if len(body) > MAX_BYTES:
                raise ApiError("UPSTREAM_ERROR", "Trang tra ve qua lon")
            text = body.decode(response.encoding or "utf-8", errors="replace")
            lowered = text.lower()
            if "wafchallenge" in lowered or ("please wait" in lowered and len(text) < 5000):
                raise ApiError("UPSTREAM_ERROR", "Nen tang dang chan request tu dong")
            return text, current
        raise ApiError("UPSTREAM_ERROR", "Qua nhieu redirect")
    finally:
        session.close()
