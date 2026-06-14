"""BM25 sparse retrieval provider with revision-aware reload."""

from __future__ import annotations

import os

from local_rag import config
from local_rag.index.bm25_store import load_bm25_payload
from local_rag.index.bm25_store_backend import resolve_bm25_store
from local_rag.index.fusion import align_sparse_chunk_ids_from_dense
from local_rag.index.types import SearchResult
from local_rag.logger import log


def bm25_max_chunks() -> int:
    raw = os.getenv("BM25_MAX_CHUNKS", "500000").strip()
    try:
        return max(0, int(raw))
    except ValueError:
        return 500_000


class BM25SparseProvider:
    """Keyword sparse search via in-memory BM25 sidecar."""

    name = "bm25-sparse"

    def __init__(self, store) -> None:
        self._store = store
        self._skipped_large_corpus = False

    @property
    def skipped_large_corpus(self) -> bool:
        return self._skipped_large_corpus

    def is_ready(self) -> bool:
        if self._skipped_large_corpus:
            return False
        payload = getattr(self._store, "_bm25_payload", None)
        if not payload:
            return False
        ids = payload.get("ids") or []
        if not ids:
            return False
        cap = bm25_max_chunks()
        if cap > 0 and len(ids) > cap:
            self._skipped_large_corpus = True
            log.warning(
                "[retrieval] BM25 sparse search disabled — corpus %d exceeds cap %d",
                len(ids),
                cap,
            )
            return False
        return True

    def reload(self) -> None:
        self._skipped_large_corpus = False
        reload_payload = getattr(self._store, "reload_payload", None)
        if callable(reload_payload):
            reload_payload()
            return
        store_backend = resolve_bm25_store()
        bm25_dir = config.active_bm25_path()
        payload = store_backend.load_payload(bm25_dir)
        if payload is None:
            payload = load_bm25_payload(bm25_dir)
        self._store._bm25_payload = payload

    def search(
        self,
        query: str,
        top_k: int,
        filters: dict | None = None,
    ) -> list[SearchResult]:
        if not self.is_ready():
            return []
        return self._store.search_bm25(query=query, n_results=top_k, where=filters)

    def align_chunk_ids(
        self,
        dense_hits: list[SearchResult],
        sparse_hits: list[SearchResult],
    ) -> None:
        payload = getattr(self._store, "_bm25_payload", None)
        if not payload or not payload.get("ids"):
            align_sparse_chunk_ids_from_dense(dense_hits, sparse_hits)
