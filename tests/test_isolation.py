import multiprocessing
import os
import threading
import time
from functools import partial
from pathlib import Path

import pytest

from app.deadline import Deadline, reset_deadline, set_deadline
from app.errors import ApiError


def fixture_fetch(platform, url):
    return Path(__file__).with_name('fixtures').joinpath('tiktok_video.html').read_text(encoding='utf-8'), url


def crash_fetch(platform, url):
    os._exit(23)


def blocking_fetch(platform, url, started):
    started.set()
    threading.Event().wait(60)
    return '', url


def test_isolated_fetch_returns_normal_contract():
    from app.isolation import inspect_isolated
    result = inspect_isolated('https://www.tiktok.com/@u/video/123', fixture_fetch, budget_seconds=5)
    assert result['metrics']['reactions'] == 1200
    assert result['post_id'] == '123'


def test_isolated_crash_returns_error_and_reaps_process():
    from app.isolation import inspect_isolated
    before = {p.pid for p in multiprocessing.active_children()}
    with pytest.raises(ApiError, match='worker'):
        inspect_isolated('https://www.tiktok.com/@u/video/123', crash_fetch, budget_seconds=5)
    assert {p.pid for p in multiprocessing.active_children()} == before


def test_blocked_child_is_terminated_on_deadline_cancellation():
    from app.isolation import inspect_isolated
    started = multiprocessing.get_context('spawn').Event()
    deadline = Deadline(8)
    outcome = []
    before = {p.pid for p in multiprocessing.active_children()}
    def run():
        token = set_deadline(deadline)
        try:
            inspect_isolated('https://www.tiktok.com/@u/video/123', partial(blocking_fetch, started=started))
        except ApiError as error:
            outcome.append(error.code)
        finally:
            reset_deadline(token)
    parent = threading.Thread(target=run)
    parent.start()
    try:
        assert started.wait(5), 'Child must actually enter the blocking fetch'
        deadline.cancel()
        parent.join(3)
        assert not parent.is_alive()
        assert outcome == ['UPSTREAM_ERROR']
        assert {p.pid for p in multiprocessing.active_children()} == before
    finally:
        deadline.cancel()
        parent.join(3)


def test_expired_budget_does_not_launch_child():
    from app.isolation import inspect_isolated
    clock = [0]
    deadline = Deadline(1, clock=lambda: clock[0])
    clock[0] = 2
    token = set_deadline(deadline)
    try:
        with pytest.raises(ApiError):
            inspect_isolated('https://www.tiktok.com/@u/video/123', fixture_fetch)
    finally:
        reset_deadline(token)
