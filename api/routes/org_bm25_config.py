"""Organization-scoped BM25 storage configuration routes."""

from __future__ import annotations

import asyncio
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from api.deps.admin import require_platform_admin
from api.deps.org_request import require_org_path_reader
from api.openapi_responses import RESPONSE_ORG_POSTGRES
from api.services import org_bm25_config_service as bm25_svc

router = APIRouter(prefix="/api/organizations", tags=["organizations", "bm25"])
admin_router = APIRouter(prefix="/api/admin/organizations", tags=["admin", "bm25"])


class OrgBm25PatchRequest(BaseModel):
    storage_backend: str | None = Field(default=None, max_length=16)
    bucket_name: str | None = Field(default=None, max_length=256)
    prefix: str | None = Field(default=None, max_length=512)
    endpoint_url: str | None = Field(default=None, max_length=2048)
    credentials: dict[str, str] | None = None
    clear_credentials: bool = False


def _require_postgres() -> None:
    from local_rag.db.postgres import is_postgres_store_enabled

    if not is_postgres_store_enabled():
        raise HTTPException(
            status_code=501,
            detail="PROJECT_STORE=postgres is required for org BM25 configuration.",
        )


def _handle_value_error(exc: ValueError) -> None:
    raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/{org_id}/bm25", responses=RESPONSE_ORG_POSTGRES)
async def get_org_bm25(
    org_id: Annotated[str, Depends(require_org_path_reader)],
) -> dict[str, Any]:
    _require_postgres()
    return await asyncio.to_thread(bm25_svc.get_org_bm25, org_id)


@admin_router.get("/{org_id}/bm25", responses=RESPONSE_ORG_POSTGRES)
async def admin_get_org_bm25(
    org_id: str,
    _: Annotated[None, Depends(require_platform_admin)],
) -> dict[str, Any]:
    _require_postgres()
    return await asyncio.to_thread(bm25_svc.get_org_bm25, org_id)


@admin_router.patch("/{org_id}/bm25", responses=RESPONSE_ORG_POSTGRES)
async def admin_patch_org_bm25(
    org_id: str,
    body: OrgBm25PatchRequest,
    _: Annotated[None, Depends(require_platform_admin)],
) -> dict[str, Any]:
    _require_postgres()
    try:
        return await asyncio.to_thread(
            bm25_svc.patch_org_bm25,
            org_id,
            storage_backend=body.storage_backend,
            bucket_name=body.bucket_name,
            prefix=body.prefix,
            endpoint_url=body.endpoint_url,
            credentials=body.credentials,
            clear_credentials=body.clear_credentials,
        )
    except ValueError as exc:
        _handle_value_error(exc)


@admin_router.delete("/{org_id}/bm25", responses=RESPONSE_ORG_POSTGRES)
async def admin_delete_org_bm25(
    org_id: str,
    _: Annotated[None, Depends(require_platform_admin)],
) -> dict[str, Any]:
    _require_postgres()
    return await asyncio.to_thread(bm25_svc.delete_org_bm25, org_id)
