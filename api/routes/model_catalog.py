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
from local_rag.db.model_catalog_types import CatalogProvisionRequest, ModelCatalogError, ModelClass, ModelStatus
from api.workers.model_download_worker import enqueue_model_download, is_download_running
from api.openapi_responses import RESPONSE_MODEL_CATALOG, RESPONSE_MODEL_CATALOG_PUBLIC

_MODEL_NOT_FOUND_DETAIL = "Model not found."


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


@admin_router.get("/search-hub", responses=RESPONSE_MODEL_CATALOG)
@admin_router.get("/hub/search", responses=RESPONSE_MODEL_CATALOG)
async def search_hub(
    _: Annotated[None, Depends(require_platform_admin)],
    query: Annotated[str, Query(alias="query")] = "",
    q: Annotated[str, Query(alias="q")] = "",
    task: Annotated[str | None, Query()] = None,
    model_class: Annotated[ModelClass | None, Query(alias="class")] = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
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


@admin_router.get("", responses=RESPONSE_MODEL_CATALOG)
async def list_admin_catalog(
    _: Annotated[None, Depends(require_platform_admin)],
    status_filter: Annotated[ModelStatus | None, Query(alias="status")] = None,
    model_class: Annotated[ModelClass | None, Query(alias="class")] = None,
) -> dict[str, Any]:
    _require_catalog_db()
    models = await asyncio.to_thread(
        catalog_svc.list_admin_models,
        status=status_filter,
        model_class=model_class,
    )
    return {"models": models}


@admin_router.post("/provision", status_code=status.HTTP_202_ACCEPTED, responses=RESPONSE_MODEL_CATALOG)
@admin_router.post("", status_code=status.HTTP_202_ACCEPTED, responses=RESPONSE_MODEL_CATALOG)
async def provision_model(
    body: ModelProvisionRequest,
    _: Annotated[None, Depends(require_platform_admin)],
) -> dict[str, Any]:
    _require_catalog_db()
    try:
        provision_request = CatalogProvisionRequest(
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
        row = await asyncio.to_thread(catalog_svc.provision_catalog_model, provision_request)
    except Exception as exc:
        _catalog_error(exc)
    if catalog_svc.should_start_catalog_download(row, start_download=body.start_download):
        enqueue_model_download(row.id)
    payload = catalog_svc.admin_row_payload(row)
    payload["download_enqueued"] = is_download_running(row.id)
    return payload


@admin_router.post("/{model_id}/download", status_code=status.HTTP_202_ACCEPTED, responses=RESPONSE_MODEL_CATALOG)
async def trigger_download(
    model_id: str,
    _: Annotated[None, Depends(require_platform_admin)],
) -> dict[str, Any]:
    _require_catalog_db()
    row = await get_catalog_row_by_id_async(model_id)
    if row is None:
        raise HTTPException(
            status_code=404,
            detail=problem_detail(code=ErrorCode.NOT_FOUND, detail=_MODEL_NOT_FOUND_DETAIL),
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


@admin_router.get("/status", responses=RESPONSE_MODEL_CATALOG)
async def download_status_bulk(
    _: Annotated[None, Depends(require_platform_admin)],
) -> dict[str, Any]:
    _require_catalog_db()
    return await asyncio.to_thread(catalog_svc.bulk_download_status)


@admin_router.get("/{model_id}/progress", responses=RESPONSE_MODEL_CATALOG)
async def download_progress(
    model_id: str,
    _: Annotated[None, Depends(require_platform_admin)],
) -> dict[str, Any]:
    _require_catalog_db()
    progress = await asyncio.to_thread(catalog_svc.progress_payload, model_id)
    if progress is None:
        raise HTTPException(
            status_code=404,
            detail=problem_detail(code=ErrorCode.NOT_FOUND, detail=_MODEL_NOT_FOUND_DETAIL),
        )
    progress["download_running"] = is_download_running(model_id)
    return progress


@admin_router.patch("/{model_id}/activate", responses=RESPONSE_MODEL_CATALOG)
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
            detail=problem_detail(code=ErrorCode.NOT_FOUND, detail=_MODEL_NOT_FOUND_DETAIL),
        )
    return catalog_svc.admin_row_payload(row)


@admin_router.patch("/{model_id}/deactivate", responses=RESPONSE_MODEL_CATALOG)
async def deactivate_catalog_model(
    model_id: str,
    _: Annotated[None, Depends(require_platform_admin)],
) -> dict[str, Any]:
    _require_catalog_db()
    row = await asyncio.to_thread(catalog_svc.deactivate_model, model_id)
    if row is None:
        raise HTTPException(
            status_code=404,
            detail=problem_detail(code=ErrorCode.NOT_FOUND, detail=_MODEL_NOT_FOUND_DETAIL),
        )
    return catalog_svc.admin_row_payload(row)


@admin_router.delete("/{model_id}", responses=RESPONSE_MODEL_CATALOG)
async def delete_catalog_model(
    model_id: str,
    _: Annotated[None, Depends(require_platform_admin)],
    delete_files: Annotated[bool, Query()] = False,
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
            detail=problem_detail(code=ErrorCode.NOT_FOUND, detail=_MODEL_NOT_FOUND_DETAIL),
        )
    return {"deleted": True, "id": model_id}


def _resolve_verified_active_models_org_id(x_org_id: str | None) -> str | None:
    """Resolve org_id for /api/models/active without trusting an unverified X-Org-Id header."""
    from local_rag.org.context import get_active_org_id
    from local_rag.security.request_principal import get_request_principal

    requested = (x_org_id or "").strip() or None
    principal = get_request_principal()
    active_org = (get_active_org_id() or "").strip() or None
    if principal is None:
        return active_org
    if getattr(principal, "is_platform_admin", False) or getattr(principal, "role", None) == "platform_admin":
        return requested or active_org
    allowed_orgs: set[str] = set()
    for oid in getattr(principal, "org_ids", None) or ():
        if str(oid).strip():
            allowed_orgs.add(str(oid).strip())
    single_org = getattr(principal, "org_id", None)
    if single_org and str(single_org).strip():
        allowed_orgs.add(str(single_org).strip())
    if active_org:
        allowed_orgs.add(active_org)
    if requested:
        if requested not in allowed_orgs:
            raise HTTPException(
                status_code=403,
                detail=problem_detail(
                    code=ErrorCode.FORBIDDEN,
                    detail="Not authorized to query model status for the requested organization.",
                ),
            )
        return requested
    return active_org


@public_router.get("/active", responses=RESPONSE_MODEL_CATALOG_PUBLIC)
async def list_active_models(
    model_class: Annotated[str | None, Query(alias="class")] = None,
    x_org_id: Annotated[str | None, Header(alias="X-Org-Id")] = None,
) -> dict[str, Any]:
    _require_catalog_db()
    org_id = _resolve_verified_active_models_org_id(x_org_id)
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
