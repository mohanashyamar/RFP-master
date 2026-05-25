"""Dependency-injection root for pipelines."""

from __future__ import annotations

import dataclasses
from typing import Any

from local_rag.contracts.formatter import ContextFormatter
from local_rag.contracts.llm import LLMClient
from local_rag.contracts.reranker import Reranker
from local_rag.core.rag_config import RAGConfig
from local_rag.index.backend import IndexBackend


@dataclasses.dataclass
class RAGContext:
    """Wired components for retrieval, ingest, and generation."""

    config: RAGConfig
    index_backend: IndexBackend
    reranker: Reranker
    llm: LLMClient
    manifest: dict[str, Any] | None = None
    formatter: ContextFormatter | None = None

    def copy_with(self, **overrides: Any) -> RAGContext:
        """Return a shallow copy with selected fields replaced (thread-safe overrides)."""
        updated: RAGContext = dataclasses.replace(self, **overrides)
        return updated

    @classmethod
    def for_snapshot(
        cls,
        snapshot: Any,
        manifest: dict[str, Any] | None = None,
    ) -> RAGContext:
        from local_rag.core.context_builder import RAGContextBuilder
        from local_rag.runtime_config.snapshot import RuntimeSnapshot

        if not isinstance(snapshot, RuntimeSnapshot):
            raise TypeError("snapshot must be RuntimeSnapshot")
        cfg = RAGContextBuilder.config_from_snapshot(snapshot)
        return RAGContextBuilder.from_config(cfg, manifest=manifest)
