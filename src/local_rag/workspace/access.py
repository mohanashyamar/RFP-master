"""Project-level RBAC gates for search and generation."""

from __future__ import annotations

from local_rag.logger import log
from local_rag.org.storage import structure_node_for_project
from local_rag.security.request_principal import RequestPrincipal, get_request_principal
from local_rag.workspace.loader import load_workspace
from local_rag.workspace.permissions import check_node_permission


class AccessDeniedError(PermissionError):
    """Raised when the caller lacks permission on a workspace node."""


def assert_project_read_access(
    project_id: str,
    *,
    principal: RequestPrincipal | None = None,
) -> None:
    """Verify the caller may read/search the given collection project."""
    ws = load_workspace()
    _org_id, node_id = structure_node_for_project(project_id, ws)
    if not node_id:
        return
    node = ws.node_by_id(node_id)
    if node is None:
        return
    actor = principal if principal is not None else get_request_principal()
    allowed = check_node_permission(
        node,
        action="read",
        principal=actor.user_id if actor is not None else None,
        is_platform_admin=bool(actor and actor.is_platform_admin),
    )
    if not allowed:
        principal_id = actor.user_id if actor is not None else "anonymous"
        log.warning(
            "[security] Workspace access denied project=%s principal=%s action=read",
            project_id,
            principal_id,
        )
        raise AccessDeniedError(f"Read access denied for project {project_id!r}.")


def project_has_read_access(
    project_id: str,
    *,
    principal: RequestPrincipal | None = None,
) -> bool:
    """Return whether the caller may read/search the given collection project."""
    try:
        assert_project_read_access(project_id, principal=principal)
    except AccessDeniedError:
        return False
    return True


def assert_project_write_access(
    project_id: str,
    *,
    principal: RequestPrincipal | None = None,
) -> None:
    """Verify the caller may mutate content in the given collection project."""
    ws = load_workspace()
    org_id, node_id = structure_node_for_project(project_id, ws)
    if not node_id:
        return
    node = ws.node_by_id(node_id)
    if node is None:
        return
    actor = principal if principal is not None else get_request_principal()
    if actor is None and _api_key_grants_project_write(org_id):
        return
    allowed = check_node_permission(
        node,
        action="write",
        principal=actor.user_id if actor is not None else None,
        is_platform_admin=bool(actor and actor.is_platform_admin),
    )
    if not allowed:
        principal_id = actor.user_id if actor is not None else "anonymous"
        log.warning(
            "[security] Workspace access denied project=%s principal=%s action=write",
            project_id,
            principal_id,
        )
        raise AccessDeniedError(f"Write access denied for project {project_id!r}.")


def _api_key_grants_project_write(org_id: str | None) -> bool:
    """True when the current API key has org-level write access for ``org_id``."""
    oid = (org_id or "").strip()
    if not oid:
        return False
    from local_rag.security.api_key_registry import (
        get_request_api_key_org_roles,
        get_request_api_key_scope,
    )
    from local_rag.security.org_roles import api_key_role_can_write

    scope = get_request_api_key_scope()
    if scope is not None and "*" in scope:
        return True
    api_roles = get_request_api_key_org_roles()
    if api_roles is not None and oid in api_roles:
        return api_key_role_can_write(api_roles[oid])
    if scope is not None and oid in scope:
        return True
    return False


def filter_projects_with_read_access(
    project_ids: list[str],
    *,
    principal: RequestPrincipal | None = None,
) -> list[str]:
    """Drop projects the caller is not authorized to read."""
    return [
        project_id
        for project_id in project_ids
        if project_has_read_access(project_id, principal=principal)
    ]
