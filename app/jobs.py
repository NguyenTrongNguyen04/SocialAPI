import hashlib
import json
import logging
import random
import threading
import time
import uuid

from app.attempts import AttemptBudget, reset_attempt_budget, reset_job_attempt, set_attempt_budget, set_job_attempt
from app.deadline import Deadline, reset_deadline, set_deadline
from app.detector import detect_platform
from app.errors import ApiError
from app.runtime_config import RuntimeConfig, load_runtime_config
from app.service import FetchPage, resolve_post
from app.store import Store, LeaseLost

logger = logging.getLogger("socialapi.jobs")
RETRYABLE = {"UPSTREAM_ERROR", "PARSE_FAILED"}


def api_key_hash(api_key: str) -> str:
    return hashlib.sha256(api_key.encode("utf-8")).hexdigest()


def payload_hash(request_data: dict) -> str:
    encoded = json.dumps(request_data, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


class JobWorker:
    def __init__(
        self,
        store: Store,
        fetch_page: FetchPage,
        coordinator=None,
        coalescer=None,
        config: RuntimeConfig | None = None,
    ):
        self.store = store
        self.fetch_page = fetch_page
        self.coordinator = coordinator
        self.coalescer = coalescer
        self.config = config or load_runtime_config()
        self.owner = uuid.uuid4().hex
        self._stop = threading.Event()
        self._accepting = True
        self._threads: list[threading.Thread] = []
        self.last_success_at = None
        self.last_heartbeat_at = None
        self._claim_errors = 0
        self._deadlines: set[Deadline] = set()
        self._deadline_lock = threading.Lock()

    def start(self) -> None:
        self.store.recover_expired_leases(self.config.job_max_attempts)
        for index in range(self.config.global_concurrency):
            thread = threading.Thread(target=self._loop, name=f"socialapi-jobs-{index}", daemon=True)
            self._threads.append(thread)
            thread.start()

    def stop(self) -> None:
        self._accepting = False
        self._stop.set()
        with self._deadline_lock:
            for deadline in self._deadlines:
                deadline.cancel()
        shutdown_end = time.monotonic() + 3
        for thread in self._threads:
            thread.join(timeout=max(0, shutdown_end - time.monotonic()))

    def alive(self) -> bool:
        return bool(self._threads) and all(thread.is_alive() for thread in self._threads) and not self._stop.is_set()

    def _loop(self) -> None:
        while not self._stop.is_set():
            if not self._accepting:
                break
            try:
                self.store.recover_expired_leases(self.config.job_max_attempts)
                job = self.store.claim_job(f'{self.owner}:{uuid.uuid4().hex}', self.config.job_lease_seconds)
                self.last_heartbeat_at = time.time()
                if not job:
                    self.store.cleanup_expired(self.config.cleanup_batch_size)
                else:
                    self._run(job)
                self._claim_errors = 0
            except Exception:
                self._claim_errors += 1
                logger.exception("job claim failed")
                if self._claim_errors >= 5:
                    self._stop.set()
                else:
                    self._stop.wait(0.5)
                continue
            if not job:
                self._stop.wait(0.2)
                continue

    def _run(self, job: dict) -> None:
        owner = job.get('lease_owner') or self.owner
        request_data = json.loads(job["request_json"])
        platform = "unknown"
        try:
            platform = detect_platform(request_data["url"]).platform
        except ApiError:
            platform = "unknown"

        acquired = True
        if self.coordinator is not None:
            acquired = self.coordinator.acquire(platform, timeout=0)
        if not acquired:
            self.store.defer_unadmitted(job, owner)
            return

        started_at = job.get("processing_started_at") or time.time()
        remaining = self.config.job_budget_seconds - max(0.0, time.time() - started_at)
        if remaining <= 0:
            self.store.finish_job(
                job["job_id"],
                owner,
                "failed",
                error={"code": "UPSTREAM_ERROR", "message": "Hết ngân sách thời gian xử lý"},
            )
            if self.coordinator is not None:
                self.coordinator.release(platform)
            return
        deadline = Deadline(remaining)
        with self._deadline_lock:
            self._deadlines.add(deadline)
            if self._stop.is_set():
                deadline.cancel()
        token = set_deadline(deadline)
        attempt_token = set_attempt_budget(AttemptBudget(self.config.job_max_attempts))
        job_attempt_token = set_job_attempt(job["attempts"])
        started = time.monotonic()
        heartbeat_stop = threading.Event()

        def _heartbeat():
            while not heartbeat_stop.wait(self.config.job_lease_seconds / 3):
                try:
                    active = self.store.heartbeat(job["job_id"], owner, self.config.job_lease_seconds)
                except Exception:
                    active = False
                if not active:
                    deadline.cancel()
                    break

        beat = threading.Thread(target=_heartbeat, daemon=True)
        beat.start()
        try:
            result = resolve_post(
                request_data["url"],
                self.fetch_page,
                store=self.store,
                max_age_seconds=request_data.get("max_age_seconds"),
                refresh=bool(request_data.get("refresh")),
                coordinator=None,
                coalescer=self.coalescer,
                lease=(job['job_id'], owner),
                retry=job['attempts'] > 1,
            )
            deadline.check()
            saved = self.store.finish_job(job["job_id"], owner, "succeeded", result=result)
            if saved:
                self.last_success_at = time.time()
            logger.info(
                "job_done job_id=%s platform=%s attempt=%s queue_wait_ms=%s processing_ms=%s cache=%s",
                job["job_id"],
                platform,
                job["attempts"],
                job.get("queue_wait_ms"),
                int((time.monotonic() - started) * 1000),
                result.get("meta", {}).get("cached"),
            )
        except LeaseLost:
            logger.warning('job_lease_lost job_id=%s', job['job_id'])
        except ApiError as exc:
            self._fail_or_retry(job, exc.code, exc.message, platform)
        except Exception:
            logger.exception("job failed job_id=%s", job["job_id"])
            self._fail_or_retry(job, "UPSTREAM_ERROR", "Job thất bại", platform)
        finally:
            heartbeat_stop.set()
            beat.join(timeout=1)
            with self._deadline_lock:
                self._deadlines.discard(deadline)
            reset_job_attempt(job_attempt_token)
            reset_attempt_budget(attempt_token)
            reset_deadline(token)
            if self.coordinator is not None:
                self.coordinator.release(platform)

    def _fail_or_retry(self, job: dict, code: str, message: str, platform: str) -> None:
        owner = job.get('lease_owner') or self.owner
        started_at = job.get("processing_started_at") or time.time()
        remaining = self.config.job_budget_seconds - max(0.0, time.time() - started_at)
        delay = min(8, 2 ** (job["attempts"] - 1)) + random.random()
        if code in RETRYABLE and job["attempts"] < self.config.job_max_attempts and remaining > delay:
            self.store.finish_job(
                job["job_id"],
                owner,
                "queued",
                error={"code": code, "message": message},
                next_attempt_at=time.time() + delay,
            )
            logger.info("job_retry job_id=%s platform=%s attempt=%s error_code=%s", job["job_id"], platform, job["attempts"], code)
            return
        self.store.finish_job(job["job_id"], owner, "failed", error={"code": code, "message": message})
        logger.info("job_failed job_id=%s platform=%s attempt=%s error_code=%s", job["job_id"], platform, job["attempts"], code)


def submit_job(store: Store, api_key: str, request_data: dict, idempotency_key: str | None) -> dict:
    from app.store import IdempotencyConflict

    key_hash = api_key_hash(api_key)
    job_id = uuid.uuid4().hex
    try:
        job = store.create_job_with_idempotency(job_id, key_hash, request_data, payload_hash(request_data), idempotency_key)
    except IdempotencyConflict as exc:
        raise ApiError("IDEMPOTENCY_CONFLICT", str(exc)) from exc
    return {"job_id": job["job_id"], "status": job["status"]}


def read_job(store: Store, api_key: str, job_id: str) -> dict:
    job = store.get_job(job_id)
    if not job or job["api_key_hash"] != api_key_hash(api_key):
        raise ApiError("JOB_NOT_FOUND", "Không tìm thấy job")
    payload = {"ok": job["status"] == "succeeded", "job_id": job_id, "status": job["status"]}
    elapsed = None
    if job.get('processing_started_at') is not None and job['status'] in {'succeeded', 'failed'}:
        elapsed = max(0, int((job['updated_at'] - job['processing_started_at']) * 1000))
    payload['timing'] = {'queue_wait_ms': job.get('queue_wait_ms'), 'processing_elapsed_ms': elapsed, 'attempts': job['attempts']}
    if job["status"] == "succeeded" and job["result_json"]:
        payload["result"] = json.loads(job["result_json"])
    if job["status"] == "failed" and job["error_json"]:
        payload["error"] = json.loads(job["error_json"])
    return payload
