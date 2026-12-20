from app.errors import ApiError
from app.identity import extract_identity
from app.parsers.facebook import parse_facebook
from app.parsers.linkedin import parse_linkedin
from app.service import fetch_and_parse


def test_facebook_redirect_to_other_post_is_mismatch():
    html = """
    <html><body>
    <script type="application/json">
    {"story": {"post_id": "999", "permalink_url": "https://www.facebook.com/page/posts/999",
      "message": {"text": "Bai khong lien quan"},
      "feedback": {"reaction_count": {"count": 55}, "comment_count": {"total_count": 1}, "share_count": {"count": 0}}}}
    </script>
    </body></html>
    """

    def fake_fetch(platform, url):
        return html, "https://www.facebook.com/page/posts/222"

    try:
        fetch_and_parse("https://www.facebook.com/page/posts/111", fake_fetch)
        raised = None
    except ApiError as exc:
        raised = exc
    assert raised is not None
    assert raised.code == "POST_MISMATCH"


def test_tracking_query_does_not_accept_wrong_facebook_id():
    html = """
    <html><body>
    <script type="application/json">
    {"story": {"post_id": "999", "message": {"text": "Sai bai"},
      "feedback": {"reaction_count": {"count": 3}}}}
    </script>
    </body></html>
    """

    def fake_fetch(platform, url):
        return html, "https://www.facebook.com/page/posts/111/?utm_source=share"

    try:
        fetch_and_parse("https://www.facebook.com/page/posts/111/?fbclid=abc", fake_fetch)
        raised = None
    except ApiError as exc:
        raised = exc
    assert raised is not None
    assert raised.code == "POST_MISMATCH"


def test_facebook_share_url_accepts_canonical_reel():
    html = """
    <html><body>
    <script type="application/json">
    {"story": {"post_id": "1168201345931253", "video_id": "1168201345931253",
      "permalink_url": "https://www.facebook.com/reel/1168201345931253",
      "message": {"text": "Reel dich"},
      "feedback": {"id": "ZmVlZGJhY2sx", "reaction_count": {"count": 50},
        "comment_rendering_instance": {"comments": {"total_count": 12}},
        "share_count": {"count": 1}}}}
    </script>
    </body></html>
    """

    def fake_fetch(platform, url):
        return html, "https://www.facebook.com/reel/1168201345931253"

    result = fetch_and_parse("https://www.facebook.com/share/r/1BaiEVYJKL/", fake_fetch)
    assert result["ok"] is True
    assert result["content"] == "Reel dich"
    assert result["metrics"]["reactions"] == 50


def test_facebook_pfbid_maps_to_numeric_post_id():
    html = """
    <html><body>
    <script type="application/json">
    {"story": {"post_id": "4537009169959617", "permalink_url": "https://www.facebook.com/sang/posts/pfbidMAPPED",
      "message": {"text": "Bai pfbid"},
      "feedback": {"reaction_count": {"count": 7}, "share_count": {"count": 1},
        "comment_rendering_instance": {"comments": {"total_count": 2}}}}}
    </script>
    </body></html>
    """

    def fake_fetch(platform, url):
        return html, url

    result = fetch_and_parse("https://www.facebook.com/sang/posts/pfbidMAPPED", fake_fetch)
    assert result["ok"] is True
    assert result["post_id"] in {"4537009169959617", "pfbidMAPPED"}
    assert result["metrics"]["reactions"] == 7


def test_facebook_html_with_multiple_posts_returns_only_target():
    html = """
    <html><body>
    <script type="application/json">
    {"items": [
      {"post_id": "111", "permalink_url": "https://www.facebook.com/page/posts/111",
       "message": {"text": "Bai dich"},
       "feedback": {"id": "fb111", "reaction_count": {"count": 4}, "share_count": {"count": 1},
         "comment_rendering_instance": {"comments": {"total_count": 2}}}},
      {"post_id": "222", "permalink_url": "https://www.facebook.com/page/posts/222",
       "message": {"text": "Bai khac"},
       "feedback": {"id": "fb222", "reaction_count": {"count": 99}, "share_count": {"count": 8},
         "comment_rendering_instance": {"comments": {"total_count": 7}}}}
    ]}
    </script>
    </body></html>
    """
    parsed = parse_facebook(html, "https://www.facebook.com/page/posts/111")
    assert parsed.content == "Bai dich"
    assert parsed.reactions == 4
    assert parsed.comments == 2
    assert parsed.shares == 1


def test_facebook_does_not_mix_target_caption_with_other_metrics():
    html = """
    <html><body>
    <script type="application/json">
    {"items": [
      {"post_id": "111", "message": {"text": "Caption dich"},
       "feedback": {"id": "fb111"}},
      {"id": "fb222", "reaction_count": {"count": 88}, "share_count": {"count": 9},
       "comment_rendering_instance": {"comments": {"total_count": 6}}}
    ]}
    </script>
    </body></html>
    """
    parsed = parse_facebook(html, "https://www.facebook.com/page/posts/111")
    assert parsed.content == "Caption dich"
    assert parsed.reactions is None
    assert parsed.comments is None
    assert parsed.shares is None


def test_linkedin_ugcpost_url():
    assert "7538684499467935745" in extract_identity(
        "linkedin",
        "https://www.linkedin.com/feed/update/urn:li:ugcPost:7538684499467935745/",
    ).tokens


def test_linkedin_activity_slug_and_urn_and_encoded_url():
    assert "7538684499467935745" in extract_identity(
        "linkedin",
        "https://www.linkedin.com/posts/trahoangdev_hello-activity-7538684499467935745-8jOK/",
    ).tokens
    assert "7539003357856718848" in extract_identity(
        "linkedin",
        "https://www.linkedin.com/feed/update/urn:li:activity:7539003357856718848/",
    ).tokens
    assert "7539003357856718848" in extract_identity(
        "linkedin",
        "https://www.linkedin.com/feed/update/urn%3Ali%3Aactivity%3A7539003357856718848/",
    ).tokens


def test_linkedin_wrong_id_is_not_verified():
    html = """
    <html><head><meta property="og:description" content="Noi dung bai LinkedIn dich du dai"></head>
    <body>
    <div>activity-1111111111111111111</div>
    <script type="application/json">
    {"post": {"urn": "urn:li:activity:1111111111111111111", "commentary": "Noi dung bai LinkedIn dich du dai",
      "numLikes": 5, "numComments": 1, "numShares": 0}}
    </script>
    </body></html>
    """
    parsed = parse_linkedin(html, "https://www.linkedin.com/feed/update/urn:li:activity:2222222222222222222/")
    assert parsed.matched is False
    assert parsed.reactions is None


def test_linkedin_target_metrics_are_not_taken_from_suggested_post():
    html = """
    <html><body>
    <script type="application/json">
    {"posts": [
      {"urn": "urn:li:activity:111", "commentary": "Bai dich LinkedIn co noi dung du dai", "numLikes": 4, "numComments": 1, "numShares": 0},
      {"urn": "urn:li:activity:222", "commentary": "Bai de xuat LinkedIn co noi dung du dai", "numLikes": 90, "numComments": 8, "numShares": 3}
    ]}
    </script>
    </body></html>
    """
    parsed = parse_linkedin(html, "https://www.linkedin.com/feed/update/urn:li:activity:111/")
    assert parsed.content.startswith("Bai dich")
    assert parsed.reactions == 4
    assert parsed.comments == 1
    assert parsed.shares == 0


def test_linkedin_id_only_in_navigation_is_not_enough():
    html = """
    <html><body>
    <a href="/feed/update/urn:li:activity:333/">nav</a>
    <meta property="og:description" content="Noi dung khong gan voi id bai viet nay">
    <span>numLikes</span>
    </body></html>
    """
    parsed = parse_linkedin(html, "https://www.linkedin.com/feed/update/urn:li:activity:333/")
    assert parsed.matched is False


def test_linkedin_zero_count_is_preserved_and_missing_is_null():
    html = """
    <html><body>
    <script type="application/json">
    {"post": {"urn": "urn:li:activity:444", "commentary": "Bai LinkedIn co so lieu bang khong hop le",
      "numLikes": 0, "numComments": 0}}
    </script>
    </body></html>
    """
    parsed = parse_linkedin(html, "https://www.linkedin.com/feed/update/urn:li:activity:444/")
    assert parsed.reactions == 0
    assert parsed.comments == 0
    assert parsed.shares is None
