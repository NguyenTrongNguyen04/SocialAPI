import json
import sqlite3
import threading
from pathlib import Path

import pytest

from app.coordinator import Coalescer, ConcurrencyCoordinator
from app.deadline import Deadline, reset_deadline, set_deadline
from app.errors import ApiError
from app.jobs import submit_job
from app.jobs import JobWorker
from app.runtime_config import load_runtime_config
from dataclasses import replace
from app.service import resolve_post
from app.store import Store


def test_migrate_original_schema_preserves_jobs_and_idempotency(tmp_path):
    path = tmp_path / 'legacy.db'
    conn = sqlite3.connect(path)
    conn.executescript('''
      CREATE TABLE jobs(job_id TEXT PRIMARY KEY,api_key_hash TEXT NOT NULL,status TEXT NOT NULL,
        request_json TEXT NOT NULL,result_json TEXT,error_json TEXT,attempts INTEGER NOT NULL DEFAULT 0,
        created_at REAL NOT NULL,updated_at REAL NOT NULL,expires_at REAL NOT NULL);
      CREATE TABLE idempotency(api_key_hash TEXT NOT NULL,idem_key TEXT NOT NULL,job_id TEXT NOT NULL,
        created_at REAL NOT NULL,PRIMARY KEY(api_key_hash,idem_key));
    ''')
    from app.jobs import api_key_hash
    payload = {'url': 'https://www.tiktok.com/@u/video/123'}
    conn.execute('INSERT INTO jobs VALUES(?,?,?,?,NULL,NULL,1,1,1,9999999999)',
                 ('legacy', api_key_hash('key'), 'running', json.dumps(payload)))
    conn.execute('INSERT INTO idempotency VALUES(?,?,?,1)', (api_key_hash('key'), 'idem', 'legacy'))
    conn.commit()
    conn.close()
    store = Store(path)
    store.recover_expired_leases(3)
    assert store.get_job('legacy')['status'] == 'queued'
    assert submit_job(store, 'key', payload, 'idem')['job_id'] == 'legacy'


def test_expired_lease_cannot_heartbeat_or_publish(tmp_path, monkeypatch):
    monkeypatch.setattr('app.store.time.time', lambda: 100)
    store = Store(tmp_path / 'test.db')
    job = submit_job(store, 'key', {'url': 'https://www.tiktok.com/@u/video/123'}, None)
    store.claim_job('old', 30)
    monkeypatch.setattr('app.store.time.time', lambda: 131)
    assert store.heartbeat(job['job_id'], 'old', 30) is False
    assert store.finish_job(job['job_id'], 'old', 'succeeded', result={'ok': True}) is False


def test_saturated_platform_does_not_take_global_slot():
    coordinator = ConcurrencyCoordinator(2, {'facebook': 1, 'tiktok': 1})
    assert coordinator.acquire('facebook', timeout=0)
    entered = threading.Event()
    release = threading.Event()
    original = coordinator._platform_sem

    # Observe the actual second platform acquire, without timing-based races.
    class Observed:
        def acquire(self, **kwargs):
            entered.set()
            release.wait(2)
            return False

    coordinator._platform_sem = lambda p: Observed() if p == 'facebook' else original(p)
    waiter = threading.Thread(target=lambda: coordinator.acquire('facebook', timeout=1))
    waiter.start()
    assert entered.wait(2)
    try:
        assert coordinator.acquire('tiktok', timeout=0)
        coordinator.release('tiktok')
    finally:
        release.set()
        waiter.join(2)
        coordinator._platform_sem = original
        coordinator.release('facebook')


def test_waiter_retains_result_after_next_generation_begins():
    coalescer = Coalescer()
    owner, first = coalescer.begin('post')
    other, waiter = coalescer.begin('post')
    assert owner and not other
    coalescer.finish('post', 'success', {'generation': 1})
    coalescer.begin('post')
    assert waiter.wait(0)
    assert coalescer.result('post', waiter) == ('success', {'generation': 1})


def test_results_are_not_retained_for_every_completed_url():
    coalescer = Coalescer()
    for n in range(100):
        _, ticket = coalescer.begin(str(n))
        coalescer.finish(str(n), 'success', {'n': n})
        assert coalescer.result(str(n), ticket) == ('success', {'n': n})
    assert not coalescer._events
    assert not getattr(coalescer, '_results', {})


def test_expired_fetch_cannot_populate_cache(tmp_path):
    store = Store(tmp_path / 'cache.db')
    clock = [0]
    deadline = Deadline(1, clock=lambda: clock[0])
    html = Path('tests/fixtures/tiktok_video.html').read_text(encoding='utf-8')
    url = 'https://www.tiktok.com/@u/video/123'

    def slow_fetch(platform, url):
        clock[0] = 2
        return html, url

    token = set_deadline(deadline)
    try:
        with pytest.raises(ApiError):
            resolve_post(url, slow_fetch, store=store)
    finally:
        reset_deadline(token)
    cached = store.get_cache('tiktok:' + url)
    assert cached is None or cached['kind'] != 'success'


def test_request_timeout_never_exceeds_remaining_budget():
    clock = [0]
    deadline = Deadline(1, clock=lambda: clock[0])
    clock[0] = .999
    assert 0 < deadline.request_timeout(20) <= .00101


def test_busy_platform_defers_job_without_spending_attempt_or_deadline(tmp_path):
    store = Store(tmp_path / 'queue.db')
    coordinator = ConcurrencyCoordinator(2, {'facebook': 1, 'tiktok': 1})
    assert coordinator.acquire('facebook', timeout=0)
    worker = JobWorker(store, lambda p, u: ('', u), coordinator=coordinator)
    first = submit_job(store, 'key', {'url': 'https://www.facebook.com/u/posts/1'}, None)
    second = submit_job(store, 'key', {'url': 'https://www.tiktok.com/@u/video/123'}, None)
    claimed = store.claim_job(worker.owner, 30)
    done = threading.Event()
    thread = threading.Thread(target=lambda: (worker._run(claimed), done.set()))
    thread.start()
    try:
        assert done.wait(2), 'Busy platform must yield instead of parking worker'
    finally:
        coordinator.release('facebook')
        thread.join(3)
    deferred = store.get_job(first['job_id'])
    assert deferred['status'] == 'queued'
    assert deferred['attempts'] == 0
    assert deferred['processing_started_at'] is None
    assert store.claim_job('other', 30)['job_id'] == second['job_id']


def test_heartbeat_renews_lease_while_fetch_blocks(tmp_path):
    store = Store(tmp_path / 'lease.db')
    entered, release, renewed = threading.Event(), threading.Event(), threading.Event()
    html = Path('tests/fixtures/tiktok_video.html').read_text(encoding='utf-8')

    def fetch(p, u):
        entered.set()
        assert release.wait(3)
        return html, u

    original = store.heartbeat
    def heartbeat(*args):
        result = original(*args)
        if result:
            renewed.set()
        return result
    store.heartbeat = heartbeat
    worker = JobWorker(store, fetch, config=replace(load_runtime_config(), job_lease_seconds=1))
    job = submit_job(store, 'key', {'url': 'https://www.tiktok.com/@u/video/123'}, None)
    claimed = store.claim_job(worker.owner, 1)
    thread = threading.Thread(target=worker._run, args=(claimed,))
    thread.start()
    try:
        assert entered.wait(2)
        assert renewed.wait(2)
        assert store.claim_job('other', 1) is None
    finally:
        release.set()
        thread.join(3)
    assert store.get_job(job['job_id'])['status'] == 'succeeded'


def test_lost_lease_fetch_does_not_write_success_cache(tmp_path):
    store = Store(tmp_path / 'lost.db')
    url = 'https://www.tiktok.com/@u/video/123'
    html = Path('tests/fixtures/tiktok_video.html').read_text(encoding='utf-8')
    def fetch(p, u):
        conn = store._connect()
        try:
            conn.execute("UPDATE jobs SET lease_owner='other' WHERE status='running'")
        finally:
            conn.close()
        return html, u
    worker = JobWorker(store, fetch)
    submit_job(store, 'key', {'url': url}, None)
    worker._run(store.claim_job(worker.owner, 30))
    assert store.get_cache('tiktok:' + url) is None


def test_readiness_returns_503_when_database_fails(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import create_app
    app = create_app(api_key='test-key', data_dir=str(tmp_path), start_worker=False)
    def fail():
        raise sqlite3.OperationalError('database unavailable')
    monkeypatch.setattr(app.state.store, 'ping', fail)
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get('/health/ready')
    assert response.status_code == 503
    assert response.json()['database'] is False


def test_job_retry_reaches_upstream_instead_of_replaying_negative_cache(tmp_path, monkeypatch):
    store = Store(tmp_path / 'retry.db')
    calls = []
    clock = [1000]
    monkeypatch.setattr('app.store.time.time', lambda: clock[0])
    html = Path('tests/fixtures/tiktok_video.html').read_text(encoding='utf-8')
    def fetch(p, u):
        calls.append(u)
        if len(calls) == 1:
            raise ApiError('UPSTREAM_ERROR', 'temporary')
        return html, u
    worker = JobWorker(store, fetch)
    job = submit_job(store, 'key', {'url': 'https://www.tiktok.com/@u/video/123'}, None)
    worker._run(store.claim_job(worker.owner, 30))
    clock[0] += 10  # next_attempt_at passed, negative cache is still valid
    worker._run(store.claim_job(worker.owner, 30))
    assert store.get_job(job['job_id'])['status'] == 'succeeded'
    assert len(calls) == 2


def test_worker_shutdown_cancels_active_processing(tmp_path):
    entered, cancelled = threading.Event(), threading.Event()
    html = Path('tests/fixtures/tiktok_video.html').read_text(encoding='utf-8')
    def fetch(p, u):
        from app.deadline import current_deadline
        deadline = current_deadline()
        entered.set()
        if deadline.cancelled.wait(3):
            cancelled.set()
        deadline.check()
        return html, u
    store = Store(tmp_path / 'shutdown.db')
    worker = JobWorker(store, fetch)
    submit_job(store, 'key', {'url': 'https://www.tiktok.com/@u/video/123'}, None)
    worker.start()
    try:
        assert entered.wait(2)
        worker.stop()
        assert cancelled.is_set()
        assert all(not thread.is_alive() for thread in worker._threads)
    finally:
        worker.stop()


@pytest.mark.parametrize('operation', ['cache', 'heartbeat', 'finish'])
def test_waiting_for_sqlite_lock_does_not_preserve_expired_lease(tmp_path, monkeypatch, operation):
    from app.store import LeaseLost
    clock = [1000]
    monkeypatch.setattr('app.store.time.time', lambda: clock[0])
    store = Store(tmp_path / 'locked.db')
    job = submit_job(store, 'key', {'url': 'https://www.tiktok.com/@u/video/123'}, None)
    store.claim_job('old', 10)
    original = store._connect
    blocker = original()
    blocker.execute('BEGIN IMMEDIATE')
    connected = threading.Event()
    result = []
    def connect():
        connection = original()
        connected.set()
        return connection
    store._connect = connect
    def write():
        try:
            if operation == 'cache':
                store.set_cache('post', 'success', {'ok': True}, 3600, lease=(job['job_id'], 'old'))
                result.append(True)
            elif operation == 'heartbeat':
                result.append(store.heartbeat(job['job_id'], 'old', 30))
            else:
                result.append(store.finish_job(job['job_id'], 'old', 'succeeded', result={'ok': True}))
        except LeaseLost:
            result.append(False)
    thread = threading.Thread(target=write)
    thread.start()
    try:
        assert connected.wait(2)
        clock[0] = 1011
    finally:
        blocker.execute('COMMIT')
        blocker.close()
        thread.join(3)
    assert result == [False]


def test_shutdown_interrupts_waiter_owned_by_an_unrelated_request(tmp_path):
    from app.coordinator import Coalescer
    store = Store(tmp_path / 'waiter.db')
    coalescer = Coalescer()
    url = 'https://www.tiktok.com/@u/video/123'
    key = 'tiktok:' + url
    _, flight = coalescer.begin(key)  # a sync request owns this flight
    entered = threading.Event()
    original_wait = flight.wait
    def wait(timeout=None):
        entered.set()
        return original_wait(timeout)
    flight.wait = wait
    worker = JobWorker(store, lambda p, u: ('', u), coalescer=coalescer)
    submit_job(store, 'key', {'url': url}, None)
    worker.start()
    try:
        assert entered.wait(2)
        worker.stop()
        assert all(not thread.is_alive() for thread in worker._threads)
        assert not worker._deadlines
    finally:
        coalescer.finish(key, 'error', ApiError('UPSTREAM_ERROR', 'cancel fixture'))
        worker.stop()


def test_cache_deadline_is_checked_after_waiting_for_database_lock(tmp_path):
    store = Store(tmp_path / 'deadline-lock.db')
    clock = [0]
    deadline = Deadline(1, clock=lambda: clock[0])
    original = store._connect
    blocker = original()
    blocker.execute('BEGIN IMMEDIATE')
    connected = threading.Event()
    outcome = []
    def connect():
        conn = original()
        connected.set()
        return conn
    store._connect = connect
    def write():
        token = set_deadline(deadline)
        try:
            store.set_cache('post', 'success', {'ok': True}, 3600)
            outcome.append('published')
        except ApiError:
            outcome.append('expired')
        finally:
            reset_deadline(token)
    thread = threading.Thread(target=write)
    thread.start()
    try:
        assert connected.wait(2)
        clock[0] = 2
    finally:
        blocker.execute('COMMIT')
        blocker.close()
        thread.join(3)
    assert outcome == ['expired']
    assert store.get_cache('post') is None
