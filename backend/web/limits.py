"""At most so many actions per visitor in a stretch of time."""

import time
from collections import deque
from threading import Lock
from typing import Optional


class Limit:
    def __init__(self, most: int, seconds: float):
        self.most, self.seconds = most, seconds
        self._times: dict[str, deque[float]] = {}
        self._lock = Lock()

    def allow(self, visitor: str, now: Optional[float] = None) -> bool:
        now = time.monotonic() if now is None else now
        with self._lock:
            if len(self._times) >= 1000:
                self._times = {v: t for v, t in self._times.items() if t and t[-1] > now - self.seconds}
            times = self._times.setdefault(visitor, deque())
            while times and times[0] <= now - self.seconds:
                times.popleft()
            if len(times) >= self.most:
                return False
            times.append(now)
            return True
