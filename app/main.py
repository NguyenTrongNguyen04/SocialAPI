import hashlib
import hmac
import logging
from collections.abc import Callable
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Header, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.config import load_settings
from app.attempts import AttemptBudget, reset_attempt_budget, set_attempt_budget
from app.coordinator import Coalescer, ConcurrencyCoordinator
from app.deadline import Deadline, reset_deadline, set_deadline
from app.errors import ApiError
from app.fetchers import fetch_for_platform
from app.jobs import JobWorker, read_job, submit_job
from app.isolation import PlatformFetcher
from app.runtime_config import load_runtime_config
from app.schemas import MetricsRequest
from app.service import resolve_post
from app.store import Store

FetchPage = Callable[[str, str], tuple[str, str]]
logging.basicConfig(level=logging.INFO)


class UTF8JSONResponse(JSONResponse):
    media_type = "application/json; charset=utf-8"


def _error_response(code: str, message: str, status_code: int) -> JSONResponse:
    return UTF8JSONResponse(
        status_code=status_code,
        content={"ok": False, "error": {"code": code, "message": message}},
    )


def _check_api_key(x_api_key: str | None, api_key: str) -> None:
    provided = hashlib.sha256((x_api_key or "").encode("utf-8")).digest()
    expected = hashlib.sha256(api_key.encode("utf-8")).digest()
    if not x_api_key or not hmac.compare_digest(provided, expected):
        raise ApiError("UNAUTHORIZED", "Thiếu hoặc sai API key")


def create_app(
    api_key: str | None = None,
    fetch_page: FetchPage | None = None,
    data_dir: str | None = None,
    start_worker: bool = True,
) -> FastAPI:
    settings = None
    if api_key is None:
        settings = load_settings()
        api_key = settings.api_key

    cookies = {
        "facebook": settings.facebook_cookie if settings else "",
        "instagram": settings.instagram_cookie if settings else "",
        "tiktok": settings.tiktok_cookie if settings else "",
        "threads": settings.threads_cookie if settings else "",
        "linkedin": settings.linkedin_cookie if settings else "",
    }
    runtime = load_runtime_config()

    fetcher = fetch_page or PlatformFetcher(cookies)
    store = Store(Path(data_dir or (settings.data_dir if settings else "data")) / "socialapi.db")
    coordinator = ConcurrencyCoordinator(
        runtime.global_concurrency,
        {
            "facebook": runtime.facebook_concurrency,
            "tiktok": runtime.tiktok_concurrency,
            "instagram": runtime.instagram_concurrency,
            "threads": runtime.threads_concurrency,
            "linkedin": runtime.linkedin_concurrency,
        },
    )
    coalescer = Coalescer()
    worker = JobWorker(store, fetcher, coordinator=coordinator, coalescer=coalescer, config=runtime)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if start_worker:
            worker.start()
        yield
        worker.stop()

    app = FastAPI(
        title="Social Metrics API",
        docs_url=None,
        redoc_url=None,
        default_response_class=UTF8JSONResponse,
        lifespan=lifespan,
    )
    app.state.worker = worker
    app.state.store = store

    @app.exception_handler(ApiError)
    async def handle_api_error(_request: Request, exc: ApiError):
        status_code = 401 if exc.code == "UNAUTHORIZED" else 200
        return _error_response(exc.code, exc.message, status_code)

    @app.exception_handler(RequestValidationError)
    async def handle_validation(_request: Request, _exc: RequestValidationError):
        return _error_response("INVALID_URL", "Request không hợp lệ", 200)

    @app.get("/health")
    def health():
        return {"ok": True, "release": "2026.12.24.1"}

    @app.get("/health/ready")
    @app.get("/ready")
    def ready():
        queue = None
        try:
            db_ok = store.ping()
            queue = store.stats()
        except Exception:
            db_ok = False
        worker_ok = worker.alive() if start_worker else True
        ok = db_ok and worker_ok
        return JSONResponse(
            status_code=200 if ok else 503,
            content={
                "ok": ok,
                "database": db_ok,
                "worker": worker_ok,
                "queue": queue,
                "worker_heartbeat_at": worker.last_heartbeat_at,
                "last_success_at": worker.last_success_at,
            },
        )

    @app.post("/v1/posts/metrics")
    def post_metrics(payload: MetricsRequest, x_api_key: str | None = Header(default=None)):
        _check_api_key(x_api_key, api_key)
        deadline = Deadline(runtime.job_budget_seconds)
        token = set_deadline(deadline)
        attempt_token = set_attempt_budget(AttemptBudget(runtime.job_max_attempts))
        try:
            return resolve_post(
                payload.url,
                fetcher,
                store=store,
                max_age_seconds=payload.max_age_seconds,
                refresh=payload.refresh,
                coordinator=coordinator,
                coalescer=coalescer,
            )
        finally:
            reset_attempt_budget(attempt_token)
            reset_deadline(token)

    @app.post("/v1/jobs/posts/metrics", status_code=202)
    def submit_metrics_job(
        payload: MetricsRequest,
        x_api_key: str | None = Header(default=None),
        idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ):
        _check_api_key(x_api_key, api_key)
        job = submit_job(
            store,
            api_key,
            {
                "url": payload.url,
                "max_age_seconds": payload.max_age_seconds,
                "refresh": payload.refresh,
            },
            idempotency_key,
        )
        return {"ok": True, **job}

    @app.get("/v1/jobs/{job_id}")
    def get_metrics_job(job_id: str, x_api_key: str | None = Header(default=None)):
        _check_api_key(x_api_key, api_key)
        return read_job(store, api_key, job_id)

    return app


def __getattr__(name: str):
    if name == "app":
        return create_app()
    raise AttributeError(name)
