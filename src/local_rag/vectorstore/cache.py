"""LRU cache of VectorStoreManager instances keyed by runtime snapshot."""

from __future__ import annotations

import threading
import warnings
from collections import OrderedDict

from local_rag.vectorstore.chroma_binding import VectorStoreManager

import os

_DEFAULT_CACHE_MAX = 3
_env_max = os.environ.get("LOCAL_RAG_MANAGER_CACHE_MAX", "").strip()
MANAGER_CACHE_MAX = int(_env_max) if _env_max.isdigit() and int(_env_max) > 0 else _DEFAULT_CACHE_MAX
_MANAGER_CACHE_MAX = MANAGER_CACHE_MAX
_manager_cache: OrderedDict[str, VectorStoreManager] = OrderedDict()
_manager_cache_lock = threading.RLock()


def snapshot_cache_key_from_snapshot(snap: object) -> str:
    """Cache key for a runtime snapshot (path | collection | embedding model)."""
    get = getattr(snap, "get", None)
    if get is None:
        return ""
    return "|".join([
        get("VECTOR_DB_PATH", ""),
        get("COLLECTION_NAME", ""),
        get("EMBEDDING_MODEL", ""),
    ])


def _snapshot_cache_key() -> str:
    from local_rag.runtime_config.snapshot import RuntimeSnapshot

    return snapshot_cache_key_from_snapshot(RuntimeSnapshot.current())


def evict_snapshot_key(snap: object) -> bool:
    """Remove a cached VectorStoreManager for the given snapshot, if present."""
    key = snapshot_cache_key_from_snapshot(snap)
    if not key:
        return False
    with _manager_cache_lock:
        manager = _manager_cache.pop(key, None)
    if manager is not None:
        manager.reset_binding()
        return True
    return False


def manager_cache_key_count() -> int:
    with _manager_cache_lock:
        return len(_manager_cache)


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
