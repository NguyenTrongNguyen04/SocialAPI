import time
import uuid
import re
from urllib.parse import urlsplit
from collections.abc import Callable
from datetime import datetime, timezone

from app.coordinator import Coalescer
from app.deadline import current_deadline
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
            "metric_sources": parsed.metric_sources,
        },
    }


def _verify_match(platform: str, request_url: str, canonical_url: str, parsed: ParsedPost) -> dict:
    requested = extract_identity(platform, request_url)
    canonical = extract_identity(platform, canonical_url)
    tokens = set(parsed.identity_tokens)
    if parsed.post_id:
        tokens.add(parsed.post_id)
    target = requested if requested.known() else canonical
    if platform == 'facebook':
        tokens = parsed.object_ids.get('video', set()) if target.kind == 'video' else parsed.object_ids.get('post', set()) | parsed.object_ids.get('pfbid', set())
    overlap = target.tokens & tokens
    if not overlap:
        if platform == 'facebook' and parsed.share_page_evidence:
            return {
                'verified': False,
                'confidence': 'inferred',
                'matched_on': 'share_page_content',
                'matched_id': parsed.post_id,
                'matched_kind': 'post',
                'post_id_kind': parsed.post_id_kind,
                'objects': {key: sorted(values) for key, values in parsed.object_ids.items()},
                'evidence': parsed.share_page_evidence,
            }
        raise ApiError("POST_MISMATCH", "Không đủ bằng chứng khớp đúng bài viết được yêu cầu")
    return {
        'verified': True,
        'matched_on': 'requested' if requested.known() else 'resolved',
        'matched_id': sorted(overlap)[0],
        'matched_kind': target.kind,
        'post_id_kind': parsed.post_id_kind or target.kind,
        'objects': {key: sorted(values) for key, values in parsed.object_ids.items()} or {target.kind or 'post': sorted(tokens)},
    }


def fetch_and_parse(url: str, fetch_page: FetchPage) -> dict:
    detected = detect_platform(url)
    deadline = current_deadline()
    if deadline:
        deadline.check()
    html, canonical_url = fetch_page(detected.platform, detected.url)
    if deadline:
        deadline.check()
    parsed = PARSERS[detected.platform](html, canonical_url or detected.url)
    # Broader page-based inference is explicitly limited to share/p → pfbid
    # wrappers. Direct post URLs, numeric redirects and Reels remain ID-based.
    if detected.platform == 'facebook' and not parsed.matched and re.fullmatch(r'/share/p/[^/]+/?', urlsplit(detected.url).path):
        canonical = detect_platform(canonical_url) if canonical_url else None
        target = extract_identity('facebook', canonical_url or '')
        if canonical and canonical.platform == 'facebook' and target.kind == 'post' and target.tokens and all(value.startswith('pfbid') for value in target.tokens):
            inferred = parse_facebook(html, canonical_url, allow_share_page=True)
            if inferred.share_page_evidence:
                parsed = inferred
    if not parsed.has_data() and canonical_url != detected.url:
        parsed = PARSERS[detected.platform](html, detected.url)

    if parsed.identity_mismatch:
        raise ApiError('POST_MISMATCH', 'Không đủ bằng chứng khớp đúng bài viết được yêu cầu')

    if parsed.private and not parsed.has_data():
        raise ApiError("POST_NOT_FOUND", "Bài viết không ở chế độ công khai")
    if parsed.login_required and not parsed.has_data():
        raise ApiError("LOGIN_REQUIRED", "Trang yêu cầu đăng nhập hoặc cookie hợp lệ")
    if parsed.not_found and not parsed.has_data():
        raise ApiError("POST_NOT_FOUND", "Không tìm thấy bài viết")
    if not parsed.has_data():
        raise ApiError("PARSE_FAILED", "Không đọc được nội dung hoặc số liệu bài viết")

    identity = _verify_match(detected.platform, detected.url, canonical_url, parsed)
    if deadline:
        deadline.check()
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
            "identity": identity,
        },
    )


def resolve_post(
    url: str,
    fetch_page: FetchPage,
    store: Store | None = None,
    max_age_seconds: int | None = None,
    refresh: bool = False,
    coordinator=None,
    coalescer: Coalescer | None = None,
    lease: tuple[str, str] | None = None,
    retry: bool = False,
) -> dict:
    detected = detect_platform(url)
    max_age = DEFAULT_MAX_AGE_SECONDS if max_age_seconds is None else max(0, max_age_seconds)
    bypass_cache = refresh or max_age == 0
    key = _cache_key(detected.platform, detected.url)

    def cached_success(cached: dict) -> dict | None:
        age = max(0, int(time.time() - cached["fetched_at"]))
        if cached["kind"] != "success" or age > max_age or max_age == 0:
            return None
        payload = dict(cached["payload"])
        payload["meta"] = dict(payload.get("meta") or {})
        payload["meta"]["cached"] = True
        payload["meta"]["cache_age_seconds"] = age
        payload["meta"]["served_at"] = utc_now_iso()
        payload["meta"]["fetched_at"] = _iso_from_epoch(cached["fetched_at"])
        payload["meta"]["request_id"] = uuid.uuid4().hex
        return payload

    if store and not bypass_cache:
        cached = store.get_cache(key)
        if cached:
            if cached["kind"] == "success":
                payload = cached_success(cached)
                if payload:
                    return payload
            elif cached["kind"] == "error" and not retry:
                error = cached["payload"]
                raise ApiError(error["code"], error["message"])

    coalescer = coalescer or Coalescer()
    owner, event = coalescer.begin(key)
    deadline = current_deadline()
    wait_timeout = deadline.remaining() if deadline else 180
    if not owner:
        wait_end = time.monotonic() + max(0, wait_timeout)
        while not event.is_set() and time.monotonic() < wait_end:
            if deadline:
                deadline.check()
            event.wait(timeout=min(.05, max(0, wait_end - time.monotonic())))
        if deadline:
            deadline.check()
        shared = coalescer.result(key, event)
        if shared:
            kind, value = shared
            if kind == "error":
                raise value
            payload = dict(value)
            payload["meta"] = dict(payload.get("meta") or {})
            payload["meta"]["served_at"] = utc_now_iso()
            payload["meta"]["request_id"] = uuid.uuid4().hex
            if store and not bypass_cache:
                cached = store.get_cache(key)
                if cached and cached["kind"] == "success":
                    refreshed = cached_success(cached)
                    if refreshed:
                        return refreshed
                    raise ApiError("UPSTREAM_ERROR", "Cache sau khi chờ đã vượt max_age_seconds")
            return payload
        if store and not bypass_cache:
            cached = store.get_cache(key)
            if cached and cached["kind"] == "error":
                raise ApiError(cached["payload"]["code"], cached["payload"]["message"])
            if cached and cached["kind"] == "success":
                payload = cached_success(cached)
                if payload:
                    return payload
        raise ApiError("UPSTREAM_ERROR", "Tác vụ gộp không trả kết quả")

    acquired = False
    finished = False
    try:
        if deadline:
            deadline.check()
        if coordinator is not None:
            timeout = deadline.remaining() if deadline else None
            if not coordinator.acquire(detected.platform, timeout=timeout):
                raise ApiError("UPSTREAM_ERROR", "Hết ngân sách thời gian khi chờ slot xử lý")
            acquired = True
        if deadline:
            deadline.check()
        try:
            inspector = getattr(fetch_page, 'inspect', None)
            payload = inspector(url) if inspector is not None else fetch_and_parse(url, fetch_page)
        except ApiError as exc:
            if store:
                existing = store.get_cache(key)
                if not existing or existing["kind"] != "success":
                    ttl = TRANSIENT_TTL_SECONDS if exc.code in {"UPSTREAM_ERROR", "PARSE_FAILED"} else INACCESSIBLE_TTL_SECONDS
                    store.set_cache(key, "error", {"code": exc.code, "message": exc.message}, ttl, lease=lease)
            coalescer.finish(key, "error", exc)
            finished = True
            raise
        if deadline:
            deadline.check()
        if store:
            fetched_at = store.set_cache(key, "success", payload, SUCCESS_TTL_SECONDS, lease=lease)
            payload["meta"]["fetched_at"] = _iso_from_epoch(fetched_at)
            payload["meta"]["served_at"] = payload["meta"]["fetched_at"]
        if deadline:
            deadline.check()
        coalescer.finish(key, "success", payload)
        finished = True
        return payload
    except Exception as exc:
        if not finished:
            error = exc if isinstance(exc, ApiError) else ApiError("UPSTREAM_ERROR", "Không xử lý được bài viết")
            coalescer.finish(key, "error", error)
        raise
    finally:
        if acquired and coordinator is not None:
            coordinator.release(detected.platform)
