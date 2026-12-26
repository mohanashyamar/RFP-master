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
from api.deps.org_role import (
    assert_caller_may_assign_org_role,
    assert_caller_may_modify_org_member,
    require_org_admin,
    require_org_members_admin,
    require_org_reader,
)
from api.openapi_responses import RESPONSE_400, RESPONSE_403, RESPONSE_404, RESPONSE_409, RESPONSE_503, merge_responses

_ORG_ROUTE_RESPONSES = merge_responses(RESPONSE_403, RESPONSE_404)
from api.services.org_connection import build_org_connection_details
from api.services.org_runtime import get_org_registry_service
from local_rag.logger import log, log_context
from local_rag.security.api_key_registry import get_request_api_key_scope
from local_rag.security.request_principal import get_request_principal
from local_rag.workspace.loader import load_workspace
from local_rag.workspace.org import (
    create_organization,
    delete_organization,
    organizations_payload,
    project_ids_for_org,
    rollback_created_organization,
    update_organization_record,
)
from local_rag.org.chunk_stats import org_chunk_stats
from local_rag.workspace.operations import build_structure_response

router = APIRouter(prefix="/api/organizations", tags=["organizations"])

_ORG_MEMBER_POSTGRES_REQUIRED_MSG = "Org member management requires PROJECT_STORE=postgres."


def _require_postgres_for_org_members() -> None:
    from local_rag.db.postgres import is_postgres_store_enabled

    if not is_postgres_store_enabled():
        raise HTTPException(status_code=501, detail=_ORG_MEMBER_POSTGRES_REQUIRED_MSG)


def _is_org_allowed(org_id: str) -> bool:
    scope = get_request_api_key_scope()
    if scope is not None:
        if "*" in scope:
            return True
        return org_id in scope
    principal = get_request_principal()
    if principal is not None:
        if principal.is_platform_admin:
            return True
        from api.deps.org_role import resolve_effective_org_role

        return resolve_effective_org_role(org_id) is not None
    return True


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
            from local_rag.db.organization_store import is_org_active

            if not is_org_active(oid):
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
        return {
            "organizations": statuses,
            "running_org_ids": running_org_ids,
        }


@router.post("", responses=merge_responses(RESPONSE_400, RESPONSE_503))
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
            raise_from_exception(exc, status_code=400)
        from local_rag.org.vector_lifecycle import provision_org_vector_backend

        try:
            provision_org_vector_backend(record.id)
        except Exception as exc:
            log.error(
                "Organization vector provisioning failed; rolling back org_id=%s error=%s",
                record.id,
                exc,
            )
            rollback_created_organization(record.id)
            raise HTTPException(
                status_code=503,
                detail="Organization vector store provisioning failed. No partial organization state was kept.",
            ) from exc
        principal = get_request_principal()
        actor = getattr(principal, "user_id", None) if principal else None
        log.info("Organization created org_id=%s actor=%s", record.id, actor or "api-key")
        return {
            "organization": record.to_dict(),
            "root_node_id": root.id,
            "structure": build_structure_response(manifest, org_id=record.id),
        }


@router.patch("/{org_id}", responses=merge_responses(RESPONSE_400, RESPONSE_404))
async def patch_organization_api(org_id: str, req: UpdateOrganizationRequest) -> dict[str, Any]:
    assert_caller_may_access_org(org_id)
    require_org_admin(org_id)
    with log_context(phase="studio"):
        try:
            record = update_organization_record(
                org_id,
                display_name=req.display_name,
                storage_profile=req.storage_profile,
            )
        except ValueError as exc:
            status = 404 if "not found" in str(exc).lower() else 400
            raise_from_exception(exc, status_code=status)
        principal = get_request_principal()
        actor = getattr(principal, "user_id", None) if principal else None
        log.info("Organization updated org_id=%s actor=%s", org_id, actor or "api-key")
        manifest = load_workspace()
        return {
            "organization": record.to_dict(),
            "structure": build_structure_response(manifest, org_id=org_id),
        }


@router.delete("/{org_id}", responses=merge_responses(RESPONSE_400, RESPONSE_403, RESPONSE_404))
async def delete_organization_api(
    org_id: str,
    req: DeleteOrganizationRequest,
    _: Annotated[None, Depends(require_admin)],
) -> dict[str, Any]:
    with log_context(phase="studio"):
        if not req.confirm:
            raise HTTPException(status_code=400, detail="Set confirm=true to delete organization.")
        principal = get_request_principal()
        actor = getattr(principal, "user_id", None) if principal else None
        log.info("Organization delete initiated org_id=%s hard_projects=%s actor=%s", org_id, req.hard_projects, actor or "api-key")
        registry = get_org_registry_service()
        if registry.is_org_running(org_id):
            registry.stop_org(org_id)
        from local_rag.workspace.org import delete_organization_with_report

        try:
            removed, cleanup_errors = delete_organization_with_report(org_id, hard_projects=req.hard_projects)
        except ValueError as exc:
            log.warning("Organization delete failed: not found org_id=%s actor=%s", org_id, actor or "api-key")
            raise_from_exception(exc, status_code=404)
        log.info("Organization deleted org_id=%s removed_projects=%d actor=%s", org_id, len(removed), actor or "api-key")
        return {
            "org_id": org_id,
            "removed_project_ids": removed,
            "cleanup_errors": cleanup_errors,
        }


@router.post("/{org_id}/start", responses=merge_responses(RESPONSE_403, RESPONSE_404, RESPONSE_409))
async def start_organization(org_id: str) -> dict[str, Any]:
    assert_caller_may_access_org(org_id)
    require_org_admin(org_id)
    registry = get_org_registry_service()
    try:
        status = registry.start_org(org_id)
    except KeyError as exc:
        raise_from_exception(exc, status_code=404)
    except RuntimeError as exc:
        from local_rag.ingest.errors import DimensionMismatch

        if isinstance(exc, DimensionMismatch):
            log.warning("Organization start failed: dimension mismatch org_id=%s error=%s", org_id, exc)
            registry.set_runtime_error(org_id, str(exc))
            raise_from_exception(exc, status_code=409)
        raise
    registry.clear_runtime_error(org_id)
    log.info("Organization started org_id=%s", org_id)
    return status.to_dict()


@router.post("/{org_id}/stop", responses=_ORG_ROUTE_RESPONSES)
async def stop_organization(org_id: str) -> dict[str, Any]:
    assert_caller_may_access_org(org_id)
    require_org_admin(org_id)
    registry = get_org_registry_service()
    try:
        status = registry.stop_org(org_id)
    except KeyError as exc:
        raise_from_exception(exc, status_code=404)
    log.info("Organization stopped org_id=%s", org_id)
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
        from local_rag.security.request_principal import get_request_principal

        principal = get_request_principal()
        user_id = principal.user_id if principal is not None else None
        return build_org_connection_details(org_id, api_base=base, user_id=user_id)
    except ValueError as exc:
        raise_from_exception(exc, status_code=404)


@router.get("/{org_id}/projects", responses=_ORG_ROUTE_RESPONSES)
async def organization_projects(org_id: str) -> dict[str, Any]:
    assert_caller_may_access_org(org_id)
    if load_workspace().organization_by_id(org_id) is None:
        raise HTTPException(status_code=404, detail=f"Organization not found: {org_id}")
    return {"org_id": org_id, "project_ids": project_ids_for_org(org_id)}


@router.post("/{org_id}/retag", responses=_ORG_ROUTE_RESPONSES)
async def retag_organization(org_id: str) -> dict[str, Any]:
    assert_caller_may_access_org(org_id)
    require_org_admin(org_id)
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
    from local_rag.ingest.org_quota import ingest_org_chunk_quota

    stats = org_chunk_stats(org_id)
    quota = int(ingest_org_chunk_quota(org_id) or 0)
    chunk_count = int(stats.get("chunk_count", 0) or 0)
    utilization = round((chunk_count / quota) * 100.0, 2) if quota > 0 else None
    return {
        "org_id": org_id,
        **stats,
        "chunk_quota": quota if quota > 0 else None,
        "quota_utilization_pct": utilization,
    }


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


class OrgMemberRecord(BaseModel):
    user_id: str
    email: str
    display_name: str | None = None
    role: str


class OrgMemberUpsertRequest(BaseModel):
    user_id: str = Field(..., min_length=1)
    role: str = Field(default="member", min_length=1, max_length=32)


class ReplaceOrgMembersRequest(BaseModel):
    members: list[OrgMemberUpsertRequest] = Field(default_factory=list)


class InviteOrgMemberRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=254)
    role: str = Field(default="member", min_length=1, max_length=32)
    password: str | None = Field(default=None, max_length=128)
    display_name: str | None = Field(default=None, max_length=128)
    provision_mcp_key: bool = Field(default=False)


@router.post(
    "/{org_id}/members/invite",
    status_code=201,
    responses=merge_responses(RESPONSE_400, RESPONSE_403, RESPONSE_404, RESPONSE_409),
)
async def invite_organization_member(org_id: str, req: InviteOrgMemberRequest) -> dict[str, Any]:
    """Create a pending invitation. Password and MCP key fields are ignored."""
    assert_caller_may_access_org(org_id)
    require_org_members_admin(org_id)
    assert_caller_may_assign_org_role(org_id, req.role)
    from api.services.org_invitation_service import InvitationRejected, create_org_invitation

    _require_postgres_for_org_members()
    principal = get_request_principal()
    actor = getattr(principal, "user_id", None) if principal else None
    try:
        return create_org_invitation(
            org_id,
            email=str(req.email),
            role=req.role,
            invited_by=actor,
        )
    except InvitationRejected as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.get("/{org_id}/members", responses=_ORG_ROUTE_RESPONSES)
async def list_organization_members(org_id: str) -> dict[str, Any]:
    assert_caller_may_access_org(org_id)
    require_org_members_admin(org_id)
    from local_rag.security.user_store import list_org_members

    _require_postgres_for_org_members()
    members = list_org_members(org_id)
    return {"org_id": org_id, "members": members}


@router.put("/{org_id}/members", responses=merge_responses(RESPONSE_400, RESPONSE_403, RESPONSE_404))
async def replace_organization_members(org_id: str, req: ReplaceOrgMembersRequest) -> dict[str, Any]:
    assert_caller_may_access_org(org_id)
    require_org_members_admin(org_id)
    from local_rag.security.org_role_permissions import normalize_user_org_role_for_org
    from local_rag.security.user_store import (
        get_user_by_id,
        list_org_members,
        remove_user_org_grant,
        upsert_user_org_grant,
    )

    _require_postgres_for_org_members()
    if load_workspace().organization_by_id(org_id) is None:
        raise HTTPException(status_code=404, detail=f"Organization not found: {org_id}")
    from local_rag.db.org_invitation_store import has_accepted_invitation
    from local_rag.security.org_roles import USER_ORG_ROLE_ADMIN

    principal = get_request_principal()
    actor = getattr(principal, "user_id", None) if principal else None
    is_platform_admin = bool(getattr(principal, "is_platform_admin", False)) if principal else False
    current = {str(member["user_id"]): member for member in list_org_members(org_id)}
    desired_ids = {item.user_id for item in req.members}

    normalized_desired: list[tuple[str, str, object]] = []
    for item in req.members:
        user_obj = get_user_by_id(item.user_id)
        if item.user_id not in current and not is_platform_admin:
            # Uniform 403 prevents cross-tenant user UUID existence oracle (404 vs 403).
            if user_obj is None or not has_accepted_invitation(org_id, user_obj.email):
                raise HTTPException(
                    status_code=403,
                    detail="New members must accept an invitation before being added. Use the invitation endpoint instead.",
                )
        if user_obj is None:
            raise HTTPException(status_code=404, detail=f"User not found: {item.user_id}")
        try:
            role = normalize_user_org_role_for_org(item.role, org_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        existing_member = current.get(item.user_id)
        existing_role = str(existing_member.get("role") or "") if existing_member is not None else None
        if existing_role != role:
            assert_caller_may_modify_org_member(
                org_id,
                target_user_id=item.user_id,
                current_role=existing_role,
                desired_role=role,
            )
        normalized_desired.append((item.user_id, role, user_obj))

    removed_ids = sorted(current.keys() - desired_ids)
    for removed_uid in removed_ids:
        assert_caller_may_modify_org_member(
            org_id,
            target_user_id=removed_uid,
            current_role=str(current[removed_uid].get("role") or ""),
            desired_role=None,
        )

    current_admin_ids = {
        uid for uid, member in current.items() if str(member.get("role") or "") == USER_ORG_ROLE_ADMIN
    }
    desired_admin_ids = {
        uid for uid, role, _ in normalized_desired if role == USER_ORG_ROLE_ADMIN
    }
    if current_admin_ids and not desired_admin_ids:
        raise HTTPException(
            status_code=400,
            detail="Cannot remove or demote the last organization administrator.",
        )
    for user_id in removed_ids:
        from local_rag.security.personal_api_keys import revoke_personal_api_keys_for_user_org

        revoke_personal_api_keys_for_user_org(user_id, org_id, actor_user_id=actor)
        remove_user_org_grant(user_id, org_id)
    if removed_ids:
        log.info("Org members removed org_id=%s removed=%s actor=%s", org_id, removed_ids, actor or "api-key")
    updated: list[dict[str, str | None]] = []
    for item in req.members:
        if get_user_by_id(item.user_id) is None:
            raise HTTPException(status_code=404, detail=f"User not found: {item.user_id}")
        role = normalize_user_org_role_for_org(item.role, org_id)
        upsert_user_org_grant(item.user_id, org_id, role)
        user = get_user_by_id(item.user_id)
        updated.append(
            {
                "user_id": item.user_id,
                "email": user.email if user is not None else "",
                "display_name": user.display_name if user is not None else None,
                "role": role,
            }
        )
    log.info("Org members replaced org_id=%s total=%d actor=%s", org_id, len(updated), actor or "api-key")
    return {"org_id": org_id, "members": updated}

@router.get("/{org_id}/data-export", responses=merge_responses(RESPONSE_403, RESPONSE_404))
async def export_organization_data(org_id: str) -> dict[str, Any]:
    """GDPR tenant data export: org metadata, members, projects, and uploaded document inventory."""
    from datetime import datetime, timezone
    from local_rag.db.postgres import is_postgres_store_enabled
    from local_rag.project.loader import load_manifest, project_dir
    from local_rag.workspace.org import project_ids_for_org

    assert_caller_may_access_org(org_id)
    require_org_admin(org_id)
    ws = load_workspace()
    record = ws.organization_by_id(org_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"Organization not found: {org_id}")

    members: list[dict[str, Any]] = []
    if is_postgres_store_enabled():
        try:
            from local_rag.db.membership_store import list_org_members

            for member in list_org_members(org_id):
                members.append(
                    {
                        "user_id": getattr(member, "user_id", None),
                        "email": getattr(member, "email", None),
                        "role": getattr(member, "role", None),
                    }
                )
        except Exception as exc:
            log.warning("[gdpr] Could not export org members org_id=%s: %s", org_id, exc)

    projects_export: list[dict[str, Any]] = []
    for pid in project_ids_for_org(org_id):
        manifest = load_manifest(pid)
        uploads_root = project_dir(pid) / "uploads"
        files_inventory: list[dict[str, Any]] = []
        if uploads_root.is_dir():
            for fp in sorted(uploads_root.rglob("*")):
                if fp.is_file():
                    stat = fp.stat()
                    files_inventory.append(
                        {
                            "path": str(fp.relative_to(uploads_root)),
                            "size_bytes": stat.st_size,
                        }
                    )
        projects_export.append(
            {
                "project_id": pid,
                "display_name": manifest.display_name if manifest else pid,
                "manifest": manifest.to_dict() if manifest else None,
                "uploaded_files": files_inventory,
            }
        )

    return {
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "organization": {
            "id": record.id,
            "display_name": record.display_name,
            "storage_profile": record.storage_profile,
        },
        "members": members,
        "projects": projects_export,
    }
