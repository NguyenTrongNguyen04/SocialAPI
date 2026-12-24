import base64
import json

import pytest

from app.errors import ApiError
from app.service import fetch_and_parse


def page(*stories):
    return '<script type="application/json">' + json.dumps({'items': stories}) + '</script>'


def story(post_id, caption='Same caption', **extra):
    return {'post_id': post_id, 'message': {'text': caption}, **extra}


def test_matching_caption_does_not_borrow_other_post_counts():
    html = page(story('111'), story('222', feedback={'reaction_count': 999, 'comment_count': 88}))
    result = fetch_and_parse('https://www.facebook.com/u/posts/111', lambda p, u: (html, u))
    assert result['metrics']['reactions'] is None
    assert result['metrics']['comments'] is None


def test_reel_response_keeps_story_and_video_ids_distinct():
    html = page(story('999', video_id='111', feedback={'reaction_count': 5}))
    result = fetch_and_parse('https://www.facebook.com/reel/111', lambda p, u: (html, u))
    assert result['post_id'] == '999'  # compatibility
    assert result['meta']['identity']['post_id_kind'] == 'post'
    assert result['meta']['identity']['objects']['post'] == ['999']
    assert result['meta']['identity']['objects']['video'] == ['111']
    assert result['meta']['identity']['matched_id'] == '111'


def test_post_id_is_not_evidence_of_reel_with_same_digits():
    html = page(story('111', video_id='222', feedback={'reaction_count': 5}))
    with pytest.raises(ApiError) as error:
        fetch_and_parse('https://www.facebook.com/reel/111', lambda p, u: (html, u))
    assert error.value.code == 'POST_MISMATCH'


def test_actor_id_from_encoded_story_is_not_post_identity():
    encoded = base64.b64encode(b'S:_I123456789:VK:987654321').decode()
    html = page(story('555555555', id=encoded))
    with pytest.raises(ApiError):
        fetch_and_parse('https://www.facebook.com/u/posts/123456789', lambda p, u: (html, u))


def test_query_story_fbid_selects_correct_post():
    html = page(story('999', 'Other'), story('111', 'Target', feedback={'reaction_count': 0}))
    result = fetch_and_parse('https://www.facebook.com/permalink.php?story_fbid=111&id=777', lambda p, u: (html, u))
    assert result['post_id'] == '111'
    assert result['metrics']['reactions'] == 0


def test_known_post_redirect_to_different_known_post_is_not_an_alias():
    html = page(story('222', feedback={'reaction_count': 99}))
    with pytest.raises(ApiError) as error:
        fetch_and_parse('https://www.facebook.com/u/posts/111',
                        lambda p, u: (html, 'https://www.facebook.com/u/posts/222'))
    assert error.value.code == 'POST_MISMATCH'


def test_unproved_pfbid_wrapper_remains_mismatch():
    html = page(story('111', permalink_url='https://www.facebook.com/u/posts/pfbidOTHER'))
    with pytest.raises(ApiError):
        fetch_and_parse('https://www.facebook.com/share/p/opaque',
                        lambda p, u: (html, 'https://www.facebook.com/u/posts/pfbidWRAPPER'))


def test_instagram_explicit_zero_is_distinct_from_missing_and_has_source():
    def inspect(extra):
        html = page({'code': 'ABC', 'caption': 'A caption', 'like_count': 0, 'comment_count': 0, **extra})
        return fetch_and_parse('https://www.instagram.com/reel/ABC', lambda p, u: (html, u))
    explicit = inspect({'share_count': 0, 'play_count': 0, 'view_count': 99})
    assert explicit['metrics']['shares'] == 0
    assert explicit['metrics']['views'] == 0
    assert explicit['meta']['metric_sources']['shares'] == 'media.share_count'
    missing = inspect({})
    assert missing['metrics']['shares'] is None
    assert 'shares' not in missing['meta']['metric_sources']


@pytest.mark.parametrize('query', ['story_fbid=222', 'v=222', 'fbid=222', 'tracking=pfbidOTHER'])
def test_reel_path_identity_is_not_overridden_by_query_ids(query):
    html = page(story('999', video_id='222', feedback={'reaction_count': 500}))
    with pytest.raises(ApiError) as error:
        fetch_and_parse('https://www.facebook.com/reel/111?' + query, lambda p, u: (html, u))
    assert error.value.code == 'POST_MISMATCH'
