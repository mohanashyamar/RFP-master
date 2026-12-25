"""FastAPI dependencies for organization-scoped routes."""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import Header, Query

from api.deps.api_key_scope import assert_caller_may_access_org
from api.deps.org_role import require_org_admin, require_org_member, require_org_reader
from api.errors import raise_from_exception
from local_rag.logger import log
from local_rag.org.context import set_active_org_id
from local_rag.org.isolation import (
    OrgIsolationError,
    assert_org_id,
    assert_project_in_org,
    effective_org_id,
)

ORG_SCOPE_QUERY_DESCRIPTION = "Organization scope"


@dataclass(frozen=True)
class ProjectOrgScope:
    """Validated project route binding with canonical organization id."""

    project_id: str
    org_id: str


def resolve_org_id(
    org_id: str | None = Query(default=None, description=ORG_SCOPE_QUERY_DESCRIPTION),
    x_org_id: str | None = Header(default=None, alias="X-Org-Id"),
) -> str:
    oid = effective_org_id(org_id or x_org_id)
    try:
        return assert_org_id(oid)
    except OrgIsolationError as exc:
        raise_from_exception(exc, status_code=400)


def resolve_authorized_org_id(
    org_id: str | None = Query(default=None, description=ORG_SCOPE_QUERY_DESCRIPTION),
    x_org_id: str | None = Header(default=None, alias="X-Org-Id"),
) -> str:
    oid = resolve_org_id(org_id=org_id, x_org_id=x_org_id)
    return assert_caller_may_access_org(oid)


def resolve_authorized_org_reader_id(
    org_id: str | None = Query(default=None, description=ORG_SCOPE_QUERY_DESCRIPTION),
    x_org_id: str | None = Header(default=None, alias="X-Org-Id"),
) -> str:
    oid = resolve_authorized_org_id(org_id=org_id, x_org_id=x_org_id)
    require_org_reader(oid)
    return oid


def resolve_authorized_org_admin_id(
    org_id: str | None = Query(default=None, description=ORG_SCOPE_QUERY_DESCRIPTION),
    x_org_id: str | None = Header(default=None, alias="X-Org-Id"),
) -> str:
    oid = resolve_authorized_org_id(org_id=org_id, x_org_id=x_org_id)
    require_org_admin(oid)
    return oid


def resolve_authorized_org_member_id(
    org_id: str | None = Query(default=None, description=ORG_SCOPE_QUERY_DESCRIPTION),
    x_org_id: str | None = Header(default=None, alias="X-Org-Id"),
) -> str:
    oid = resolve_authorized_org_id(org_id=org_id, x_org_id=x_org_id)
    require_org_member(oid)
    return oid


def bind_active_org(org_id: str) -> str:
    """Set active org context for the request (does not stop other running orgs)."""
    try:
        assert_org_id(org_id)
    except OrgIsolationError as exc:
        raise_from_exception(exc, status_code=400)
    set_active_org_id(org_id)
    from local_rag.runtime.bootstrap import load_org_dotenv

    load_org_dotenv(org_id)
    return org_id


def validate_project_org_access(
    project_id: str,
    org_id: str | None = None,
    x_org_id: str | None = Header(default=None, alias="X-Org-Id"),
) -> str:
    """Validate org access and project membership; return validated ``org_id``."""
    oid = effective_org_id(org_id or x_org_id)
    try:
        oid = assert_org_id(oid)
    except OrgIsolationError as exc:
        log.warning("[security] Project-org isolation rejected project_id=%s org=%s", project_id, oid)
        raise_from_exception(exc, status_code=403)
    assert_caller_may_access_org(oid)
    try:
        assert_project_in_org(project_id, oid)
        set_active_org_id(oid)
        from local_rag.runtime.bootstrap import load_org_dotenv

        load_org_dotenv(oid)
    except OrgIsolationError as exc:
        log.warning("[security] Project-org isolation rejected project_id=%s org=%s", project_id, oid)
        raise_from_exception(exc, status_code=403)
    return oid


def require_validated_org_for_project(
    project_id: str,
    org_id: str | None = None,
    x_org_id: str | None = Header(default=None, alias="X-Org-Id"),
) -> str:
    """FastAPI dependency: validated org id for a project-scoped route."""
    return validate_project_org_access(project_id, org_id=org_id, x_org_id=x_org_id)


def require_project_in_org(
    project_id: str,
    org_id: str | None = None,
    x_org_id: str | None = Header(default=None, alias="X-Org-Id"),
) -> str:
    """Validate caller may access the org and ``project_id`` belongs to it."""
    validate_project_org_access(project_id, org_id=org_id, x_org_id=x_org_id)
    return project_id


def require_project_reader_in_org(
    project_id: str,
    org_id: str | None = None,
    x_org_id: str | None = Header(default=None, alias="X-Org-Id"),
) -> str:
    """Validate org access and read-capable org role for the project."""
    oid = validate_project_org_access(project_id, org_id=org_id, x_org_id=x_org_id)
    require_org_reader(oid)
    return project_id


def require_project_org_scope_for_reader(
    project_id: str,
    org_id: str | None = None,
    x_org_id: str | None = Header(default=None, alias="X-Org-Id"),
) -> ProjectOrgScope:
    """Validate org access, read role, and return canonical project/org binding."""
    oid = validate_project_org_access(project_id, org_id=org_id, x_org_id=x_org_id)
    require_org_reader(oid)
    return ProjectOrgScope(project_id=project_id, org_id=oid)


def require_project_org_scope_for_member(
    project_id: str,
    org_id: str | None = None,
    x_org_id: str | None = Header(default=None, alias="X-Org-Id"),
) -> ProjectOrgScope:
    """Validate org access, write role, and return canonical project/org binding."""
    oid = validate_project_org_access(project_id, org_id=org_id, x_org_id=x_org_id)
    require_org_member(oid)
    return ProjectOrgScope(project_id=project_id, org_id=oid)


def require_project_member_in_org(
    project_id: str,
    org_id: str | None = None,
    x_org_id: str | None = Header(default=None, alias="X-Org-Id"),
) -> str:
    """Validate org access and write-capable org role for the project."""
    return require_project_org_scope_for_member(
        project_id,
        org_id=org_id,
        x_org_id=x_org_id,
    ).project_id


def require_project_admin_in_org(
    project_id: str,
    org_id: str | None = None,
    x_org_id: str | None = Header(default=None, alias="X-Org-Id"),
) -> str:
    """Validate org access and structure-admin role for the project."""
    oid = validate_project_org_access(project_id, org_id=org_id, x_org_id=x_org_id)
    require_org_admin(oid)
    return project_id
