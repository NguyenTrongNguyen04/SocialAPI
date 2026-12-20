import hashlib
import hmac
from collections.abc import Callable

from fastapi import FastAPI, Header, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.config import load_settings
from app.errors import ApiError
from app.fetchers import fetch_for_platform
from app.schemas import MetricsRequest
from app.service import resolve_post

FetchPage = Callable[[str, str], tuple[str, str]]


class UTF8JSONResponse(JSONResponse):
    media_type = "application/json; charset=utf-8"


def _error_response(code: str, message: str, status_code: int) -> JSONResponse:
    return UTF8JSONResponse(
        status_code=status_code,
        content={"ok": False, "error": {"code": code, "message": message}},
    )


def create_app(api_key: str | None = None, fetch_page: FetchPage | None = None) -> FastAPI:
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

    def default_fetch(platform: str, url: str) -> tuple[str, str]:
        return fetch_for_platform(platform, url, cookies)

    fetcher = fetch_page or default_fetch
    app = FastAPI(
        title="Social Metrics API",
        docs_url=None,
        redoc_url=None,
        default_response_class=UTF8JSONResponse,
    )

    @app.exception_handler(ApiError)
    async def handle_api_error(_request: Request, exc: ApiError):
        # Keep 401 only for API key failures. Other errors stay HTTP 200
        # so clients can always parse the same JSON envelope.
        status_code = 401 if exc.code == "UNAUTHORIZED" else 200
        return _error_response(exc.code, exc.message, status_code)

    @app.exception_handler(RequestValidationError)
    async def handle_validation(_request: Request, _exc: RequestValidationError):
        return _error_response("INVALID_URL", "Request không hợp lệ", 200)

    @app.get("/health")
    def health():
        return {"ok": True}

    @app.post("/v1/posts/metrics")
    def post_metrics(payload: MetricsRequest, x_api_key: str | None = Header(default=None)):
        provided = hashlib.sha256((x_api_key or "").encode("utf-8")).digest()
        expected = hashlib.sha256(api_key.encode("utf-8")).digest()
        if not x_api_key or not hmac.compare_digest(provided, expected):
            raise ApiError("UNAUTHORIZED", "Thiếu hoặc sai API key")
        return resolve_post(payload.url, fetcher)

    return app


def __getattr__(name: str):
    if name == "app":
        return create_app()
    raise AttributeError(name)
