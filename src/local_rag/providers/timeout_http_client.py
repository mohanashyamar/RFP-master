"""Timeout-aware pooled HTTP client for model-server providers."""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any


class TimeoutPooledHttpClient:
    """Reuse one HTTP client and recreate it when the timeout changes."""

    def __init__(self, client_factory: Callable[[float], Any]) -> None:
        self._factory = client_factory
        self._lock = threading.Lock()
        self._client: Any | None = None
        self._timeout: float | None = None

    def get(self, timeout: float) -> Any:
        with self._lock:
            if self._client is None or self._timeout != timeout:
                self._close_unlocked()
                self._client = self._factory(timeout)
                self._timeout = timeout
            return self._client

    def close(self) -> None:
        with self._lock:
            self._close_unlocked()

    def _close_unlocked(self) -> None:
        if self._client is None:
            return
        close_fn = getattr(self._client, "close", None)
        if callable(close_fn):
            try:
                close_fn()
            except Exception:
                pass
        self._client = None
        self._timeout = None
