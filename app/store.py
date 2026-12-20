import json
import sqlite3
import threading
import time
from pathlib import Path

SUCCESS_TTL_SECONDS = 24 * 3600
TRANSIENT_TTL_SECONDS = 60
INACCESSIBLE_TTL_SECONDS = 10 * 60
JOB_TTL_SECONDS = 24 * 3600
JOB_TIMEOUT_SECONDS = 180
JOB_MAX_ATTEMPTS = 3
DEFAULT_MAX_AGE_SECONDS = 3600


class Store:
    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=30)
        conn.row_factory = sqlite3.Row
        return conn

    def _init(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS cache (
                    cache_key TEXT PRIMARY KEY,
                    kind TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    fetched_at REAL NOT NULL,
                    expires_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS jobs (
                    job_id TEXT PRIMARY KEY,
                    api_key_hash TEXT NOT NULL,
                    status TEXT NOT NULL,
                    request_json TEXT NOT NULL,
                    result_json TEXT,
                    error_json TEXT,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    expires_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS idempotency (
                    api_key_hash TEXT NOT NULL,
                    idem_key TEXT NOT NULL,
                    job_id TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    PRIMARY KEY (api_key_hash, idem_key)
                );
                """
            )

    def get_cache(self, cache_key: str) -> dict | None:
        now = time.time()
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM cache WHERE cache_key = ?", (cache_key,)).fetchone()
        if not row or row["expires_at"] < now:
            return None
        return {
            "kind": row["kind"],
            "payload": json.loads(row["payload"]),
            "fetched_at": row["fetched_at"],
        }

    def set_cache(self, cache_key: str, kind: str, payload: dict, ttl_seconds: int) -> float:
        now = time.time()
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO cache(cache_key, kind, payload, fetched_at, expires_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(cache_key) DO UPDATE SET
                    kind = excluded.kind,
                    payload = excluded.payload,
                    fetched_at = excluded.fetched_at,
                    expires_at = excluded.expires_at
                """,
                (cache_key, kind, json.dumps(payload, ensure_ascii=False), now, now + ttl_seconds),
            )
        return now

    def create_job(self, job_id: str, api_key_hash: str, request_data: dict) -> None:
        now = time.time()
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO jobs(job_id, api_key_hash, status, request_json, attempts, created_at, updated_at, expires_at)
                VALUES (?, ?, 'queued', ?, 0, ?, ?, ?)
                """,
                (job_id, api_key_hash, json.dumps(request_data), now, now, now + JOB_TTL_SECONDS),
            )

    def get_job(self, job_id: str) -> dict | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
        if not row or row["expires_at"] < time.time():
            return None
        return dict(row)

    def claim_job(self) -> dict | None:
        now = time.time()
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM jobs WHERE status = 'queued' AND expires_at >= ? ORDER BY created_at LIMIT 1",
                (now,),
            ).fetchone()
            if not row:
                return None
            conn.execute(
                "UPDATE jobs SET status = 'running', attempts = attempts + 1, updated_at = ? WHERE job_id = ?",
                (now, row["job_id"]),
            )
            claimed = dict(row)
            claimed["attempts"] = row["attempts"] + 1
            claimed["status"] = "running"
            return claimed

    def finish_job(self, job_id: str, status: str, result: dict | None = None, error: dict | None = None) -> None:
        now = time.time()
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                UPDATE jobs
                SET status = ?, result_json = ?, error_json = ?, updated_at = ?
                WHERE job_id = ?
                """,
                (
                    status,
                    json.dumps(result, ensure_ascii=False) if result is not None else None,
                    json.dumps(error, ensure_ascii=False) if error is not None else None,
                    now,
                    job_id,
                ),
            )

    def requeue_stale_running(self) -> None:
        now = time.time()
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                UPDATE jobs
                SET status = 'queued', updated_at = ?
                WHERE status = 'running' AND attempts < ?
                """,
                (now, JOB_MAX_ATTEMPTS),
            )
            conn.execute(
                """
                UPDATE jobs
                SET status = 'failed', error_json = ?, updated_at = ?
                WHERE status = 'running' AND attempts >= ?
                """,
                (json.dumps({"code": "UPSTREAM_ERROR", "message": "Job bi gian doan khi server restart"}), now, JOB_MAX_ATTEMPTS),
            )

    def get_idempotent_job(self, api_key_hash: str, idem_key: str) -> str | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT job_id FROM idempotency WHERE api_key_hash = ? AND idem_key = ?",
                (api_key_hash, idem_key),
            ).fetchone()
        return row["job_id"] if row else None

    def save_idempotency(self, api_key_hash: str, idem_key: str, job_id: str) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO idempotency(api_key_hash, idem_key, job_id, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (api_key_hash, idem_key, job_id, time.time()),
            )
