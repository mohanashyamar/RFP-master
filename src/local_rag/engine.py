"""
local_rag.engine
----------------
Public retrieval lifecycle API for product teams.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from local_rag import vectorstore
from local_rag.core.context import RAGContext
from local_rag.formatters import compile_xml_context
from local_rag.index.registry import reset_index_backend
from local_rag.logger import log
from local_rag.retrieval import RetrievalOutcome, execute_retrieval
from local_rag.runtime_config.state import get_active_manifest
from local_rag.settings import Settings, get_settings


@dataclass
class RetrievalEngine:
    """Loads indexes once and runs the shared retrieval pipeline."""

    _bootstrapped: bool = False
    _settings: Settings | None = None
    _ctx: RAGContext | None = field(default=None, repr=False)

    @classmethod
    def from_env(cls) -> RetrievalEngine:
        return cls.from_settings(get_settings())

    @classmethod
    def from_context(cls, ctx: RAGContext) -> RetrievalEngine:
        return cls(_ctx=ctx)

    @classmethod
    def from_settings(cls, settings: Settings) -> RetrievalEngine:
        from local_rag.core.context_builder import RAGContextBuilder
        from local_rag.runtime_config.snapshot import RuntimeSnapshot

        snap = RuntimeSnapshot.from_values({
            "VECTOR_DB_PATH": str(settings.vector_db_path),
            "COLLECTION_NAME": settings.collection_name,
            "EMBEDDING_MODEL": settings.embedding_model,
            "RERANKER_MODEL": settings.reranker_model,
        })
        cfg = RAGContextBuilder.config_from_snapshot(snap)
        return cls(_settings=settings, _ctx=RAGContextBuilder.from_config(cfg))

    @property
    def context(self) -> RAGContext:
        if self._ctx is not None:
            return self._ctx
        from local_rag.core.active_context import get_active_context
        return get_active_context()

    def bootstrap(self) -> bool:
        from local_rag.runtime_config.snapshot import RuntimeSnapshot, runtime_snapshot_context

        if self._settings is not None:
            snap = RuntimeSnapshot.from_values({
                "VECTOR_DB_PATH": str(self._settings.vector_db_path),
                "COLLECTION_NAME": self._settings.collection_name,
                "EMBEDDING_MODEL": self._settings.embedding_model,
                "RERANKER_MODEL": self._settings.reranker_model,
            })
            snap_ctx = runtime_snapshot_context(snap)
        else:
            from contextlib import nullcontext
            snap_ctx = nullcontext()
        with snap_ctx:
            ctx = self.context
            ok1 = ctx.index_backend.load()
            ok2 = ctx.reranker.preload()
            self._bootstrapped = bool(ok1 and ctx.index_backend.is_ready())
        if not self._bootstrapped:
            log.error("RetrievalEngine bootstrap failed index_backend=%s reranker=%s", ok1, ok2)
        elif not ok2:
            log.warning(
                "RetrievalEngine started without reranker preload; "
                "configure models in the catalog before retrieval"
            )
        return self._bootstrapped

    def is_ready(self) -> bool:
        if not self._bootstrapped:
            return False
        return self.context.index_backend.is_ready()

    def search(
        self,
        query: str,
        *,
        max_results: int = 10,
        filter_source: str | None = None,
        filter_doc_type: str | None = None,
    ) -> RetrievalOutcome:
        if not self.is_ready():
            raise RuntimeError("RetrievalEngine not bootstrapped. Call bootstrap() first.")
        where = None
        if filter_source or filter_doc_type:
            conditions: list[dict[str, Any]] = []
            if filter_source:
                conditions.append({"source": {"$eq": filter_source}})
            if filter_doc_type:
                conditions.append({"type": {"$eq": filter_doc_type.lower()}})
            where = {"$and": conditions} if len(conditions) > 1 else conditions[0]
        return execute_retrieval(
            query=query,
            max_results=max_results,
            where=where,
            ctx=self.context,
        )

    def format_context(self, results: list[Any], *, profile_id: str | None = None) -> str:
        return compile_xml_context(results, profile_id=profile_id)

    def status(self) -> vectorstore.KBStatus:
        return vectorstore.status()

    def shutdown(self, *, reset_global_backend: bool = True) -> None:
        self._bootstrapped = False
        if reset_global_backend:
            reset_index_backend()
