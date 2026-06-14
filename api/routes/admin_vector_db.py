"""Platform admin vector database catalog routes."""

from __future__ import annotations

import asyncio
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from api.deps.admin import require_platform_admin
from api.errors import ErrorCode, problem_detail
from api.openapi_responses import RESPONSE_VECTOR_DB_ADMIN
from api.services import vector_db_catalog_service as vdb_svc
from local_rag.db.vector_db_catalog_store import is_vector_db_catalog_enabled
from local_rag.db.vector_db_catalog_types import VectorDbCatalogError

router = APIRouter(prefix="/api/admin/vector-db", tags=["vector-db-admin"])


class VendorDbProvisionRequest(BaseModel):
    db_type: str = Field(..., pattern="^(pgvector|chroma|qdrant)$")
    display_name: str = Field(..., min_length=1, max_length=128)
    endpoint: str | None = None
    port: int | None = Field(default=None, ge=1, le=65535)
    api_key: str | None = None
    connection_string: str | None = None
    collection_name: str | None = None
    extra_config: dict[str, Any] = Field(default_factory=dict)
    is_default: bool = False


def _require_catalog_db() -> None:
    if not is_vector_db_catalog_enabled():
        raise HTTPException(
            status_code=503,
            detail=problem_detail(
                code=ErrorCode.SERVICE_UNAVAILABLE,
                detail="Vector DB catalog requires PROJECT_STORE=postgres and DATABASE_URL.",
            ),
        )


def _catalog_error(exc: Exception) -> None:
    if isinstance(exc, VectorDbCatalogError):
        raise HTTPException(
            status_code=400,
            detail=problem_detail(code=ErrorCode.REQUEST_INVALID, detail=str(exc)),
        ) from exc
    raise exc


@router.get("", responses=RESPONSE_VECTOR_DB_ADMIN)
async def list_vendor_vector_dbs(
    _: Annotated[None, Depends(require_platform_admin)],
) -> dict[str, Any]:
    _require_catalog_db()
    rows = await asyncio.to_thread(vdb_svc.list_vendor_dbs)
    return {"instances": rows}


@router.post("/provision", status_code=status.HTTP_201_CREATED, responses=RESPONSE_VECTOR_DB_ADMIN)
async def provision_vendor_vector_db(
    _: Annotated[None, Depends(require_platform_admin)],
    body: VendorDbProvisionRequest,
) -> dict[str, Any]:
    _require_catalog_db()
    try:
        payload = await asyncio.to_thread(
            vdb_svc.provision_vendor_db_entry,
            db_type=body.db_type,
            display_name=body.display_name,
            endpoint=body.endpoint,
            port=body.port,
            api_key=body.api_key,
            connection_string=body.connection_string,
            collection_name=body.collection_name,
            extra_config=body.extra_config,
            is_default=body.is_default,
        )
    except Exception as exc:
        _catalog_error(exc)
        return {}
    return payload


@router.patch("/{catalog_id}/activate", responses=RESPONSE_VECTOR_DB_ADMIN)
async def activate_vendor_vector_db(
    _: Annotated[None, Depends(require_platform_admin)],
    catalog_id: str,
) -> dict[str, Any]:
    _require_catalog_db()
    try:
        payload = await asyncio.to_thread(vdb_svc.activate_vendor_db, catalog_id)
    except Exception as exc:
        _catalog_error(exc)
        return {}
    return payload


@router.patch("/{catalog_id}/deactivate", responses=RESPONSE_VECTOR_DB_ADMIN)
async def deactivate_vendor_vector_db(
    _: Annotated[None, Depends(require_platform_admin)],
    catalog_id: str,
) -> dict[str, Any]:
    _require_catalog_db()
    try:
        payload = await asyncio.to_thread(vdb_svc.deactivate_vendor_db, catalog_id)
    except Exception as exc:
        _catalog_error(exc)
        return {}
    return payload


@router.delete("/{catalog_id}", responses=RESPONSE_VECTOR_DB_ADMIN)
async def remove_vendor_vector_db(
    _: Annotated[None, Depends(require_platform_admin)],
    catalog_id: str,
) -> dict[str, Any]:
    _require_catalog_db()
    removed = await asyncio.to_thread(vdb_svc.remove_vendor_db, catalog_id)
    if not removed:
        raise HTTPException(
            status_code=404,
            detail=problem_detail(code=ErrorCode.NOT_FOUND, detail="Vendor vector DB instance not found."),
        )
    return {"deleted": True, "id": catalog_id}
