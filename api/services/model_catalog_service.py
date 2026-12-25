"""Business logic for the global model catalog API."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import httpx

from local_rag.db.model_catalog_paths import compute_local_dir, models_root
from local_rag.db.model_catalog_store import (
    delete_catalog_row,
    get_catalog_row_by_id,
    insert_catalog_row,
    list_active_models,
    list_catalog_rows,
    list_status_snapshots,
    repo_id_registered,
    set_catalog_status,
)
from local_rag.db.model_catalog_org import (
    connect_org_cloud_model,
    disconnect_org_cloud_model,
    list_connectable_cloud_models,
    list_org_cloud_connections,
    org_has_cloud_credential,
)
from local_rag.db.model_catalog_types import (
    CatalogProvisionRequest,
    CatalogRowInsert,
    ModelCatalogError,
    ModelCatalogRow,
    ModelClass,
    ModelStatus,
)
from local_rag.logger import log

HF_HUB_MODELS_URL = "https://huggingface.co/api/models"
HF_SEARCH_TIMEOUT = 15.0


def _invalidate_catalog_caches() -> None:
    from local_rag.compatibility import clear_compatibility_caches

    clear_compatibility_caches()


def configure_hf_cache_env() -> None:
    root = models_root()
    os.environ.setdefault("MODELS_ROOT", root)
    os.environ["HF_HOME"] = f"{root}/.hf_cache"


def _pipeline_tag_for_class(model_class: ModelClass) -> str:
    if model_class == ModelClass.OFFLINE_RERANKING:
        return "text-classification"
    return "feature-extraction"


def _display_name(repo_id: str, display_name: str | None) -> str:
    label = (display_name or "").strip()
    return label or repo_id


async def search_huggingface_hub(
    query: str,
    *,
    task: str | None = None,
    limit: int = 20,
) -> list[dict[str, Any]]:
    params: dict[str, str | int] = {
        "search": query.strip(),
        "sort": "downloads",
        "limit": max(1, min(limit, 50)),
    }
    if task:
        params["pipeline_tag"] = task.strip()
    async with httpx.AsyncClient(timeout=HF_SEARCH_TIMEOUT, follow_redirects=True) as client:
        response = await client.get(HF_HUB_MODELS_URL, params=params)
        response.raise_for_status()
        payload = response.json()
    if not isinstance(payload, list):
        return []
    results: list[dict[str, Any]] = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        repo_id = str(item.get("id") or item.get("modelId") or "").strip()
        if not repo_id:
            continue
        model_id = str(item.get("modelId") or repo_id)
        pipeline_tag = str(item.get("pipeline_tag") or "")
        tags = item.get("tags") if isinstance(item.get("tags"), list) else []
        embed_registered = repo_id_registered(repo_id, ModelClass.OFFLINE_EMBEDDING, org_id=None)
        rerank_registered = repo_id_registered(repo_id, ModelClass.OFFLINE_RERANKING, org_id=None)
        results.append(
            {
                "repo_id": repo_id,
                "model_id": model_id,
                "pipeline_tag": pipeline_tag,
                "downloads": int(item.get("downloads") or 0),
                "likes": int(item.get("likes") or 0),
                "tags": [str(tag) for tag in tags],
                "already_registered": embed_registered or rerank_registered,
            }
        )
    return results


def provision_catalog_model(request: CatalogProvisionRequest) -> ModelCatalogRow:
    repo = request.repo_id.strip()
    if not repo:
        raise ModelCatalogError("repo_id is required.")
    model_class = request.model_class
    if repo_id_registered(repo, model_class):
        raise ModelCatalogError(f"Model {repo!r} is already registered as {model_class.value}.")
    role = "rerank" if model_class == ModelClass.OFFLINE_RERANKING else "embedding"
    if model_class in {ModelClass.ONLINE_LLM, ModelClass.OFFLINE_LLM}:
        role = "chat"
    skip_download = bool(request.cloud_inference_provider) or model_class in {
        ModelClass.ONLINE_LLM,
        ModelClass.OFFLINE_LLM,
    }
    initial_status = ModelStatus.ACTIVE if skip_download else ModelStatus.PENDING
    row = insert_catalog_row(
        CatalogRowInsert(
            repo_id=repo,
            display_name=_display_name(repo, request.display_name),
            model_class=model_class,
            status=initial_status,
            embedding_dim=request.embedding_dim,
            max_tokens=request.max_tokens,
            query_style=request.query_style,
            embedding_family=request.embedding_family,
            tags=request.tags,
            base_url=request.base_url,
            api_key_plain=request.api_key,
            provider_tag=request.provider_tag,
            cloud_inference_provider=request.cloud_inference_provider,
            cloud_model_id=request.cloud_model_id,
            endpoint=request.endpoint,
            role=role,
            download_pct=100 if skip_download else 0,
        ),
    )
    _invalidate_catalog_caches()
    return get_catalog_row_by_id(row.id) or row


def should_start_catalog_download(row: ModelCatalogRow, *, start_download: bool) -> bool:
    """True when provision should enqueue a model-server download from the async route handler."""
    if not start_download:
        return False
    if row.model_class in {ModelClass.ONLINE_LLM, ModelClass.OFFLINE_LLM}:
        return False
    if row.cloud_inference_provider:
        return False
    return bool(row.local_dir)


def admin_row_payload(row: ModelCatalogRow) -> dict[str, Any]:
    return {
        "id": row.id,
        "repo_id": row.repo_id,
        "display_name": row.display_name,
        "model_class": row.model_class.value,
        "status": row.status.value,
        "download_pct": row.download_pct,
        "error_message": row.error_message,
        "local_dir": row.local_dir,
        "base_url": row.base_url,
        "provider_tag": row.provider_tag,
        "embedding_dim": row.embedding_dim,
        "max_tokens": row.max_tokens,
        "query_style": row.query_style,
        "embedding_family": row.embedding_family,
        "tags": list(row.tags),
        "cloud_inference_provider": row.cloud_inference_provider,
        "cloud_model_id": row.cloud_model_id,
        "compatible_rerankers": list(row.compatible_rerankers),
        "endpoint": row.endpoint,
        "recommended_chunk_tokens": row.recommended_chunk_tokens,
        "recommended_overlap_tokens": row.recommended_overlap_tokens,
        "rerank_passage_tokens": row.rerank_passage_tokens,
        "min_recommended_ram_gb": row.min_recommended_ram_gb,
        "block_on_insufficient_hardware": row.block_on_insufficient_hardware,
        "tier": row.tier,
        "provider": row.provider,
        "role": row.role,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "activated_at": row.activated_at.isoformat() if row.activated_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def customer_row_payload(row: ModelCatalogRow, *, org_id: str | None = None) -> dict[str, Any]:
    payload = {
        "id": row.id,
        "repo_id": row.repo_id,
        "display_name": row.display_name,
        "model_class": row.model_class.value,
        "embedding_dim": row.embedding_dim,
        "max_tokens": row.max_tokens,
        "query_style": row.query_style,
        "embedding_family": row.embedding_family,
        "tags": list(row.tags),
        "cloud_inference_provider": row.cloud_inference_provider,
        "compatible_rerankers": list(row.compatible_rerankers),
        "endpoint": row.endpoint,
        "provider_tag": row.provider_tag,
        "role": row.role,
    }
    provider = (row.cloud_inference_provider or "").strip()
    needs_org_key = provider in {"jina_cloud", "cohere_cloud"} or row.model_class == ModelClass.ONLINE_LLM
    if needs_org_key and not (row.api_key_enc or "").strip():
        payload["requires_org_credential"] = True
        if org_id:
            payload["org_connected"] = org_has_cloud_credential(
                org_id,
                repo_id=row.repo_id,
                model_class=row.model_class,
            )
    return payload


def list_admin_models(
    *,
    status: ModelStatus | None = None,
    model_class: ModelClass | None = None,
) -> list[dict[str, Any]]:
    rows = list_catalog_rows(status=status, model_class=model_class, vendor_only=True)
    return [admin_row_payload(row) for row in rows]


def list_customer_active_models(
    *,
    model_classes: list[ModelClass] | None = None,
    org_id: str | None = None,
) -> list[dict[str, Any]]:
    if model_classes:
        rows: list[ModelCatalogRow] = []
        for model_class in model_classes:
            rows.extend(list_active_models(model_class=model_class, vendor_only=True))
        rows.sort(key=lambda item: item.display_name.lower())
        return [customer_row_payload(row, org_id=org_id) for row in rows]
    return [
        customer_row_payload(row, org_id=org_id)
        for row in list_active_models(vendor_only=True)
    ]


def bulk_download_status() -> dict[str, Any]:
    snapshots = list_status_snapshots()
    active = list_catalog_rows(status=ModelStatus.ACTIVE, vendor_only=True)
    downloading = [admin_row_payload(row) for row in snapshots]
    return {
        "downloading": downloading,
        "active_count": len(active),
    }


def progress_payload(model_id: str) -> dict[str, Any] | None:
    row = get_catalog_row_by_id(model_id)
    if row is None:
        return None
    return {
        "id": row.id,
        "status": row.status.value,
        "download_pct": row.download_pct,
        "error_message": row.error_message,
        "local_dir": row.local_dir,
    }


def _local_weights_present(row: ModelCatalogRow) -> bool:
    """Return True when weights for an offline catalog model exist locally or on the model server."""
    if row.local_dir:
        local_path = Path(row.local_dir)
        if local_path.is_dir() and any(local_path.iterdir()):
            return True
    role = "rerank" if row.model_class == ModelClass.OFFLINE_RERANKING else "embedding"
    from local_rag.models.server_probe import model_availability_on_server

    server_id = (row.server_id or "bge").strip() or "bge"
    probe = model_availability_on_server(server_id, row.repo_id, role=role)
    return probe.get("status") in {"local", "loaded"}


def activate_model(model_id: str) -> ModelCatalogRow | None:
    row = get_catalog_row_by_id(model_id)
    if row is None:
        return None
    if row.model_class in {ModelClass.OFFLINE_EMBEDDING, ModelClass.OFFLINE_RERANKING}:
        if not row.cloud_inference_provider:
            if not row.local_dir:
                raise ModelCatalogError("Offline model has no local_dir; download before activate.")
            if not _local_weights_present(row):
                raise ModelCatalogError(
                    f"Offline model weights for '{row.repo_id}' are not present on disk; "
                    "download the model before activating."
                )
    return set_catalog_status(model_id, ModelStatus.ACTIVE, download_pct=100)


def deactivate_model(model_id: str) -> ModelCatalogRow | None:
    return set_catalog_status(model_id, ModelStatus.DEACTIVATED)


def remove_model(model_id: str, *, delete_files: bool = False) -> bool:
    row = get_catalog_row_by_id(model_id)
    if row is None:
        return False
    if delete_files and row.local_dir:
        from api.services.model_download_client import delete_remote_model_files

        try:
            delete_remote_model_files(
                model_id=row.repo_id,
                model_class=row.model_class.value,
                repo_id=row.repo_id,
            )
        except Exception as exc:
            log.warning("Failed to remove model dir on model-server %s: %s", row.local_dir, exc)
    return delete_catalog_row(model_id)


def resolve_model_class_filter(raw: str | None) -> ModelClass | None:
    if not raw:
        return None
    try:
        return ModelClass(raw.strip())
    except ValueError as exc:
        raise ModelCatalogError(f"Unknown model class: {raw!r}") from exc


def resolve_model_class_list(raw: str | None) -> list[ModelClass] | None:
    if not raw:
        return None
    classes: list[ModelClass] = []
    for part in raw.split(","):
        part = part.strip()
        if part:
            classes.append(ModelClass(part))
    return classes or None


def suggested_local_dir(model_class: ModelClass, repo_id: str) -> str | None:
    return compute_local_dir(model_class, repo_id)


def default_hub_task(model_class: ModelClass | None) -> str:
    if model_class == ModelClass.OFFLINE_RERANKING:
        return "text-classification"
    return "feature-extraction"


def org_model_payload(row: ModelCatalogRow) -> dict[str, Any]:
    return {
        "id": row.id,
        "org_id": row.org_id,
        "repo_id": row.repo_id,
        "display_name": row.display_name,
        "model_class": row.model_class.value,
        "status": row.status.value,
        "cloud_inference_provider": row.cloud_inference_provider,
        "cloud_model_id": row.cloud_model_id,
        "role": row.role,
        "api_key_configured": bool((row.api_key_enc or "").strip()),
        "platform_model_id": None,
    }


def org_connectable_payload(row: ModelCatalogRow, org_id: str) -> dict[str, Any]:
    connected = org_has_cloud_credential(
        org_id,
        repo_id=row.repo_id,
        model_class=row.model_class,
    )
    org_row = None
    if connected:
        for item in list_org_cloud_connections(org_id):
            if item.repo_id == row.repo_id and item.model_class == row.model_class:
                org_row = item
                break
    return {
        "platform_model_id": row.id,
        "repo_id": row.repo_id,
        "display_name": row.display_name,
        "model_class": row.model_class.value,
        "cloud_inference_provider": row.cloud_inference_provider,
        "cloud_model_id": row.cloud_model_id,
        "role": row.role,
        "connected": connected,
        "org_model_id": org_row.id if org_row is not None else None,
        "api_key_configured": connected,
    }


def list_org_connectable_models(org_id: str) -> list[dict[str, Any]]:
    return [org_connectable_payload(row, org_id) for row in list_connectable_cloud_models()]


def list_org_connected_models(org_id: str) -> list[dict[str, Any]]:
    return [org_model_payload(row) for row in list_org_cloud_connections(org_id)]


def connect_org_model(org_id: str, *, platform_model_id: str, api_key: str) -> dict[str, Any]:
    oid = (org_id or "").strip()
    if not oid:
        raise ModelCatalogError("org_id is required.")
    row = connect_org_cloud_model(oid, platform_model_id=platform_model_id, api_key_plain=api_key)
    _invalidate_catalog_caches()
    payload = org_model_payload(row)
    payload["platform_model_id"] = platform_model_id
    return payload


def update_org_model_credentials(org_id: str, org_model_id: str, *, api_key: str) -> dict[str, Any]:
    from local_rag.db.model_catalog_store import get_catalog_row_by_id, update_catalog_api_key

    oid = (org_id or "").strip()
    row = get_catalog_row_by_id(org_model_id)
    if row is None or row.org_id != oid:
        raise ModelCatalogError("Organization model not found.")
    key = (api_key or "").strip()
    if not key:
        raise ModelCatalogError("api_key is required.")
    updated = update_catalog_api_key(org_model_id, key)
    if updated is None:
        raise ModelCatalogError("Failed to update organization model credentials.")
    _invalidate_catalog_caches()
    return org_model_payload(updated)


def disconnect_org_model(org_id: str, org_model_id: str) -> bool:
    oid = (org_id or "").strip()
    if not oid:
        raise ModelCatalogError("org_id is required.")
    removed = disconnect_org_cloud_model(oid, org_model_id)
    if removed:
        _invalidate_catalog_caches()
    return removed

