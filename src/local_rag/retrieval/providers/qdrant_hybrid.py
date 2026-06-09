"""Qdrant native hybrid provider — delegates to dense + BM25 fusion at orchestrator level."""

from __future__ import annotations

from local_rag.index.types import SearchResult


class QdrantHybridProvider:
    name = "qdrant-hybrid"

    def __init__(self) -> None:
        from local_rag.retrieval.providers.qdrant_dense import QdrantDenseProvider

        self._dense = QdrantDenseProvider()

    def is_ready(self) -> bool:
        return self._dense.is_ready()

    def reload(self) -> None:
        return None

    def search(self, query: str, top_k: int, filters: dict | None = None) -> list[SearchResult]:
        return self._dense.search(query, top_k, filters)

    def align_chunk_ids(self, dense_hits: list[SearchResult], sparse_hits: list[SearchResult]) -> None:
        self._dense.align_chunk_ids(dense_hits, sparse_hits)
