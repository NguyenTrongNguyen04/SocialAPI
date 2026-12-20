from app.fetchers.tiktok import tiktok_fetch_url


def test_tiktok_photo_url_is_fetched_as_video_url():
    assert (
        tiktok_fetch_url("https://www.tiktok.com/@hauxoan/photo/7718015000756981010")
        == "https://www.tiktok.com/@hauxoan/video/7718015000756981010"
    )


def test_tiktok_video_url_is_unchanged():
    url = "https://www.tiktok.com/@user/video/123"
    assert tiktok_fetch_url(url) == url


def test_tiktok_bare_video_url_gets_placeholder_username():
    assert (
        tiktok_fetch_url("https://www.tiktok.com/video/7719815570623008008")
        == "https://www.tiktok.com/@/video/7719815570623008008"
    )
