"""Shared types for the global model catalog."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any, Sequence


class ModelClass(StrEnum):
    OFFLINE_EMBEDDING = "offline_embedding"
    OFFLINE_RERANKING = "offline_reranking"
    OFFLINE_LLM = "offline_llm"
    ONLINE_LLM = "online_llm"


class ModelStatus(StrEnum):
    PENDING = "pending"
    DOWNLOADING = "downloading"
    ACTIVE = "active"
    FAILED = "failed"
    DEACTIVATED = "deactivated"


@dataclass(frozen=True)
class ModelCatalogRow:
    id: str
    org_id: str | None
    repo_id: str
    display_name: str
    model_class: ModelClass
    status: ModelStatus
    download_pct: int
    error_message: str | None
    local_dir: str | None
    base_url: str | None
    api_key_enc: str | None
    provider_tag: str | None
    embedding_dim: int | None
    max_tokens: int | None
    query_style: str | None
    embedding_family: str | None
    tags: tuple[str, ...]
    hf_downloads: int | None
    hf_likes: int | None
    cloud_inference_provider: str | None
    cloud_model_id: str | None
    compatible_rerankers: tuple[str, ...]
    endpoint: str | None
    recommended_chunk_tokens: int | None
    recommended_overlap_tokens: int | None
    rerank_passage_tokens: int | None
    min_recommended_ram_gb: float | None
    block_on_insufficient_hardware: bool
    tier: str
    provider: str
    role: str
    created_at: datetime | None
    activated_at: datetime | None
    updated_at: datetime | None


class ModelCatalogError(RuntimeError):
    """Base error for catalog store operations."""


class ModelNotFoundError(ModelCatalogError):
    """Raised when a catalog row is missing."""


class ModelNotReadyError(ModelCatalogError):
    """Raised when no active model is available for runtime use."""


@dataclass
class CatalogRowInsert:
    repo_id: str
    display_name: str
    model_class: ModelClass
    status: ModelStatus = ModelStatus.PENDING
    org_id: str | None = None
    local_dir: str | None = None
    base_url: str | None = None
    api_key_plain: str | None = None
    provider_tag: str | None = None
    embedding_dim: int | None = None
    max_tokens: int | None = None
    query_style: str | None = "plain"
    embedding_family: str | None = None
    tags: Sequence[str] | None = None
    cloud_inference_provider: str | None = None
    cloud_model_id: str | None = None
    compatible_rerankers: Sequence[str] | None = None
    endpoint: str | None = None
    recommended_chunk_tokens: int | None = None
    recommended_overlap_tokens: int | None = None
    rerank_passage_tokens: int | None = None
    min_recommended_ram_gb: float | None = None
    block_on_insufficient_hardware: bool = False
    tier: str = "curated"
    provider: str = "local"
    role: str = "embedding"
    download_pct: int = 0


@dataclass
class CatalogProvisionRequest:
    repo_id: str
    model_class: ModelClass
    display_name: str | None = None
    embedding_dim: int | None = None
    max_tokens: int | None = None
    query_style: str | None = None
    embedding_family: str | None = None
    tags: list[str] | None = None
    base_url: str | None = None
    api_key: str | None = None
    provider_tag: str | None = None
    cloud_inference_provider: str | None = None
    cloud_model_id: str | None = None
    endpoint: str | None = None


def row_to_model_spec_dict(row: ModelCatalogRow) -> dict[str, Any]:
    """Map a catalog row to the shape expected by ``ModelSpec.from_dict``."""
    return {
        "id": row.repo_id,
        "tier": row.tier,
        "provider": row.provider,
        "role": row.role,
        "embedding_family": row.embedding_family,
        "query_style": row.query_style,
        "server": None,
        "endpoint": row.endpoint,
        "dimensions": row.embedding_dim,
        "max_input_tokens": row.max_tokens,
        "recommended_chunk_tokens": row.recommended_chunk_tokens,
        "recommended_overlap_tokens": row.recommended_overlap_tokens,
        "rerank_passage_tokens": row.rerank_passage_tokens,
        "compatible_rerankers": list(row.compatible_rerankers),
        "cloud_model_id": row.cloud_model_id,
        "cloud_inference_provider": row.cloud_inference_provider,
        "min_recommended_ram_gb": row.min_recommended_ram_gb,
        "block_on_insufficient_hardware": row.block_on_insufficient_hardware,
    }
