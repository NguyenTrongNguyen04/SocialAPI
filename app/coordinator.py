import threading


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
        if not self._global.acquire(timeout=timeout):
            return False
        platform_sem = self._platform_sem(platform)
        if not platform_sem.acquire(timeout=timeout):
            self._global.release()
            return False
        return True

    def release(self, platform: str) -> None:
        self._platform_sem(platform).release()
        self._global.release()


class Coalescer:
    def __init__(self):
        self._lock = threading.Lock()
        self._events: dict[str, threading.Event] = {}
        self._results: dict[str, tuple[str, object]] = {}

    def begin(self, key: str) -> tuple[bool, threading.Event]:
        with self._lock:
            event = self._events.get(key)
            if event is None:
                self._results.pop(key, None)
                event = threading.Event()
                self._events[key] = event
                return True, event
            return False, event

    def finish(self, key: str, kind: str, value: object) -> None:
        with self._lock:
            self._results[key] = (kind, value)
            event = self._events.pop(key, None)
        if event:
            event.set()

    def result(self, key: str) -> tuple[str, object] | None:
        with self._lock:
            return self._results.get(key)
