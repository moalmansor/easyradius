"""Slows down guessing. Waits grow, stay short, and end by themselves, so nobody is locked out for long."""

import threading
import time
from collections import OrderedDict
from datetime import timedelta


def wait_after(failures: int) -> timedelta:
    """Free tries first, then 1, 2, 4, 8 and at most 15 minutes."""
    return timedelta() if failures < 5 else timedelta(minutes=min(2 ** (failures - 5), 15))


class Limiter:
    """Counts events per key inside a moving window, in the memory of the one API process."""

    def __init__(self, limit: int, seconds: float, keys: int = 10_000) -> None:
        self.limit, self.seconds, self.keys = limit, seconds, keys
        self._seen: OrderedDict[str, list[float]] = OrderedDict()
        self._lock = threading.Lock()

    def blocked(self, key: str) -> bool:
        with self._lock:
            return len(self._recent(key)) >= self.limit

    def add(self, key: str) -> None:
        with self._lock:
            recent = self._recent(key)
            recent.append(time.monotonic())
            self._seen[key] = recent[-self.limit :]
            self._seen.move_to_end(key)
            while len(self._seen) > self.keys:
                self._seen.popitem(last=False)

    def clear(self, key: str) -> None:
        with self._lock:
            self._seen.pop(key, None)

    def _recent(self, key: str) -> list[float]:
        start = time.monotonic() - self.seconds
        return [t for t in self._seen.get(key, []) if t > start]


sign_in_by_address = Limiter(30, 900)
sign_in_unknown_email = Limiter(5, 900)
email_by_address = Limiter(10, 3600)
email_by_account = Limiter(3, 900)
tests_by_admin = Limiter(10, 600)
login_tests_by_admin = Limiter(30, 300)
