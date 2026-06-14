"""Business logic for org custom roles."""

from __future__ import annotations

from typing import Any

from local_rag.db.org_custom_roles_store import (
    create_org_custom_role,
    delete_org_custom_role,
    effective_org_custom_role_payload,
    list_org_custom_roles,
    update_org_custom_role,
)
from local_rag.db.organization_store import ensure_organization
from local_rag.security.org_role_permissions import resolve_role_permissions


def list_roles(org_id: str) -> dict[str, Any]:
    ensure_organization(org_id)
    rows = list_org_custom_roles(org_id)
    return {"org_id": org_id, "roles": [effective_org_custom_role_payload(row) for row in rows]}


def create_role(
    org_id: str,
    *,
    role_key: str,
    display_name: str,
    permissions: list[str],
) -> dict[str, Any]:
    ensure_organization(org_id)
    row = create_org_custom_role(
        org_id,
        role_key=role_key,
        display_name=display_name,
        permissions=permissions,
    )
    return effective_org_custom_role_payload(row)


def update_role(
    org_id: str,
    role_key: str,
    *,
    display_name: str | None = None,
    permissions: list[str] | None = None,
) -> dict[str, Any]:
    ensure_organization(org_id)
    row = update_org_custom_role(
        org_id,
        role_key,
        display_name=display_name,
        permissions=permissions,
    )
    return effective_org_custom_role_payload(row)


def delete_role(org_id: str, role_key: str) -> dict[str, Any]:
    ensure_organization(org_id)
    delete_org_custom_role(org_id, role_key)
    return list_roles(org_id)


def get_org_access(org_id: str, role: str) -> dict[str, Any]:
    perms = sorted(resolve_role_permissions(org_id, role))
    return {
        "org_id": org_id,
        "role": role,
        "permissions": perms,
        "can_manage_structure": "structure:manage" in perms or role == "org_admin",
        "can_manage_members": "members:manage" in perms or role == "org_admin",
        "can_manage_settings": "settings:manage" in perms or role == "org_admin",
        "can_manage_ingest": "ingest:manage" in perms or role == "org_admin",
    }
