"""Failure counters for sign-in, reset and password checks.

Counters use fixed 15-minute windows. ``FailureLimiter`` keeps them in memory (one process);
``SharedFailureLimiter`` keeps them in the database so every serverless instance sees the same
counts, which is what stops a brute-force attack spread across instances.
"""
import hashlib
import time

from sqlalchemy import delete


class FailureLimiter:
    def __init__(self, limit: int, window: int = 900, clock=time.time, max_keys: int = 10000):
        self.limit, self.window, self.clock, self.max_keys = limit, window, clock, max_keys
        self.counts: dict[str, tuple[int, int]] = {}

    def _bucket(self) -> int:
        return int(self.clock() // self.window)

    def _count(self, key: str) -> int:
        bucket, count = self.counts.get(key, (None, 0))
        return count if bucket == self._bucket() else 0

    def count(self, key: str) -> int:
        return self._count(key)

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


class SharedFailureLimiter(FailureLimiter):
    """Same interface, stored in the auth_throttle table. Keys are hashed, so no emails or IPs are stored."""

    def __init__(self, factory, name: str, limit: int, window: int = 900, clock=time.time):
        super().__init__(limit, window, clock)
        self.factory, self.name = factory, name

    def _row_key(self, key: str) -> str:
        return f"{self.name}:" + hashlib.sha256(key.encode()).hexdigest()

    def _count(self, key: str) -> int:
        from . import models as m
        with self.factory() as db:
            row = db.get(m.AuthThrottle, self._row_key(key))
            return row.count if row and row.bucket == self._bucket() else 0

    def fail(self, key: str) -> None:
        from . import models as m
        bucket = self._bucket()
        with self.factory() as db:
            row = db.get(m.AuthThrottle, self._row_key(key), with_for_update=db.bind.dialect.name == "postgresql")
            if row is None:
                db.add(m.AuthThrottle(key=self._row_key(key), bucket=bucket, count=1))
            elif row.bucket != bucket:
                row.bucket, row.count = bucket, 1
            else:
                row.count += 1
            # Old windows are useless; trim them now and then so the table stays small.
            if bucket % 7 == 0:
                db.execute(delete(m.AuthThrottle).where(m.AuthThrottle.bucket < bucket - 1, m.AuthThrottle.key.like(f"{self.name}:%")))
            db.commit()

    def clear(self, key: str) -> None:
        from . import models as m
        with self.factory() as db:
            db.execute(delete(m.AuthThrottle).where(m.AuthThrottle.key == self._row_key(key)))
            db.commit()
