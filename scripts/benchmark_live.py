"""Live benchmark. Runs only when SOCIALAPI_LIVE_URLS points to a file of real URLs.

Without that file, the script prints CHƯA CHẠY and exits 0.
It never treats ok:true as proof that the returned post is correct.
A comparison file may be supplied with SOCIALAPI_LIVE_EXPECTATIONS.
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def percentile(values: list[float], pct: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(round((pct / 100) * (len(ordered) - 1)))))
    return ordered[index]


def main() -> None:
    urls_path = os.getenv("SOCIALAPI_LIVE_URLS")
    if not urls_path or not Path(urls_path).exists():
        print("LIVE BENCHMARK CHƯA CHẠY: thiếu SOCIALAPI_LIVE_URLS hoặc file danh sách link.")
        return

    from app.detector import detect_platform
    from app.errors import ApiError
    from app.fetchers import fetch_for_platform
    from app.service import resolve_post

    urls = [line.strip() for line in Path(urls_path).read_text(encoding="utf-8").splitlines() if line.strip() and not line.startswith("#")]
    expectations = {}
    expect_path = os.getenv("SOCIALAPI_LIVE_EXPECTATIONS")
    if expect_path and Path(expect_path).exists():
        expectations = json.loads(Path(expect_path).read_text(encoding="utf-8"))

    cookies = {
        "facebook": os.getenv("FACEBOOK_COOKIE", ""),
        "instagram": os.getenv("INSTAGRAM_COOKIE", ""),
        "tiktok": os.getenv("TIKTOK_COOKIE", ""),
        "threads": os.getenv("THREADS_COOKIE", ""),
        "linkedin": os.getenv("LINKEDIN_COOKIE", ""),
    }

    def fetch_page(platform: str, url: str) -> tuple[str, str]:
        return fetch_for_platform(platform, url, cookies)

    results = []
    for url in urls:
        started = time.perf_counter()
        try:
            payload = resolve_post(url, fetch_page, store=None, refresh=True)
            error = None
        except ApiError as exc:
            payload = None
            error = exc.code
        elapsed_ms = (time.perf_counter() - started) * 1000
        expected = expectations.get(url) or {}
        correct_post = None
        if payload and expected.get("post_id"):
            correct_post = payload.get("post_id") == expected["post_id"]
        metric_complete = None
        if payload:
            metric_complete = {
                key: payload["metrics"].get(key) is not None
                for key in ("reactions", "comments", "shares", "views")
            }
        results.append(
            {
                "url": url,
                "platform": detect_platform(url).platform if error != "UNSUPPORTED_URL" else None,
                "ok": bool(payload and payload.get("ok")),
                "error": error,
                "elapsed_ms": elapsed_ms,
                "correct_post": correct_post,
                "metric_complete": metric_complete,
            }
        )

    compared = [item for item in results if item["correct_post"] is not None]
    report = {
        "mode": "live",
        "ran": True,
        "count": len(results),
        "success_rate": (sum(1 for item in results if item["ok"]) / len(results)) if results else 0,
        "correct_post_rate": (sum(1 for item in compared if item["correct_post"]) / len(compared)) if compared else None,
        "correct_post_note": None if compared else "Chưa có dữ liệu đối chiếu; không kết luận đúng bài chỉ vì ok:true.",
        "p50_ms": percentile([item["elapsed_ms"] for item in results], 50),
        "p95_ms": percentile([item["elapsed_ms"] for item in results], 95),
        "results": results,
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
