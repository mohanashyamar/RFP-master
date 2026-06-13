"""Global model catalog — vendor admin CRUD and customer read-only access."""

from __future__ import annotations

import asyncio
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from pydantic import BaseModel, Field

from api.deps.admin import require_platform_admin
from api.errors import ErrorCode, problem_detail, raise_from_exception
from api.services import model_catalog_service as catalog_svc
from local_rag.db.model_catalog_store import is_model_catalog_enabled
from local_rag.db.model_catalog_store_async import get_catalog_row_by_id_async
from local_rag.db.model_catalog_types import ModelCatalogError, ModelClass, ModelStatus
from api.workers.model_download_worker import enqueue_model_download, is_download_running

admin_router = APIRouter(prefix="/api/admin/models", tags=["model-catalog-admin"])
public_router = APIRouter(prefix="/api/models", tags=["model-catalog"])


class ModelProvisionRequest(BaseModel):
    repo_id: str = Field(..., min_length=1, max_length=256)
    display_name: str | None = Field(default=None, max_length=256)
    model_class: ModelClass
    embedding_dim: int | None = Field(default=None, ge=1)
    max_tokens: int | None = Field(default=None, ge=1)
    query_style: str | None = None
    embedding_family: str | None = None
    tags: list[str] = Field(default_factory=list)
    base_url: str | None = None
    api_key: str | None = None
    provider_tag: str | None = None
    cloud_inference_provider: str | None = None
    cloud_model_id: str | None = None
    endpoint: str | None = None
    start_download: bool = True


def _require_catalog_db() -> None:
    if not is_model_catalog_enabled():
        raise HTTPException(
            status_code=503,
            detail=problem_detail(
                code=ErrorCode.SERVICE_UNAVAILABLE,
                detail="Model catalog requires PROJECT_STORE=postgres and DATABASE_URL.",
            ),
        )


def _catalog_error(exc: Exception) -> None:
    if isinstance(exc, ModelCatalogError):
        raise HTTPException(
            status_code=409 if "already registered" in str(exc).lower() else 400,
            detail=problem_detail(code=ErrorCode.REQUEST_INVALID, detail=str(exc)),
        ) from exc
    raise_from_exception(exc)


@admin_router.get("/search-hub")
@admin_router.get("/hub/search")
async def search_hub(
    _: Annotated[None, Depends(require_platform_admin)],
    query: str = Query("", alias="query"),
    q: str = Query("", alias="q"),
    task: str | None = Query(default=None),
    model_class: ModelClass | None = Query(default=None, alias="class"),
    limit: int = Query(default=20, ge=1, le=50),
) -> dict[str, Any]:
    _require_catalog_db()
    search_text = (query or q).strip()
    if not search_text:
        raise HTTPException(
            status_code=400,
            detail=problem_detail(code=ErrorCode.REQUEST_INVALID, detail="query parameter is required."),
        )
    hub_task = task or catalog_svc.default_hub_task(model_class)
    try:
        models = await catalog_svc.search_huggingface_hub(
            search_text,
            task=hub_task,
            limit=limit,
        )
    except Exception as exc:
        raise_from_exception(exc, status_code=502)
    return {"models": models, "query": search_text, "task": hub_task}


@admin_router.get("")
async def list_admin_catalog(
    _: Annotated[None, Depends(require_platform_admin)],
    status_filter: ModelStatus | None = Query(default=None, alias="status"),
    model_class: ModelClass | None = Query(default=None, alias="class"),
) -> dict[str, Any]:
    _require_catalog_db()
    models = await asyncio.to_thread(
        catalog_svc.list_admin_models,
        status=status_filter,
        model_class=model_class,
    )
    return {"models": models}


@admin_router.post("/provision", status_code=status.HTTP_202_ACCEPTED)
@admin_router.post("", status_code=status.HTTP_202_ACCEPTED)
async def provision_model(
    body: ModelProvisionRequest,
    _: Annotated[None, Depends(require_platform_admin)],
) -> dict[str, Any]:
    _require_catalog_db()
    try:
        row = await asyncio.to_thread(
            catalog_svc.provision_catalog_model,
            repo_id=body.repo_id,
            display_name=body.display_name,
            model_class=body.model_class,
            embedding_dim=body.embedding_dim,
            max_tokens=body.max_tokens,
            query_style=body.query_style,
            embedding_family=body.embedding_family,
            tags=body.tags,
            base_url=body.base_url,
            api_key=body.api_key,
            provider_tag=body.provider_tag,
            cloud_inference_provider=body.cloud_inference_provider,
            cloud_model_id=body.cloud_model_id,
            endpoint=body.endpoint,
        )
    except Exception as exc:
        _catalog_error(exc)
    if catalog_svc.should_start_catalog_download(row, start_download=body.start_download):
        enqueue_model_download(row.id)
    payload = catalog_svc.admin_row_payload(row)
    payload["download_enqueued"] = is_download_running(row.id)
    return payload


@admin_router.post("/{model_id}/download", status_code=status.HTTP_202_ACCEPTED)
async def trigger_download(
    model_id: str,
    _: Annotated[None, Depends(require_platform_admin)],
) -> dict[str, Any]:
    _require_catalog_db()
    row = await get_catalog_row_by_id_async(model_id)
    if row is None:
        raise HTTPException(
            status_code=404,
            detail=problem_detail(code=ErrorCode.NOT_FOUND, detail="Model not found."),
        )
    if not row.local_dir:
        raise HTTPException(
            status_code=400,
            detail=problem_detail(
                code=ErrorCode.REQUEST_INVALID,
                detail="Model has no local_dir; cloud-only entries cannot be downloaded.",
            ),
        )
    enqueue_model_download(model_id)
    progress = await asyncio.to_thread(catalog_svc.progress_payload, model_id)
    return {"status": "accepted", "progress": progress}


@admin_router.get("/status")
async def download_status_bulk(
    _: Annotated[None, Depends(require_platform_admin)],
) -> dict[str, Any]:
    _require_catalog_db()
    return await asyncio.to_thread(catalog_svc.bulk_download_status)


@admin_router.get("/{model_id}/progress")
async def download_progress(
    model_id: str,
    _: Annotated[None, Depends(require_platform_admin)],
) -> dict[str, Any]:
    _require_catalog_db()
    progress = await asyncio.to_thread(catalog_svc.progress_payload, model_id)
    if progress is None:
        raise HTTPException(
            status_code=404,
            detail=problem_detail(code=ErrorCode.NOT_FOUND, detail="Model not found."),
        )
    progress["download_running"] = is_download_running(model_id)
    return progress


@admin_router.patch("/{model_id}/activate")
async def activate_catalog_model(
    model_id: str,
    _: Annotated[None, Depends(require_platform_admin)],
) -> dict[str, Any]:
    _require_catalog_db()
    try:
        row = await asyncio.to_thread(catalog_svc.activate_model, model_id)
    except Exception as exc:
        _catalog_error(exc)
    if row is None:
        raise HTTPException(
            status_code=404,
            detail=problem_detail(code=ErrorCode.NOT_FOUND, detail="Model not found."),
        )
    return catalog_svc.admin_row_payload(row)


@admin_router.patch("/{model_id}/deactivate")
async def deactivate_catalog_model(
    model_id: str,
    _: Annotated[None, Depends(require_platform_admin)],
) -> dict[str, Any]:
    _require_catalog_db()
    row = await asyncio.to_thread(catalog_svc.deactivate_model, model_id)
    if row is None:
        raise HTTPException(
            status_code=404,
            detail=problem_detail(code=ErrorCode.NOT_FOUND, detail="Model not found."),
        )
    return catalog_svc.admin_row_payload(row)


@admin_router.delete("/{model_id}")
async def delete_catalog_model(
    model_id: str,
    _: Annotated[None, Depends(require_platform_admin)],
    delete_files: bool = Query(default=False),
) -> dict[str, Any]:
    _require_catalog_db()
    try:
        removed = await asyncio.to_thread(
            catalog_svc.remove_model,
            model_id,
            delete_files=delete_files,
        )
    except Exception as exc:
        _catalog_error(exc)
        return {}
    if not removed:
        raise HTTPException(
            status_code=404,
            detail=problem_detail(code=ErrorCode.NOT_FOUND, detail="Model not found."),
        )
    return {"deleted": True, "id": model_id}


@public_router.get("/active")
async def list_active_models(
    model_class: str | None = Query(default=None, alias="class"),
    x_org_id: Annotated[str | None, Header(alias="X-Org-Id")] = None,
) -> dict[str, Any]:
    _require_catalog_db()
    org_id = (x_org_id or "").strip() or None
    try:
        classes = await asyncio.to_thread(catalog_svc.resolve_model_class_list, model_class)
    except ModelCatalogError as exc:
        raise HTTPException(
            status_code=400,
            detail=problem_detail(code=ErrorCode.REQUEST_INVALID, detail=str(exc)),
        ) from exc
    models = await asyncio.to_thread(
        catalog_svc.list_customer_active_models,
        model_classes=classes,
        org_id=org_id,
    )
    return {"models": models}
