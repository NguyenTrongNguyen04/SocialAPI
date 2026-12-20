from collections.abc import Callable

from app.detector import detect_platform
from app.errors import ApiError
from app.parsers.facebook import parse_facebook
from app.parsers.instagram import parse_instagram
from app.parsers.linkedin import parse_linkedin
from app.parsers.threads import parse_threads
from app.parsers.tiktok import parse_tiktok

PARSERS = {
    "facebook": parse_facebook,
    "tiktok": parse_tiktok,
    "instagram": parse_instagram,
    "threads": parse_threads,
    "linkedin": parse_linkedin,
}

FetchPage = Callable[[str, str], tuple[str, str]]


def resolve_post(url: str, fetch_page: FetchPage) -> dict:
    detected = detect_platform(url)
    html, canonical_url = fetch_page(detected.platform, detected.url)
    parsed = PARSERS[detected.platform](html, canonical_url)
    if parsed.login_required and not parsed.has_data():
        raise ApiError("LOGIN_REQUIRED", "Trang yêu cầu đăng nhập hoặc cookie hợp lệ")
    if parsed.not_found and not parsed.has_data():
        raise ApiError("POST_NOT_FOUND", "Không tìm thấy bài viết")
    if not parsed.has_data():
        raise ApiError("PARSE_FAILED", "Không đọc được nội dung hoặc số liệu bài viết")
    return {
        "ok": True,
        "platform": detected.platform,
        "url": detected.url,
        "canonical_url": canonical_url,
        "content": parsed.content,
        "metrics": {
            "reactions": parsed.reactions,
            "comments": parsed.comments,
            "shares": parsed.shares,
        },
    }
