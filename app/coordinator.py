import threading
import time


class ConcurrencyCoordinator:
    def __init__(self, global_limit: int, platform_limits: dict[str, int]):
        self._global = threading.BoundedSemaphore(global_limit)
        self._platforms = {
            platform: threading.BoundedSemaphore(limit) for platform, limit in platform_limits.items()
        }
        self._default_platform_limit = 1
        self._lock = threading.Lock()

    def _platform_sem(self, platform: str) -> threading.BoundedSemaphore:
        with self._lock:
            if platform not in self._platforms:
                self._platforms[platform] = threading.BoundedSemaphore(self._default_platform_limit)
            return self._platforms[platform]

    def acquire(self, platform: str, timeout: float | None = None) -> bool:
        end = None if timeout is None else time.monotonic() + max(0, timeout)
        remaining = lambda: None if end is None else max(0, end - time.monotonic())
        platform_sem = self._platform_sem(platform)
        # Wait for the platform first: a congested source must not reserve
        # every global slot while other sources could still make progress.
        if not platform_sem.acquire(timeout=remaining()):
            return False
        if not self._global.acquire(timeout=remaining()):
            platform_sem.release()
            return False
        return True

    def release(self, platform: str) -> None:
        self._platform_sem(platform).release()
        self._global.release()


class Flight(threading.Event):
    def __init__(self):
        super().__init__()
        self.outcome: tuple[str, object] | None = None


class Coalescer:
    def __init__(self):
        self._lock = threading.Lock()
        self._events: dict[str, Flight] = {}

    def begin(self, key: str) -> tuple[bool, threading.Event]:
        with self._lock:
            event = self._events.get(key)
            if event is None:
                event = Flight()
                self._events[key] = event
                return True, event
            return False, event

    def finish(self, key: str, kind: str, value: object) -> None:
        with self._lock:
            event = self._events.pop(key, None)
            if event:
                event.outcome = (kind, value)
                event.set()

    def result(self, key: str, flight: Flight) -> tuple[str, object] | None:
        # Each waiter retains its generation. No global result map retains
        # captions forever or loses a completed result on the next begin().
        return flight.outcome
