"""Organization-scoped vector database catalog routes."""

from __future__ import annotations

import asyncio
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from api.deps.org_request import require_org_path_admin, require_org_path_reader
from api.errors import ErrorCode, problem_detail
from api.routes.admin_vector_db import _catalog_error, _require_catalog_db
from api.services import vector_db_catalog_service as vdb_svc
from api.openapi_responses import (
    merge_responses,
    RESPONSE_400,
    RESPONSE_401,
    RESPONSE_403,
    RESPONSE_404,
    RESPONSE_409,
    RESPONSE_410,
    RESPONSE_413,
    RESPONSE_415,
    RESPONSE_422,
    RESPONSE_500,
    RESPONSE_501,
    RESPONSE_502,
    RESPONSE_503,
)


router = APIRouter(prefix="/api/organizations", tags=["organizations", "vector-db"])


class OrgVectorDbConnectRequest(BaseModel):
    vendor_catalog_id: str = Field(..., min_length=1)


class OrgVectorDbByodRequest(BaseModel):
    db_type: str = Field(..., pattern="^(pgvector|chroma|qdrant)$")
    display_name: str = Field(..., min_length=1, max_length=128)
    endpoint: str | None = None
    port: int | None = Field(default=None, ge=1, le=65535)
    api_key: str | None = None
    connection_string: str | None = None
    collection_name: str | None = None
    extra_config: dict[str, Any] = Field(default_factory=dict)


class OrgVectorDbCredentialsRequest(BaseModel):
    api_key: str | None = None
    connection_string: str | None = None
    endpoint: str | None = None
    port: int | None = Field(default=None, ge=1, le=65535)
    collection_name: str | None = None
    extra_config: dict[str, Any] = Field(default_factory=dict)


@router.get("/{org_id}/vector-db")
async def list_org_vector_dbs(
    org_id: Annotated[str, Depends(require_org_path_reader)],
) -> dict[str, Any]:
    _require_catalog_db()
    return await asyncio.to_thread(vdb_svc.list_org_dbs, org_id)


@router.post("/{org_id}/vector-db/connect", status_code=status.HTTP_201_CREATED)
async def connect_org_vector_db(
    org_id: Annotated[str, Depends(require_org_path_admin)],
    body: OrgVectorDbConnectRequest,
) -> dict[str, Any]:
    _require_catalog_db()
    try:
        payload = await asyncio.to_thread(
            vdb_svc.connect_org_to_vendor,
            org_id,
            body.vendor_catalog_id.strip(),
        )
    except Exception as exc:
        _catalog_error(exc)
        return {}
    return payload


@router.post("/{org_id}/vector-db/byod", status_code=status.HTTP_201_CREATED)
async def provision_org_byod_vector_db(
    org_id: Annotated[str, Depends(require_org_path_admin)],
    body: OrgVectorDbByodRequest,
) -> dict[str, Any]:
    _require_catalog_db()
    try:
        payload = await asyncio.to_thread(
            vdb_svc.provision_org_byod_entry,
            org_id,
            db_type=body.db_type,
            display_name=body.display_name,
            endpoint=body.endpoint,
            port=body.port,
            api_key=body.api_key,
            connection_string=body.connection_string,
            collection_name=body.collection_name,
            extra_config=body.extra_config,
        )
    except Exception as exc:
        _catalog_error(exc)
        return {}
    return payload


@router.patch("/{org_id}/vector-db/{catalog_id}/credentials")
async def update_org_vector_db_credentials(
    org_id: Annotated[str, Depends(require_org_path_admin)],
    catalog_id: str,
    body: OrgVectorDbCredentialsRequest,
) -> dict[str, Any]:
    _require_catalog_db()
    try:
        payload = await asyncio.to_thread(
            vdb_svc.update_org_credentials_entry,
            org_id,
            catalog_id,
            api_key=body.api_key,
            connection_string=body.connection_string,
            endpoint=body.endpoint,
            port=body.port,
            collection_name=body.collection_name,
            extra_config=body.extra_config or None,
        )
    except Exception as exc:
        _catalog_error(exc)
        return {}
    return payload


@router.delete("/{org_id}/vector-db/{catalog_id}", responses=RESPONSE_404)
async def disconnect_org_vector_db(
    org_id: Annotated[str, Depends(require_org_path_admin)],
    catalog_id: str,
) -> dict[str, Any]:
    _require_catalog_db()
    removed = await asyncio.to_thread(vdb_svc.disconnect_org_db_entry, org_id, catalog_id)
    if not removed:
        raise HTTPException(
            status_code=404,
            detail=problem_detail(code=ErrorCode.NOT_FOUND, detail="Organization vector DB not found."),
        )
    return {"deleted": True, "id": catalog_id}
