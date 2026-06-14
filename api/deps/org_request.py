"""FastAPI adapters for kernel org request scope (``org_request_scope``)."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Annotated, Iterator

from fastapi import Header, HTTPException

from api.deps.api_key_scope import assert_caller_may_access_org
from api.deps.org_role import require_org_admin, require_org_ingest_admin, require_org_members_admin, require_org_reader, require_org_settings_admin
from api.deps.structure_completeness import require_org_structure_complete
from local_rag.org.request_scope import OrgScopeContext, org_request_scope

_LEGACY_ORG_REQUIRED_DETAIL = (
    "Global access without organization scope is removed. "
    "Use POST /api/organizations/{org_id}/search or send header X-Org-Id."
)


def require_org_path_reader(org_id: str) -> str:
    """Validate path ``org_id`` for read/query routes; return validated id."""
    assert_caller_may_access_org(org_id)
    require_org_reader(org_id)
    require_org_structure_complete(org_id)
    return org_id


def require_org_path_ingest_admin(org_id: str) -> str:
    """Validate path ``org_id`` for ingest-config routes; return validated id."""
    assert_caller_may_access_org(org_id)
    require_org_ingest_admin(org_id)
    return org_id


def require_org_path_settings_admin(org_id: str) -> str:
    """Validate path ``org_id`` for org settings routes; return validated id."""
    assert_caller_may_access_org(org_id)
    require_org_settings_admin(org_id)
    return org_id


def require_org_path_members_admin(org_id: str) -> str:
    """Validate path ``org_id`` for member-management routes; return validated id."""
    assert_caller_may_access_org(org_id)
    require_org_members_admin(org_id)
    return org_id


def require_org_path_admin(org_id: str) -> str:
    """Validate path ``org_id`` for org-admin routes; return validated id."""
    assert_caller_may_access_org(org_id)
    require_org_admin(org_id)
    return org_id


def legacy_org_from_header(
    x_org_id: Annotated[str | None, Header(alias="X-Org-Id")] = None,
) -> str:
    """Require ``X-Org-Id`` for legacy /api/search and /api/generate routes."""
    org_id = (x_org_id or "").strip()
    if not org_id:
        raise HTTPException(status_code=410, detail=_LEGACY_ORG_REQUIRED_DETAIL)
    assert_caller_may_access_org(org_id)
    return org_id


@contextmanager
def org_scoped_execution(
    org_id: str,
    *,
    scope_node_id: str | None = None,
    warm: bool = True,
) -> Iterator[OrgScopeContext]:
    """Establish active org context for one HTTP handler (same as MCP tools)."""
    with org_request_scope(org_id, scope_node_id=scope_node_id, warm=warm) as scope:
        yield scope
