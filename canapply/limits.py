"""A simple limit, because the page is public. It counts calls in this process only."""
import time
from collections import deque
from threading import Lock


class PerMinute:
    def __init__(self, limit: int):
        self.limit = limit
        self._calls: deque[float] = deque()
        self._lock = Lock()

    def allow(self) -> bool:
        with self._lock:
            now = time.monotonic()
            while self._calls and now - self._calls[0] > 60:
                self._calls.popleft()
            if len(self._calls) >= self.limit:
                return False
            self._calls.append(now)
            return True
