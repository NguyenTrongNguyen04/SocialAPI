import json
import sqlite3
import time
import uuid
import hashlib
from pathlib import Path
from app.deadline import current_deadline

SUCCESS_TTL_SECONDS = 24 * 3600
TRANSIENT_TTL_SECONDS = 60
INACCESSIBLE_TTL_SECONDS = 10 * 60
JOB_TTL_SECONDS = 24 * 3600
JOB_TIMEOUT_SECONDS = 180
JOB_MAX_ATTEMPTS = 3
DEFAULT_MAX_AGE_SECONDS = 3600


class IdempotencyConflict(Exception):
    pass


class LeaseLost(Exception):
    pass


class Store:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout=30000")
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def _init(self) -> None:
        conn = self._connect()
        try:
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
                    payload_hash TEXT,
                    result_json TEXT,
                    error_json TEXT,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    expires_at REAL NOT NULL,
                    next_attempt_at REAL NOT NULL DEFAULT 0,
                    lease_owner TEXT,
                    lease_expires_at REAL,
                    processing_started_at REAL,
                    queue_wait_ms INTEGER
                );
                CREATE TABLE IF NOT EXISTS idempotency (
                    api_key_hash TEXT NOT NULL,
                    idem_key TEXT NOT NULL,
                    job_id TEXT NOT NULL,
                    payload_hash TEXT,
                    created_at REAL NOT NULL,
                    PRIMARY KEY (api_key_hash, idem_key)
                );
                """
            )
            self._ensure_column(conn, "jobs", "payload_hash", "TEXT")
            self._ensure_column(conn, "jobs", "next_attempt_at", "REAL NOT NULL DEFAULT 0")
            self._ensure_column(conn, "jobs", "lease_owner", "TEXT")
            self._ensure_column(conn, "jobs", "lease_expires_at", "REAL")
            self._ensure_column(conn, "jobs", "processing_started_at", "REAL")
            self._ensure_column(conn, "jobs", "queue_wait_ms", "INTEGER")
            self._ensure_column(conn, "idempotency", "payload_hash", "TEXT")
            # Indexes referencing new columns must follow additive migration.
            conn.executescript('''
                CREATE INDEX IF NOT EXISTS idx_jobs_claim ON jobs(status, next_attempt_at, created_at);
                CREATE INDEX IF NOT EXISTS idx_jobs_lease ON jobs(status, lease_expires_at);
                CREATE INDEX IF NOT EXISTS idx_cache_expires ON cache(expires_at);
                CREATE INDEX IF NOT EXISTS idx_jobs_expires ON jobs(expires_at);
                CREATE INDEX IF NOT EXISTS idx_idempotency_job ON idempotency(job_id);
            ''')
        finally:
            conn.close()

    def _ensure_column(self, conn: sqlite3.Connection, table: str, column: str, decl: str) -> None:
        existing = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}
        if column not in existing:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {decl}")

    def get_cache(self, cache_key: str) -> dict | None:
        now = time.time()
        conn = self._connect()
        try:
            row = conn.execute("SELECT * FROM cache WHERE cache_key = ?", (cache_key,)).fetchone()
        finally:
            conn.close()
        if not row or row["expires_at"] < now:
            return None
        return {"kind": row["kind"], "payload": json.loads(row["payload"]), "fetched_at": row["fetched_at"]}

    def set_cache(self, cache_key: str, kind: str, payload: dict, ttl_seconds: int, lease: tuple[str, str] | None = None) -> float:
        encoded = json.dumps(payload, ensure_ascii=False)
        conn = self._connect()
        try:
            conn.execute('BEGIN IMMEDIATE')
            now = time.time()
            deadline = current_deadline()
            if deadline:
                deadline.check()
            if lease:
                active = conn.execute("SELECT 1 FROM jobs WHERE job_id=? AND lease_owner=? AND status='running' AND lease_expires_at>?",
                                      (*lease, now)).fetchone()
                if not active:
                    raise LeaseLost('Job no longer owns an active lease')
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
                (cache_key, kind, encoded, now, now + ttl_seconds),
            )
            conn.execute('COMMIT')
        except Exception:
            if conn.in_transaction:
                conn.execute('ROLLBACK')
            raise
        finally:
            conn.close()
        return now

    def create_job_with_idempotency(
        self,
        job_id: str,
        api_key_hash: str,
        request_data: dict,
        payload_hash: str,
        idem_key: str | None,
    ) -> dict:
        now = time.time()
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            now = time.time()
            if idem_key:
                row = conn.execute(
                    "SELECT job_id, payload_hash FROM idempotency WHERE api_key_hash = ? AND idem_key = ?",
                    (api_key_hash, idem_key),
                ).fetchone()
                if row:
                    job = conn.execute("SELECT * FROM jobs WHERE job_id = ?", (row["job_id"],)).fetchone()
                    if job and job["expires_at"] >= now:
                        stored_hash = row["payload_hash"] or job["payload_hash"]
                        if not stored_hash:
                            stored_hash = hashlib.sha256(json.dumps(json.loads(job['request_json']), sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()
                        if stored_hash != payload_hash:
                            conn.execute("ROLLBACK")
                            raise IdempotencyConflict("Idempotency-Key đã dùng cho payload khác")
                        conn.execute("COMMIT")
                        return dict(job)
                    conn.execute(
                        "DELETE FROM idempotency WHERE api_key_hash = ? AND idem_key = ?",
                        (api_key_hash, idem_key),
                    )
            conn.execute(
                """
                INSERT INTO jobs(
                    job_id, api_key_hash, status, request_json, payload_hash, attempts,
                    created_at, updated_at, expires_at, next_attempt_at
                ) VALUES (?, ?, 'queued', ?, ?, 0, ?, ?, ?, ?)
                """,
                (job_id, api_key_hash, json.dumps(request_data), payload_hash, now, now, now + JOB_TTL_SECONDS, now),
            )
            if idem_key:
                conn.execute(
                    """
                    INSERT INTO idempotency(api_key_hash, idem_key, job_id, payload_hash, created_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (api_key_hash, idem_key, job_id, payload_hash, now),
                )
            conn.execute("COMMIT")
        except IdempotencyConflict:
            raise
        except Exception:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.OperationalError:
                pass
            raise
        finally:
            conn.close()
        return self.get_job(job_id)

    def get_job(self, job_id: str) -> dict | None:
        conn = self._connect()
        try:
            row = conn.execute("SELECT * FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
        finally:
            conn.close()
        if not row or row["expires_at"] < time.time():
            return None
        return dict(row)

    def claim_job(self, owner: str, lease_seconds: int, limit: int = 1) -> dict | None:
        now = time.time()
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            now = time.time()
            row = conn.execute(
                """
                SELECT * FROM jobs
                WHERE expires_at >= ?
                  AND next_attempt_at <= ?
                  AND (
                    status = 'queued'
                    OR (status = 'running' AND lease_expires_at IS NOT NULL AND lease_expires_at < ?)
                  )
                ORDER BY created_at
                LIMIT ?
                """,
                (now, now, now, limit),
            ).fetchone()
            if not row:
                conn.execute("COMMIT")
                return None
            started = row["processing_started_at"] or now
            wait_ms = int(max(0, (now - row["created_at"]) * 1000)) if row["processing_started_at"] is None else row["queue_wait_ms"]
            conn.execute(
                """
                UPDATE jobs
                SET status = 'running',
                    attempts = attempts + 1,
                    updated_at = ?,
                    lease_owner = ?,
                    lease_expires_at = ?,
                    processing_started_at = ?,
                    queue_wait_ms = ?
                WHERE job_id = ?
                """,
                (now, owner, now + lease_seconds, started, wait_ms, row["job_id"]),
            )
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()
        claimed = self.get_job(row["job_id"])
        if claimed:
            claimed['_first_claim'] = row['processing_started_at'] is None
        return claimed

    def defer_unadmitted(self, job: dict, owner: str) -> bool:
        """No execution slot was obtained; do not spend an attempt or budget."""
        now = time.time()
        conn = self._connect()
        try:
            conn.execute('BEGIN IMMEDIATE')
            now = time.time()
            cur = conn.execute('''
                UPDATE jobs SET status='queued', attempts=MAX(0,attempts-1),
                    lease_owner=NULL, lease_expires_at=NULL, updated_at=?, next_attempt_at=?,
                    processing_started_at=CASE WHEN ? THEN NULL ELSE processing_started_at END,
                    queue_wait_ms=CASE WHEN ? THEN NULL ELSE queue_wait_ms END
                WHERE job_id=? AND lease_owner=? AND status='running' AND lease_expires_at>?
            ''', (now, now + .2, job.get('_first_claim', False), job.get('_first_claim', False), job['job_id'], owner, now))
            conn.execute('COMMIT')
            return cur.rowcount == 1
        finally:
            conn.close()

    def heartbeat(self, job_id: str, owner: str, lease_seconds: int) -> bool:
        now = time.time()
        conn = self._connect()
        try:
            conn.execute('BEGIN IMMEDIATE')
            now = time.time()
            cur = conn.execute(
                """
                UPDATE jobs SET lease_expires_at = ?, updated_at = ?
                WHERE job_id = ? AND lease_owner = ? AND status = 'running' AND lease_expires_at > ?
                """,
                (now + lease_seconds, now, job_id, owner, now),
            )
            conn.execute('COMMIT')
            return cur.rowcount == 1
        finally:
            conn.close()

    def finish_job(
        self,
        job_id: str,
        owner: str,
        status: str,
        result: dict | None = None,
        error: dict | None = None,
        next_attempt_at: float | None = None,
    ) -> bool:
        result_json = json.dumps(result, ensure_ascii=False) if result is not None else None
        error_json = json.dumps(error, ensure_ascii=False) if error is not None else None
        conn = self._connect()
        try:
            conn.execute('BEGIN IMMEDIATE')
            now = time.time()
            cur = conn.execute(
                """
                UPDATE jobs
                SET status = ?, result_json = ?, error_json = ?, updated_at = ?,
                    next_attempt_at = ?, lease_owner = NULL, lease_expires_at = NULL
                WHERE job_id = ? AND lease_owner = ? AND status = 'running' AND lease_expires_at > ?
                """,
                (
                    status,
                    result_json,
                    error_json,
                    now,
                    next_attempt_at or now,
                    job_id,
                    owner,
                    now,
                ),
            )
            conn.execute('COMMIT')
            return cur.rowcount == 1
        finally:
            conn.close()

    def recover_expired_leases(self, max_attempts: int) -> None:
        now = time.time()
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            now = time.time()
            conn.execute(
                """
                UPDATE jobs
                SET status = 'queued', lease_owner = NULL, lease_expires_at = NULL, updated_at = ?, next_attempt_at = ?
                WHERE status = 'running' AND (lease_expires_at IS NULL OR lease_expires_at <= ?) AND attempts < ?
                """,
                (now, now, now, max_attempts),
            )
            conn.execute(
                """
                UPDATE jobs
                SET status = 'failed', error_json = ?, updated_at = ?, lease_owner = NULL, lease_expires_at = NULL
                WHERE status = 'running' AND (lease_expires_at IS NULL OR lease_expires_at <= ?) AND attempts >= ?
                """,
                (
                    json.dumps({"code": "UPSTREAM_ERROR", "message": "Job mất lease và hết số lần thử"}),
                    now,
                    now,
                    max_attempts,
                ),
            )
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    def cleanup_expired(self, batch_size: int = 100) -> None:
        now = time.time()
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            now = time.time()
            conn.execute(
                "DELETE FROM cache WHERE cache_key IN (SELECT cache_key FROM cache WHERE expires_at < ? LIMIT ?)",
                (now, batch_size),
            )
            expired_jobs = [
                row["job_id"]
                for row in conn.execute("SELECT job_id FROM jobs WHERE expires_at < ? LIMIT ?", (now, batch_size))
            ]
            if expired_jobs:
                conn.executemany("DELETE FROM jobs WHERE job_id = ?", [(job_id,) for job_id in expired_jobs])
                conn.executemany("DELETE FROM idempotency WHERE job_id = ?", [(job_id,) for job_id in expired_jobs])
            conn.execute(
                """
                DELETE FROM idempotency
                WHERE job_id NOT IN (SELECT job_id FROM jobs)
                """
            )
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    def stats(self) -> dict:
        now = time.time()
        conn = self._connect()
        try:
            queued = conn.execute("SELECT COUNT(*) AS n FROM jobs WHERE status = 'queued'").fetchone()["n"]
            running = conn.execute("SELECT COUNT(*) AS n FROM jobs WHERE status = 'running'").fetchone()["n"]
            oldest = conn.execute(
                "SELECT MIN(created_at) AS t FROM jobs WHERE status = 'queued'"
            ).fetchone()["t"]
        finally:
            conn.close()
        return {
            "queue_depth": queued,
            "running_jobs": running,
            "oldest_queued_age_seconds": None if oldest is None else max(0, int(now - oldest)),
        }

    def ping(self) -> bool:
        conn = self._connect()
        try:
            conn.execute("SELECT 1").fetchone()
            return True
        finally:
            conn.close()
