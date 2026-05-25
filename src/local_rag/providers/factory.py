"""Build DI providers from manifest + runtime config."""

from __future__ import annotations

from typing import Any

from local_rag import config
from local_rag.contracts.reranker import Reranker
from local_rag.core.rag_config import RAGConfig
from local_rag.embeddings.registry import resolve_embedding_provider
from local_rag.providers.embedding.sentence_transformers import SentenceTransformersEmbedding
from local_rag.providers.reranker.cloud_gemini import CloudGeminiReranker
from local_rag.providers.reranker.cloud_jina import CloudJinaReranker
from local_rag.providers.reranker.cloud_tir import CloudTIRReranker
from local_rag.plugins.registry import get_reranker_registry
from local_rag.providers.reranker.cross_encoder import CrossEncoderReranker
from local_rag.rerankers.registry import resolve_rerank_provider


def build_embedding_provider(
    manifest: dict[str, Any] | None,
    cfg: RAGConfig,
) -> SentenceTransformersEmbedding:
    """Local embedding provider (cloud embed wiring uses config module paths)."""
    _ = resolve_embedding_provider(manifest or {})
    return SentenceTransformersEmbedding(cfg.models.embedding_model)


def build_reranker(manifest: dict[str, Any] | None, cfg: RAGConfig) -> Reranker:
    """Select local CrossEncoder or cloud reranker from manifest and config."""
    _ = cfg
    man = manifest or {}
    if resolve_rerank_provider(man) == "local":
        return CrossEncoderReranker()
    rerank_backend = str(getattr(config, "RERANK_PROVIDER", "local") or "local").lower()
    plugin_cls = get_reranker_registry().get(rerank_backend)
    if plugin_cls is not None:
        return plugin_cls()
    if rerank_backend == "gemini":
        return CloudGeminiReranker()
    if rerank_backend == "jina":
        return CloudJinaReranker()
    return CloudTIRReranker()
