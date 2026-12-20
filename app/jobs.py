import hashlib
import json
import threading
import time
import uuid

from app.errors import ApiError
from app.service import FetchPage, resolve_post
from app.store import JOB_MAX_ATTEMPTS, JOB_TIMEOUT_SECONDS, Store


def api_key_hash(api_key: str) -> str:
    return hashlib.sha256(api_key.encode("utf-8")).hexdigest()


class JobWorker:
    def __init__(self, store: Store, fetch_page: FetchPage):
        self.store = store
        self.fetch_page = fetch_page
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="socialapi-jobs", daemon=True)

    def start(self) -> None:
        self.store.requeue_stale_running()
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        while not self._stop.is_set():
            job = self.store.claim_job()
            if not job:
                time.sleep(0.2)
                continue
            self._run(job)

    def _run(self, job: dict) -> None:
        request_data = json.loads(job["request_json"])
        started = time.time()
        try:
            result = resolve_post(
                request_data["url"],
                self.fetch_page,
                store=self.store,
                max_age_seconds=request_data.get("max_age_seconds"),
                refresh=bool(request_data.get("refresh")),
            )
            if time.time() - started > JOB_TIMEOUT_SECONDS:
                raise ApiError("UPSTREAM_ERROR", "Job vuot qua thoi gian cho phep")
            self.store.finish_job(job["job_id"], "succeeded", result=result)
        except ApiError as exc:
            if exc.code in {"UPSTREAM_ERROR", "PARSE_FAILED"} and job["attempts"] < JOB_MAX_ATTEMPTS:
                self.store.finish_job(job["job_id"], "queued", error={"code": exc.code, "message": exc.message})
                return
            self.store.finish_job(job["job_id"], "failed", error={"code": exc.code, "message": exc.message})
        except Exception:
            self.store.finish_job(
                job["job_id"],
                "failed",
                error={"code": "UPSTREAM_ERROR", "message": "Job that bai"},
            )


def submit_job(store: Store, api_key: str, request_data: dict, idempotency_key: str | None) -> dict:
    key_hash = api_key_hash(api_key)
    if idempotency_key:
        existing = store.get_idempotent_job(key_hash, idempotency_key)
        if existing:
            job = store.get_job(existing)
            if job:
                return {"job_id": existing, "status": job["status"]}
    job_id = uuid.uuid4().hex
    store.create_job(job_id, key_hash, request_data)
    if idempotency_key:
        store.save_idempotency(key_hash, idempotency_key, job_id)
        existing = store.get_idempotent_job(key_hash, idempotency_key)
        if existing and existing != job_id:
            job = store.get_job(existing)
            if job:
                return {"job_id": existing, "status": job["status"]}
    return {"job_id": job_id, "status": "queued"}


def read_job(store: Store, api_key: str, job_id: str) -> dict:
    job = store.get_job(job_id)
    if not job or job["api_key_hash"] != api_key_hash(api_key):
        raise ApiError("JOB_NOT_FOUND", "Không tìm thấy job")
    payload = {
        "ok": job["status"] == "succeeded",
        "job_id": job_id,
        "status": job["status"],
    }
    if job["status"] == "succeeded" and job["result_json"]:
        payload["result"] = json.loads(job["result_json"])
    if job["status"] == "failed" and job["error_json"]:
        payload["error"] = json.loads(job["error_json"])
    return payload
