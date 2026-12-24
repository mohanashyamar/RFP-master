"""Build DI providers from manifest + runtime catalog."""

from __future__ import annotations

import os
from typing import Any

from local_rag.contracts.reranker import Reranker
from local_rag.core.rag_config import RAGConfig
from local_rag.db.model_catalog_resolve import (
    catalog_row_for_repo,
    resolve_embedding_repo_id,
    resolve_reranker_repo_id,
)
from local_rag.logger import log
from local_rag.models.routing import resolve_embedding_server_url, resolve_reranker_server_url
from local_rag.providers.inference_backend import (
    cohere_cloud_configured,
    jina_cloud_configured,
    resolve_embedding_backend,
    resolve_reranker_backend,
)

_CLOUD_CONNECT_HINT = (
    "Connect the model under Platform → Organization defaults → Cloud inference models."
)


def _active_manifest_dict(manifest: dict[str, Any] | None) -> dict[str, Any] | None:
    if manifest is not None:
        return manifest
    from local_rag.runtime_config.state import get_active_manifest

    active = get_active_manifest()
    if active is None:
        return None
    if hasattr(active, "to_dict"):
        return active.to_dict()
    if isinstance(active, dict):
        return active
    return None


def _model_server_payload_id(repo_id: str, _row) -> str:
    # The model server resolves hub ids to catalog directories. Sending a
    # catalog path fails the whole embed call when that directory is absent.
    return repo_id


def build_embedding_provider_for_model(
    model_id: str,
    *,
    cfg: RAGConfig | None = None,
    manifest: dict[str, Any] | None = None,
):
    """Build embedding provider for a catalog model id."""
    man = _active_manifest_dict(manifest)
    try:
        repo_id = resolve_embedding_repo_id(model_id=model_id, cfg=cfg, manifest=man)
    except Exception as exc:
        log.error("[provider] Embedding model resolution failed: %s", exc)
        raise RuntimeError("Embedding model is not configured.") from exc
    row = catalog_row_for_repo(repo_id)
    backend = resolve_embedding_backend(man, catalog_row=row)
    if backend == "jina_cloud":
        if not jina_cloud_configured(catalog_model_id=repo_id):
            log.error("[provider] Config missing for provider=jina_cloud: org catalog credential not set")
            raise RuntimeError(
                f"Jina Cloud API key is not connected for model '{repo_id}'. {_CLOUD_CONNECT_HINT}"
            )
        from local_rag.providers.embedding.jina_cloud import JinaCloudEmbeddingProvider

        return JinaCloudEmbeddingProvider(repo_id)
    if backend == "cohere_cloud":
        if not cohere_cloud_configured(catalog_model_id=repo_id):
            log.error("[provider] Config missing for provider=cohere_cloud: org catalog credential not set")
            raise RuntimeError(
                f"Cohere Cloud API key is not connected for model '{repo_id}'. {_CLOUD_CONNECT_HINT}"
            )
        from local_rag.providers.embedding.cohere_cloud import CohereCloudEmbeddingProvider

        return CohereCloudEmbeddingProvider(repo_id)
    from local_rag.providers.embedding.http_inference import HttpEmbeddingProvider

    base_url = resolve_embedding_server_url(repo_id) or os.getenv("EMBEDDING_SERVER_URL", "").strip()
    if not base_url:
        log.error("[provider] Config missing for provider=model_server: EMBEDDING_SERVER_URL not set")
        raise RuntimeError(
            f"EMBEDDING_SERVER_URL is not configured. "
            f"A model-server container must be running for model '{repo_id}'."
        )
    return HttpEmbeddingProvider(
        repo_id,
        model_path=_model_server_payload_id(repo_id, row),
    )


def build_embedding_provider(
    cfg: RAGConfig,
    manifest: dict[str, Any] | None = None,
):
    """Embedding provider via model-server or cloud BYOK."""
    return build_embedding_provider_for_model(
        cfg.models.embedding_model,
        cfg=cfg,
        manifest=manifest,
    )


def build_reranker(manifest: dict[str, Any] | None, cfg: RAGConfig) -> Reranker:
    """Reranker via model-server or cloud BYOK."""
    man = _active_manifest_dict(manifest)
    try:
        repo_id = resolve_reranker_repo_id(cfg=cfg, manifest=man)
    except Exception as exc:
        log.error("[provider] Reranker model resolution failed: %s", exc)
        raise RuntimeError("Reranker model is not configured.") from exc
    row = catalog_row_for_repo(repo_id)
    backend = resolve_reranker_backend(man, catalog_row=row)
    if backend == "jina_cloud":
        if not jina_cloud_configured(catalog_model_id=repo_id):
            log.error("[provider] Config missing for provider=jina_cloud reranker: org catalog credential not set")
            raise RuntimeError(
                f"Jina Cloud API key is not connected for model '{repo_id}'. {_CLOUD_CONNECT_HINT}"
            )
        from local_rag.providers.reranker.jina_cloud import JinaCloudReranker

        return JinaCloudReranker(repo_id)
    if backend == "cohere_cloud":
        if not cohere_cloud_configured(catalog_model_id=repo_id):
            log.error("[provider] Config missing for provider=cohere_cloud reranker: org catalog credential not set")
            raise RuntimeError(
                f"Cohere Cloud API key is not connected for model '{repo_id}'. {_CLOUD_CONNECT_HINT}"
            )
        from local_rag.providers.reranker.cohere_cloud import CohereCloudReranker

        return CohereCloudReranker(repo_id)
    from local_rag.providers.reranker.http_cross_encoder import HttpCrossEncoderReranker

    base_url = resolve_reranker_server_url(repo_id) or os.getenv("RERANKER_SERVER_URL", "").strip()
    if not base_url:
        log.error("[provider] Config missing for provider=model_server reranker: RERANKER_SERVER_URL not set")
        raise RuntimeError(
            f"RERANKER_SERVER_URL is not configured. "
            f"A model-server container must be running for model '{repo_id}'."
        )
    return HttpCrossEncoderReranker(
        repo_id,
        model_path=_model_server_payload_id(repo_id, row),
    )
