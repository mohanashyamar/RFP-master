"""Org role permission resolution."""

from __future__ import annotations

from local_rag.db.org_custom_roles_store import get_org_custom_role
from local_rag.db.org_custom_roles_types import (
    ADMIN_PERMISSIONS,
    KNOWN_PERMISSIONS,
    MEMBER_PERMISSIONS,
    PERM_MEMBERS_MANAGE,
    PERM_SETTINGS_MANAGE,
    PERM_STRUCTURE_MANAGE,
    PERM_INGEST_MANAGE,
)
from local_rag.security.org_roles import USER_ORG_ROLE_ADMIN, USER_ORG_ROLE_MEMBER, USER_ORG_ROLES


def resolve_role_permissions(org_id: str, role: str) -> frozenset[str]:
    oid = (org_id or "").strip()
    value = (role or USER_ORG_ROLE_MEMBER).strip().lower()
    if value == USER_ORG_ROLE_ADMIN:
        return ADMIN_PERMISSIONS
    if value == USER_ORG_ROLE_MEMBER:
        return MEMBER_PERMISSIONS
    custom = get_org_custom_role(oid, value)
    if custom is not None:
        return frozenset(custom.permissions)
    return MEMBER_PERMISSIONS


def role_has_permission(org_id: str, role: str, permission: str) -> bool:
    perm = (permission or "").strip()
    if perm not in KNOWN_PERMISSIONS:
        return False
    return perm in resolve_role_permissions(org_id, role)


def role_can_manage_structure(org_id: str, role: str) -> bool:
    return role_has_permission(org_id, role, PERM_STRUCTURE_MANAGE) or (role or "").strip().lower() == USER_ORG_ROLE_ADMIN


def role_can_manage_members(org_id: str, role: str) -> bool:
    return role_has_permission(org_id, role, PERM_MEMBERS_MANAGE) or (role or "").strip().lower() == USER_ORG_ROLE_ADMIN


def role_can_manage_settings(org_id: str, role: str) -> bool:
    return role_has_permission(org_id, role, PERM_SETTINGS_MANAGE) or (role or "").strip().lower() == USER_ORG_ROLE_ADMIN


def role_can_manage_ingest(org_id: str, role: str) -> bool:
    return role_has_permission(org_id, role, PERM_INGEST_MANAGE) or (role or "").strip().lower() == USER_ORG_ROLE_ADMIN


def normalize_user_org_role_for_org(role: str | None, org_id: str) -> str:
    value = (role or USER_ORG_ROLE_MEMBER).strip().lower()
    if value in USER_ORG_ROLES:
        return value
    if get_org_custom_role(org_id, value) is not None:
        return value
    raise ValueError(f"Invalid user org role: {role!r}")
