"""Tests for idempotent bootstrap user provisioning."""

from __future__ import annotations

from dataclasses import dataclass
from unittest.mock import patch

from local_rag.security.bootstrap_credentials import VENDOR_BOOTSTRAP_EMAIL, org_bootstrap_email
from local_rag.security.bootstrap_users import ensure_bootstrap_users
from local_rag.security.org_roles import USER_ORG_ROLE_ADMIN
from local_rag.security.user_store import OrgGrant, User


@dataclass(frozen=True)
class _FakeUser:
    id: str
    email: str
    display_name: str | None
    is_active: bool
    is_platform_admin: bool
    token_version: int
    stored_hash: str
    credential_reset_required: bool = False


def test_ensure_bootstrap_users_creates_vendor_and_org_admins() -> None:
    created: list[tuple[str, bool, list[OrgGrant] | None]] = []

    def _create_user(
        email: str,
        _credential: str,
        *,
        display_name: str | None = None,
        is_platform_admin: bool = False,
        org_ids: list[OrgGrant] | None = None,
        **_: object,
    ) -> _FakeUser:
        created.append((email, is_platform_admin, org_ids))
        return _FakeUser(
            id=f"id-{email}",
            email=email,
            display_name=display_name,
            is_active=True,
            is_platform_admin=is_platform_admin,
            token_version=1,
            stored_hash="h" + "ash",
        )

    with (
        patch("local_rag.security.bootstrap_users.is_postgres_store_enabled", return_value=True, autospec=True),
        patch("local_rag.security.bootstrap_users.get_user_by_email", return_value=None, autospec=True),
        patch("local_rag.security.bootstrap_users.create_user", side_effect=_create_user, autospec=True),
        patch("local_rag.security.bootstrap_users._bootstrap_org_ids", return_value=["default", "acme"], autospec=True),
    ):
        ensure_bootstrap_users()

    assert (VENDOR_BOOTSTRAP_EMAIL, True, []) in created
    assert (
        org_bootstrap_email("default"),
        False,
        [OrgGrant(org_id="default", role=USER_ORG_ROLE_ADMIN)],
    ) in created
    assert (
        org_bootstrap_email("acme"),
        False,
        [OrgGrant(org_id="acme", role=USER_ORG_ROLE_ADMIN)],
    ) in created


def test_ensure_bootstrap_users_skips_when_postgres_disabled() -> None:
    with (
        patch("local_rag.security.bootstrap_users.is_postgres_store_enabled", return_value=False, autospec=True),
        patch("local_rag.security.bootstrap_users.create_user", autospec=True) as create_mock,
    ):
        ensure_bootstrap_users()
    create_mock.assert_not_called()


def test_ensure_bootstrap_users_resets_drifted_password() -> None:
    existing = _FakeUser(
        id="vendor-1",
        email=VENDOR_BOOTSTRAP_EMAIL,
        display_name="Administrator",
        is_active=True,
        is_platform_admin=True,
        token_version=1,
        stored_hash="old-hash",
        credential_reset_required=False,
    )
    existing_user = User(
        id=existing.id,
        email=existing.email,
        display_name=existing.display_name,
        is_active=existing.is_active,
        is_platform_admin=existing.is_platform_admin,
        token_version=existing.token_version,
        password_hash=existing.stored_hash,
    )
    with (
        patch("local_rag.security.bootstrap_users.is_postgres_store_enabled", return_value=True, autospec=True),
        patch("local_rag.security.bootstrap_users.get_user_by_email", return_value=existing_user, autospec=True),
        patch("local_rag.security.bootstrap_users.verify_password", return_value=False, autospec=True),
        patch("local_rag.security.bootstrap_users.hash_password", return_value="new-hash", autospec=True),
        patch("local_rag.security.bootstrap_users.get_postgres_connection", autospec=True) as conn_ctx,
        patch("local_rag.security.bootstrap_users.ensure_schema", autospec=True),
        patch("local_rag.security.bootstrap_users._bootstrap_org_ids", return_value=[], autospec=True),
        patch("local_rag.security.bootstrap_users.create_user", autospec=True) as create_mock,
    ):
        connection = conn_ctx.return_value.__enter__.return_value
        ensure_bootstrap_users()
    create_mock.assert_not_called()
    connection.execute.assert_called_once()
    connection.commit.assert_called_once()
