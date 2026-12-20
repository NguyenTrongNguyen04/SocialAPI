import contextvars

from app.errors import ApiError

_ATTEMPTS: contextvars.ContextVar["AttemptBudget | None"] = contextvars.ContextVar("attempts", default=None)
_JOB_ATTEMPT: contextvars.ContextVar[int] = contextvars.ContextVar("job_attempt", default=1)


class AttemptBudget:
    def __init__(self, max_attempts: int = 3):
        if max_attempts < 1:
            raise ValueError("max_attempts must be >= 1")
        self.max_attempts = max_attempts
        self.used = 0

    def consume(self) -> None:
        if self.used >= self.max_attempts:
            raise ApiError("UPSTREAM_ERROR", "Đã hết số lần thử cho phép")
        self.used += 1

    def remaining(self) -> int:
        return max(0, self.max_attempts - self.used)


def set_attempt_budget(budget: AttemptBudget | None):
    return _ATTEMPTS.set(budget)


def reset_attempt_budget(token) -> None:
    _ATTEMPTS.reset(token)


def current_attempt_budget() -> AttemptBudget | None:
    return _ATTEMPTS.get()


def consume_attempt() -> None:
    budget = current_attempt_budget()
    if budget is not None:
        budget.consume()


def set_job_attempt(attempt: int):
    return _JOB_ATTEMPT.set(max(1, attempt))


def reset_job_attempt(token) -> None:
    _JOB_ATTEMPT.reset(token)


def current_job_attempt() -> int:
    return _JOB_ATTEMPT.get()
