from pathlib import Path

from app.parsers.facebook import parse_facebook
from app.parsers.instagram import parse_instagram
from app.parsers.linkedin import parse_linkedin
from app.parsers.threads import parse_threads
from app.parsers.tiktok import parse_tiktok

FIXTURES = Path(__file__).parent / "fixtures"


def read_fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_parse_tiktok_video_metrics_and_caption():
    result = parse_tiktok(read_fixture("tiktok_video.html"), "https://www.tiktok.com/@user/video/123")
    assert result.content == "Caption TikTok mau"
    assert result.reactions == 1200
    assert result.comments == 34
    assert result.shares == 12
    assert result.login_required is False
    assert result.not_found is False


def test_parse_tiktok_missing_video():
    result = parse_tiktok(read_fixture("tiktok_missing.html"), "https://www.tiktok.com/@user/video/123")
    assert result.not_found is True


def test_parse_instagram_post_metrics_and_caption():
    result = parse_instagram(read_fixture("instagram_post.html"), "https://www.instagram.com/p/ABC123/")
    assert result.content == "Caption Instagram mau"
    assert result.reactions == 1200
    assert result.comments == 34
    assert result.shares is None


def test_parse_instagram_legacy_counts_without_share():
    result = parse_instagram(read_fixture("instagram_no_share.html"), "https://www.instagram.com/p/ABC123/")
    assert result.content == "Bai Instagram khong co share"
    assert result.reactions == 88
    assert result.comments == 7
    assert result.shares is None


def test_parse_instagram_login_wall():
    result = parse_instagram(read_fixture("instagram_login.html"), "https://www.instagram.com/p/ABC123/")
    assert result.login_required is True


def test_parse_facebook_post_metrics_and_content():
    result = parse_facebook(read_fixture("facebook_post.html"), "https://www.facebook.com/page/posts/123")
    assert result.content == "Noi dung bai Facebook mau"
    assert result.reactions == 1500
    assert result.comments == 45
    assert result.shares == 9


def test_parse_facebook_share_page_ignores_error_and_merges_split_metrics():
    result = parse_facebook(
        read_fixture("facebook_share_split.html"),
        "https://www.facebook.com/hnamsflex/posts/pfbid038SHAREWRAPPER",
    )
    assert result.content.startswith("TÔI LÀ AI SAU AI THỰC CHIẾN")
    assert result.reactions == 90
    assert result.comments == 21
    assert result.shares == 4
    assert "field_exception" not in (result.content or "")


def test_parse_facebook_reel_matches_video_id_and_reel_metrics():
    result = parse_facebook(
        read_fixture("facebook_reel.html"),
        "https://www.facebook.com/reel/1168201345931253",
    )
    assert result.content.startswith("Hòa chung không khí của tuần lễ Doomsday")
    assert result.reactions == 50
    assert result.comments == 12
    assert result.shares == 1
    assert "Crash 2 Road of Fury" not in (result.content or "")


def test_parse_facebook_permalink_when_url_pfbid_differs_from_story():
    result = parse_facebook(
        read_fixture("facebook_pfbid_mismatch.html"),
        "https://www.facebook.com/sang.phan.249/posts/pfbidMAPPED",
    )
    assert result.content.startswith('Sau AI Thực chiến, tôi là "AI"?')
    assert result.reactions == 1
    assert result.comments == 2
    assert result.shares == 3


def test_parse_facebook_login_wall():
    result = parse_facebook(read_fixture("facebook_login.html"), "https://www.facebook.com/page/posts/123")
    assert result.login_required is True


def test_parse_tiktok_waf_page_is_not_treated_as_login():
    result = parse_tiktok(read_fixture("tiktok_waf.html"), "https://www.tiktok.com/@user/video/123")
    assert result.login_required is False
    assert result.has_data() is False


def test_parse_threads_post_matches_shortcode_and_metrics():
    result = parse_threads(
        read_fixture("threads_post.html"),
        "https://www.threads.com/@zuck/post/Dd1MqfcG0aH",
    )
    assert result.content.startswith("We believe superintelligence")
    assert result.reactions == 2867
    assert result.comments == 2581
    assert result.shares == 186
    assert "Bai Threads khac" not in (result.content or "")


def test_parse_linkedin_post_content_and_metrics():
    result = parse_linkedin(
        read_fixture("linkedin_post.html"),
        "https://www.linkedin.com/feed/update/urn:li:activity:555/",
    )
    assert result.content == "Bai LinkedIn mau ve AI Thuc chien"
    assert result.reactions == 12
    assert result.comments == 3
    assert result.shares == 1


def test_parse_threads_missing_post():
    result = parse_threads(
        read_fixture("threads_missing.html"),
        "https://www.threads.com/@zuck/post/Dd1MqfcG0aH",
    )
    assert result.not_found is True


def test_parse_unreadable_page_has_no_data():
    result = parse_tiktok(read_fixture("unreadable.html"), "https://www.tiktok.com/@user/video/123")
    assert result.content is None
    assert result.reactions is None
    assert result.comments is None
    assert result.shares is None
    assert result.login_required is False
    assert result.not_found is False
