"""Dense vector store protocol for ingest and retrieval."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from local_rag.index.filters import IndexFilter
from local_rag.index.types import SearchResult


@runtime_checkable
class DenseVectorStore(Protocol):
    """Backend-neutral dense index: upsert, query, delete."""

    def is_ready(self) -> bool:
        ...

    def count(self, *, org_id: str | None = None) -> int:
        ...

    def get_chunks_for_source(
        self,
        source: str,
        *,
        org_id: str | None = None,
    ) -> tuple[list[str], list[dict]]:
        ...

    def upsert_batch(
        self,
        ids: list[str],
        documents: list[str],
        metadatas: list[dict],
    ) -> None:
        ...

    def delete_by_ids(self, ids: list[str], *, org_id: str | None = None) -> None:
        ...

    def delete_by_source(self, source: str, *, org_id: str | None = None) -> int:
        ...

    def query_by_text(
        self,
        query: str,
        top_k: int,
        filters: IndexFilter = None,
        *,
        org_id: str | None = None,
    ) -> list[SearchResult]:
        ...
