"""Tests for idempotent bootstrap user provisioning."""

from __future__ import annotations

from dataclasses import dataclass
from unittest.mock import patch

from local_rag.security.bootstrap_credentials import VENDOR_BOOTSTRAP_EMAIL, org_bootstrap_email
from local_rag.security.bootstrap_users import ensure_bootstrap_users


@dataclass(frozen=True)
class _FakeUser:
    id: str
    email: str
    display_name: str | None
    is_active: bool
    is_platform_admin: bool
    token_version: int
    password_hash: str
    must_change_password: bool = False


def test_ensure_bootstrap_users_creates_vendor_and_org_admins() -> None:
    created: list[tuple[str, bool, list[str] | None]] = []

    def _create_user(
        email: str,
        _password: str,
        *,
        display_name: str | None = None,
        is_platform_admin: bool = False,
        org_ids: list[str] | None = None,
        must_change_password: bool = False,
    ) -> _FakeUser:
        created.append((email, is_platform_admin, org_ids))
        return _FakeUser(
            id=f"id-{email}",
            email=email,
            display_name=display_name,
            is_active=True,
            is_platform_admin=is_platform_admin,
            token_version=1,
            password_hash="hash",
            must_change_password=must_change_password,
        )

    with (
        patch("local_rag.security.bootstrap_users.is_postgres_store_enabled", return_value=True),
        patch("local_rag.security.bootstrap_users.get_user_by_email", return_value=None),
        patch("local_rag.security.bootstrap_users.create_user", side_effect=_create_user),
        patch("local_rag.security.bootstrap_users._bootstrap_org_ids", return_value=["default", "acme"]),
    ):
        ensure_bootstrap_users()

    assert (VENDOR_BOOTSTRAP_EMAIL, True, []) in created
    assert (org_bootstrap_email("default"), False, ["default"]) in created
    assert (org_bootstrap_email("acme"), False, ["acme"]) in created


def test_ensure_bootstrap_users_skips_when_postgres_disabled() -> None:
    with (
        patch("local_rag.security.bootstrap_users.is_postgres_store_enabled", return_value=False),
        patch("local_rag.security.bootstrap_users.create_user") as create_mock,
    ):
        ensure_bootstrap_users()
    create_mock.assert_not_called()
