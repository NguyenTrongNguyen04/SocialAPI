import pytest

from app.detector import detect_platform
from app.errors import ApiError


def test_detects_facebook_www_url():
    result = detect_platform("https://www.facebook.com/page/posts/123")
    assert result.platform == "facebook"
    assert result.url == "https://www.facebook.com/page/posts/123"


def test_detects_facebook_short_hosts():
    assert detect_platform("https://fb.watch/abc123/").platform == "facebook"
    assert detect_platform("https://fb.com/story.php?story_fbid=1").platform == "facebook"


def test_detects_tiktok_and_short_links():
    assert detect_platform("https://www.tiktok.com/@user/video/123").platform == "tiktok"
    assert detect_platform("https://vm.tiktok.com/ZMabcdef/").platform == "tiktok"
    assert detect_platform("https://vt.tiktok.com/ZSabcdef/").platform == "tiktok"


def test_detects_instagram_hosts():
    assert detect_platform("https://www.instagram.com/p/ABC123/").platform == "instagram"
    assert detect_platform("https://instagr.am/p/ABC123/").platform == "instagram"


def test_detects_linkedin_hosts():
    assert detect_platform("https://www.linkedin.com/feed/update/urn:li:activity:1/").platform == "linkedin"
    assert detect_platform("https://lnkd.in/p/gP3kUwUT").platform == "linkedin"


def test_detects_threads_hosts():
    assert detect_platform("https://www.threads.com/@zuck/post/Dd1MqfcG0aH").platform == "threads"
    assert detect_platform("https://www.threads.net/@zuck/post/Dd1MqfcG0aH").platform == "threads"
    assert detect_platform("https://www.threads.com/t/Dd1MqfcG0aH").platform == "threads"


def test_trims_whitespace():
    result = detect_platform("  https://www.tiktok.com/@user/video/123  ")
    assert result.url == "https://www.tiktok.com/@user/video/123"


def test_rejects_non_https():
    with pytest.raises(ApiError) as exc:
        detect_platform("http://www.facebook.com/page/posts/123")
    assert exc.value.code == "INVALID_URL"


def test_rejects_unsupported_host():
    with pytest.raises(ApiError) as exc:
        detect_platform("https://www.youtube.com/watch?v=123")
    assert exc.value.code == "UNSUPPORTED_URL"


def test_rejects_localhost_and_private_hosts():
    with pytest.raises(ApiError) as exc:
        detect_platform("https://127.0.0.1/posts/1")
    assert exc.value.code == "INVALID_URL"


def test_rejects_url_with_userinfo():
    with pytest.raises(ApiError) as exc:
        detect_platform("https://user:pass@www.facebook.com/page/posts/123")
    assert exc.value.code == "INVALID_URL"


def test_rejects_malformed_url():
    with pytest.raises(ApiError) as exc:
        detect_platform("not-a-url")
    assert exc.value.code == "INVALID_URL"
