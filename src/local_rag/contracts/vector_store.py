"""Dense vector store protocol."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from local_rag.index.types import SearchResult


@runtime_checkable
class VectorStore(Protocol):
    """Persist and query dense embeddings."""

    def add(
        self,
        ids: list[str],
        embeddings: list[list[float]],
        documents: list[str],
        metadatas: list[dict],
    ) -> None:
        ...

    def query(
        self,
        embedding: list[float],
        top_n: int,
        where: dict | None = None,
    ) -> list[SearchResult]:
        ...

    def delete(self, source_paths: list[str]) -> int:
        ...

    def clear(self) -> None:
        ...

    def count(self) -> int:
        ...

    def is_ready(self) -> bool:
        ...
