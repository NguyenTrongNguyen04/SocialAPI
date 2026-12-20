import threading
import time
import uuid
from collections.abc import Callable
from datetime import datetime, timezone

from app.detector import detect_platform
from app.errors import ApiError
from app.identity import extract_identity, identities_overlap
from app.parsers.common import ParsedPost
from app.parsers.facebook import parse_facebook
from app.parsers.instagram import parse_instagram
from app.parsers.linkedin import parse_linkedin
from app.parsers.threads import parse_threads
from app.parsers.tiktok import parse_tiktok
from app.store import (
    DEFAULT_MAX_AGE_SECONDS,
    INACCESSIBLE_TTL_SECONDS,
    SUCCESS_TTL_SECONDS,
    TRANSIENT_TTL_SECONDS,
    Store,
)
from app.timeutil import utc_now_iso

PARSERS = {
    "facebook": parse_facebook,
    "tiktok": parse_tiktok,
    "instagram": parse_instagram,
    "threads": parse_threads,
    "linkedin": parse_linkedin,
}

FetchPage = Callable[[str, str], tuple[str, str]]
_INFLIGHT: dict[str, threading.Event] = {}
_INFLIGHT_LOCK = threading.Lock()


def _iso_from_epoch(value: float) -> str:
    return datetime.fromtimestamp(value, timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _cache_key(platform: str, url: str) -> str:
    return f"{platform}:{url}"


def _response_from_parsed(detected_url: str, platform: str, canonical_url: str, parsed: ParsedPost, meta: dict) -> dict:
    missing = parsed.missing_fields()
    return {
        "ok": True,
        "platform": platform,
        "url": detected_url,
        "canonical_url": canonical_url,
        "post_id": parsed.post_id,
        "content": parsed.content,
        "published_at": parsed.published_at,
        "content_type": parsed.content_type or "unknown",
        "video_duration_seconds": parsed.video_duration_seconds,
        "image_count": parsed.image_count,
        "visibility": parsed.visibility or "unknown",
        "author": {
            "id": parsed.author_id,
            "name": parsed.author_name,
            "profile_url": parsed.author_profile_url,
            "avatar_url": parsed.author_avatar_url,
        },
        "metrics": {
            "reactions": parsed.reactions,
            "comments": parsed.comments,
            "shares": parsed.shares,
            "views": parsed.views,
        },
        "meta": {
            **meta,
            "partial": bool(missing),
            "missing_fields": missing,
        },
    }


def _verify_match(platform: str, request_url: str, canonical_url: str, parsed: ParsedPost) -> None:
    requested = extract_identity(platform, request_url)
    canonical = extract_identity(platform, canonical_url)
    tokens = set(parsed.identity_tokens)
    if parsed.post_id:
        tokens.add(parsed.post_id)

    if requested.known():
        if identities_overlap(requested, tokens):
            return
        # Facebook share/permalink aliases can differ; require canonical identity overlap instead.
        if platform == "facebook" and canonical.known() and identities_overlap(canonical, tokens):
            return
        if platform == "facebook" and parsed.matched and canonical_url != request_url:
            return
        raise ApiError("POST_MISMATCH", "Không đủ bằng chứng khớp đúng bài viết được yêu cầu")

    if canonical.known() and tokens and not identities_overlap(canonical, tokens):
        raise ApiError("POST_MISMATCH", "Không đủ bằng chứng khớp đúng bài viết được yêu cầu")
    if not parsed.matched and not tokens:
        raise ApiError("POST_MISMATCH", "Không đủ bằng chứng khớp đúng bài viết được yêu cầu")


def fetch_and_parse(url: str, fetch_page: FetchPage) -> dict:
    detected = detect_platform(url)
    html, canonical_url = fetch_page(detected.platform, detected.url)
    parsed = PARSERS[detected.platform](html, canonical_url or detected.url)
    if not parsed.has_data() and canonical_url != detected.url:
        parsed = PARSERS[detected.platform](html, detected.url)

    if parsed.private and not parsed.has_data():
        raise ApiError("POST_NOT_FOUND", "Bài viết không ở chế độ công khai")
    if parsed.login_required and not parsed.has_data():
        raise ApiError("LOGIN_REQUIRED", "Trang yêu cầu đăng nhập hoặc cookie hợp lệ")
    if parsed.not_found and not parsed.has_data():
        raise ApiError("POST_NOT_FOUND", "Không tìm thấy bài viết")
    if not parsed.has_data():
        raise ApiError("PARSE_FAILED", "Không đọc được nội dung hoặc số liệu bài viết")

    _verify_match(detected.platform, detected.url, canonical_url, parsed)
    if not canonical_url:
        raise ApiError("PARSE_FAILED", "Chưa xác định được canonical URL")

    fetched_at = utc_now_iso()
    return _response_from_parsed(
        detected.url,
        detected.platform,
        canonical_url,
        parsed,
        {
            "request_id": uuid.uuid4().hex,
            "fetched_at": fetched_at,
            "served_at": fetched_at,
            "cached": False,
            "cache_age_seconds": 0,
        },
    )


def resolve_post(
    url: str,
    fetch_page: FetchPage,
    store: Store | None = None,
    max_age_seconds: int | None = None,
    refresh: bool = False,
) -> dict:
    detected = detect_platform(url)
    max_age = DEFAULT_MAX_AGE_SECONDS if max_age_seconds is None else max(0, max_age_seconds)
    key = _cache_key(detected.platform, detected.url)

    if store and not refresh and max_age > 0:
        cached = store.get_cache(key)
        if cached and cached["kind"] == "success":
            age = max(0, int(time.time() - cached["fetched_at"]))
            if age <= max_age:
                payload = dict(cached["payload"])
                payload["meta"] = dict(payload.get("meta") or {})
                payload["meta"]["cached"] = True
                payload["meta"]["cache_age_seconds"] = age
                payload["meta"]["served_at"] = utc_now_iso()
                payload["meta"]["fetched_at"] = _iso_from_epoch(cached["fetched_at"])
                payload["meta"]["request_id"] = uuid.uuid4().hex
                return payload

    owner = False
    event = None
    with _INFLIGHT_LOCK:
        event = _INFLIGHT.get(key)
        if event is None:
            event = threading.Event()
            _INFLIGHT[key] = event
            owner = True
    if not owner:
        event.wait(timeout=180)
        if store:
            cached = store.get_cache(key)
            if cached and cached["kind"] == "success":
                age = max(0, int(time.time() - cached["fetched_at"]))
                payload = dict(cached["payload"])
                payload["meta"] = dict(payload.get("meta") or {})
                payload["meta"]["cached"] = True
                payload["meta"]["cache_age_seconds"] = age
                payload["meta"]["served_at"] = utc_now_iso()
                payload["meta"]["fetched_at"] = _iso_from_epoch(cached["fetched_at"])
                payload["meta"]["request_id"] = uuid.uuid4().hex
                return payload
        return fetch_and_parse(url, fetch_page)

    try:
        try:
            payload = fetch_and_parse(url, fetch_page)
        except ApiError as exc:
            if store:
                ttl = TRANSIENT_TTL_SECONDS if exc.code in {"UPSTREAM_ERROR", "PARSE_FAILED"} else INACCESSIBLE_TTL_SECONDS
                store.set_cache(key, "error", {"code": exc.code, "message": exc.message}, ttl)
            raise
        if store:
            fetched_at = store.set_cache(key, "success", payload, SUCCESS_TTL_SECONDS)
            payload["meta"]["fetched_at"] = _iso_from_epoch(fetched_at)
            payload["meta"]["served_at"] = payload["meta"]["fetched_at"]
        return payload
    finally:
        event.set()
        with _INFLIGHT_LOCK:
            _INFLIGHT.pop(key, None)
