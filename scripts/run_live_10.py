"""One-off live run for 10 sheet URLs. Does not print cookies, API keys, or captions."""

from __future__ import annotations

import json
import sys
import tempfile
import time
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

load_dotenv(ROOT / ".env")

from app.config import load_settings
from app.detector import detect_platform
from app.errors import ApiError
from app.fetchers import fetch_for_platform
from app.identity import extract_identity, identities_overlap
from app.service import resolve_post
from app.store import Store

CASES = [
    {"id": "SUB-001", "platform": "threads", "url": "https://www.threads.com/share/N52fckkXn", "prev_canonical": "https://www.threads.com/@tranvu_417/post/DhAf9e6kTm8"},
    {"id": "SUB-002", "platform": "tiktok", "url": "https://www.tiktok.com/@loccockysu/video/7719362868419792134", "prev_canonical": "https://www.tiktok.com/@loccockysu/video/7719362868419792134"},
    {"id": "SUB-005", "platform": "facebook", "url": "https://www.facebook.com/share/p/1EuQn6TSkv/", "prev_canonical": "https://www.facebook.com/hnamsflex/posts/pfbid038EvdU8WBDEd4oK85com5gXDWPeyvX7C5TMjUzExc3oyqUy92PDmR8XQy77KXJWeul"},
    {"id": "SUB-007", "platform": "tiktok", "url": "https://vt.tiktok.com/ZSG59gyjo/", "prev_canonical": "https://www.tiktok.com/@nyumi.io/video/7719774286143065396"},
    {"id": "SUB-010", "platform": "linkedin", "url": "https://lnkd.in/p/gP3kUwUT", "prev_canonical": "https://www.linkedin.com/posts/trahoangdev_aithucchien-aiambassador-khoanhkhacaithucchien-ugcPost-7538684499467935745-8jOK/"},
    {"id": "SUB-016", "platform": "facebook", "url": "https://www.facebook.com/share/r/1BaiEVYJKL/", "prev_canonical": "https://www.facebook.com/reel/1058827077236118/"},
    {"id": "SUB-020", "platform": "tiktok", "url": "https://www.tiktok.com/@emtrang_ngo/photo/7719932583563545876", "prev_canonical": "https://www.tiktok.com/@emtrang_ngo/video/7719932583563545876"},
    {"id": "SUB-021", "platform": "facebook", "url": "https://www.facebook.com/reel/1168201345931253", "prev_canonical": "https://www.facebook.com/reel/1168201345931253"},
    {"id": "SUB-032", "platform": "linkedin", "url": "https://www.linkedin.com/feed/update/urn:li:activity:7539003357856718848/", "prev_canonical": "https://www.linkedin.com/feed/update/urn:li:activity:7539003357856718848/"},
    {"id": "SUB-056", "platform": "instagram", "url": "https://www.instagram.com/reel/DhBEGAQScG-/", "prev_canonical": "https://www.instagram.com/reels/DhBEGAQScG-/"},
]


def percentile(values: list[float], pct: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(round((pct / 100) * (len(ordered) - 1)))))
    return round(ordered[index], 1)


def identity_ok(platform: str, request_url: str, payload: dict | None, prev_canonical: str) -> dict:
    if not payload:
        return {"correct_post": False, "reason": "no_payload"}
    tokens = set()
    if payload.get("post_id"):
        tokens.add(str(payload["post_id"]))
    requested = extract_identity(platform, request_url)
    canonical = extract_identity(platform, payload.get("canonical_url") or "")
    previous = extract_identity(platform, prev_canonical)
    request_match = identities_overlap(requested, tokens) if requested.known() else None
    canonical_match = identities_overlap(canonical, tokens) if canonical.known() else None
    previous_match = bool(previous.tokens & (canonical.tokens | tokens | requested.tokens)) if previous.known() else None
    if requested.known():
        correct = bool(request_match or (canonical_match and previous_match is not False))
        reason = "request_id_overlap" if request_match else "canonical_or_previous"
    elif canonical.known() and canonical_match:
        correct = previous_match is not False
        reason = "share_or_shortlink_canonical"
    else:
        correct = False
        reason = "insufficient_identity"
    if previous.known() and previous_match is False:
        correct = False
        reason = "canonical_differs_from_previous_batch"
    return {
        "correct_post": correct,
        "reason": reason,
        "request_match": request_match,
        "canonical_match": canonical_match,
        "previous_match": previous_match,
        "canonical_tokens": sorted(canonical.tokens),
        "previous_tokens": sorted(previous.tokens),
    }


def metric_flags(payload: dict | None) -> dict | None:
    if not payload:
        return None
    metrics = payload.get("metrics") or {}
    return {key: metrics.get(key) is not None for key in ("reactions", "comments", "shares", "views")}


def main() -> None:
    settings = load_settings()
    cookies = {
        "facebook": settings.facebook_cookie,
        "instagram": settings.instagram_cookie,
        "tiktok": settings.tiktok_cookie,
        "threads": settings.threads_cookie,
        "linkedin": settings.linkedin_cookie,
    }

    def fetch_page(platform: str, url: str) -> tuple[str, str]:
        return fetch_for_platform(platform, url, cookies)

    results = []
    cold_times = []
    cache_times = []
    with tempfile.TemporaryDirectory() as tmp:
        store = Store(Path(tmp) / "live.db")
        for case in CASES:
            detected = detect_platform(case["url"])
            started = time.perf_counter()
            payload = None
            error = None
            try:
                payload = resolve_post(case["url"], fetch_page, store=store, refresh=True)
            except ApiError as exc:
                error = {"code": exc.code, "message": exc.message}
            cold_ms = (time.perf_counter() - started) * 1000
            cold_times.append(cold_ms)

            cache_payload = None
            cache_error = None
            cache_ms = None
            if payload:
                started = time.perf_counter()
                try:
                    cache_payload = resolve_post(case["url"], fetch_page, store=store, max_age_seconds=3600)
                except ApiError as exc:
                    cache_error = exc.code
                cache_ms = (time.perf_counter() - started) * 1000
                cache_times.append(cache_ms)

            check = identity_ok(detected.platform, detected.url, payload, case["prev_canonical"])
            item = {
                "id": case["id"],
                "platform": detected.platform,
                "url": case["url"],
                "ok": bool(payload and payload.get("ok")),
                "error": error,
                "cold_ms": round(cold_ms, 1),
                "cache_ms": None if cache_ms is None else round(cache_ms, 1),
                "cached": None if not cache_payload else cache_payload.get("meta", {}).get("cached"),
                "cache_error": cache_error,
                "fetched_at_preserved": None
                if not (payload and cache_payload)
                else payload.get("meta", {}).get("fetched_at") == cache_payload.get("meta", {}).get("fetched_at"),
                "post_id": None if not payload else payload.get("post_id"),
                "canonical_url": None if not payload else payload.get("canonical_url"),
                "content_present": None if not payload else bool(payload.get("content")),
                "metrics": None if not payload else payload.get("metrics"),
                "metric_complete": metric_flags(payload),
                "partial": None if not payload else payload.get("meta", {}).get("partial"),
                "missing_fields": None if not payload else payload.get("meta", {}).get("missing_fields"),
                "identity": check,
            }
            results.append(item)
            status = "OK" if item["ok"] else (error or {}).get("code")
            print(f"{case['id']} {detected.platform} {status} {round(cold_ms)}ms correct={check['correct_post']}", flush=True)

    compared = [item for item in results if item["ok"]]
    report = {
        "mode": "live",
        "count": len(results),
        "success_rate": sum(1 for item in results if item["ok"]) / len(results),
        "correct_post_rate": (sum(1 for item in compared if item["identity"]["correct_post"]) / len(compared)) if compared else None,
        "cold_ms": {"p50": percentile(cold_times, 50), "p95": percentile(cold_times, 95)},
        "cache_hit_ms": {"p50": percentile(cache_times, 50), "p95": percentile(cache_times, 95)},
        "metric_rates": {
            key: (
                sum(1 for item in compared if item["metric_complete"] and item["metric_complete"][key]) / len(compared)
                if compared
                else None
            )
            for key in ("reactions", "comments", "shares", "views")
        },
        "results": results,
        "note": "correct_post uses URL/canonical identity and previous batch canonical IDs. ok:true alone is not treated as proof.",
    }
    out = ROOT / "tests" / "_live_10_results.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: report[k] for k in report if k != "results"}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
