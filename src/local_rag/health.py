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


def chroma_reachable() -> bool:
    import os

    host = os.getenv("CHROMA_HOST", "").strip()
    if not host:
        return True
    try:
        from local_rag.vectorstore.chroma_client import create_chroma_client

        client = create_chroma_client(path="")
        heartbeat = getattr(client, "heartbeat", None)
        if callable(heartbeat):
            heartbeat()
        return True
    except Exception:
        return False


def model_server_reachable() -> bool | None:
    import os

    import httpx

    from local_rag import config
    from local_rag.models.routing import resolve_embedding_server_url, resolve_reranker_server_url

    embed_url = resolve_embedding_server_url(config.EMBEDDING_MODEL) or os.getenv(
        "EMBEDDING_SERVER_URL", ""
    ).strip()
    rerank_url = resolve_reranker_server_url(config.RERANKER_MODEL) or os.getenv(
        "RERANKER_SERVER_URL", ""
    ).strip()
    if not embed_url and not rerank_url:
        return None
    for base in {embed_url, rerank_url}:
        if not base:
            continue
        try:
            with httpx.Client(timeout=5.0) as client:
                response = client.get(f"{base.rstrip('/')}/health")
                if response.status_code >= 400:
                    return False
        except Exception:
            return False
    return True


def disk_usage_for_path(path) -> dict[str, float]:
    import shutil
    from pathlib import Path

    target = Path(path)
    if not target.exists():
        target = target.parent if target.parent.exists() else Path.cwd()
    usage = shutil.disk_usage(target)
    used_pct = (usage.used / usage.total * 100.0) if usage.total else 0.0
    return {
        "path": str(target),
        "total_gb": round(usage.total / (1024 ** 3), 2),
        "free_gb": round(usage.free / (1024 ** 3), 2),
        "used_pct": round(used_pct, 2),
    }
