"""Wave 4 tests: workspace type choice, Terms/Privacy consent, and empty-org workspace creation."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.deps.auth import AuthenticatedUser, require_authenticated_user
from api.routes import auth_self_service, auth_workspace
from api.routes.auth import TokenResponse
from local_rag.security.rate_limit.service import LoginRateLimitStatus
from local_rag.security.user_store import OrgGrant, User


def _self_client() -> TestClient:
    app = FastAPI()
    app.include_router(auth_self_service.router)
    return TestClient(app)


def _ws_client(auth_user: AuthenticatedUser) -> TestClient:
    app = FastAPI()
    app.include_router(auth_workspace.router)
    app.dependency_overrides[require_authenticated_user] = lambda: auth_user
    return TestClient(app)


def _fake_tokens() -> TokenResponse:
    return TokenResponse(
        access_token="access-tok",
        refresh_token="refresh-tok",
        token_type="bearer",
        expires_in=900,
    )


def _user(**overrides) -> User:
    vals = {
        "id": "u-w4",
        "email": "founder@acme.test",
        "display_name": "Founder",
        "is_active": True,
        "is_platform_admin": False,
        "token_version": 1,
        "password_hash": "hash",
        "password_login_enabled": True,
    }
    vals.update(overrides)
    return User(**vals)


def test_public_config_includes_terms_version() -> None:
    client = _self_client()
    r = client.get("/api/auth/public-config")
    assert r.status_code == 200
    assert r.json()["terms_version"] == auth_self_service.CURRENT_TERMS_VERSION


def test_signup_requires_terms_acceptance_and_team_company_name(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AUTH_SELF_SIGNUP_ENABLED", "true")
    monkeypatch.delenv("SMTP_HOST", raising=False)
    client = _self_client()

    with (
        patch.object(auth_self_service, "_ensure_identity_ready", autospec=True),
        patch.object(auth_self_service, "login_rate_limit_status", return_value=LoginRateLimitStatus.ALLOWED, autospec=True),
    ):
        r_no_terms = client.post(
            "/api/auth/signup",
            json={
                "name": "Founder",
                "email": "founder@acme.test",
                "password": "correct-horse-battery-staple",
                "accept_terms": False,
            },
        )
        assert r_no_terms.status_code == 400
        assert "Terms of Service" in r_no_terms.json()["detail"]

        r_team_no_name = client.post(
            "/api/auth/signup",
            json={
                "name": "Founder",
                "email": "founder@acme.test",
                "password": "correct-horse-battery-staple",
                "workspace_type": "team",
                "accept_terms": True,
            },
        )
        assert r_team_no_name.status_code == 400
        assert "company or team workspace name" in r_team_no_name.json()["detail"].lower()


def test_signup_team_workspace_provisions_team_org_and_records_terms(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AUTH_SELF_SIGNUP_ENABLED", "true")
    monkeypatch.delenv("SMTP_HOST", raising=False)
    client = _self_client()
    created = _user()
    terms_mock = MagicMock()
    provision_mock = MagicMock(return_value=("acme-ai-123456", "Acme AI"))

    with (
        patch.object(auth_self_service, "_ensure_identity_ready", autospec=True),
        patch.object(auth_self_service, "login_rate_limit_status", return_value=LoginRateLimitStatus.ALLOWED, autospec=True),
        patch.object(auth_self_service, "get_user_by_email", return_value=None, autospec=True),
        patch.object(auth_self_service, "create_user", return_value=created, autospec=True),
        patch.object(auth_self_service, "record_terms_acceptance", terms_mock),
        patch.object(auth_self_service, "provision_workspace", provision_mock),
        patch.object(auth_self_service, "_issue_token_pair", return_value=_fake_tokens(), autospec=True),
    ):
        r = client.post(
            "/api/auth/signup",
            json={
                "name": "Founder",
                "email": "founder@acme.test",
                "password": "correct-horse-battery-staple",
                "workspace_type": "team",
                "company_name": "Acme AI",
                "accept_terms": True,
                "terms_version": "2026-12-25",
            },
        )
    assert r.status_code == 200
    body = r.json()
    assert body["org_id"] == "acme-ai-123456"
    assert body["workspace_name"] == "Acme AI"
    terms_mock.assert_called_once_with("u-w4", "2026-12-25")
    provision_mock.assert_called_once_with(
        user_id="u-w4",
        email="founder@acme.test",
        display_name="Founder",
        workspace_name=None,
        workspace_type="team",
        company_name="Acme AI",
    )


def test_create_first_workspace_for_empty_org_user(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AUTH_SELF_SIGNUP_ENABLED", "true")
    auth_u = AuthenticatedUser(
        user_id="u-w4",
        claims=SimpleNamespace(),  # type: ignore[arg-type]
        email="founder@acme.test",
        display_name="Founder",
        is_platform_admin=False,
        org_grants=[],
        must_change_password=False,
    )
    client = _ws_client(auth_u)
    user = _user()

    with (
        patch.object(auth_workspace, "_ensure_identity_ready", autospec=True),
        patch.object(auth_workspace, "get_user_by_id", return_value=user, autospec=True),
        patch.object(auth_workspace, "get_user_org_grants", return_value=[], autospec=True),
        patch.object(auth_workspace, "provision_workspace", return_value=("founder-ws-abc", "Founder Labs"), autospec=True) as prov,
        patch.object(auth_workspace, "_issue_token_pair", return_value=_fake_tokens(), autospec=True),
    ):
        r = client.post(
            "/api/auth/workspaces/create",
            json={"workspace_type": "team", "company_name": "Founder Labs"},
        )
    assert r.status_code == 200
    assert r.json()["org_id"] == "founder-ws-abc"
    assert r.json()["workspace_name"] == "Founder Labs"
    assert r.json()["access_token"] == "access-tok"
    prov.assert_called_once()

    # Rejects if user already has an org grant
    with (
        patch.object(auth_workspace, "_ensure_identity_ready", autospec=True),
        patch.object(auth_workspace, "get_user_by_id", return_value=user, autospec=True),
        patch.object(auth_workspace, "get_user_org_grants", return_value=[OrgGrant(org_id="existing", role="member")], autospec=True),
    ):
        r_dup = client.post("/api/auth/workspaces/create", json={"workspace_type": "personal"})
        assert r_dup.status_code == 400

    # Rejects when self-signup is disabled
    monkeypatch.setenv("AUTH_SELF_SIGNUP_ENABLED", "false")
    with patch.object(auth_workspace, "_ensure_identity_ready", autospec=True):
        r_off = client.post("/api/auth/workspaces/create", json={"workspace_type": "personal"})
        assert r_off.status_code == 403
