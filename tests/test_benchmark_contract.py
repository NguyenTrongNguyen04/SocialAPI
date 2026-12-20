from scripts.benchmark_live import assess, percentile, summarize


def test_benchmark_does_not_treat_ok_or_canonical_as_independent_proof():
    payload = {'ok': True, 'post_id': '111', 'canonical_url': 'https://example.com/111', 'metrics': {'shares': 0}}
    assert assess(payload, {})['correct_post'] is None
    assert assess(payload, {'source': 'previous_batch', 'post_id': '111'})['correct_post'] is None


def test_typed_video_identity_can_match_without_equal_story_id():
    payload = {'post_id': '999', 'meta': {'identity': {'objects': {'post': ['999'], 'video': ['111']}}}, 'metrics': {'shares': 0}}
    result = assess(payload, {'source': 'manual', 'checked_at': '2026-12-20T12:00:00Z', 'object_ids': {'video': ['111']}, 'metrics': {'shares': 0, 'views': 7}})
    assert result['correct_post'] is True
    assert result['metrics_match'] == {'shares': True, 'views': None}


def test_summary_separates_verified_count_from_success():
    rows = [{'ok': True, 'elapsed_ms': 1, 'correct_post': None}, {'ok': False, 'elapsed_ms': 10, 'correct_post': None}]
    result = summarize(rows)
    assert result['success_rate'] == .5
    assert result['verified_posts'] == 0
    assert result['correct_post_rate'] is None
    assert percentile([1, 10], 95) == 10
