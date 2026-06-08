"""HTTP tests for /api/auth routes."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.middleware.api_key import ApiKeyMiddleware
from api.routes import auth as auth_routes
from local_rag.security.jwt_auth import create_access_token
from local_rag.security.user_scope_cache import UserScopeSnapshot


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


@pytest.fixture
def auth_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PROJECT_STORE", "postgres")
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@localhost/db")
    monkeypatch.setenv("JWT_SECRET_KEY", "t" * 32)
    monkeypatch.setenv("JWT_ACCESS_EXPIRE_MINUTES", "15")
    monkeypatch.setenv("AUTH_LOGIN_RATE_LIMIT_ENABLED", "0")


def test_login_returns_tokens(auth_env: None) -> None:
    user = _FakeUser(
        id="user-1",
        email="user@example.com",
        display_name="User",
        is_active=True,
        is_platform_admin=False,
        token_version=1,
        password_hash="hash",
    )
    with (
        patch("api.routes.auth.get_user_by_email", return_value=user),
        patch("api.routes.auth.verify_password_or_dummy", return_value=True),
        patch("api.routes.auth.issue_refresh_token", return_value=("refresh-plain", object())),
    ):
        client = _auth_client()
        response = client.post(
            "/api/auth/login",
            json={"email": "user@example.com", "password": "secret"},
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
        password_hash="hash",
    )
    with (
        patch("api.routes.auth.get_user_by_email", return_value=user),
        patch("api.routes.auth.verify_password_or_dummy", return_value=True),
    ):
        client = _auth_client()
        response = client.post(
            "/api/auth/login",
            json={"email": "inactive@example.com", "password": "secret"},
        )
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "INVALID_CREDENTIALS"


def test_login_invalid_password_returns_401(auth_env: None) -> None:
    with (
        patch("api.routes.auth.get_user_by_email", return_value=None),
        patch("api.routes.auth.verify_password_or_dummy", return_value=False),
    ):
        client = _auth_client()
        response = client.post(
            "/api/auth/login",
            json={"email": "missing@example.com", "password": "secret"},
        )
    assert response.status_code == 401


def test_login_exempt_from_api_key_middleware(auth_env: None) -> None:
    with patch.dict("os.environ", {"SMARTD_API_KEY": "required-secret"}, clear=False):
        with (
            patch("api.routes.auth.get_user_by_email", return_value=None),
            patch("api.routes.auth.verify_password_or_dummy", return_value=False),
        ):
            client = _auth_client()
            response = client.post(
                "/api/auth/login",
                json={"email": "user@example.com", "password": "secret"},
            )
    assert response.status_code == 401


def test_register_requires_admin_scope(auth_env: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SMARTD_API_KEYS", '{"tenant-key": ["org-a"]}')
    monkeypatch.delenv("SMARTD_API_KEY", raising=False)
    client = _auth_client()
    response = client.post(
        "/api/auth/register",
        json={
            "email": "new@example.com",
            "password": "password123",
            "org_grants": ["org-a"],
        },
        headers={"X-API-Key": "tenant-key"},
    )
    assert response.status_code == 403


def test_register_creates_user_for_admin(auth_env: None) -> None:
    created = _FakeUser(
        id="user-2",
        email="new@example.com",
        display_name=None,
        is_active=True,
        is_platform_admin=False,
        token_version=1,
        password_hash="hash",
    )
    with patch.dict("os.environ", {"SMARTD_API_KEY": "admin-secret"}, clear=False):
        with (
            patch("api.routes.auth.get_user_by_email", return_value=None),
            patch("api.routes.auth.create_user", return_value=created),
        ):
            client = _auth_client()
            response = client.post(
                "/api/auth/register",
                json={
                    "email": "new@example.com",
                    "password": "password123",
                    "org_grants": ["org-a"],
                },
                headers={"X-API-Key": "admin-secret"},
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
        password_hash="hash",
    )
    token, _jti = create_access_token(
        user.id,
        token_version=user.token_version,
        is_platform_admin=user.is_platform_admin,
    )
    snapshot = UserScopeSnapshot(
        is_active=True,
        is_platform_admin=False,
        org_grants=frozenset({"org-a"}),
        token_version=1,
    )
    with (
        patch("api.deps.auth.get_user_by_id", return_value=user),
        patch("api.deps.auth.get_user_org_grants", return_value=["org-a"]),
        patch("api.deps.auth.load_user_scope_snapshot", return_value=snapshot),
        patch("api.middleware.api_key.load_user_scope_snapshot", return_value=snapshot),
        patch("api.routes.auth.get_user_org_grants", return_value=["org-a"]),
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
        password_hash="hash",
    )
    record = _FakeRefreshRecord(
        id="rt-1",
        user_id=user.id,
        expires_at=datetime.now(UTC) + timedelta(days=1),
        revoked_at=None,
    )
    with (
        patch("api.routes.auth.get_refresh_token_by_plaintext", return_value=record),
        patch("api.routes.auth.get_user_by_id", return_value=user),
        patch("api.routes.auth.revoke_refresh_token", return_value=True),
        patch("api.routes.auth.issue_refresh_token", return_value=("new-refresh", record)),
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
        password_hash="hash",
        must_change_password=True,
    )
    with (
        patch("api.routes.auth.get_user_by_email", return_value=user),
        patch("api.routes.auth.verify_password_or_dummy", return_value=True),
        patch("api.routes.auth.issue_refresh_token", return_value=("refresh-plain", object())),
    ):
        client = _auth_client()
        response = client.post(
            "/api/auth/login/vendor",
            json={"username": "admin", "password": "admin"},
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
        password_hash="hash",
    )
    with (
        patch("api.routes.auth.get_user_by_email", return_value=user),
        patch("api.routes.auth.verify_password_or_dummy", return_value=True),
    ):
        client = _auth_client()
        response = client.post(
            "/api/auth/login/org",
            json={"username": "admin", "org_id": "default", "password": "admin"},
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
        password_hash="hash",
        must_change_password=True,
    )
    with (
        patch("api.routes.auth.get_user_by_email", return_value=user),
        patch("api.routes.auth.verify_password_or_dummy", return_value=True),
        patch("api.routes.auth.get_user_org_grants", return_value=["default"]),
        patch("api.routes.auth.issue_refresh_token", return_value=("refresh-plain", object())),
    ):
        client = _auth_client()
        response = client.post(
            "/api/auth/login/org",
            json={"username": "admin", "org_id": "default", "password": "admin"},
        )
    assert response.status_code == 200
    assert response.json()["must_change_password"] is True


def test_change_password_clears_must_change_flag(auth_env: None) -> None:
    user = _FakeUser(
        id="user-1",
        email="admin@org.default.local",
        display_name=None,
        is_active=True,
        is_platform_admin=False,
        token_version=1,
        password_hash="hash",
        must_change_password=True,
    )
    updated = _FakeUser(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        is_active=True,
        is_platform_admin=False,
        token_version=2,
        password_hash="new-hash",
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
        org_grants=frozenset({"default"}),
        token_version=1,
        must_change_password=True,
    )
    with (
        patch("api.routes.auth.get_user_by_id", return_value=user),
        patch("api.routes.auth.verify_password_or_dummy", side_effect=[True, False]),
        patch("api.routes.auth.change_user_password", return_value=updated),
        patch("api.routes.auth.issue_refresh_token", return_value=("refresh-plain", object())),
        patch("api.deps.auth.get_user_by_id", return_value=user),
        patch("api.deps.auth.get_user_org_grants", return_value=["default"]),
        patch("api.deps.auth.load_user_scope_snapshot", return_value=snapshot),
        patch("api.middleware.api_key.load_user_scope_snapshot", return_value=snapshot),
    ):
        client = _auth_client()
        response = client.post(
            "/api/auth/change-password",
            headers={"Authorization": f"Bearer {token}"},
            json={"current_password": "admin", "new_password": "new-password-1"},
        )
    assert response.status_code == 200
    assert response.json()["must_change_password"] is False
