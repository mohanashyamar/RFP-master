"""Per-organization custom RBAC roles."""

from __future__ import annotations

import pytest

from local_rag.db.org_custom_roles_types import PERM_MEMBERS_MANAGE, PERM_STRUCTURE_MANAGE
from local_rag.security.org_role_permissions import (
    normalize_user_org_role_for_org,
    resolve_role_permissions,
    role_can_manage_members,
    role_can_manage_structure,
)


def test_resolve_builtin_org_admin_permissions() -> None:
    perms = resolve_role_permissions("acme", "org_admin")
    assert PERM_STRUCTURE_MANAGE in perms
    assert PERM_MEMBERS_MANAGE in perms


def test_resolve_custom_role_permissions(monkeypatch: pytest.MonkeyPatch) -> None:
    from local_rag.db.org_custom_roles_types import OrgCustomRoleRow

    row = OrgCustomRoleRow(
        id="r1",
        org_id="acme",
        role_key="librarian",
        display_name="Librarian",
        permissions=(PERM_STRUCTURE_MANAGE,),
        created_at=None,
        updated_at=None,
    )
    monkeypatch.setattr(
        "local_rag.security.org_role_permissions.get_org_custom_role",
        lambda org_id, role_key: row if org_id == "acme" and role_key == "librarian" else None,
    )
    perms = resolve_role_permissions("acme", "librarian")
    assert perms == frozenset({PERM_STRUCTURE_MANAGE})
    assert role_can_manage_structure("acme", "librarian") is True
    assert role_can_manage_members("acme", "librarian") is False


def test_normalize_user_org_role_for_org_accepts_custom(monkeypatch: pytest.MonkeyPatch) -> None:
    from local_rag.db.org_custom_roles_types import OrgCustomRoleRow

    row = OrgCustomRoleRow(
        id="r1",
        org_id="acme",
        role_key="librarian",
        display_name="Librarian",
        permissions=(PERM_STRUCTURE_MANAGE,),
        created_at=None,
        updated_at=None,
    )
    monkeypatch.setattr(
        "local_rag.security.org_role_permissions.get_org_custom_role",
        lambda org_id, role_key: row if org_id == "acme" and role_key == "librarian" else None,
    )
    assert normalize_user_org_role_for_org("librarian", "acme") == "librarian"


def test_role_can_manage_ingest(monkeypatch: pytest.MonkeyPatch) -> None:
    from local_rag.db.org_custom_roles_types import OrgCustomRoleRow, PERM_INGEST_MANAGE
    from local_rag.security.org_role_permissions import role_can_manage_ingest

    row = OrgCustomRoleRow(
        id="r2",
        org_id="acme",
        role_key="ingestor",
        display_name="Ingestor",
        permissions=(PERM_INGEST_MANAGE,),
        created_at=None,
        updated_at=None,
    )
    monkeypatch.setattr(
        "local_rag.security.org_role_permissions.get_org_custom_role",
        lambda org_id, role_key: row if org_id == "acme" and role_key == "ingestor" else None,
    )
    assert role_can_manage_ingest("acme", "ingestor") is True
    assert role_can_manage_ingest("acme", "member") is False


def test_normalize_user_org_role_for_org_rejects_unknown() -> None:
    with pytest.raises(ValueError, match="Invalid"):
        normalize_user_org_role_for_org("unknown", "acme")
