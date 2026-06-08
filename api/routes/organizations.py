"""
api/routes/organizations.py
----------------------------
Multi-organization CRUD and org-level warm runtime.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request

from api.errors import raise_from_exception
from pydantic import BaseModel, Field

from api.deps.admin import require_admin
from api.deps.api_key_scope import assert_caller_may_access_org
from api.openapi_responses import RESPONSE_400, RESPONSE_403, RESPONSE_404, RESPONSE_409, merge_responses

_ORG_ROUTE_RESPONSES = merge_responses(RESPONSE_403, RESPONSE_404)
from api.services.org_connection import build_org_connection_details
from api.services.org_runtime import get_org_registry_service
from local_rag.logger import log, log_context
from local_rag.security.api_key_registry import get_request_api_key_scope
from local_rag.workspace.loader import load_workspace
from local_rag.workspace.org import (
    create_organization,
    delete_organization,
    organizations_payload,
    project_ids_for_org,
    update_organization_record,
)
from local_rag.org.chunk_stats import org_chunk_stats
from local_rag.workspace.operations import build_structure_response

router = APIRouter(prefix="/api/organizations", tags=["organizations"])


def _is_org_allowed(org_id: str) -> bool:
    scope = get_request_api_key_scope()
    if scope is None or "*" in scope:
        return True
    return org_id in scope


class CreateOrganizationRequest(BaseModel):
    display_name: str = Field(..., min_length=1, max_length=128)
    storage_profile: str = Field(default="local", max_length=32)
    org_id: str | None = Field(default=None, max_length=48)


class UpdateOrganizationRequest(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=128)
    storage_profile: str | None = Field(default=None, max_length=32)


class DeleteOrganizationRequest(BaseModel):
    hard_projects: bool = False
    confirm: bool = False


@router.get("")
async def list_organizations_api() -> dict[str, Any]:
    with log_context(phase="studio"):
        manifest = load_workspace()
        registry = get_org_registry_service()
        orgs = organizations_payload(manifest)
        statuses = []
        for org in orgs:
            oid = org["id"]
            if not _is_org_allowed(oid):
                continue
            st = registry.org_runtime_status(oid)
            st_dict = st.to_dict()
            statuses.append({
                **org,
                **st_dict,
                "query_allowed": not registry.is_org_stopped(oid),
                "runtime_error": registry.get_runtime_error(oid),
                "collection_count": st.total_collections,
            })
        allowed_org_ids = {org["id"] for org in statuses}
        running_org_ids = registry.running_org_ids_for_scope(allowed_org_ids)
        active_org_id = registry.active_org_id()
        if active_org_id not in allowed_org_ids:
            active_org_id = None
        return {
            "organizations": statuses,
            "running_org_ids": running_org_ids,
            "active_org_id": active_org_id,
        }


@router.post("", responses=merge_responses(RESPONSE_400))
async def create_organization_api(
    req: CreateOrganizationRequest,
    _: Annotated[None, Depends(require_admin)],
) -> dict[str, Any]:
    with log_context(phase="studio"):
        try:
            manifest, record, root = create_organization(
                display_name=req.display_name,
                storage_profile=req.storage_profile,
                org_id=req.org_id,
            )
        except ValueError as exc:
            raise_from_exception(exc, status_code=400, fallback_detail="Request could not be processed.")
        from local_rag.vectorstore.chroma_client import provision_org_chroma

        provision_org_chroma(record.id)
        log.info(f"Organization created id={record.id}")
        return {
            "organization": record.to_dict(),
            "root_node_id": root.id,
            "structure": build_structure_response(manifest, org_id=record.id),
        }


@router.patch("/{org_id}", responses=merge_responses(RESPONSE_400, RESPONSE_404))
async def patch_organization_api(org_id: str, req: UpdateOrganizationRequest) -> dict[str, Any]:
    assert_caller_may_access_org(org_id)
    with log_context(phase="studio"):
        try:
            record = update_organization_record(
                org_id,
                display_name=req.display_name,
                storage_profile=req.storage_profile,
            )
        except ValueError as exc:
            raise_from_exception(exc, status_code=404, fallback_detail="Request could not be processed.")
        manifest = load_workspace()
        return {
            "organization": record.to_dict(),
            "structure": build_structure_response(manifest, org_id=org_id),
        }


@router.delete("/{org_id}", responses=merge_responses(RESPONSE_400, RESPONSE_404))
async def delete_organization_api(org_id: str, req: DeleteOrganizationRequest) -> dict[str, Any]:
    assert_caller_may_access_org(org_id)
    with log_context(phase="studio"):
        if not req.confirm:
            raise HTTPException(status_code=400, detail="Set confirm=true to delete organization.")
        registry = get_org_registry_service()
        if registry.is_org_running(org_id):
            registry.stop_org(org_id)
        try:
            removed = delete_organization(org_id, hard_projects=req.hard_projects)
        except ValueError as exc:
            raise_from_exception(exc, status_code=404, fallback_detail="Request could not be processed.")
        from local_rag.vectorstore.chroma_client import deprovision_org_chroma

        deprovision_org_chroma(org_id)
        return {"org_id": org_id, "removed_project_ids": removed}


@router.post("/{org_id}/activate", responses=_ORG_ROUTE_RESPONSES)
async def activate_organization(org_id: str) -> dict[str, Any]:
    assert_caller_may_access_org(org_id)
    registry = get_org_registry_service()
    try:
        registry.activate_org(org_id, stop_previous=False)
    except KeyError as exc:
        raise_from_exception(exc, status_code=404, fallback_detail="Request could not be processed.")
    return {"active_org_id": org_id}


@router.post("/{org_id}/start", responses=merge_responses(RESPONSE_403, RESPONSE_404, RESPONSE_409))
async def start_organization(org_id: str) -> dict[str, Any]:
    assert_caller_may_access_org(org_id)
    registry = get_org_registry_service()
    try:
        status = registry.start_org(org_id)
    except KeyError as exc:
        raise_from_exception(exc, status_code=404, fallback_detail="Request could not be processed.")
    except RuntimeError as exc:
        from local_rag.ingest.errors import DimensionMismatch

        if isinstance(exc, DimensionMismatch):
            registry.set_runtime_error(org_id, str(exc))
            raise_from_exception(exc, status_code=409, fallback_detail="Request could not be processed.")
        raise
    registry.clear_runtime_error(org_id)
    return status.to_dict()


@router.post("/{org_id}/stop", responses=_ORG_ROUTE_RESPONSES)
async def stop_organization(org_id: str) -> dict[str, Any]:
    assert_caller_may_access_org(org_id)
    registry = get_org_registry_service()
    try:
        status = registry.stop_org(org_id)
    except KeyError as exc:
        raise_from_exception(exc, status_code=404, fallback_detail="Request could not be processed.")
    return status.to_dict()


@router.get("/{org_id}/runtime-status", responses=_ORG_ROUTE_RESPONSES)
async def organization_runtime_status(org_id: str) -> dict[str, Any]:
    assert_caller_may_access_org(org_id)
    manifest = load_workspace()
    if manifest.organization_by_id(org_id) is None:
        raise HTTPException(status_code=404, detail=f"Organization not found: {org_id}")
    return get_org_registry_service().org_runtime_status(org_id).to_dict()


@router.get("/{org_id}/connection-details", responses=_ORG_ROUTE_RESPONSES)
async def organization_connection_details(org_id: str, request: Request) -> dict[str, Any]:
    """API + MCP connection strings for operators (Dashboard copy panel)."""
    assert_caller_may_access_org(org_id)
    if load_workspace().organization_by_id(org_id) is None:
        raise HTTPException(status_code=404, detail=f"Organization not found: {org_id}")
    try:
        base = str(request.base_url).rstrip("/")
        return build_org_connection_details(org_id, api_base=base)
    except ValueError as exc:
        raise_from_exception(exc, status_code=404, fallback_detail="Request could not be processed.")


@router.get("/{org_id}/projects", responses=_ORG_ROUTE_RESPONSES)
async def organization_projects(org_id: str) -> dict[str, Any]:
    assert_caller_may_access_org(org_id)
    if load_workspace().organization_by_id(org_id) is None:
        raise HTTPException(status_code=404, detail=f"Organization not found: {org_id}")
    return {"org_id": org_id, "project_ids": project_ids_for_org(org_id)}


@router.post("/{org_id}/retag", responses=_ORG_ROUTE_RESPONSES)
async def retag_organization(org_id: str) -> dict[str, Any]:
    assert_caller_may_access_org(org_id)
    if load_workspace().organization_by_id(org_id) is None:
        raise HTTPException(status_code=404, detail=f"Organization not found: {org_id}")
    from local_rag.org.metadata_ops import retag_project_ids
    pids = project_ids_for_org(org_id)
    result = retag_project_ids(pids)
    return {"org_id": org_id, **result}


@router.get("/{org_id}/stats", responses=_ORG_ROUTE_RESPONSES)
async def organization_stats(org_id: str) -> dict[str, Any]:
    assert_caller_may_access_org(org_id)
    if load_workspace().organization_by_id(org_id) is None:
        raise HTTPException(status_code=404, detail=f"Organization not found: {org_id}")
    return {"org_id": org_id, **org_chunk_stats(org_id)}


@router.get("/{org_id}/kb-revision", responses=_ORG_ROUTE_RESPONSES)
async def organization_kb_revision(org_id: str) -> dict[str, Any]:
    assert_caller_may_access_org(org_id)
    if load_workspace().organization_by_id(org_id) is None:
        raise HTTPException(status_code=404, detail=f"Organization not found: {org_id}")
    from local_rag.vectorstore.revision import read_kb_revision_marker

    return {"org_id": org_id, "kb_revision": read_kb_revision_marker()}


@router.get("/{org_id}/troubleshoot", responses=_ORG_ROUTE_RESPONSES)
async def troubleshoot_organization(
    org_id: str,
    q: str = "",
    project_id: str | None = None,
) -> dict[str, Any]:
    assert_caller_may_access_org(org_id)
    if load_workspace().organization_by_id(org_id) is None:
        raise HTTPException(status_code=404, detail=f"Organization not found: {org_id}")
    from api.services.org_troubleshoot import troubleshoot_org_search

    return troubleshoot_org_search(org_id, q, project_id=project_id)
