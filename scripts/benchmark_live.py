"""Opt-in live benchmark through real sync/cache/async API routes.

No request is made unless SOCIALAPI_LIVE_URLS names an input file.
Use local TestClient (production fetcher) or SOCIALAPI_BENCH_BASE_URL.
Results contain IDs/counts, never cookies, avatars, captions or upstream HTML.
"""
from __future__ import annotations

import json
import math
import os
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def percentile(values: list[float], pct: float) -> float | None:
    """Nearest rank: small-sample percentile definition is explicit."""
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, min(len(ordered) - 1, math.ceil(pct / 100 * len(ordered)) - 1))]


def assess(payload: dict, expected: dict) -> dict:
    verified = expected.get('source') in {'manual', 'official_api', 'independent_provider'} and bool(expected.get('checked_at'))
    identity = payload.get('meta', {}).get('identity', {})
    correct = None
    if verified:
        if expected.get('object_ids'):
            objects = identity.get('objects', {})
            correct = all(set(map(str, ids)).issubset(set(objects.get(kind, []))) for kind, ids in expected['object_ids'].items())
        elif expected.get('post_id'):
            correct = str(payload.get('post_id')) == str(expected['post_id'])
    actual = payload.get('metrics', {})
    return {
        'correct_post': correct,
        'expectation_checked_at': expected.get('checked_at') if verified else None,
        'metrics_match': {key: None if actual.get(key) is None or value is None else actual[key] == value
                          for key, value in expected.get('metrics', {}).items()} if verified else {},
        'metric_complete': {key: actual.get(key) is not None for key in ('reactions', 'comments', 'shares', 'views')},
    }


def summarize(rows: list[dict]) -> dict:
    compared = [row for row in rows if row.get('correct_post') is not None]
    return {
        'count': len(rows),
        'success_rate': sum(bool(row['ok']) for row in rows) / len(rows) if rows else None,
        'verified_posts': len(compared),
        'correct_post_rate': sum(row['correct_post'] for row in compared) / len(compared) if compared else None,
        'p50_ms': percentile([row['elapsed_ms'] for row in rows], 50),
        'p95_ms': percentile([row['elapsed_ms'] for row in rows], 95),
    }


def main() -> None:
    from dotenv import load_dotenv
    load_dotenv(ROOT / '.env')
    urls_path = os.getenv('SOCIALAPI_LIVE_URLS')
    if not urls_path or not Path(urls_path).is_file():
        print('LIVE BENCHMARK CHUA CHAY: missing SOCIALAPI_LIVE_URLS file.')
        return
    urls = [line.strip() for line in Path(urls_path).read_text(encoding='utf-8-sig').splitlines()
            if line.strip() and not line.lstrip().startswith('#')]
    if not urls:
        raise SystemExit('URL file is empty')
    rounds = int(os.getenv('SOCIALAPI_LIVE_ROUNDS', '3'))
    if rounds < 1:
        raise SystemExit('SOCIALAPI_LIVE_ROUNDS must be positive')
    expectations = {}
    if os.getenv('SOCIALAPI_LIVE_EXPECTATIONS'):
        expectations = json.loads(Path(os.environ['SOCIALAPI_LIVE_EXPECTATIONS']).read_text(encoding='utf-8'))
    base = os.getenv('SOCIALAPI_BENCH_BASE_URL')
    records = []
    started_at = datetime.now(timezone.utc).isoformat()
    try:
        sha = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
        dirty = bool(subprocess.check_output(['git', 'status', '--porcelain'], cwd=ROOT, text=True).strip())
    except (OSError, subprocess.CalledProcessError):
        sha, dirty = None, None
    with ExitStack() as stack:
        key = os.getenv('API_KEY')
        if not key:
            raise SystemExit('API_KEY is required; never pass it on the command line')
        if base:
            import httpx
            if not base.startswith('https://') and not base.startswith(('http://127.0.0.1:', 'http://localhost:')):
                raise SystemExit('Remote benchmark requires HTTPS')
            client = stack.enter_context(httpx.Client(base_url=base, timeout=210))
        else:
            from fastapi.testclient import TestClient
            from app.main import create_app
            directory = stack.enter_context(tempfile.TemporaryDirectory(prefix='socialapi-benchmark-'))
            client = stack.enter_context(TestClient(create_app(data_dir=directory)))
        headers = {'X-API-Key': key}

        def measure(url, mode, round_index):
            started = time.perf_counter()
            payload, timing, job_id = {}, None, None
            try:
                path = '/v1/jobs/posts/metrics' if mode == 'async' else '/v1/posts/metrics'
                response = client.post(path, headers=headers, json={'url': url, 'refresh': mode != 'cache'})
                response.raise_for_status()
                payload = response.json()
                if mode == 'async' and payload.get('job_id'):
                    job_id = payload['job_id']
                    ceiling = time.monotonic() + 600
                    while time.monotonic() < ceiling:
                        polled = client.get('/v1/jobs/' + job_id, headers=headers)
                        polled.raise_for_status()
                        status = polled.json()
                        if status.get('status') in {'succeeded', 'failed'} or status.get('error'):
                            payload = status.get('result') or status
                            timing = status.get('timing')
                            break
                        time.sleep(1)
                    else:
                        payload = {'ok': False, 'error': {'code': 'CLIENT_POLL_TIMEOUT'}}
            except Exception as error:
                # Avoid exception text: HTTP client errors can expose request URLs.
                payload = {'ok': False, 'error': {'code': type(error).__name__}}
            row = {
                'url': url, 'mode': mode, 'round': round_index, 'job_id': job_id,
                'ok': payload.get('ok') is True,
                'error': payload.get('error', {}).get('code'),
                'elapsed_ms': round((time.perf_counter() - started) * 1000, 2),
                'post_id': payload.get('post_id'), 'metrics': payload.get('metrics'),
                'identity': payload.get('meta', {}).get('identity'),
                'metric_sources': payload.get('meta', {}).get('metric_sources'),
                'fetched_at': payload.get('meta', {}).get('fetched_at'),
                'cached': payload.get('meta', {}).get('cached'), 'timing': timing,
                **assess(payload, expectations.get(url, {})),
            }
            records.append(row)
            return row

        for round_index in range(1, rounds + 1):
            for url in urls:
                cold = measure(url, 'cold', round_index)
                if cold['ok']:
                    cached = measure(url, 'cache', round_index)
                    cached['fetched_at_preserved'] = cached['cached'] is True and cached['fetched_at'] == cold['fetched_at']
        for url in urls:
            measure(url, 'async', 1)

    report = {
        'started_at': started_at, 'commit': sha, 'working_tree_dirty': dirty,
        'execution': 'remote_api' if base else 'local_api_production_fetcher',
        'percentile_method': 'nearest_rank', 'rounds': rounds,
        'cookie_configured': {p: bool(os.getenv(p.upper() + '_COOKIE')) for p in ('facebook', 'tiktok', 'instagram', 'threads', 'linkedin')} if not base else None,
        'summary_by_mode': {mode: summarize([row for row in records if row['mode'] == mode]) for mode in ('cold', 'cache', 'async')},
        'results': records,
        'note': 'IDs and previous batches are not independent ground truth. Counts can change after expectation.checked_at. Local timings do not measure Vercel network latency.',
    }
    output = os.getenv('SOCIALAPI_BENCH_OUTPUT')
    serialized = json.dumps(report, ensure_ascii=False, indent=2)
    if output:
        Path(output).parent.mkdir(parents=True, exist_ok=True)
        Path(output).write_text(serialized, encoding='utf-8')
        print(json.dumps(report['summary_by_mode'], indent=2))
    else:
        print(serialized)


if __name__ == '__main__':
    main()
