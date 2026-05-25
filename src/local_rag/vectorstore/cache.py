"""LRU cache of VectorStoreManager instances keyed by runtime snapshot."""

from __future__ import annotations

import threading
import warnings
from collections import OrderedDict

from local_rag.vectorstore.chroma_binding import VectorStoreManager

_MANAGER_CACHE_MAX = 3
_manager_cache: OrderedDict[str, VectorStoreManager] = OrderedDict()
_manager_cache_lock = threading.RLock()


def _snapshot_cache_key() -> str:
    from local_rag.runtime_config.snapshot import RuntimeSnapshot

    snap = RuntimeSnapshot.current()
    return "|".join([
        snap.get("VECTOR_DB_PATH", ""),
        snap.get("COLLECTION_NAME", ""),
        snap.get("EMBEDDING_MODEL", ""),
    ])


def get_db() -> VectorStoreManager:
    """Return a VectorStoreManager bound to the current runtime snapshot."""
    with _manager_cache_lock:
        key = _snapshot_cache_key()
        cached = _manager_cache.get(key)
        if cached is not None:
            return cached
        while len(_manager_cache) >= _MANAGER_CACHE_MAX:
            _, evicted = _manager_cache.popitem(last=False)
            evicted.reset_binding()
        manager = VectorStoreManager()
        _manager_cache[key] = manager
        return manager


class _DeprecatedDbProxy:
    """Legacy ``vectorstore.db`` access — prefer ``get_db()`` or ``index.operations``."""

    def __getattr__(self, name: str):
        warnings.warn(
            "Accessing vectorstore.db is deprecated. Use get_db(), RAGApp.context, or "
            "local_rag.index.operations instead.",
            DeprecationWarning,
            stacklevel=2,
        )
        return getattr(get_db(), name)


db = _DeprecatedDbProxy()
