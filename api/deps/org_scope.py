"""FastAPI dependencies for organization-scoped routes."""

from __future__ import annotations

from fastapi import Header, HTTPException, Query

from api.deps.api_key_scope import assert_caller_may_access_org
from local_rag.org.context import get_active_org_id, set_active_org_id
from local_rag.org.isolation import (
    OrgIsolationError,
    assert_org_id,
    assert_project_in_org,
    effective_org_id,
)


def resolve_org_id(
    org_id: str | None = Query(default=None, description="Organization scope"),
    x_org_id: str | None = Header(default=None, alias="X-Org-Id"),
) -> str:
    oid = effective_org_id(org_id or x_org_id)
    try:
        return assert_org_id(oid)
    except OrgIsolationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def resolve_authorized_org_id(
    org_id: str | None = Query(default=None, description="Organization scope"),
    x_org_id: str | None = Header(default=None, alias="X-Org-Id"),
) -> str:
    oid = resolve_org_id(org_id=org_id, x_org_id=x_org_id)
    return assert_caller_may_access_org(oid)


def bind_active_org(org_id: str) -> str:
    """Set active org context for the request (does not stop other running orgs)."""
    try:
        assert_org_id(org_id)
    except OrgIsolationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    set_active_org_id(org_id)
    return org_id


def require_project_in_org(
    project_id: str,
    org_id: str | None = None,
    x_org_id: str | None = Header(default=None, alias="X-Org-Id"),
) -> str:
    """Validate ``project_id`` belongs to the resolved organization."""
    oid = effective_org_id(org_id or x_org_id)
    try:
        assert_org_id(oid)
        assert_project_in_org(project_id, oid)
        set_active_org_id(oid)
    except OrgIsolationError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    return project_id
