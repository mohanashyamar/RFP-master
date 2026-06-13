"""Resolve embedding/rerank inference backend (model_server vs cloud providers)."""

from __future__ import annotations

import os
from typing import TYPE_CHECKING, Any, Literal

from local_rag.logger import log

if TYPE_CHECKING:
    from local_rag.core.rag_config import RAGConfig
    from local_rag.db.model_catalog_types import ModelCatalogRow

InferenceBackend = Literal["model_server", "jina_cloud", "cohere_cloud"]

_MODEL_SERVER = "model_server"
_JINA_CLOUD = "jina_cloud"
_COHERE_CLOUD = "cohere_cloud"
_VALID_BACKENDS = frozenset({_MODEL_SERVER, _JINA_CLOUD, _COHERE_CLOUD})
KNOWN_CLOUD_BACKENDS = frozenset({_JINA_CLOUD, _COHERE_CLOUD})

JINA_EMBEDDINGS_URL = "https://api.jina.ai/v1/embeddings"
JINA_RERANK_URL = "https://api.jina.ai/v1/rerank"
COHERE_EMBED_URL = "https://api.cohere.com/v2/embed"
COHERE_RERANK_URL = "https://api.cohere.com/v2/rerank"


def normalize_inference_backend(value: str | None) -> InferenceBackend:
    raw = (value or "").strip().lower()
    if raw in (_COHERE_CLOUD, "cohere", "cohere-cloud"):
        return _COHERE_CLOUD
    if raw in (_JINA_CLOUD, "jina", "jina-cloud"):
        return _JINA_CLOUD
    if raw in (_MODEL_SERVER, "local", "cloud", "provider", ""):
        return _MODEL_SERVER
    if raw in _VALID_BACKENDS:
        if raw == _COHERE_CLOUD:
            return _COHERE_CLOUD
        if raw == _JINA_CLOUD:
            return _JINA_CLOUD
        return _MODEL_SERVER
    return _MODEL_SERVER


def _api_key_from_catalog_row(catalog_model_id: str | None) -> str:
    mid = (catalog_model_id or "").strip()
    if not mid:
        return ""
    try:
        from local_rag.db.model_catalog_store import decrypt_catalog_api_key, get_catalog_row_by_repo_id
        from local_rag.org.context import get_active_org_id

        oid = get_active_org_id()
        row = get_catalog_row_by_repo_id(mid, active_only=True, org_id=oid)
        if row is not None and row.api_key_enc:
            return decrypt_catalog_api_key(row).strip()
    except Exception as exc:
        log.debug("[provider] Catalog API key lookup failed model=%s: %s", mid, exc)
    return ""


def jina_api_key(*, catalog_model_id: str | None = None) -> str:
    key = _api_key_from_catalog_row(catalog_model_id)
    if key:
        return key
    key = os.getenv("JINA_API_KEY", "").strip()
    if key:
        return key
    try:
        from local_rag.runtime_config.access import active_rag_config

        return (active_rag_config().models.jina_api_key or "").strip()
    except Exception as exc:
        log.debug("[provider] Config lookup failed provider=jina: %s", exc)
        return ""


def cohere_api_key(*, catalog_model_id: str | None = None) -> str:
    key = _api_key_from_catalog_row(catalog_model_id)
    if key:
        return key
    key = os.getenv("COHERE_API_KEY", "").strip()
    if key:
        return key
    try:
        from local_rag.runtime_config.access import active_rag_config

        return (active_rag_config().models.cohere_api_key or "").strip()
    except Exception as exc:
        log.debug("[provider] Config lookup failed provider=cohere: %s", exc)
        return ""


def jina_cloud_configured(*, catalog_model_id: str | None = None) -> bool:
    return bool(jina_api_key(catalog_model_id=catalog_model_id))


def cohere_cloud_configured(*, catalog_model_id: str | None = None) -> bool:
    return bool(cohere_api_key(catalog_model_id=catalog_model_id))


def _manifest_embedding_provider(manifest: dict[str, Any] | None) -> str:
    if not manifest:
        return ""
    embedding = manifest.get("embedding") or {}
    if not isinstance(embedding, dict):
        return ""
    return str(embedding.get("provider", "") or "").strip()


def _runtime_provider_env(key: str) -> str:
    """Merged runtime value (manifest + bootstrap cache), not raw host ``os.environ``."""
    try:
        from local_rag.runtime_config.resolver import get_runtime_config

        return str(get_runtime_config().get(key, "") or "").strip()
    except Exception as exc:
        log.debug("[provider] Runtime config lookup failed key=%s: %s", key, exc)
        return ""


def resolve_embedding_backend(
    manifest: dict[str, Any] | None = None,
    *,
    catalog_row: ModelCatalogRow | None = None,
    env_override: str | None = None,
) -> InferenceBackend:
    if env_override:
        return normalize_inference_backend(env_override)
    from_manifest = _manifest_embedding_provider(manifest)
    if from_manifest:
        return normalize_inference_backend(from_manifest)
    if catalog_row is not None and catalog_row.cloud_inference_provider:
        return normalize_inference_backend(catalog_row.cloud_inference_provider)
    return _MODEL_SERVER


def resolve_reranker_backend(
    manifest: dict[str, Any] | None = None,
    *,
    catalog_row: ModelCatalogRow | None = None,
    env_override: str | None = None,
) -> InferenceBackend:
    if env_override:
        return normalize_inference_backend(env_override)
    rerank = (manifest or {}).get("retrieval") or {}
    if isinstance(rerank, dict):
        block = rerank.get("rerank") or {}
        if isinstance(block, dict):
            from_manifest = str(block.get("provider", "") or "").strip()
            if from_manifest:
                return normalize_inference_backend(from_manifest)
    if catalog_row is not None and catalog_row.cloud_inference_provider:
        return normalize_inference_backend(catalog_row.cloud_inference_provider)
    return _MODEL_SERVER


def jina_cloud_model_id(catalog_model_id: str) -> str:
    """Map catalog hub id to Jina Cloud API model name."""
    mid = (catalog_model_id or "").strip()
    if not mid:
        raise ValueError("embedding/rerank model id is required for Jina Cloud")
    from local_rag.compatibility.catalog import get_model_spec

    spec = get_model_spec(mid)
    if spec is not None and spec.cloud_model_id:
        return spec.cloud_model_id.strip()
    if mid.startswith("jinaai/"):
        return mid.split("/", 1)[1]
    return mid


def cohere_cloud_model_id(catalog_model_id: str) -> str:
    """Map catalog hub id to Cohere Cloud API model name."""
    mid = (catalog_model_id or "").strip()
    if not mid:
        raise ValueError("embedding/rerank model id is required for Cohere Cloud")
    from local_rag.compatibility.catalog import get_model_spec

    spec = get_model_spec(mid)
    if spec is not None and spec.cloud_model_id:
        return spec.cloud_model_id.strip()
    if mid.startswith("cohere/"):
        return mid.split("/", 1)[1]
    return mid
