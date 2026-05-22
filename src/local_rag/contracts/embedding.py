"""Embedding provider protocol."""

from __future__ import annotations

from typing import Protocol, runtime_checkable


@runtime_checkable
class EmbeddingProvider(Protocol):
    """Encode documents and queries for vector retrieval."""

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Return one embedding vector per document."""
        ...

    def embed_query(self, text: str) -> list[float]:
        """Return a single query embedding."""
        ...

    def dimension(self) -> int:
        """Vector dimension for this model."""
        ...

    def model_name(self) -> str:
        """Human- or hub-readable model identifier."""
        ...
