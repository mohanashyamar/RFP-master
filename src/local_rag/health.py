"""Unified system health probe for API, MCP, and RAGApp."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from local_rag.core.context import RAGContext


@dataclass(frozen=True)
class SystemHealth:
    started: bool
    vector_store: bool
    reranker: bool
    llm: bool
    models: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "started": self.started,
            "vector_store": self.vector_store,
            "reranker": self.reranker,
            "llm": self.llm,
            "models": dict(self.models),
        }


def probe_health(ctx: RAGContext | None = None, *, use_active_context: bool = True) -> SystemHealth:
    """Probe vector store, reranker, LLM, and local model readiness from context."""
    from local_rag.core.active_context import get_active_context
    from local_rag.generation.config import generation_from_manifest
    from local_rag.models.startup import local_model_status

    if ctx is None and use_active_context:
        try:
            ctx = get_active_context()
        except RuntimeError:
            ctx = None
    if ctx is None:
        return SystemHealth(
            started=False,
            vector_store=False,
            reranker=False,
            llm=False,
            models={},
        )
    started = True
    cfg = ctx.config
    model_status = local_model_status(
        cfg.models.embedding_model,
        cfg.models.reranker_model,
    )
    gen_cfg = generation_from_manifest(ctx.manifest)
    llm_ready = (
        not gen_cfg.enabled
        or bool(cfg.models.llm_provider.strip() and cfg.models.llm_model.strip())
    )
    return SystemHealth(
        started=started,
        vector_store=ctx.index_backend.is_ready(),
        reranker=ctx.reranker.is_ready(),
        llm=llm_ready,
        models=model_status,
    )
