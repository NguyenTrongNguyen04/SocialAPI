import os
from dataclasses import dataclass


def _int_env(name: str, default: int, minimum: int = 1) -> int:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise RuntimeError(f"{name} phải là số nguyên") from exc
    if value < minimum:
        raise RuntimeError(f"{name} phải >= {minimum}")
    return value


@dataclass(frozen=True)
class RuntimeConfig:
    job_budget_seconds: int
    job_max_attempts: int
    job_lease_seconds: int
    global_concurrency: int
    facebook_concurrency: int
    tiktok_concurrency: int
    instagram_concurrency: int
    threads_concurrency: int
    linkedin_concurrency: int
    cleanup_batch_size: int


def load_runtime_config() -> RuntimeConfig:
    return RuntimeConfig(
        job_budget_seconds=_int_env("JOB_BUDGET_SECONDS", 180),
        job_max_attempts=_int_env("JOB_MAX_ATTEMPTS", 3),
        job_lease_seconds=_int_env("JOB_LEASE_SECONDS", 30),
        global_concurrency=_int_env("GLOBAL_CONCURRENCY", 4),
        facebook_concurrency=_int_env("FACEBOOK_CONCURRENCY", 2),
        tiktok_concurrency=_int_env("TIKTOK_CONCURRENCY", 1),
        instagram_concurrency=_int_env("INSTAGRAM_CONCURRENCY", 2),
        threads_concurrency=_int_env("THREADS_CONCURRENCY", 2),
        linkedin_concurrency=_int_env("LINKEDIN_CONCURRENCY", 1),
        cleanup_batch_size=_int_env("CLEANUP_BATCH_SIZE", 100),
    )
