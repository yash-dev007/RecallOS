"""Small in-process sliding-window limiter for auth endpoints.

One warm server instance throttles repeated failures; it is a defence in depth
alongside PBKDF2 cost and generic error messages, not a distributed quota.
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque


class SlidingWindowLimiter:
    def __init__(self, limit: int, window_seconds: int) -> None:
        self.limit = limit
        self.window = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def retry_after(self, key: str) -> int | None:
        """Seconds to wait when the key is at its limit, else None."""
        now = time.monotonic()
        with self._lock:
            hits = self._hits.get(key)
            if not hits:
                return None
            cutoff = now - self.window
            while hits and hits[0] <= cutoff:
                hits.popleft()
            if not hits:
                self._hits.pop(key, None)
                return None
            if len(hits) < self.limit:
                return None
            return max(1, int(self.window - (now - hits[0])) + 1)

    def add(self, key: str) -> None:
        now = time.monotonic()
        with self._lock:
            if len(self._hits) > 10_000:
                cutoff = now - self.window
                for stale in [k for k, v in self._hits.items() if not v or v[-1] <= cutoff]:
                    self._hits.pop(stale, None)
            self._hits[key].append(now)

    def reset(self, key: str) -> None:
        with self._lock:
            self._hits.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._hits.clear()
