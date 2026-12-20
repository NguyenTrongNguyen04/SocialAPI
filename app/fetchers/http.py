from urllib.parse import urljoin

from app.attempts import consume_attempt
from app.deadline import current_deadline
from app.detector import assert_same_platform
from app.errors import ApiError

MAX_BYTES = 8 * 1024 * 1024
TIMEOUT = 20


def read_limited_body(chunks, max_bytes: int = MAX_BYTES) -> bytes:
    deadline = current_deadline()
    body = bytearray()
    for chunk in chunks:
        if deadline:
            deadline.check()
        if not chunk:
            continue
        body.extend(chunk)
        if len(body) > max_bytes:
            raise ApiError("UPSTREAM_ERROR", "Trang tra ve qua lon")
    return bytes(body)


def fetch_html(
    url: str,
    platform: str,
    cookie: str = "",
    impersonate: str = "chrome",
    timeout: int = TIMEOUT,
    http_get=None,
) -> tuple[str, str]:
    session = None
    if http_get is None:
        try:
            from curl_cffi import requests
        except ImportError as exc:
            raise ApiError("UPSTREAM_ERROR", "Can cai thu vien curl_cffi") from exc
        session = requests.Session()

        def http_get(current_url, timeout, stream=True):
            return session.get(
                current_url,
                headers=headers,
                impersonate=impersonate,
                allow_redirects=False,
                timeout=timeout,
                stream=stream,
            )

    current = url
    headers = {
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.8",
    }
    if cookie:
        headers["Cookie"] = cookie

    try:
        consume_attempt()
        for _ in range(10):
            deadline = current_deadline()
            request_timeout = deadline.request_timeout(timeout) if deadline else timeout
            try:
                response = http_get(current, timeout=request_timeout, stream=True)
            except ApiError:
                raise
            except Exception as exc:
                raise ApiError("UPSTREAM_ERROR", "Khong tai duoc trang nen tang") from exc

            try:
                status = response.status_code
                location = response.headers.get("Location")
                if status in (301, 302, 303, 307, 308) and location:
                    nxt = urljoin(current, location)
                    current = assert_same_platform(nxt, platform)
                    continue
                if status in (401, 403, 404):
                    raise ApiError("UPSTREAM_ERROR", "Nen tang tra loi khong du de ket luan bai viet")
                if status >= 400:
                    raise ApiError("UPSTREAM_ERROR", f"Nen tang tra HTTP {status}")

                body = read_limited_body(response.iter_content(chunk_size=65536))
                text = body.decode(getattr(response, "encoding", None) or "utf-8", errors="replace")
                lowered = text.lower()
                if "wafchallenge" in lowered or ("please wait" in lowered and len(text) < 5000):
                    raise ApiError("UPSTREAM_ERROR", "Nen tang dang chan request tu dong")
                return text, current
            finally:
                close = getattr(response, "close", None)
                if close:
                    close()
        raise ApiError("UPSTREAM_ERROR", "Qua nhieu redirect")
    finally:
        if session is not None:
            session.close()
