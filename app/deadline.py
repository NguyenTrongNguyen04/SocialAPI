import contextvars
import time
import threading

from app.errors import ApiError

_DEADLINE: contextvars.ContextVar["Deadline | None"] = contextvars.ContextVar("deadline", default=None)


class Deadline:
    def __init__(self, budget_seconds: float, clock=time.monotonic):
        if budget_seconds <= 0:
            raise ValueError("budget_seconds must be positive")
        self.clock = clock
        self.started = clock()
        self.end = self.started + budget_seconds
        self.cancelled = threading.Event()

    def cancel(self) -> None:
        self.cancelled.set()

    def remaining(self) -> float:
        return self.end - self.clock()

    def expired(self) -> bool:
        return self.remaining() <= 0

    def check(self) -> None:
        if self.cancelled.is_set() or self.expired():
            raise ApiError("UPSTREAM_ERROR", "Hết ngân sách thời gian xử lý")

    def request_timeout(self, default_timeout: float) -> float:
        self.check()
        remaining = self.remaining()
        if remaining <= 0:
            self.check()
        return min(default_timeout, remaining)


def set_deadline(deadline: Deadline | None):
    return _DEADLINE.set(deadline)


def reset_deadline(token) -> None:
    _DEADLINE.reset(token)


def current_deadline() -> Deadline | None:
    return _DEADLINE.get()
