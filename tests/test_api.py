from pathlib import Path
import tempfile

from fastapi.testclient import TestClient

from app.main import create_app

FIXTURES = Path(__file__).parent / "fixtures"


def make_client(fetch_page=None):
    app = create_app(
        api_key="test-key",
        fetch_page=fetch_page,
        data_dir=tempfile.mkdtemp(),
    )
    return TestClient(app)


def test_health_does_not_require_api_key():
    client = make_client()
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"ok": True, "release": "2026.12.24.1"}


def test_json_response_declares_utf8_charset():
    html = (FIXTURES / "tiktok_video.html").read_text(encoding="utf-8")

    def fake_fetch(platform, url):
        return html, url

    client = make_client(fetch_page=fake_fetch)
    response = client.post(
        "/v1/posts/metrics",
        headers={"X-API-Key": "test-key"},
        json={"url": "https://www.tiktok.com/@user/video/123"},
    )
    assert response.status_code == 200
    assert "charset=utf-8" in response.headers["content-type"].lower()
    assert "Caption TikTok mau" in response.content.decode("utf-8")


def test_metrics_requires_api_key():
    client = make_client()
    response = client.post("/v1/posts/metrics", json={"url": "https://www.tiktok.com/@user/video/123"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHORIZED"


def test_metrics_rejects_wrong_api_key():
    client = make_client()
    response = client.post(
        "/v1/posts/metrics",
        headers={"X-API-Key": "wrong"},
        json={"url": "https://www.tiktok.com/@user/video/123"},
    )
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHORIZED"


def test_metrics_rejects_unsupported_url():
    client = make_client()
    response = client.post(
        "/v1/posts/metrics",
        headers={"X-API-Key": "test-key"},
        json={"url": "https://www.youtube.com/watch?v=123"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is False
    assert body["error"]["code"] == "UNSUPPORTED_URL"


def test_metrics_success_with_fake_fetcher():
    html = (FIXTURES / "tiktok_video.html").read_text(encoding="utf-8")

    def fake_fetch(platform, url):
        assert platform == "tiktok"
        return html, "https://www.tiktok.com/@user/video/123"

    client = make_client(fetch_page=fake_fetch)
    response = client.post(
        "/v1/posts/metrics",
        headers={"X-API-Key": "test-key"},
        json={"url": "https://www.tiktok.com/@user/video/123"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True
    assert body["platform"] == "tiktok"
    assert body["content"] == "Caption TikTok mau"
    assert body["metrics"]["reactions"] == 1200
    assert body["metrics"]["comments"] == 34
    assert body["metrics"]["shares"] == 12
    assert body["metrics"]["views"] == 9999
    assert body["post_id"] == "123"
    assert body["meta"]["cached"] is False
    assert body["content_type"] == "video"


def test_metrics_login_required():
    html = (FIXTURES / "facebook_login.html").read_text(encoding="utf-8")

    def fake_fetch(platform, url):
        return html, url

    client = make_client(fetch_page=fake_fetch)
    response = client.post(
        "/v1/posts/metrics",
        headers={"X-API-Key": "test-key"},
        json={"url": "https://www.facebook.com/page/posts/123"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is False
    assert body["error"]["code"] == "LOGIN_REQUIRED"


def test_metrics_parse_failed():
    def fake_fetch(platform, url):
        return "<html><body>empty</body></html>", url

    client = make_client(fetch_page=fake_fetch)
    response = client.post(
        "/v1/posts/metrics",
        headers={"X-API-Key": "test-key"},
        json={"url": "https://www.tiktok.com/@user/video/123"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is False
    assert body["error"]["code"] == "PARSE_FAILED"


def test_metrics_deleted_post_returns_json_error():
    def fake_fetch(platform, url):
        return "<html><body>This content isn't available right now</body></html>", url

    client = make_client(fetch_page=fake_fetch)
    response = client.post(
        "/v1/posts/metrics",
        headers={"X-API-Key": "test-key"},
        json={"url": "https://www.facebook.com/groups/itforbeginners/posts/2689311941502639/"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is False
    assert body["error"]["code"] == "POST_NOT_FOUND"
