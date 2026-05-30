"""Build DI providers from manifest + runtime config."""

from __future__ import annotations

from typing import Any

from local_rag.contracts.reranker import Reranker
from local_rag.core.rag_config import RAGConfig
from local_rag.embeddings.registry import resolve_embedding_provider
from local_rag.plugins.registry import get_reranker_registry
from local_rag.providers.reranker.cross_encoder import CrossEncoderReranker
from local_rag.rerankers.registry import resolve_rerank_provider


def build_embedding_provider(
    manifest: dict[str, Any] | None,
    cfg: RAGConfig,
):
    """Local or HTTP embedding provider."""
    import os

    from local_rag.models.routing import resolve_embedding_server_url

    model_id = cfg.models.embedding_model
    if resolve_embedding_server_url(model_id) or os.getenv("EMBEDDING_SERVER_URL", "").strip():
        from local_rag.providers.embedding.http_inference import HttpEmbeddingProvider

        return HttpEmbeddingProvider(model_id)
    _ = resolve_embedding_provider(manifest or {})
    from local_rag.providers.embedding.sentence_transformers import SentenceTransformersEmbedding

    return SentenceTransformersEmbedding(model_id)


def build_reranker(manifest: dict[str, Any] | None, cfg: RAGConfig) -> Reranker:
    """Select local CrossEncoder or plugin reranker from manifest and config."""
    _ = cfg
    man = manifest or {}
    if resolve_rerank_provider(man) == "local":
        import os

        from local_rag.models.routing import resolve_reranker_server_url

        if resolve_reranker_server_url(cfg.models.reranker_model) or os.getenv("RERANKER_SERVER_URL", "").strip():
            from local_rag.providers.reranker.http_cross_encoder import HttpCrossEncoderReranker

            return HttpCrossEncoderReranker(cfg.models.reranker_model)
        return CrossEncoderReranker()
    from local_rag import config as _cfg

    rerank_backend = str(getattr(_cfg, "RERANK_PROVIDER", "local") or "local").lower()
    plugin_cls = get_reranker_registry().get(rerank_backend)
    if plugin_cls is not None:
        return plugin_cls()
    return CrossEncoderReranker()
