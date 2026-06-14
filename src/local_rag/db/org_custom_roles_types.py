"""Types for per-organization custom RBAC roles."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

PERM_STRUCTURE_MANAGE = "structure:manage"
PERM_MEMBERS_MANAGE = "members:manage"
PERM_SETTINGS_MANAGE = "settings:manage"
PERM_INGEST_MANAGE = "ingest:manage"
KNOWN_PERMISSIONS = frozenset(
    {
        PERM_STRUCTURE_MANAGE,
        PERM_MEMBERS_MANAGE,
        PERM_SETTINGS_MANAGE,
        PERM_INGEST_MANAGE,
    }
)
ADMIN_PERMISSIONS = frozenset(KNOWN_PERMISSIONS)
MEMBER_PERMISSIONS: frozenset[str] = frozenset()


@dataclass(frozen=True)
class OrgCustomRoleRow:
    id: str
    org_id: str
    role_key: str
    display_name: str
    permissions: tuple[str, ...]
    created_at: datetime | None
    updated_at: datetime | None
