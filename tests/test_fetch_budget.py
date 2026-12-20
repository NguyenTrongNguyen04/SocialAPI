import time

from app.attempts import AttemptBudget, reset_attempt_budget, set_attempt_budget
from app.deadline import Deadline, reset_deadline, set_deadline
from app.errors import ApiError
from app.fetchers.http import MAX_BYTES, fetch_html, read_limited_body


class FakeResponse:
    def __init__(self, status=200, headers=None, chunks=None, encoding="utf-8"):
        self.status_code = status
        self.headers = headers or {}
        self._chunks = chunks or [b"<html>ok</html>"]
        self.encoding = encoding
        self.closed = False
        self.yielded = 0

    def iter_content(self, chunk_size=65536):
        for chunk in self._chunks:
            self.yielded += 1
            yield chunk

    def close(self):
        self.closed = True


def test_redirects_share_one_deadline():
    timeouts = []

    def http_get(url, timeout, stream=True):
        timeouts.append(timeout)
        if url.endswith("/start"):
            return FakeResponse(status=302, headers={"Location": "https://www.tiktok.com/@user/video/123"})
        return FakeResponse()

    deadline = Deadline(5)
    token = set_deadline(deadline)
    try:
        html, canonical = fetch_html(
            "https://www.tiktok.com/start",
            "tiktok",
            http_get=http_get,
        )
    finally:
        reset_deadline(token)

    assert "ok" in html
    assert canonical.endswith("/video/123")
    assert len(timeouts) == 2
    assert timeouts[1] <= timeouts[0]


def test_expired_deadline_does_not_call_upstream():
    calls = {"count": 0}

    def http_get(url, timeout, stream=True):
        calls["count"] += 1
        return FakeResponse()

    deadline = Deadline(0.01)
    token = set_deadline(deadline)
    time.sleep(0.02)
    try:
        try:
            fetch_html("https://www.tiktok.com/@user/video/123", "tiktok", http_get=http_get)
            raised = None
        except ApiError as exc:
            raised = exc
    finally:
        reset_deadline(token)

    assert raised is not None
    assert calls["count"] == 0


def test_oversized_response_stops_before_reading_all_chunks():
    response = FakeResponse(chunks=[b"a" * 65536] * 200)

    def http_get(url, timeout, stream=True):
        return response

    try:
        fetch_html("https://www.tiktok.com/@user/video/123", "tiktok", http_get=http_get)
        raised = None
    except ApiError as exc:
        raised = exc

    assert raised is not None
    assert "qua lon" in raised.message
    assert response.yielded < 200
    assert response.closed is True
    assert response.yielded * 65536 > MAX_BYTES


def test_attempt_budget_blocks_extra_fetch():
    calls = {"count": 0}

    def http_get(url, timeout, stream=True):
        calls["count"] += 1
        return FakeResponse()

    token = set_attempt_budget(AttemptBudget(1))
    try:
        fetch_html("https://www.tiktok.com/@user/video/123", "tiktok", http_get=http_get)
        try:
            fetch_html("https://www.tiktok.com/@user/video/123", "tiktok", http_get=http_get)
            raised = None
        except ApiError as exc:
            raised = exc
    finally:
        reset_attempt_budget(token)

    assert calls["count"] == 1
    assert raised is not None


def test_read_limited_body_rejects_over_limit():
    try:
        read_limited_body([b"x" * (MAX_BYTES + 1)])
        raised = False
    except ApiError:
        raised = True
    assert raised is True
