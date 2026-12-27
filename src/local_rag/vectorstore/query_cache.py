"""LRU hybrid search result cache keyed by model, query, filters, store identity, and KB epoch."""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from collections import OrderedDict
from dataclasses import replace

from local_rag.index.types import SearchResult
from local_rag.vectorstore.revision import read_effective_kb_epoch, read_kb_revision_marker

_DEFAULT_TTL_SECONDS = 300.0


def _clone_hits(hits: list[SearchResult]) -> list[SearchResult]:
    return [
        replace(hit, bboxes=[dict(box) for box in (hit.bboxes or [])])
        for hit in hits
    ]


def query_cache_enabled() -> bool:
    from local_rag.retrieval.adaptive_policy import parse_adaptive_mode_env, query_cache_active

    legacy = os.getenv("QUERY_CACHE_ENABLED")
    explicit_mode = os.getenv("QUERY_CACHE_MODE", "").strip() or None
    try:
        from local_rag.runtime_config.access import active_rag_config

        mode = parse_adaptive_mode_env(
            explicit_mode,
            legacy if not explicit_mode else None,
            default=active_rag_config().retrieval.query_cache_mode,
        )
        return query_cache_active(mode)
    except Exception:
        mode = parse_adaptive_mode_env(explicit_mode, legacy, default="auto")
        return query_cache_active(mode)


def _active_store_identity() -> str:
    """Identify the bound collection so cached hits cannot cross projects."""
    try:
        from local_rag.org.context import get_active_org_id
        from local_rag.runtime_config.access import active_rag_config
        from local_rag.vectorstore import bm25_index_loaded

        cfg = active_rag_config()
        backend = str(getattr(cfg, "vector_backend", "") or getattr(getattr(cfg, "index", None), "backend", "") or "")
        rrf_k = str(getattr(getattr(cfg, "retrieval", None), "rrf_k", ""))
        bm25_flag = "1" if bm25_index_loaded() else "0"
        return "|".join(
            [
                (get_active_org_id() or "").strip(),
                str(cfg.active_vector_db_path()),
                cfg.active_collection_name(),
                str(cfg.active_bm25_path()),
                cfg.active_tenant() or "",
                cfg.active_database() or "",
                backend,
                rrf_k,
                bm25_flag,
            ]
        )
    except Exception:
        return ""


def _cache_maxsize() -> int:
    raw = os.getenv("QUERY_CACHE_MAX_ENTRIES", "256").strip()
    try:
        return max(1, int(raw))
    except ValueError:
        return 256


def _cache_ttl_seconds() -> float:
    raw = os.getenv("QUERY_CACHE_TTL_SECONDS", str(int(_DEFAULT_TTL_SECONDS))).strip()
    try:
        return max(1.0, float(raw))
    except ValueError:
        return _DEFAULT_TTL_SECONDS


class HybridQueryCache:
    """Process-local LRU cache keyed per (model, store_identity+query digest, kb_epoch)."""

    def __init__(self, *, maxsize: int = 256, ttl_seconds: float | None = None) -> None:
        self._maxsize = maxsize
        self._ttl_seconds = ttl_seconds if ttl_seconds is not None else _cache_ttl_seconds()
        self._entries: OrderedDict[tuple[str, str, str], tuple[float, list[SearchResult]]] = OrderedDict()
        self._lock = threading.RLock()

    @staticmethod
    def make_key(
        *,
        embedding_model: str,
        query: str,
        top_k: int,
        where: dict | None,
        rrf_dense_weight: float | None = None,
        rrf_sparse_weight: float | None = None,
    ) -> tuple[str, str, str]:
        where_blob = json.dumps(where, sort_keys=True, default=str) if where else ""
        store_identity = _active_store_identity()
        if not store_identity:
            return ("__bypass__", "", "")
        digest = hashlib.sha256(
            (
                f"{query.strip()}|{where_blob}|{top_k}|"
                f"{rrf_dense_weight}|{rrf_sparse_weight}|{store_identity}"
            ).encode("utf-8"),
        ).hexdigest()
        epoch = read_effective_kb_epoch() if os.getenv("REDIS_URL", "").strip() else read_kb_revision_marker()
        return (embedding_model, digest, epoch)

    def get(self, key: tuple[str, str, str]) -> list[SearchResult] | None:
        if not key or key[0] == "__bypass__":
            return None
        now = time.monotonic()
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return None
            expires_at, hits = entry
            if now >= expires_at:
                self._entries.pop(key, None)
                return None
            self._entries.move_to_end(key)
            return _clone_hits(hits)

    def set(self, key: tuple[str, str, str], hits: list[SearchResult]) -> None:
        if not key or key[0] == "__bypass__":
            return
        expires_at = time.monotonic() + self._ttl_seconds
        with self._lock:
            self._entries[key] = (expires_at, _clone_hits(hits))
            self._entries.move_to_end(key)
            while len(self._entries) > self._maxsize:
                self._entries.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()


_CACHE: HybridQueryCache | None = None
_CACHE_LOCK = threading.Lock()


def get_hybrid_query_cache() -> HybridQueryCache:
    global _CACHE
    if _CACHE is not None:
        return _CACHE
    with _CACHE_LOCK:
        if _CACHE is None:
            _CACHE = HybridQueryCache(maxsize=_cache_maxsize())
        return _CACHE
