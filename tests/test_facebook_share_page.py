import json

import pytest

from app.errors import ApiError
from app.service import fetch_and_parse

SHARE = 'https://www.facebook.com/share/p/opaque/'
WRAPPER = 'https://www.facebook.com/u/posts/pfbidWRAPPER'
CAPTION = 'This is the original ambassador challenge story with a distinctive opening sentence.'


def make_story(post_id='111', text=CAPTION, feedback_id='fb-target'):
    return {'post_id': post_id, 'message': {'text': text},
            'permalink_url': 'https://www.facebook.com/u/posts/pfbidORIGINAL',
            'feedback': {'id': feedback_id}}


def page(primary, *, title=None, other=None, duplicate=None):
    payload = {'__bbox': {'result': {'data': {
        'node_v2': {'comet_sections': {'content': {'story': primary}}}
    }}}}
    if duplicate:
        payload['duplicate'] = {'__bbox': {'result': {'data': {
            'node_v2': {'comet_sections': {'content': {'story': duplicate}}}
        }}}}
    payload['viewer'] = {'news_feed': {'edges': [{'node': other or make_story('999', 'Unrelated suggested story', 'fb-other')}]}}
    payload['metrics'] = [
        {'feedback': {'id': 'fb-target', 'reaction_count': 90, 'comment_count': 21, 'share_count': 4}},
        {'feedback': {'id': 'fb-other', 'reaction_count': 999, 'comment_count': 888, 'share_count': 777}},
    ]
    return '<title>' + (title if title is not None else 'Author - ' + CAPTION[:45] + '...') + '</title><script type="application/json">' + json.dumps(payload) + '</script>'


def test_share_p_wrapper_uses_unique_primary_story_and_marks_inference():
    html = page(make_story())
    result = fetch_and_parse(SHARE, lambda p, u: (html, WRAPPER))
    assert result['post_id'] == '111'
    assert result['metrics'] == {'reactions': 90, 'comments': 21, 'shares': 4, 'views': None}
    identity = result['meta']['identity']
    assert identity['verified'] is False
    assert identity['confidence'] == 'inferred'
    assert identity['matched_on'] == 'share_page_content'
    assert identity['matched_id'] == '111'
    assert 'pfbidWRAPPER' not in identity['objects'].get('pfbid', [])
    assert result['canonical_url'] == WRAPPER


@pytest.mark.parametrize('request_url', [WRAPPER, 'https://www.facebook.com/u/posts/222', 'https://www.facebook.com/share/r/opaque/'])
def test_page_inference_only_applies_to_share_p(request_url):
    with pytest.raises(ApiError):
        fetch_and_parse(request_url, lambda p, u: (page(make_story()), WRAPPER))


def test_no_inference_when_title_does_not_match_primary_story():
    with pytest.raises(ApiError):
        fetch_and_parse(SHARE, lambda p, u: (page(make_story(), title='Facebook'), WRAPPER))


def test_recommended_story_matching_title_is_not_primary_evidence():
    html = page(make_story(text='Unrelated primary story with enough length but the wrong content.'),
                other=make_story('999', CAPTION, 'fb-other'))
    with pytest.raises(ApiError):
        fetch_and_parse(SHARE, lambda p, u: (html, WRAPPER))


def test_ambiguous_primary_stories_are_not_inferred():
    html = page(make_story(), duplicate=make_story('222', CAPTION, 'fb-duplicate'))
    with pytest.raises(ApiError):
        fetch_and_parse(SHARE, lambda p, u: (html, WRAPPER))


def test_duplicate_fragments_of_same_primary_story_are_allowed():
    html = page(make_story(), duplicate=make_story())
    result = fetch_and_parse(SHARE, lambda p, u: (html, WRAPPER))
    assert result['post_id'] == '111'
    assert result['metrics']['reactions'] == 90


def test_plain_post_redirect_stays_strict_even_with_matching_title():
    with pytest.raises(ApiError):
        fetch_and_parse(SHARE, lambda p, u: (page(make_story()), 'https://www.facebook.com/u/posts/222'))
