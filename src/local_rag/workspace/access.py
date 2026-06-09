"""Project-level RBAC gates for search and generation."""

from __future__ import annotations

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
        raise AccessDeniedError(f"Read access denied for project {project_id!r}.")
