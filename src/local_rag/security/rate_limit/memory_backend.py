"""In-process emergency rate limit backend."""

from __future__ import annotations

import threading
import time
from collections import defaultdict


class MemoryRateLimitBackend:
    def __init__(self) -> None:
        self._counts: dict[str, int] = defaultdict(int)
        self._lock = threading.Lock()

    def increment(self, bucket_key: str, window_minute: int) -> int:
        key = f"{bucket_key}:{window_minute}"
        with self._lock:
            self._counts[key] += 1
            self._prune_locked(window_minute)
            return self._counts[key]

    def _prune_locked(self, current_window: int) -> None:
        stale = [key for key in self._counts if not key.endswith(f":{current_window}")]
        for key in stale:
            del self._counts[key]

    @staticmethod
    def current_window_minute() -> int:
        return int(time.time() // 60)
