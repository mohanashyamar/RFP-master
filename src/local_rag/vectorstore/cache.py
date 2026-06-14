"""LRU cache of VectorStoreManager instances keyed by runtime snapshot."""

from __future__ import annotations

import threading
import warnings
from collections import OrderedDict

from local_rag.logger import log
from local_rag.vectorstore.chroma_binding import VectorStoreManager
from local_rag.runtime_config.access import runtime_str

_DEFAULT_CACHE_MAX = 3
_MAX_CACHE_BOUND = 64
MANAGER_CACHE_MAX = _DEFAULT_CACHE_MAX
_MANAGER_CACHE_MAX = MANAGER_CACHE_MAX
_manager_cache: OrderedDict[str, VectorStoreManager] = OrderedDict()
_manager_cache_lock = threading.RLock()


def _resolved_manager_cache_max() -> int:
    raw = runtime_str("LOCAL_RAG_MANAGER_CACHE_MAX", str(_DEFAULT_CACHE_MAX)).strip()
    if not raw.isdigit():
        return _DEFAULT_CACHE_MAX
    value = int(raw)
    if value < 1:
        return 1
    return min(value, _MAX_CACHE_BOUND)


def snapshot_cache_key_from_snapshot(snap: object) -> str:
    """Cache key for a runtime snapshot (path | collection | embedding model)."""
    from local_rag.db.vector_db_catalog_resolve import resolve_active_vector_db_config

    get = getattr(snap, "get", None)
    if get is None:
        return ""
    catalog = resolve_active_vector_db_config()
    catalog_id = catalog.id if catalog is not None else ""
    return "|".join([
        get("CHROMA_TENANT", ""),
        get("CHROMA_DATABASE", ""),
        get("VECTOR_DB_PATH", ""),
        get("COLLECTION_NAME", ""),
        get("EMBEDDING_MODEL", ""),
        catalog_id,
    ])


def _snapshot_cache_key() -> str:
    from local_rag.runtime_config.snapshot import RuntimeSnapshot, get_scoped_request_snapshot
    from local_rag.runtime_config.state import get_request_manifest

    scoped = get_scoped_request_snapshot()
    if scoped is None and get_request_manifest() is not None:
        raise RuntimeError(
            "Request manifest scope is set without a runtime snapshot. "
            "Enter runtime_snapshot_context() together with request_manifest_context()."
        )
    snap = scoped or RuntimeSnapshot.current()
    key = snapshot_cache_key_from_snapshot(snap)
    if not key:
        raise RuntimeError("Runtime snapshot cache key is empty for VectorStoreManager lookup.")
    return key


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
    global _MANAGER_CACHE_MAX
    _MANAGER_CACHE_MAX = _resolved_manager_cache_max()
    with _manager_cache_lock:
        key = _snapshot_cache_key()
        cached = _manager_cache.get(key)
        if cached is not None:
            return cached
        while len(_manager_cache) >= _MANAGER_CACHE_MAX:
            evicted_key, evicted = _manager_cache.popitem(last=False)
            evicted.reset_binding()
            log.warning(
                "VectorStore manager cache evicted key=%s cache_size=%d max=%d",
                evicted_key,
                len(_manager_cache),
                _MANAGER_CACHE_MAX,
            )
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
