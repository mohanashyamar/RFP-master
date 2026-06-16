"""Org-scoped model catalog operations (cloud inference credentials)."""

from __future__ import annotations

from local_rag.db.model_catalog_store import (
    delete_catalog_row,
    get_catalog_row_by_id,
    get_catalog_row_by_repo_id,
    get_org_catalog_row_by_repo_id,
    insert_catalog_row,
    list_active_models,
    update_catalog_api_key,
)
from local_rag.db.model_catalog_types import (
    CatalogRowInsert,
    ModelCatalogError,
    ModelCatalogRow,
    ModelClass,
    ModelStatus,
)

_CLOUD_PROVIDERS = frozenset({"jina_cloud", "cohere_cloud"})
_CONNECTABLE_CLASSES = frozenset(
    {ModelClass.OFFLINE_EMBEDDING, ModelClass.OFFLINE_RERANKING, ModelClass.ONLINE_LLM}
)


def _is_connectable_platform_row(row: ModelCatalogRow) -> bool:
    if row.org_id is not None or row.status != ModelStatus.ACTIVE:
        return False
    provider = (row.cloud_inference_provider or "").strip()
    if provider in _CLOUD_PROVIDERS:
        return True
    return row.model_class == ModelClass.ONLINE_LLM


def _require_connectable_platform_row(platform_model_id: str) -> ModelCatalogRow:
    row = get_catalog_row_by_id(platform_model_id)
    if row is None or row.org_id is not None:
        raise ModelCatalogError("Platform model not found.")
    if not _is_connectable_platform_row(row):
        raise ModelCatalogError(
            "Only cloud inference models (Jina/Cohere) or online LLMs can be connected per organization."
        )
    return row


def connect_org_cloud_model(
    org_id: str,
    *,
    platform_model_id: str,
    api_key_plain: str,
) -> ModelCatalogRow:
    oid = (org_id or "").strip()
    if not oid:
        raise ModelCatalogError("org_id is required.")
    key = (api_key_plain or "").strip()
    if not key:
        raise ModelCatalogError("api_key is required.")
    platform = _require_connectable_platform_row(platform_model_id)
    existing = get_org_catalog_row_by_repo_id(
        oid,
        platform.repo_id,
        model_class=platform.model_class,
    )
    if existing is not None:
        updated = update_catalog_api_key(existing.id, key)
        if updated is None:
            raise ModelCatalogError("Failed to update organization model credentials.")
        return updated
    return insert_catalog_row(
        CatalogRowInsert(
            org_id=oid,
            repo_id=platform.repo_id,
            display_name=platform.display_name,
            model_class=platform.model_class,
            status=ModelStatus.ACTIVE,
            local_dir=None,
            base_url=platform.base_url,
            api_key_plain=key,
            provider_tag=platform.provider_tag,
            embedding_dim=platform.embedding_dim,
            max_tokens=platform.max_tokens,
            query_style=platform.query_style,
            embedding_family=platform.embedding_family,
            tags=list(platform.tags),
            cloud_inference_provider=platform.cloud_inference_provider,
            cloud_model_id=platform.cloud_model_id,
            compatible_rerankers=list(platform.compatible_rerankers),
            endpoint=platform.endpoint,
            recommended_chunk_tokens=platform.recommended_chunk_tokens,
            recommended_overlap_tokens=platform.recommended_overlap_tokens,
            rerank_passage_tokens=platform.rerank_passage_tokens,
            min_recommended_ram_gb=platform.min_recommended_ram_gb,
            block_on_insufficient_hardware=platform.block_on_insufficient_hardware,
            tier=platform.tier,
            provider=platform.provider,
            role=platform.role,
            download_pct=100,
        ),
    )


def disconnect_org_cloud_model(org_id: str, org_model_id: str) -> bool:
    oid = (org_id or "").strip()
    row = get_catalog_row_by_id(org_model_id)
    if row is None or row.org_id != oid:
        return False
    return delete_catalog_row(org_model_id)


def org_has_cloud_credential(
    org_id: str,
    *,
    repo_id: str,
    model_class: ModelClass,
) -> bool:
    row = get_org_catalog_row_by_repo_id(
        org_id,
        repo_id,
        model_class=model_class,
        active_only=True,
    )
    return row is not None and bool((row.api_key_enc or "").strip())


def list_org_cloud_connections(org_id: str) -> list[ModelCatalogRow]:
    oid = (org_id or "").strip()
    if not oid:
        return []
    return list_active_models(org_id=oid, vendor_only=False)


def list_connectable_cloud_models() -> list[ModelCatalogRow]:
    rows = list_active_models(vendor_only=True)
    return [row for row in rows if _is_connectable_platform_row(row)]


def resolve_runtime_catalog_row(
    repo_id: str,
    *,
    model_class: ModelClass | None = None,
    org_id: str | None = None,
) -> ModelCatalogRow | None:
    return get_catalog_row_by_repo_id(
        repo_id,
        model_class=model_class,
        active_only=True,
        org_id=org_id,
    )
