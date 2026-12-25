"""Shared pooled HTTP client lifecycle for cloud embedding providers."""

from __future__ import annotations

import threading

import httpx


class PooledHttpEmbeddingMixin:
    """Reuse one httpx.Client per provider instance."""

    _client_lock: threading.Lock
    _client: httpx.Client | None

    def _init_pooled_http(self) -> None:
        self._client_lock = threading.Lock()
        self._client = None

    def _get_client(self) -> httpx.Client:
        with self._client_lock:
            if self._client is None:
                self._client = httpx.Client(timeout=120.0)
            return self._client

    def close(self) -> None:
        with self._client_lock:
            if self._client is not None:
                close_fn = getattr(self._client, "close", None)
                if callable(close_fn):
                    try:
                        close_fn()
                    except Exception:
                        pass
                self._client = None

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass
