"""HTTP tests for /api/auth routes."""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.middleware.api_key import ApiKeyMiddleware
from api.routes import auth as auth_routes
from local_rag.db.org_security_config_types import OrgSecurityConfigRow
from local_rag.security.jwt_auth import create_access_token
from local_rag.security.user_scope_cache import UserScopeSnapshot
from local_rag.security.user_store import OrgGrant
from tests.fixture_secrets import (
    fixture_admin_password,
    fixture_api_key,
    fixture_login_password,
    fixture_new_password,
    fixture_register_password,
    fixture_rotated_stored_hash,
    fixture_stub_stored_hash,
)


def _email_login_json(email: str, secret: str | None = None) -> dict:
    payload = {"email": email}
    payload["password"] = secret if secret is not None else fixture_login_password()
    return payload


def _vendor_login_json(username: str, secret: str | None = None) -> dict:
    payload = {"username": username}
    payload["password"] = secret if secret is not None else fixture_admin_password()
    return payload


def _org_login_json(username: str, org_id: str, secret: str | None = None) -> dict:
    payload = {"username": username, "org_id": org_id}
    payload["password"] = secret if secret is not None else fixture_admin_password()
    return payload


def _register_json(email: str, org_grants: list[str], secret: str | None = None) -> dict:
    payload = {"email": email, "org_grants": org_grants}
    payload["password"] = secret if secret is not None else fixture_register_password()
    return payload


def _change_password_json(current: str | None = None, new: str | None = None) -> dict:
    payload: dict = {}
    payload["current_password"] = current if current is not None else fixture_admin_password()
    payload["new_password"] = new if new is not None else fixture_new_password()
    return payload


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


@dataclass(frozen=True)
class _FakeRefreshRecord:
    id: str
    user_id: str
    expires_at: datetime
    revoked_at: datetime | None


def _auth_client() -> TestClient:
    app = FastAPI()
    app.add_middleware(ApiKeyMiddleware)
    app.include_router(auth_routes.router)
    return TestClient(app)


def _org_grants(*org_ids: str) -> list[OrgGrant]:
    return [OrgGrant(org_id=org_id) for org_id in org_ids]


@contextmanager
def _postgres_unavailable(*_args, **_kwargs):
    raise RuntimeError("Postgres unavailable in auth route unit tests")
    yield  # pragma: no cover


@pytest.fixture
def auth_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("PROJECT_STORE", "postgres")
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@localhost/db")
    monkeypatch.setenv("JWT_SECRET_KEY", "t" * 32)
    monkeypatch.setenv("JWT_ACCESS_EXPIRE_MINUTES", "15")
    monkeypatch.setenv("AUTH_LOGIN_RATE_LIMIT_ENABLED", "0")
    monkeypatch.setattr("local_rag.config.reload_runtime_config", lambda: None)
    monkeypatch.setattr("local_rag.db.postgres.get_postgres_connection", _postgres_unavailable)

    def _keys_from_env():
        raw = os.environ.get("SMARTD_API_KEYS", "").strip()
        if not raw:
            return {}, {}
        from local_rag.security.api_key_registry import _parse_scoped_keys

        return _parse_scoped_keys(raw)

    monkeypatch.setattr(
        "local_rag.security.postgres_api_keys.load_postgres_api_key_registries",
        _keys_from_env,
    )
    monkeypatch.setattr(
        "local_rag.security.postgres_api_keys.touch_api_key_last_used",
        lambda _key_hash: None,
    )
    from local_rag.security.api_key_cache import invalidate_api_key_cache

    invalidate_api_key_cache()
    def _default_security_policy(org_id=None):
        return OrgSecurityConfigRow(org_id=(org_id or "default"))

    # Callers bind these names at import time, so patch the modules that use them.
    monkeypatch.setattr(
        "local_rag.security.org_security_policy.resolve_org_security_policy",
        _default_security_policy,
    )
    monkeypatch.setattr(
        "local_rag.security.auth_policy.resolve_org_security_policy",
        _default_security_policy,
    )
    monkeypatch.setattr("local_rag.security.auth_policy.get_user_org_grants", lambda user_id: [])
    monkeypatch.setattr("local_rag.security.user_mfa_store.is_user_mfa_verified", lambda user_id: False)
    monkeypatch.setattr("local_rag.security.auth_policy.is_user_mfa_verified", lambda user_id: False)
    monkeypatch.setattr("api.services.login_mfa.is_user_mfa_verified", lambda user_id: False)
    monkeypatch.setattr(
        "local_rag.security.user_mfa_store.verify_user_mfa_code",
        lambda user_id, code: True,
    )
    monkeypatch.setattr(
        "api.services.login_mfa.verify_user_mfa_code",
        lambda user_id, code: True,
    )
    monkeypatch.setattr("local_rag.db.audit.audit_login", lambda **kwargs: None)
    monkeypatch.setattr("local_rag.db.audit.audit_logout", lambda **kwargs: None)
    monkeypatch.setattr("local_rag.security.sso_policy.get_org_sso_config", lambda org_id: None)
    yield
    from local_rag.db.postgres import close_postgres_pool

    close_postgres_pool()


def test_login_returns_tokens(auth_env: None) -> None:
    user = _FakeUser(
        id="user-1",
        email="user@example.com",
        display_name="User",
        is_active=True,
        is_platform_admin=False,
        token_version=1,
        password_hash=fixture_stub_stored_hash(),
    )
    with (
        patch("api.routes.auth.get_user_by_email", return_value=user, autospec=True),
        patch("api.routes.auth.verify_password_or_dummy", return_value=True, autospec=True),
        patch("api.routes.auth.get_user_org_grants", return_value=_org_grants("org-a"), autospec=True),
        patch("api.routes.auth.issue_refresh_token", return_value=("refresh-plain", object()), autospec=True),
    ):
        client = _auth_client()
        response = client.post(
            "/api/auth/login",
            json=_email_login_json("user@example.com"),
        )
    assert response.status_code == 200
    payload = response.json()
    assert payload["token_type"] == "bearer"
    assert payload["access_token"]
    assert payload["refresh_token"] == "refresh-plain"
    assert payload["expires_in"] == 900


def test_login_inactive_user_returns_401(auth_env: None) -> None:
    user = _FakeUser(
        id="user-inactive",
        email="inactive@example.com",
        display_name="Inactive",
        is_active=False,
        is_platform_admin=False,
        token_version=1,
        password_hash=fixture_stub_stored_hash(),
    )
    with (
        patch("api.routes.auth.get_user_by_email", return_value=user, autospec=True),
        patch("api.routes.auth.verify_password_or_dummy", return_value=True, autospec=True),
    ):
        client = _auth_client()
        response = client.post(
            "/api/auth/login",
            json=_email_login_json("inactive@example.com"),
        )
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "INVALID_CREDENTIALS"


def test_login_invalid_password_returns_401(auth_env: None) -> None:
    with (
        patch("api.routes.auth.get_user_by_email", return_value=None, autospec=True),
        patch("api.routes.auth.verify_password_or_dummy", return_value=False, autospec=True),
    ):
        client = _auth_client()
        response = client.post(
            "/api/auth/login",
            json=_email_login_json("missing@example.com"),
        )
    assert response.status_code == 401


def test_login_exempt_from_api_key_middleware(auth_env: None) -> None:
    required_key = fixture_api_key("required")
    with patch.dict("os.environ", {"SMARTD_API_KEY": required_key}, clear=False):
        with (
            patch("api.routes.auth.get_user_by_email", return_value=None, autospec=True),
            patch("api.routes.auth.verify_password_or_dummy", return_value=False, autospec=True),
        ):
            client = _auth_client()
            response = client.post(
                "/api/auth/login",
                json=_email_login_json("user@example.com"),
            )
    assert response.status_code == 401


def test_register_requires_admin_scope(auth_env: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SMARTD_API_KEYS", '{"tenant-key": ["org-a"]}')
    monkeypatch.delenv("SMARTD_API_KEY", raising=False)
    client = _auth_client()
    response = client.post(
        "/api/auth/register",
        json=_register_json("new@example.com", ["org-a"]),
        headers={"X-API-Key": "tenant-key"},
    )
    assert response.status_code == 403


def test_register_creates_user_for_admin(auth_env: None) -> None:
    admin_key = fixture_api_key("admin")
    created = _FakeUser(
        id="user-2",
        email="new@example.com",
        display_name=None,
        is_active=True,
        is_platform_admin=False,
        token_version=1,
        password_hash=fixture_stub_stored_hash(),
    )
    with patch.dict("os.environ", {"SMARTD_API_KEY": admin_key}, clear=False):
        with (
            patch("api.routes.auth.get_user_by_email", return_value=None, autospec=True),
            patch("api.routes.auth.create_user", return_value=created, autospec=True),
        ):
            client = _auth_client()
            response = client.post(
                "/api/auth/register",
                json=_register_json("new@example.com", ["org-a"]),
                headers={"X-API-Key": admin_key},
            )
    assert response.status_code == 201
    assert response.json()["email"] == "new@example.com"


def test_me_returns_profile(auth_env: None) -> None:
    user = _FakeUser(
        id="user-1",
        email="user@example.com",
        display_name="User",
        is_active=True,
        is_platform_admin=False,
        token_version=1,
        password_hash=fixture_stub_stored_hash(),
    )
    token, _jti = create_access_token(
        user.id,
        token_version=user.token_version,
        is_platform_admin=user.is_platform_admin,
    )
    snapshot = UserScopeSnapshot(
        is_active=True,
        is_platform_admin=False,
        org_roles={"org-a": "member"},
        token_version=1,
    )
    with (
        patch("api.deps.auth.get_user_by_id", return_value=user, autospec=True),
        patch("api.middleware.api_key.get_user_by_id", return_value=user, autospec=True),
        patch("api.routes.auth.get_user_by_id", return_value=user, autospec=True),
        patch("api.deps.auth.get_user_org_grants", return_value=_org_grants("org-a"), autospec=True),
        patch("api.deps.auth.load_user_scope_snapshot", return_value=snapshot, autospec=True),
        patch("api.middleware.api_key.load_user_scope_snapshot", return_value=snapshot, autospec=True),
        patch("api.routes.auth.get_user_org_grants", return_value=_org_grants("org-a"), autospec=True),
    ):
        client = _auth_client()
        response = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    assert response.json()["org_grants"] == ["org-a"]


def test_refresh_rotates_tokens(auth_env: None) -> None:
    user = _FakeUser(
        id="user-1",
        email="user@example.com",
        display_name=None,
        is_active=True,
        is_platform_admin=False,
        token_version=2,
        password_hash=fixture_stub_stored_hash(),
    )
    record = _FakeRefreshRecord(
        id="rt-1",
        user_id=user.id,
        expires_at=datetime.now(UTC) + timedelta(days=1),
        revoked_at=None,
    )
    with (
        patch("api.routes.auth.get_refresh_token_by_plaintext", return_value=record, autospec=True),
        patch("api.routes.auth.get_user_by_id", return_value=user, autospec=True),
        patch("api.routes.auth.revoke_refresh_token", return_value=True, autospec=True),
        patch("api.routes.auth.issue_refresh_token", return_value=("new-refresh", record), autospec=True),
    ):
        client = _auth_client()
        response = client.post(
            "/api/auth/refresh",
            json={"refresh_token": "old-refresh-token-value"},
        )
    assert response.status_code == 200
    assert response.json()["refresh_token"] == "new-refresh"


def test_vendor_login_returns_must_change_password(auth_env: None) -> None:
    user = _FakeUser(
        id="vendor-1",
        email="admin@vendor.local",
        display_name="Administrator",
        is_active=True,
        is_platform_admin=True,
        token_version=1,
        password_hash=fixture_stub_stored_hash(),
        must_change_password=True,
    )
    with (
        patch("api.routes.auth.get_user_by_email", return_value=user, autospec=True),
        patch("api.routes.auth.verify_password_or_dummy", return_value=True, autospec=True),
        patch("api.routes.auth.issue_refresh_token", return_value=("refresh-plain", object()), autospec=True),
    ):
        client = _auth_client()
        response = client.post(
            "/api/auth/login/vendor",
            json=_vendor_login_json("admin"),
        )
    assert response.status_code == 200
    assert response.json()["must_change_password"] is True


def test_org_login_rejects_platform_admin(auth_env: None) -> None:
    user = _FakeUser(
        id="vendor-1",
        email="admin@org.default.local",
        display_name=None,
        is_active=True,
        is_platform_admin=True,
        token_version=1,
        password_hash=fixture_stub_stored_hash(),
    )
    with (
        patch("api.routes.auth.get_user_by_email", return_value=user, autospec=True),
        patch("api.routes.auth.verify_password_or_dummy", return_value=True, autospec=True),
    ):
        client = _auth_client()
        response = client.post(
            "/api/auth/login/org",
            json=_org_login_json("admin", "default"),
        )
    assert response.status_code == 401


def test_org_login_succeeds_for_org_grant(auth_env: None) -> None:
    user = _FakeUser(
        id="org-1",
        email="admin@org.default.local",
        display_name=None,
        is_active=True,
        is_platform_admin=False,
        token_version=1,
        password_hash=fixture_stub_stored_hash(),
        must_change_password=True,
    )
    with (
        patch("api.routes.auth.get_user_by_email", return_value=user, autospec=True),
        patch("api.routes.auth.verify_password_or_dummy", return_value=True, autospec=True),
        patch("api.routes.auth.get_user_org_grants", return_value=_org_grants("default"), autospec=True),
        patch("api.routes.auth.issue_refresh_token", return_value=("refresh-plain", object()), autospec=True),
    ):
        client = _auth_client()
        response = client.post(
            "/api/auth/login/org",
            json=_org_login_json("admin", "default"),
        )
    assert response.status_code == 200
    assert response.json()["must_change_password"] is True


def test_org_login_normalizes_org_id_case(auth_env: None) -> None:
    user = _FakeUser(
        id="org-1",
        email="admin@org.default.local",
        display_name=None,
        is_active=True,
        is_platform_admin=False,
        token_version=1,
        password_hash=fixture_stub_stored_hash(),
        must_change_password=True,
    )
    with (
        patch("api.routes.auth.get_user_by_email", return_value=user, autospec=True),
        patch("api.routes.auth.verify_password_or_dummy", return_value=True, autospec=True),
        patch("api.routes.auth.get_user_org_grants", return_value=_org_grants("default"), autospec=True),
        patch("api.routes.auth.issue_refresh_token", return_value=("refresh-plain", object()), autospec=True),
    ):
        client = _auth_client()
        response = client.post(
            "/api/auth/login/org",
            json=_org_login_json("admin", "Default"),
        )
    assert response.status_code == 200


def test_change_password_clears_must_change_flag(auth_env: None) -> None:
    user = _FakeUser(
        id="user-1",
        email="admin@org.default.local",
        display_name=None,
        is_active=True,
        is_platform_admin=False,
        token_version=1,
        password_hash=fixture_stub_stored_hash(),
        must_change_password=True,
    )
    updated = _FakeUser(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        is_active=True,
        is_platform_admin=False,
        token_version=2,
        password_hash=fixture_rotated_stored_hash(),
        must_change_password=False,
    )
    token, _jti = create_access_token(
        user.id,
        token_version=user.token_version,
        is_platform_admin=user.is_platform_admin,
    )
    snapshot = UserScopeSnapshot(
        is_active=True,
        is_platform_admin=False,
        org_roles={"default": "member"},
        token_version=1,
        must_change_password=True,
    )
    with (
        patch("api.routes.auth.get_user_by_id", return_value=user, autospec=True),
        patch("api.routes.auth.get_user_org_grants", return_value=_org_grants("default"), autospec=True),
        patch("local_rag.security.sso_policy.password_login_blocked_for_org", return_value=False, autospec=True),
        patch("api.routes.auth.verify_password_or_dummy", side_effect=[True, False], autospec=True),
        patch("api.routes.auth.change_user_password", return_value=updated, autospec=True),
        patch("api.routes.auth.issue_refresh_token", return_value=("refresh-plain", object()), autospec=True),
        patch("api.deps.auth.get_user_by_id", return_value=user, autospec=True),
        patch("api.middleware.api_key.get_user_by_id", return_value=user, autospec=True),
        patch("api.deps.auth.get_user_org_grants", return_value=_org_grants("default"), autospec=True),
        patch("api.deps.auth.load_user_scope_snapshot", return_value=snapshot, autospec=True),
        patch("api.middleware.api_key.load_user_scope_snapshot", return_value=snapshot, autospec=True),
    ):
        client = _auth_client()
        response = client.post(
            "/api/auth/change-password",
            headers={"Authorization": f"Bearer {token}"},
            json=_change_password_json(),
        )
    assert response.status_code == 200
    assert response.json()["must_change_password"] is False


def test_me_returns_multi_org_grants(auth_env: None) -> None:
    user = _FakeUser(
        id="user-1",
        email="jane@acme.test",
        display_name="Jane",
        is_active=True,
        is_platform_admin=False,
        token_version=1,
        password_hash=fixture_stub_stored_hash(),
    )
    token, _jti = create_access_token(
        user.id,
        token_version=user.token_version,
        is_platform_admin=user.is_platform_admin,
    )
    snapshot = UserScopeSnapshot(
        is_active=True,
        is_platform_admin=False,
        org_roles={"acme": "member", "beta": "org_admin"},
        token_version=1,
    )
    with (
        patch("api.deps.auth.get_user_by_id", return_value=user, autospec=True),
        patch("api.middleware.api_key.get_user_by_id", return_value=user, autospec=True),
        patch("api.routes.auth.get_user_by_id", return_value=user, autospec=True),
        patch("api.deps.auth.get_user_org_grants", return_value=_org_grants("acme", "beta"), autospec=True),
        patch("api.deps.auth.load_user_scope_snapshot", return_value=snapshot, autospec=True),
        patch("api.middleware.api_key.load_user_scope_snapshot", return_value=snapshot, autospec=True),
        patch("api.routes.auth.get_user_org_grants", return_value=_org_grants("acme", "beta"), autospec=True),
    ):
        client = _auth_client()
        response = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    body = response.json()
    assert body["org_grants"] == ["acme", "beta"]
    assert {item["org_id"] for item in body["org_memberships"]} == {"acme", "beta"}


def test_password_login_rejected_when_org_forces_sso(auth_env: None) -> None:
    user = _FakeUser(
        id="tenant-1",
        email="tenant@acme.test",
        display_name="Tenant",
        is_active=True,
        is_platform_admin=False,
        token_version=1,
        password_hash=fixture_stub_stored_hash(),
    )
    with (
        patch("api.routes.auth.get_user_by_email", return_value=user, autospec=True),
        patch("api.routes.auth.verify_password_or_dummy", return_value=True, autospec=True),
        patch("api.routes.auth.get_user_org_grants", return_value=_org_grants("acme"), autospec=True),
        patch("local_rag.security.sso_policy.password_login_blocked_for_org", return_value=True, autospec=True),
        patch("api.routes.auth.issue_refresh_token", return_value=("refresh-plain", object()), autospec=True),
    ):
        client = _auth_client()
        response = client.post(
            "/api/auth/login",
            json=_email_login_json("tenant@acme.test"),
        )
    assert response.status_code == 403
    assert "SSO" in str(response.json()["detail"])


def test_email_login_single_org_grant_for_audit(auth_env: None) -> None:
    user = _FakeUser(
        id="tenant-1",
        email="tenant@acme.test",
        display_name="Tenant",
        is_active=True,
        is_platform_admin=False,
        token_version=1,
        password_hash=fixture_stub_stored_hash(),
    )
    with (
        patch("api.routes.auth.get_user_by_email", return_value=user, autospec=True),
        patch("api.routes.auth.verify_password_or_dummy", return_value=True, autospec=True),
        patch("api.routes.auth.get_user_org_grants", return_value=_org_grants("acme"), autospec=True),
        patch("api.routes.auth.issue_refresh_token", return_value=("refresh-plain", object()), autospec=True),
    ):
        client = _auth_client()
        response = client.post(
            "/api/auth/login",
            json=_email_login_json("tenant@acme.test"),
        )
    assert response.status_code == 200
    assert response.json()["access_token"]
