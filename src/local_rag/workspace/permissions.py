"""Workspace node permissions (RBAC post-MVP stub)."""

from __future__ import annotations

from local_rag.workspace.schema import StructureNode


def check_node_permission(
    node: StructureNode,
    *,
    action: str = "read",
    principal: str | None = None,
) -> bool:
    """
    Return whether ``principal`` may perform ``action`` on ``node``.

    Permissions on ``StructureNode.permissions`` are persisted but not enforced yet.
    Always returns ``True`` until RBAC is implemented.
    """
    _ = node, action, principal
    return True
