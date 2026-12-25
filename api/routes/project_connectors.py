"""Per-project enterprise data-source connectors and incremental sync endpoints."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from api.deps.org_scope import (
    ProjectOrgScope,
    require_project_org_scope_for_member,
    require_project_org_scope_for_reader,
)
from api.openapi_responses import RESPONSE_400, RESPONSE_404, merge_responses
from local_rag.connectors import SUPPORTED_CONNECTOR_TYPES, create_connector
from local_rag.connectors.credentials import redact_secrets_from_text
from local_rag.connectors.store import (
    create_connector_source,
    delete_connector_source,
    get_connector_runtime_config,
    list_connector_sources,
    update_connector_source,
)
from local_rag.connectors.store_items import list_sync_runs
from local_rag.connectors.sync_engine import cleanup_connector_documents, run_connector_sync
from local_rag.connectors.sync_lock import ConnectorSyncBusy
from local_rag.security.request_principal import get_request_principal
from local_rag.workspace.access import AccessDeniedError, assert_project_read_access

router = APIRouter(prefix="/api/projects", tags=["connectors"])


class CreateConnectorRequest(BaseModel):
    connector_type: str = Field(..., min_length=1, max_length=64)
    name: str = Field(..., min_length=1, max_length=200)
    config: dict[str, Any] = Field(default_factory=dict)
    credentials: dict[str, Any] = Field(default_factory=dict)
    enabled: bool = True
    sync_interval_minutes: int = Field(default=0, ge=0, le=43200)


class UpdateConnectorRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    config: dict[str, Any] | None = None
    credentials: dict[str, Any] | None = None
    enabled: bool | None = None
    sync_interval_minutes: int | None = Field(default=None, ge=0, le=43200)


class TriggerSyncRequest(BaseModel):
    full_sync: bool = False


def _caller_identity() -> str:
    user = get_request_principal()
    if user is None:
        return ""
    return str(getattr(user, "email", None) or getattr(user, "user_id", "") or "")


def _assert_workspace_read(project_id: str) -> None:
    try:
        assert_project_read_access(project_id)
    except AccessDeniedError as exc:
        from api.safe_errors import ACCESS_DENIED_DETAIL

        raise HTTPException(status_code=403, detail=ACCESS_DENIED_DETAIL) from exc


@router.get(
    "/{project_id}/connectors",
    responses=RESPONSE_404,
)
def list_project_connectors(
    scope: Annotated[ProjectOrgScope, Depends(require_project_org_scope_for_reader)],
) -> dict[str, Any]:
    _assert_workspace_read(scope.project_id)
    connectors = list_connector_sources(org_id=scope.org_id, project_id=scope.project_id)
    return {
        "connectors": connectors,
        "total": len(connectors),
        "supported_types": list(SUPPORTED_CONNECTOR_TYPES),
    }


@router.post(
    "/{project_id}/connectors",
    status_code=201,
    responses=merge_responses(RESPONSE_400, RESPONSE_404),
)
def create_project_connector(
    scope: Annotated[ProjectOrgScope, Depends(require_project_org_scope_for_member)],
    req: CreateConnectorRequest,
) -> dict[str, Any]:
    _assert_workspace_read(scope.project_id)
    try:
        return create_connector_source(
            org_id=scope.org_id,
            project_id=scope.project_id,
            connector_type=req.connector_type,
            name=req.name,
            config=req.config,
            credentials=req.credentials,
            enabled=req.enabled,
            sync_interval_minutes=req.sync_interval_minutes,
            created_by=_caller_identity(),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.patch(
    "/{project_id}/connectors/{connector_id}",
    responses=merge_responses(RESPONSE_400, RESPONSE_404),
)
def update_project_connector(
    connector_id: str,
    scope: Annotated[ProjectOrgScope, Depends(require_project_org_scope_for_member)],
    req: UpdateConnectorRequest,
) -> dict[str, Any]:
    _assert_workspace_read(scope.project_id)
    try:
        updated = update_connector_source(
            org_id=scope.org_id,
            project_id=scope.project_id,
            connector_id=connector_id,
            name=req.name,
            config=req.config,
            credentials=req.credentials,
            enabled=req.enabled,
            sync_interval_minutes=req.sync_interval_minutes,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if updated is None:
        raise HTTPException(status_code=404, detail="Connector not found.")
    return updated


@router.delete(
    "/{project_id}/connectors/{connector_id}",
    responses=RESPONSE_404,
)
def delete_project_connector(
    connector_id: str,
    scope: Annotated[ProjectOrgScope, Depends(require_project_org_scope_for_member)],
) -> dict[str, Any]:
    _assert_workspace_read(scope.project_id)
    try:
        cleanup_connector_documents(
            org_id=scope.org_id,
            project_id=scope.project_id,
            connector_id=connector_id,
        )
    except ConnectorSyncBusy as exc:
        raise HTTPException(status_code=409, detail=str(exc), headers={"Retry-After": "30"}) from exc
    deleted = delete_connector_source(
        org_id=scope.org_id,
        project_id=scope.project_id,
        connector_id=connector_id,
    )
    if not deleted:
        raise HTTPException(status_code=404, detail="Connector not found.")
    return {"deleted": True, "connector_id": connector_id}


@router.post(
    "/{project_id}/connectors/{connector_id}/test",
    responses=RESPONSE_404,
)
def test_project_connector(
    connector_id: str,
    scope: Annotated[ProjectOrgScope, Depends(require_project_org_scope_for_member)],
) -> dict[str, Any]:
    _assert_workspace_read(scope.project_id)
    runtime_cfg = get_connector_runtime_config(
        org_id=scope.org_id,
        project_id=scope.project_id,
        connector_id=connector_id,
    )
    if runtime_cfg is None:
        raise HTTPException(status_code=404, detail="Connector not found.")
    secrets = list(runtime_cfg.credentials.values())
    try:
        with create_connector(runtime_cfg) as connector:
            result = connector.test_connection().to_dict()
    except Exception as exc:
        result = {"ok": False, "message": str(exc), "details": {}}
    result["message"] = redact_secrets_from_text(str(result.get("message") or ""), secrets)
    return result


@router.post(
    "/{project_id}/connectors/{connector_id}/sync",
    responses=merge_responses(RESPONSE_400, RESPONSE_404),
)
def sync_project_connector(
    connector_id: str,
    scope: Annotated[ProjectOrgScope, Depends(require_project_org_scope_for_member)],
    req: TriggerSyncRequest | None = None,
) -> dict[str, Any]:
    _assert_workspace_read(scope.project_id)
    full_sync = bool(req.full_sync) if req is not None else False
    try:
        return run_connector_sync(
            org_id=scope.org_id,
            project_id=scope.project_id,
            connector_id=connector_id,
            full_sync=full_sync,
            triggered_by=_caller_identity(),
        )
    except ConnectorSyncBusy as exc:
        raise HTTPException(status_code=409, detail=str(exc), headers={"Retry-After": "30"}) from exc
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get(
    "/{project_id}/connectors/{connector_id}/syncs",
    responses=RESPONSE_404,
)
def list_project_connector_syncs(
    connector_id: str,
    scope: Annotated[ProjectOrgScope, Depends(require_project_org_scope_for_reader)],
    limit: int = Query(default=25, ge=1, le=100),
) -> dict[str, Any]:
    _assert_workspace_read(scope.project_id)
    runtime_cfg = get_connector_runtime_config(
        org_id=scope.org_id,
        project_id=scope.project_id,
        connector_id=connector_id,
    )
    if runtime_cfg is None:
        raise HTTPException(status_code=404, detail="Connector not found.")
    runs = list_sync_runs(
        org_id=scope.org_id,
        project_id=scope.project_id,
        connector_id=connector_id,
        limit=limit,
    )
    return {"runs": runs, "total": len(runs)}
