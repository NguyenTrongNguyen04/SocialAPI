import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


@dataclass(frozen=True)
class Settings:
    api_key: str
    facebook_cookie: str
    instagram_cookie: str
    tiktok_cookie: str
    threads_cookie: str
    linkedin_cookie: str
    data_dir: str


def _clean(value: str | None) -> str:
    return (value or "").strip()


def load_settings() -> Settings:
    api_key = _clean(os.getenv("API_KEY"))
    if not api_key:
        raise RuntimeError("Thieu API_KEY trong file .env")
    return Settings(
        api_key=api_key,
        facebook_cookie=_clean(os.getenv("FACEBOOK_COOKIE")),
        instagram_cookie=_clean(os.getenv("INSTAGRAM_COOKIE")),
        tiktok_cookie=_clean(os.getenv("TIKTOK_COOKIE")),
        threads_cookie=_clean(os.getenv("THREADS_COOKIE")),
        linkedin_cookie=_clean(os.getenv("LINKEDIN_COOKIE")),
        data_dir=_clean(os.getenv("DATA_DIR")) or str(ROOT / "data"),
    )
