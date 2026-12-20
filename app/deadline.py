import contextvars
import time

from app.errors import ApiError

_DEADLINE: contextvars.ContextVar["Deadline | None"] = contextvars.ContextVar("deadline", default=None)


class Deadline:
    def __init__(self, budget_seconds: float, clock=time.monotonic):
        if budget_seconds <= 0:
            raise ValueError("budget_seconds must be positive")
        self.clock = clock
        self.started = clock()
        self.end = self.started + budget_seconds

    def remaining(self) -> float:
        return self.end - self.clock()

    def expired(self) -> bool:
        return self.remaining() <= 0

    def check(self) -> None:
        if self.expired():
            raise ApiError("UPSTREAM_ERROR", "Hết ngân sách thời gian xử lý")

    def request_timeout(self, default_timeout: float) -> float:
        self.check()
        return max(0.1, min(default_timeout, self.remaining()))


def set_deadline(deadline: Deadline | None):
    return _DEADLINE.set(deadline)


def reset_deadline(token) -> None:
    _DEADLINE.reset(token)


def current_deadline() -> Deadline | None:
    return _DEADLINE.get()
