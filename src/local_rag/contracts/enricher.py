"""Chunk enricher protocol."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable

from local_rag.contracts.parser import Chunk


@dataclass
class EnrichContext:
    """Optional context passed to enrichers."""

    project_id: str = ""
    extra: dict[str, Any] | None = None


@runtime_checkable
class ChunkEnricher(Protocol):
    """Augment chunk text or metadata before indexing."""

    async def enrich(self, chunk: Chunk, context: EnrichContext) -> Chunk:
        ...
