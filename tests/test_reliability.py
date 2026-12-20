import threading
import time
from pathlib import Path

from app.deadline import Deadline, reset_deadline, set_deadline
from app.errors import ApiError
from app.jobs import JobWorker, submit_job
from app.service import resolve_post
from app.store import Store
from app.coordinator import Coalescer


def test_idempotency_is_atomic_under_concurrency(tmp_path):
    store = Store(tmp_path / "socialapi.db")
    results = []
    barrier = threading.Barrier(20)

    def worker():
        barrier.wait()
        results.append(
            submit_job(
                store,
                "test-key",
                {"url": "https://www.tiktok.com/@user/video/123", "max_age_seconds": None, "refresh": False},
                "same-key",
            )["job_id"]
        )

    threads = [threading.Thread(target=worker) for _ in range(20)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert len(set(results)) == 1
    conn = store._connect()
    try:
        count = conn.execute("SELECT COUNT(*) AS n FROM jobs").fetchone()["n"]
    finally:
        conn.close()
    assert count == 1


def test_idempotency_conflict_on_different_payload(tmp_path):
    store = Store(tmp_path / "socialapi.db")
    submit_job(store, "test-key", {"url": "https://www.tiktok.com/@user/video/123"}, "k1")
    try:
        submit_job(store, "test-key", {"url": "https://www.tiktok.com/@user/video/999"}, "k1")
        raised = None
    except ApiError as exc:
        raised = exc
    assert raised is not None
    assert raised.code == "IDEMPOTENCY_CONFLICT"


def test_two_stores_cannot_claim_same_job(tmp_path):
    path = tmp_path / "socialapi.db"
    first = Store(path)
    second = Store(path)
    submit_job(first, "test-key", {"url": "https://www.tiktok.com/@user/video/123"}, None)
    claimed = []
    barrier = threading.Barrier(2)

    def claim(store, owner):
        barrier.wait()
        claimed.append(store.claim_job(owner, 30))

    threads = [
        threading.Thread(target=claim, args=(first, "a")),
        threading.Thread(target=claim, args=(second, "b")),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    winners = [item for item in claimed if item]
    assert len(winners) == 1


def test_lost_lease_cannot_finish_job(tmp_path):
    store = Store(tmp_path / "socialapi.db")
    job = submit_job(store, "test-key", {"url": "https://www.tiktok.com/@user/video/123"}, None)
    claimed = store.claim_job("owner-a", 30)
    assert claimed["job_id"] == job["job_id"]
    assert store.finish_job(job["job_id"], "owner-b", "succeeded", result={"ok": True}) is False
    assert store.get_job(job["job_id"])["status"] == "running"


def test_valid_lease_is_not_requeued_on_recover(tmp_path):
    store = Store(tmp_path / "socialapi.db")
    submit_job(store, "test-key", {"url": "https://www.tiktok.com/@user/video/123"}, None)
    claimed = store.claim_job("owner-a", 30)
    store.recover_expired_leases(3)
    assert store.get_job(claimed["job_id"])["status"] == "running"


def test_expired_lease_is_recovered(tmp_path):
    store = Store(tmp_path / "socialapi.db")
    submit_job(store, "test-key", {"url": "https://www.tiktok.com/@user/video/123"}, None)
    claimed = store.claim_job("owner-a", 0)
    time.sleep(0.01)
    store.recover_expired_leases(3)
    assert store.get_job(claimed["job_id"])["status"] == "queued"


def test_negative_cache_avoids_second_upstream_call(tmp_path):
    store = Store(tmp_path / "socialapi.db")
    calls = {"count": 0}

    def fake_fetch(platform, url):
        calls["count"] += 1
        raise ApiError("UPSTREAM_ERROR", "tam thoi")

    for _ in range(2):
        try:
            resolve_post("https://www.tiktok.com/@user/video/123", fake_fetch, store=store, coalescer=Coalescer())
        except ApiError as exc:
            assert exc.code == "UPSTREAM_ERROR"
    assert calls["count"] == 1


def test_refresh_and_zero_max_age_bypass_cache(tmp_path):
    store = Store(tmp_path / "socialapi.db")
    html = Path("tests/fixtures/tiktok_video.html").read_text(encoding="utf-8")
    calls = {"count": 0}

    def fake_fetch(platform, url):
        calls["count"] += 1
        return html, url

    resolve_post("https://www.tiktok.com/@user/video/123", fake_fetch, store=store, coalescer=Coalescer())
    resolve_post("https://www.tiktok.com/@user/video/123", fake_fetch, store=store, refresh=True, coalescer=Coalescer())
    resolve_post("https://www.tiktok.com/@user/video/123", fake_fetch, store=store, max_age_seconds=0, coalescer=Coalescer())
    assert calls["count"] == 3


def test_cached_success_keeps_fetched_at(tmp_path):
    store = Store(tmp_path / "socialapi.db")
    html = Path("tests/fixtures/tiktok_video.html").read_text(encoding="utf-8")

    def fake_fetch(platform, url):
        return html, url

    first = resolve_post("https://www.tiktok.com/@user/video/123", fake_fetch, store=store, coalescer=Coalescer())
    second = resolve_post("https://www.tiktok.com/@user/video/123", fake_fetch, store=store, coalescer=Coalescer())
    assert second["meta"]["cached"] is True
    assert second["meta"]["fetched_at"] == first["meta"]["fetched_at"]


def test_deadline_blocks_new_request_after_expiry():
    deadline = Deadline(0.01)
    token = set_deadline(deadline)
    time.sleep(0.02)
    try:
        deadline.check()
        raised = False
    except ApiError:
        raised = True
    finally:
        reset_deadline(token)
    assert raised is True


def test_coalesced_waiters_share_upstream_error(tmp_path):
    store = Store(tmp_path / "socialapi.db")
    coalescer = Coalescer()
    calls = {"count": 0}
    started = threading.Event()
    release = threading.Event()
    errors = []

    def fake_fetch(platform, url):
        calls["count"] += 1
        started.set()
        release.wait(timeout=2)
        raise ApiError("UPSTREAM_ERROR", "tam thoi")

    def worker():
        try:
            resolve_post("https://www.tiktok.com/@user/video/123", fake_fetch, store=store, coalescer=coalescer)
        except ApiError as exc:
            errors.append(exc.code)

    first = threading.Thread(target=worker)
    first.start()
    assert started.wait(timeout=2)
    waiters = [threading.Thread(target=worker) for _ in range(3)]
    for thread in waiters:
        thread.start()
    release.set()
    first.join()
    for thread in waiters:
        thread.join()
    assert calls["count"] == 1
    assert errors == ["UPSTREAM_ERROR"] * 4


def test_backoff_job_does_not_block_other_jobs(tmp_path):
    store = Store(tmp_path / "socialapi.db")
    first = submit_job(store, "test-key", {"url": "https://www.tiktok.com/@user/video/111"}, None)
    second = submit_job(store, "test-key", {"url": "https://www.tiktok.com/@user/video/222"}, None)
    claimed = store.claim_job("owner", 30)
    store.finish_job(claimed["job_id"], "owner", "queued", next_attempt_at=time.time() + 30)
    next_job = store.claim_job("owner", 30)
    assert next_job["job_id"] == second["job_id"]
    assert store.get_job(first["job_id"])["status"] == "queued"


def test_non_retryable_error_fails_job(tmp_path):
    store = Store(tmp_path / "socialapi.db")
    worker = JobWorker(store, lambda platform, url: ("", url))
    submit_job(store, "test-key", {"url": "https://www.tiktok.com/@user/video/123"}, None)
    claimed = store.claim_job(worker.owner, 30)
    worker._fail_or_retry(claimed, "POST_MISMATCH", "sai bai", "tiktok")
    assert store.get_job(claimed["job_id"])["status"] == "failed"


def test_negative_cache_expires_then_calls_upstream_again(tmp_path):
    store = Store(tmp_path / "socialapi.db")
    calls = {"count": 0}

    def fake_fetch(platform, url):
        calls["count"] += 1
        raise ApiError("UPSTREAM_ERROR", "tam thoi")

    try:
        resolve_post("https://www.tiktok.com/@user/video/123", fake_fetch, store=store, coalescer=Coalescer())
    except ApiError:
        pass
    store.set_cache("tiktok:https://www.tiktok.com/@user/video/123", "error", {"code": "UPSTREAM_ERROR", "message": "tam thoi"}, 0)
    time.sleep(0.01)
    try:
        resolve_post("https://www.tiktok.com/@user/video/123", fake_fetch, store=store, coalescer=Coalescer())
    except ApiError:
        pass
    assert calls["count"] == 2


def test_upstream_error_does_not_replace_success_cache(tmp_path):
    store = Store(tmp_path / "socialapi.db")
    html = Path("tests/fixtures/tiktok_video.html").read_text(encoding="utf-8")

    def ok_fetch(platform, url):
        return html, url

    def bad_fetch(platform, url):
        raise ApiError("UPSTREAM_ERROR", "tam thoi")

    first = resolve_post("https://www.tiktok.com/@user/video/123", ok_fetch, store=store, coalescer=Coalescer())
    try:
        resolve_post(
            "https://www.tiktok.com/@user/video/123",
            bad_fetch,
            store=store,
            refresh=True,
            coalescer=Coalescer(),
        )
    except ApiError:
        pass
    cached = resolve_post("https://www.tiktok.com/@user/video/123", bad_fetch, store=store, coalescer=Coalescer())
    assert cached["metrics"]["reactions"] == first["metrics"]["reactions"]
    assert cached["meta"]["fetched_at"] == first["meta"]["fetched_at"]


def test_ready_reports_worker(tmp_path):
    from fastapi.testclient import TestClient
    from app.main import create_app

    app = create_app(api_key="test-key", fetch_page=lambda platform, url: ("", url), data_dir=str(tmp_path))
    with TestClient(app) as client:
        live = client.get("/health")
        ready = client.get("/health/ready")
    assert live.status_code == 200
    assert ready.status_code == 200
    assert ready.json()["worker"] is True
