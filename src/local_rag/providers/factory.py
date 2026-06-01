"""Build DI providers from manifest + runtime config (model-server HTTP only)."""

from __future__ import annotations

import os
from typing import Any

from local_rag.contracts.reranker import Reranker
from local_rag.core.rag_config import RAGConfig
from local_rag.models.routing import resolve_embedding_server_url, resolve_reranker_server_url


def build_embedding_provider(cfg: RAGConfig):
    """HTTP embedding provider via model-server."""
    from local_rag.providers.embedding.http_inference import HttpEmbeddingProvider

    model_id = cfg.models.embedding_model
    base_url = resolve_embedding_server_url(model_id) or os.getenv("EMBEDDING_SERVER_URL", "").strip()
    if not base_url:
        raise RuntimeError(
            f"EMBEDDING_SERVER_URL is not configured. "
            f"A model-server container must be running for model '{model_id}'."
        )
    return HttpEmbeddingProvider(model_id)


def build_reranker(manifest: dict[str, Any] | None, cfg: RAGConfig) -> Reranker:
    """HTTP reranker via model-server (only supported path)."""
    _ = manifest
    from local_rag.providers.reranker.http_cross_encoder import HttpCrossEncoderReranker

    model_id = cfg.models.reranker_model
    base_url = resolve_reranker_server_url(model_id) or os.getenv("RERANKER_SERVER_URL", "").strip()
    if not base_url:
        raise RuntimeError(
            f"RERANKER_SERVER_URL is not configured. "
            f"A model-server container must be running for model '{model_id}'."
        )
    return HttpCrossEncoderReranker(model_id)
