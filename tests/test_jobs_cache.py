import time
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import create_app

FIXTURES = Path(__file__).parent / "fixtures"


def tiktok_html() -> str:
    return (FIXTURES / "tiktok_video.html").read_text(encoding="utf-8")


def make_client(tmp_path, fetch_page):
    app = create_app(api_key="test-key", fetch_page=fetch_page, data_dir=str(tmp_path))
    return TestClient(app)


def test_cache_returns_original_fetched_at(tmp_path):
    calls = {"count": 0}

    def fake_fetch(platform, url):
        calls["count"] += 1
        return tiktok_html(), url

    with make_client(tmp_path, fake_fetch) as client:
        first = client.post(
            "/v1/posts/metrics",
            headers={"X-API-Key": "test-key"},
            json={"url": "https://www.tiktok.com/@user/video/123", "max_age_seconds": 3600},
        ).json()
        second = client.post(
            "/v1/posts/metrics",
            headers={"X-API-Key": "test-key"},
            json={"url": "https://www.tiktok.com/@user/video/123", "max_age_seconds": 3600},
        ).json()

    assert calls["count"] == 1
    assert first["meta"]["cached"] is False
    assert second["meta"]["cached"] is True
    assert second["meta"]["fetched_at"] == first["meta"]["fetched_at"]
    assert second["meta"]["cache_age_seconds"] >= 0


def test_refresh_bypasses_cache(tmp_path):
    calls = {"count": 0}

    def fake_fetch(platform, url):
        calls["count"] += 1
        return tiktok_html(), url

    with make_client(tmp_path, fake_fetch) as client:
        client.post(
            "/v1/posts/metrics",
            headers={"X-API-Key": "test-key"},
            json={"url": "https://www.tiktok.com/@user/video/123"},
        )
        refreshed = client.post(
            "/v1/posts/metrics",
            headers={"X-API-Key": "test-key"},
            json={"url": "https://www.tiktok.com/@user/video/123", "refresh": True},
        ).json()

    assert calls["count"] == 2
    assert refreshed["meta"]["cached"] is False


def test_async_job_submit_and_poll(tmp_path):
    def fake_fetch(platform, url):
        return tiktok_html(), url

    with make_client(tmp_path, fake_fetch) as client:
        submitted = client.post(
            "/v1/jobs/posts/metrics",
            headers={"X-API-Key": "test-key", "Idempotency-Key": "abc"},
            json={"url": "https://www.tiktok.com/@user/video/123"},
        )
        assert submitted.status_code == 202
        job_id = submitted.json()["job_id"]

        again = client.post(
            "/v1/jobs/posts/metrics",
            headers={"X-API-Key": "test-key", "Idempotency-Key": "abc"},
            json={"url": "https://www.tiktok.com/@user/video/123"},
        )
        assert again.json()["job_id"] == job_id

        result = None
        for _ in range(30):
            polled = client.get(f"/v1/jobs/{job_id}", headers={"X-API-Key": "test-key"}).json()
            if polled["status"] in {"succeeded", "failed"}:
                result = polled
                break
            time.sleep(0.1)

    assert result is not None
    assert result["status"] == "succeeded"
    assert result["result"]["metrics"]["reactions"] == 1200
    assert result["result"]["post_id"] == "123"


def test_job_requires_same_api_key(tmp_path):
    def fake_fetch(platform, url):
        return tiktok_html(), url

    app = create_app(api_key="test-key", fetch_page=fake_fetch, data_dir=str(tmp_path))
    with TestClient(app) as client:
        submitted = client.post(
            "/v1/jobs/posts/metrics",
            headers={"X-API-Key": "test-key"},
            json={"url": "https://www.tiktok.com/@user/video/123"},
        ).json()
        denied = client.get(
            f"/v1/jobs/{submitted['job_id']}",
            headers={"X-API-Key": "other-key"},
        )
    assert denied.status_code == 401


def test_mismatched_tiktok_id_is_rejected(tmp_path):
    def fake_fetch(platform, url):
        return tiktok_html(), url

    with make_client(tmp_path, fake_fetch) as client:
        response = client.post(
            "/v1/posts/metrics",
            headers={"X-API-Key": "test-key"},
            json={"url": "https://www.tiktok.com/@user/video/999"},
        ).json()
    assert response["ok"] is False
    assert response["error"]["code"] == "POST_MISMATCH"
