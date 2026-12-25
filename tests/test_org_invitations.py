"""Invitation accept, expiry, revoke, and force-SSO tests."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.routes import auth_invitations, org_invitations
from api.services.org_invitation_service import INVALID_INVITATION_DETAIL
from local_rag.db.org_invitation_store import OrgInvitation, hash_invitation_token, invitation_is_open
from local_rag.security.rate_limit.service import LoginRateLimitStatus
from tests.fixture_secrets import fixture_register_password


@dataclass(frozen=True)
class _FakeUser:
    id: str
    email: str
    display_name: str | None
    is_active: bool
    is_platform_admin: bool
    token_version: int
    password_hash: str | None
    must_change_password: bool = False
    password_login_enabled: bool = True


@dataclass(frozen=True)
class _FakeOrg:
    id: str
    display_name: str


def _invitation(**overrides) -> OrgInvitation:
    values = {
        "id": "inv-1",
        "org_id": "acme",
        "email": "new@acme.test",
        "role": "member",
        "expires_at": datetime.now(UTC) + timedelta(days=7),
        "accepted_at": None,
        "revoked_at": None,
        "invited_by": "admin-1",
    }
    values.update(overrides)
    return OrgInvitation(**values)


def _user(**overrides) -> _FakeUser:
    values = {
        "id": "user-new",
        "email": "new@acme.test",
        "display_name": None,
        "is_active": True,
        "is_platform_admin": False,
        "token_version": 1,
        "password_hash": "stored-hash",
    }
    values.update(overrides)
    return _FakeUser(**values)


@pytest.fixture
def invite_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SMARTD_ALLOW_INSECURE_API", "true")
    monkeypatch.setenv("JWT_SECRET_KEY", "j" * 32)


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(org_invitations.router)
    app.include_router(auth_invitations.router)
    return TestClient(app)


def _workspace():
    return type("Ws", (), {"organization_by_id": lambda _self, oid: _FakeOrg(oid, "Acme")})()


def test_invitation_token_is_stored_as_hash() -> None:
    token = "plain-invitation-token"
    digest = hash_invitation_token(token)
    assert digest != token
    assert digest == hash_invitation_token(token)
    assert len(digest) == 64


def test_expired_invitation_is_not_open() -> None:
    invitation = _invitation(expires_at=datetime.now(UTC) - timedelta(minutes=1))
    assert invitation_is_open(invitation) is False


def test_create_invitation_returns_token_once(invite_env: None) -> None:
    client = _client()
    with (
        patch("api.routes.org_invitations.assert_caller_may_access_org", autospec=True),
        patch("api.routes.org_invitations.require_org_members_admin", autospec=True),
        patch("api.routes.org_invitations.is_postgres_store_enabled", return_value=True, autospec=True),
        patch("api.services.org_invitation_service.load_workspace", return_value=_workspace(), autospec=True),
        patch("api.services.org_invitation_service.get_user_by_email", return_value=None, autospec=True),
        patch(
            "api.services.org_invitation_service.create_invitation",
            return_value=(_invitation(), "one-time-token"),
            autospec=True,
        ),
    ):
        response = client.post(
            "/api/organizations/acme/invitations",
            json={"email": "new@acme.test", "role": "member"},
        )
    assert response.status_code == 201
    body = response.json()
    assert body["token"] == "one-time-token"
    assert "one-time-token" in body["accept_url"]
    assert body["invitation"]["id"] == "inv-1"


def test_accept_invitation_sets_invitee_password(invite_env: None) -> None:
    client = _client()
    created = _user()
    with (
        patch("api.routes.auth_invitations.is_postgres_store_enabled", return_value=True, autospec=True),
        patch("api.routes.auth_invitations.is_jwt_configured", return_value=True, autospec=True),
        patch("api.services.org_invitation_service.get_invitation_by_token", return_value=_invitation(), autospec=True),
        patch("api.services.org_invitation_service.password_login_blocked_for_org", return_value=False, autospec=True),
        patch("api.services.org_invitation_service.org_sso_enabled", return_value=False, autospec=True),
        patch("api.services.org_invitation_service.get_user_by_email", return_value=None, autospec=True),
        patch("api.services.org_invitation_service.create_user", return_value=created, autospec=True) as create_mock,
        patch("api.services.org_invitation_service.mark_invitation_accepted", return_value=True, autospec=True) as mark_mock,
        patch("local_rag.security.personal_api_keys.insert_user_org_api_key", autospec=True) as provision_mock,
    ):
        response = client.post(
            "/api/auth/invitations/accept",
            json={"token": "one-time-token-value", "password": fixture_register_password()},
        )
    assert response.status_code == 200
    body = response.json()
    assert body["next"] == "login"
    assert body["email"] == "new@acme.test"
    assert "mcp_api_key" not in body
    assert "password" not in body
    create_mock.assert_called_once()
    assert create_mock.call_args.kwargs["must_change_password"] is False
    mark_mock.assert_called_once_with("inv-1")
    provision_mock.assert_not_called()


def test_accept_expired_invitation_fails(invite_env: None) -> None:
    client = _client()
    expired = _invitation(expires_at=datetime.now(UTC) - timedelta(hours=1))
    with (
        patch("api.routes.auth_invitations.is_postgres_store_enabled", return_value=True, autospec=True),
        patch("api.routes.auth_invitations.is_jwt_configured", return_value=True, autospec=True),
        patch("api.services.org_invitation_service.get_invitation_by_token", return_value=expired, autospec=True),
        patch("api.services.org_invitation_service.create_user", autospec=True) as create_mock,
    ):
        response = client.post(
            "/api/auth/invitations/accept",
            json={"token": "expired-token-value", "password": fixture_register_password()},
        )
    assert response.status_code == 400
    assert response.json()["detail"] == INVALID_INVITATION_DETAIL
    create_mock.assert_not_called()


def test_accept_reused_invitation_fails(invite_env: None) -> None:
    client = _client()
    reused = _invitation(accepted_at=datetime.now(UTC))
    with (
        patch("api.routes.auth_invitations.is_postgres_store_enabled", return_value=True, autospec=True),
        patch("api.routes.auth_invitations.is_jwt_configured", return_value=True, autospec=True),
        patch("api.services.org_invitation_service.get_invitation_by_token", return_value=reused, autospec=True),
        patch("api.services.org_invitation_service.create_user", autospec=True) as create_mock,
    ):
        response = client.post(
            "/api/auth/invitations/accept",
            json={"token": "reused-token-value1", "password": fixture_register_password()},
        )
    assert response.status_code == 400
    assert response.json()["detail"] == INVALID_INVITATION_DETAIL
    create_mock.assert_not_called()


def test_revoke_invitation(invite_env: None) -> None:
    client = _client()
    with (
        patch("api.routes.org_invitations.assert_caller_may_access_org", autospec=True),
        patch("api.routes.org_invitations.require_org_members_admin", autospec=True),
        patch("api.routes.org_invitations.is_postgres_store_enabled", return_value=True, autospec=True),
        patch("api.services.org_invitation_service.load_workspace", return_value=_workspace(), autospec=True),
        patch("api.services.org_invitation_service.revoke_invitation", return_value=True, autospec=True) as revoke_mock,
    ):
        response = client.post("/api/organizations/acme/invitations/inv-1/revoke")
    assert response.status_code == 200
    assert response.json()["revoked"] is True
    revoke_mock.assert_called_once_with("acme", "inv-1")


def test_revoked_invitation_cannot_be_accepted(invite_env: None) -> None:
    client = _client()
    revoked = _invitation(revoked_at=datetime.now(UTC))
    with (
        patch("api.routes.auth_invitations.is_postgres_store_enabled", return_value=True, autospec=True),
        patch("api.routes.auth_invitations.is_jwt_configured", return_value=True, autospec=True),
        patch("api.services.org_invitation_service.get_invitation_by_token", return_value=revoked, autospec=True),
    ):
        preview = client.post("/api/auth/invitations/preview", json={"token": "revoked-token-value"})
        accept = client.post(
            "/api/auth/invitations/accept",
            json={"token": "revoked-token-value", "password": fixture_register_password()},
        )
    assert preview.status_code == 400
    assert accept.status_code == 400
    assert accept.json()["detail"] == INVALID_INVITATION_DETAIL


def test_force_sso_invitation_creates_sso_only_user(invite_env: None) -> None:
    client = _client()
    created = _user(password_hash=None, password_login_enabled=False)
    with (
        patch("api.routes.auth_invitations.is_postgres_store_enabled", return_value=True, autospec=True),
        patch("api.routes.auth_invitations.is_jwt_configured", return_value=True, autospec=True),
        patch("api.services.org_invitation_service.get_invitation_by_token", return_value=_invitation(), autospec=True),
        patch("api.services.org_invitation_service.password_login_blocked_for_org", return_value=True, autospec=True),
        patch("api.services.org_invitation_service.org_sso_enabled", return_value=True, autospec=True),
        patch("api.services.org_invitation_service.get_user_by_email", return_value=None, autospec=True),
        patch(
            "api.services.org_invitation_service.create_user_without_password",
            return_value=created,
            autospec=True,
        ) as sso_mock,
        patch("api.services.org_invitation_service.create_user", autospec=True) as password_mock,
        patch("api.services.org_invitation_service.mark_invitation_accepted", return_value=True, autospec=True),
    ):
        preview = client.post("/api/auth/invitations/preview", json={"token": "force-sso-token-value"})
        accept = client.post(
            "/api/auth/invitations/accept",
            json={"token": "force-sso-token-value"},
        )
        rejected = client.post(
            "/api/auth/invitations/accept",
            json={"token": "force-sso-token-value", "password": fixture_register_password()},
        )
    assert preview.status_code == 200
    assert preview.json()["force_sso"] is True
    assert preview.json()["password_required"] is False
    assert accept.status_code == 200
    assert accept.json()["next"] == "sso"
    assert accept.json()["sso_authorize_path"] == "/api/auth/sso/acme/authorize"
    sso_mock.assert_called_once()
    password_mock.assert_not_called()
    assert rejected.status_code == 400
    assert "SSO" in rejected.json()["detail"]


def test_password_login_disabled_for_sso_only_user(invite_env: None) -> None:
    from api.routes import auth as auth_routes

    app = FastAPI()
    app.include_router(auth_routes.router)
    client = TestClient(app)
    sso_user = _user(password_hash=None, password_login_enabled=False)
    with (
        patch("api.routes.auth._ensure_identity_ready", autospec=True),
        patch("api.routes.auth.login_rate_limit_status", return_value=LoginRateLimitStatus.ALLOWED, autospec=True),
        patch("api.routes.auth.get_user_by_email", return_value=sso_user, autospec=True),
        patch("api.routes.auth.verify_password_or_dummy", return_value=False, autospec=True) as verify_mock,
    ):
        response = client.post(
            "/api/auth/login",
            json={"email": "new@acme.test", "password": fixture_register_password()},
        )
    assert response.status_code == 401
    verify_mock.assert_called_once()
    assert verify_mock.call_args.args[1] is None
