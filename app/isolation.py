"""Cancellable production fetch + parse, without moving DB writes into children.

Spawn is used on every OS so worker threads never fork SQLite/curl state.
The child has no Store and cannot publish cache or job results after cancellation.
"""

import json
import multiprocessing
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from app.attempts import AttemptBudget, current_job_attempt, set_attempt_budget, set_job_attempt
from app.deadline import Deadline, current_deadline, set_deadline
from app.errors import ApiError

MAX_RESULT_BYTES = 16 * 1024 * 1024


def _inspect_child(output: str, url: str, fetcher, budget: float, attempt: int):
    from app.service import fetch_and_parse
    set_deadline(Deadline(budget))
    set_attempt_budget(AttemptBudget(3))
    set_job_attempt(attempt)
    try:
        payload = {'result': fetch_and_parse(url, fetcher)}
    except ApiError as error:
        payload = {'error': {'code': error.code, 'message': error.message}}
    except Exception:
        # Never serialize raw transport exceptions: they can contain signed URLs.
        payload = {'error': {'code': 'UPSTREAM_ERROR', 'message': 'Inspection worker failed'}}
    encoded = json.dumps(payload, ensure_ascii=False).encode('utf-8')
    if len(encoded) > MAX_RESULT_BYTES:
        encoded = b'{"error":{"code":"UPSTREAM_ERROR","message":"Inspection result too large"}}'
    Path(output).write_bytes(encoded)


def inspect_isolated(url: str, fetcher, budget_seconds: float = 180) -> dict:
    deadline = current_deadline() or Deadline(budget_seconds)
    deadline.check()
    with tempfile.TemporaryDirectory(prefix='socialapi-inspection-') as directory:
        output = Path(directory) / 'result.json'
        process = multiprocessing.get_context('spawn').Process(
            target=_inspect_child,
            args=(str(output), url, fetcher, deadline.remaining(), current_job_attempt()),
            name='socialapi-inspection',
            daemon=True,
        )
        try:
            process.start()
            while process.is_alive():
                deadline.check()
                process.join(timeout=min(.05, max(0, deadline.remaining())))
            deadline.check()
            if process.exitcode != 0 or not output.exists():
                raise ApiError('UPSTREAM_ERROR', 'Inspection worker stopped unexpectedly')
            if output.stat().st_size > MAX_RESULT_BYTES:
                raise ApiError('UPSTREAM_ERROR', 'Inspection worker result too large')
            payload = json.loads(output.read_text(encoding='utf-8'))
            deadline.check()
            if 'error' in payload:
                raise ApiError(payload['error']['code'], payload['error']['message'])
            return payload['result']
        finally:
            if process.pid is not None:
                if process.is_alive():
                    process.terminate()
                    process.join(timeout=1)
                if process.is_alive():
                    process.kill()
                    process.join(timeout=1)
                if process.is_alive():
                    raise RuntimeError('Inspection worker could not be reaped')
                process.close()


@dataclass
class PlatformFetcher:
    cookies: dict[str, str] = field(repr=False)

    def __call__(self, platform: str, url: str):
        from app.fetchers import fetch_for_platform
        return fetch_for_platform(platform, url, self.cookies)

    def inspect(self, url: str) -> dict:
        return inspect_isolated(url, self)
