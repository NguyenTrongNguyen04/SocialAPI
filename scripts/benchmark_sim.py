"""Synthetic benchmark for queue, concurrency, cache, and recovery.

This script never calls Facebook, TikTok, Instagram, Threads, or LinkedIn.
"""

from __future__ import annotations

import json
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.coordinator import Coalescer
from app.jobs import JobWorker, submit_job
from app.runtime_config import RuntimeConfig
from app.service import resolve_post
from app.store import Store

FIXTURE = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "tiktok_video.html"


def percentile(values: list[float], pct: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(round((pct / 100) * (len(ordered) - 1)))))
    return ordered[index]


def main() -> None:
    html = FIXTURE.read_text(encoding="utf-8")
    calls = {"count": 0}

    def fake_fetch(platform: str, url: str) -> tuple[str, str]:
        calls["count"] += 1
        video_id = url.rstrip("/").rsplit("/", 1)[-1]
        return html.replace('"id": "123"', f'"id": "{video_id}"'), url

    with tempfile.TemporaryDirectory() as tmp:
        store = Store(Path(tmp) / "socialapi.db")
        coalescer = Coalescer()
        cold_times = []
        for index in range(10):
            started = time.perf_counter()
            resolve_post(
                f"https://www.tiktok.com/@user/video/{1000 + index}",
                fake_fetch,
                store=store,
                coalescer=coalescer,
            )
            cold_times.append((time.perf_counter() - started) * 1000)

        cache_times = []
        for index in range(10):
            started = time.perf_counter()
            payload = resolve_post(
                f"https://www.tiktok.com/@user/video/{1000 + index}",
                fake_fetch,
                store=store,
                coalescer=coalescer,
            )
            cache_times.append((time.perf_counter() - started) * 1000)
            assert payload["meta"]["cached"] is True

        config = RuntimeConfig(
            job_budget_seconds=180,
            job_max_attempts=3,
            job_lease_seconds=30,
            global_concurrency=2,
            facebook_concurrency=1,
            tiktok_concurrency=1,
            instagram_concurrency=1,
            threads_concurrency=1,
            linkedin_concurrency=1,
            cleanup_batch_size=100,
        )
        worker = JobWorker(store, fake_fetch, coalescer=coalescer, config=config)
        worker.start()
        job_ids = []
        submitted_at = {}
        for index in range(8):
            job = submit_job(
                store,
                "bench-key",
                {"url": f"https://www.tiktok.com/@user/video/{2000 + index}", "max_age_seconds": 3600, "refresh": False},
                None,
            )
            job_ids.append(job["job_id"])
            submitted_at[job["job_id"]] = time.time()

        queue_waits = []
        processing = []
        deadline = time.time() + 10
        done = {}
        while time.time() < deadline and len(done) < len(job_ids):
            for job_id in job_ids:
                row = store.get_job(job_id)
                if row and row["status"] in {"succeeded", "failed"} and job_id not in done:
                    done[job_id] = row
                    queue_waits.append(row.get("queue_wait_ms") or 0)
                    if row.get("processing_started_at"):
                        processing.append(max(0.0, (row["updated_at"] - row["processing_started_at"]) * 1000))
            time.sleep(0.05)
        worker.stop()

        report = {
            "mode": "synthetic",
            "live_platforms_called": False,
            "cold_fetch_ms": {
                "p50": percentile(cold_times, 50),
                "p95": percentile(cold_times, 95),
            },
            "cache_hit_ms": {
                "p50": percentile(cache_times, 50),
                "p95": percentile(cache_times, 95),
            },
            "jobs": {
                "submitted": len(job_ids),
                "completed": len(done),
                "success_rate": (sum(1 for row in done.values() if row["status"] == "succeeded") / len(job_ids)) if job_ids else 0,
                "queue_wait_ms": {
                    "p50": percentile(queue_waits, 50),
                    "p95": percentile(queue_waits, 95),
                },
                "processing_ms": {
                    "p50": percentile(processing, 50),
                    "p95": percentile(processing, 95),
                },
            },
            "upstream_calls": calls["count"],
            "note": "Synthetic fixture numbers do not prove real Facebook/TikTok/LinkedIn stability or 73 posts/hour capacity.",
        }
        print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
