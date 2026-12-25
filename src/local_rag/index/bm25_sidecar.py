"""Filesystem BM25 sidecar binding without Chroma VectorStoreManager."""

from __future__ import annotations

import threading
from collections import OrderedDict
from pathlib import Path
from typing import Any

from local_rag import config
from local_rag.index.bm25_store import _bm25_paths, load_bm25_payload, search_bm25_payload
from local_rag.index.bm25_store_backend import resolve_bm25_store
from local_rag.index.types import SearchResult

_MAX_SIDECAR_BINDINGS = 64

Bm25Fingerprint = tuple[str, int | None, int | None, int | None, int | None]


def _stat_file(path: Path) -> tuple[int | None, int | None]:
    try:
        st = path.stat()
        return int(st.st_mtime_ns), int(st.st_size)
    except OSError:
        return None, None


def _bm25_fingerprint(target: Path, store_backend: Any | None = None) -> Bm25Fingerprint:
    backend = store_backend if store_backend is not None else resolve_bm25_store()
    try:
        epoch = str(backend.read_epoch(target) or "").strip()
    except Exception:
        epoch = ""
    json_path, pkl_path = _bm25_paths(target)
    json_mtime, json_size = _stat_file(json_path)
    pkl_mtime, pkl_size = _stat_file(pkl_path)
    return (epoch, json_mtime, json_size, pkl_mtime, pkl_size)


class Bm25SidecarBinding:
    """Load and search BM25 corpus from a specific project bm25 path."""

    def __init__(self, *, db_path: Path | None = None) -> None:
        self._db_path = db_path
        self._bm25_payload: dict[str, Any] | None = None
        self._fingerprint: Bm25Fingerprint | None = None
        self._lock = threading.RLock()

    def reload_payload(self, *, db_path: Path | None = None) -> None:
        target = db_path or self._db_path or config.active_bm25_path()
        self._db_path = target
        store_backend = resolve_bm25_store()
        fp = _bm25_fingerprint(target, store_backend)
        payload = store_backend.load_payload(target)
        if payload is None:
            payload = load_bm25_payload(target)
        with self._lock:
            self._bm25_payload = payload
            self._fingerprint = fp

    def is_stale(self) -> bool:
        with self._lock:
            if self._fingerprint is None:
                if self._bm25_payload is not None:
                    return False
                return self._db_path is not None
            recorded = self._fingerprint
        target = self._db_path or config.active_bm25_path()
        current = _bm25_fingerprint(target)
        return current != recorded

    def refresh_if_stale(self) -> bool:
        if not self.is_stale():
            return False
        self.reload_payload()
        return True

    def is_ready(self) -> bool:
        self.refresh_if_stale()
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
        self.refresh_if_stale()
        with self._lock:
            return search_bm25_payload(self._bm25_payload, query, n_results, where=where)


_sidecar_bindings: OrderedDict[str, Bm25SidecarBinding] = OrderedDict()
_sidecar_lock = threading.RLock()


def _sidecar_key(target: Path) -> str:
    try:
        return str(target.resolve())
    except OSError:
        return str(target)


def get_bm25_sidecar(*, db_path: Path | None = None) -> Bm25SidecarBinding:
    """Return BM25 sidecar binding scoped to the active (or explicit) bm25 path."""
    target = db_path or config.active_bm25_path()
    key = _sidecar_key(target)
    created = False
    with _sidecar_lock:
        binding = _sidecar_bindings.get(key)
        if binding is not None:
            _sidecar_bindings.move_to_end(key)
        else:
            binding = Bm25SidecarBinding(db_path=target)
            _sidecar_bindings[key] = binding
            created = True
            while len(_sidecar_bindings) > _MAX_SIDECAR_BINDINGS:
                _sidecar_bindings.popitem(last=False)
    if created:
        binding.reload_payload(db_path=target)
    else:
        binding.refresh_if_stale()
    return binding


def reset_bm25_sidecar(*, db_path: Path | None = None) -> None:
    """Drop cached sidecar binding(s) (all when db_path is None)."""
    with _sidecar_lock:
        if db_path is None:
            _sidecar_bindings.clear()
        else:
            _sidecar_bindings.pop(_sidecar_key(db_path), None)
