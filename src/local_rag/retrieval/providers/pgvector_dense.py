"""pgvector dense retrieval provider."""

from __future__ import annotations

from local_rag.index.types import SearchResult
from local_rag.index.chroma_filters import index_filter_from_chroma_where


class PgVectorDenseProvider:
    name = "pgvector-dense"

    def __init__(self) -> None:
        from local_rag.index.dense.pgvector_store import PgVectorDenseStore

        self._store = PgVectorDenseStore.from_runtime_config()

    def is_ready(self) -> bool:
        return self._store.is_ready()

    def reload(self) -> None:
        return None

    def search(
        self,
        query: str,
        top_k: int,
        filters: dict | None = None,
    ) -> list[SearchResult]:
        return self._store.query_by_text(
            query,
            top_k,
            index_filter_from_chroma_where(filters),
        )

    def align_chunk_ids(self, dense_hits: list[SearchResult], sparse_hits: list[SearchResult]) -> None:
        from local_rag.index.fusion import align_sparse_chunk_ids_from_dense

        align_sparse_chunk_ids_from_dense(dense_hits, sparse_hits)
