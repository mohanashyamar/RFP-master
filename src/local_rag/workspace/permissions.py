"""Workspace node permissions (RBAC)."""

from __future__ import annotations

from local_rag.workspace.schema import StructureNode


def _normalize_action(action: str) -> str:
    return (action or "read").strip().lower()


def _allowed_principals(raw: object) -> frozenset[str]:
    if not isinstance(raw, list):
        return frozenset()
    return frozenset(str(item).strip() for item in raw if str(item).strip())


def check_node_permission(
    node: StructureNode,
    *,
    action: str = "read",
    principal: str | None = None,
    is_platform_admin: bool = False,
) -> bool:
    """
    Return whether ``principal`` may perform ``action`` on ``node``.

    Empty ``node.permissions`` means open access (backward compatible).
    When permissions are configured, unauthenticated callers are denied.
    """
    if is_platform_admin:
        return True
    perms = node.permissions if isinstance(node.permissions, dict) else {}
    if not perms:
        return True
    allowed = _allowed_principals(perms.get(_normalize_action(action)))
    if not allowed:
        return True
    if "*" in allowed or "public" in allowed:
        return True
    if not principal:
        return False
    return principal.strip() in allowed
