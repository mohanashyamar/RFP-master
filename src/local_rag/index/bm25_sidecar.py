"""Filesystem BM25 sidecar binding without Chroma VectorStoreManager."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

from local_rag import config
from local_rag.index.bm25_store import load_bm25_payload, search_bm25_payload
from local_rag.index.bm25_store_backend import resolve_bm25_store
from local_rag.index.types import SearchResult


class Bm25SidecarBinding:
    """Load and search BM25 corpus from the active project bm25 path."""

    def __init__(self) -> None:
        self._bm25_payload: dict[str, Any] | None = None
        self._lock = threading.RLock()

    def reload_payload(self, *, db_path: Path | None = None) -> None:
        target = db_path or config.active_bm25_path()
        store_backend = resolve_bm25_store()
        payload = store_backend.load_payload(target)
        if payload is None:
            payload = load_bm25_payload(target)
        with self._lock:
            self._bm25_payload = payload

    def is_ready(self) -> bool:
        with self._lock:
            payload = self._bm25_payload
            if not payload:
                return False
            ids = payload.get("ids") or []
            return bool(ids)

    def search_bm25(
        self,
        query: str,
        n_results: int,
        where: dict | None = None,
    ) -> list[SearchResult]:
        with self._lock:
            return search_bm25_payload(self._bm25_payload, query, n_results, where=where)


_sidecar_binding: Bm25SidecarBinding | None = None
_sidecar_lock = threading.RLock()


def get_bm25_sidecar() -> Bm25SidecarBinding:
    """Return process-wide BM25 sidecar binding (reload after index mutations)."""
    global _sidecar_binding
    with _sidecar_lock:
        if _sidecar_binding is None:
            binding = Bm25SidecarBinding()
            binding.reload_payload()
            _sidecar_binding = binding
        return _sidecar_binding


def reset_bm25_sidecar() -> None:
    """Drop cached sidecar binding (e.g. after snapshot eviction)."""
    global _sidecar_binding
    with _sidecar_lock:
        _sidecar_binding = None
