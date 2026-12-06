"""In-memory failure counters for sign-in and password checks.

Counters live in one process (the API runs a single worker) and reset on restart.
Fixed 15-minute windows keep the arithmetic simple and the memory bounded.
"""
import time


class FailureLimiter:
    def __init__(self, limit: int, window: int = 900, clock=time.time, max_keys: int = 10000):
        self.limit, self.window, self.clock, self.max_keys = limit, window, clock, max_keys
        self.counts: dict[str, tuple[int, int]] = {}

    def _bucket(self) -> int:
        return int(self.clock() // self.window)

    def _count(self, key: str) -> int:
        bucket, count = self.counts.get(key, (None, 0))
        return count if bucket == self._bucket() else 0

    def blocked(self, key: str) -> bool:
        return self._count(key) >= self.limit

    def fail(self, key: str) -> None:
        bucket = self._bucket()
        if len(self.counts) >= self.max_keys:
            self.counts = {k: v for k, v in self.counts.items() if v[0] == bucket}
        self.counts[key] = (bucket, self._count(key) + 1)

    def clear(self, key: str) -> None:
        self.counts.pop(key, None)

    def retry_after(self) -> int:
        return int(self.window - self.clock() % self.window) + 1
