"""Sign-in workflow gaps: SSO callback redirects and MFA on token exchange."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.routes import auth_social, auth_sso
from api.services.login_mfa import require_login_mfa
from local_rag.security.oidc_client import create_sso_exchange_token, create_sso_state_token
from local_rag.security.social_oidc import create_social_exchange_token


@pytest.fixture
def jwt_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JWT_SECRET_KEY", "t" * 32)
    monkeypatch.setenv("SMARTD_PUBLIC_UI_URL", "http://localhost:3000")


def _sso_client() -> TestClient:
    app = FastAPI()
    app.include_router(auth_sso.router)
    return TestClient(app)


def _social_client() -> TestClient:
    app = FastAPI()
    app.include_router(auth_social.router)
    return TestClient(app)


def test_sso_callback_without_code_redirects_to_login(jwt_env: None) -> None:
    with patch("api.routes.auth_sso._ensure_identity_ready", autospec=True):
        response = _sso_client().get("/api/auth/sso/callback", follow_redirects=False)
    assert response.status_code == 302
    assert response.headers["location"] == "http://localhost:3000/login?sso_error=sso_failed"


def test_sso_callback_keeps_org_from_state(jwt_env: None) -> None:
    state = create_sso_state_token(org_id="acme", nonce="nonce-1")
    with patch("api.routes.auth_sso._ensure_identity_ready", autospec=True):
        response = _sso_client().get(
            "/api/auth/sso/callback",
            params={"state": state, "error": "access_denied"},
            follow_redirects=False,
        )
    assert response.status_code == 302
    assert response.headers["location"] == "http://localhost:3000/login?sso_error=cancelled&org=acme"


def test_saml_acs_without_response_redirects_to_login(jwt_env: None) -> None:
    with patch("api.routes.auth_sso._ensure_identity_ready", autospec=True):
        response = _sso_client().post("/api/auth/sso/saml/acs", data={}, follow_redirects=False)
    assert response.status_code == 302
    assert response.headers["location"] == "http://localhost:3000/login?sso_error=sso_failed"


def test_require_login_mfa_rejects_missing_and_wrong_codes() -> None:
    user = SimpleNamespace(id="user-1", is_platform_admin=False)
    with (
        patch("api.services.login_mfa.mfa_required_for_user", return_value=True, autospec=True),
        patch("api.services.login_mfa.is_user_mfa_verified", return_value=True, autospec=True),
        patch("api.services.login_mfa.verify_user_mfa_code", return_value=False, autospec=True),
    ):
        with pytest.raises(Exception) as missing:
            require_login_mfa(user, None)
        assert missing.value.status_code == 401
        assert missing.value.detail["code"] == "MFA_REQUIRED"
        with pytest.raises(Exception) as wrong:
            require_login_mfa(user, "000000")
        assert wrong.value.status_code == 401
        assert "authenticator code" in wrong.value.detail["detail"]


def test_social_exchange_requires_mfa_when_enrolled(jwt_env: None) -> None:
    token = create_social_exchange_token(user_id="user-1")
    user = SimpleNamespace(id="user-1", is_active=True)
    with (
        patch("api.routes.auth_social._ensure_identity_ready", autospec=True),
        patch("api.routes.auth_social.get_user_by_id", return_value=user, autospec=True),
        patch("api.services.login_mfa.mfa_required_for_user", return_value=True, autospec=True),
        patch("api.services.login_mfa.is_user_mfa_verified", return_value=True, autospec=True),
    ):
        response = _social_client().post(
            "/api/auth/social/exchange",
            json={"exchange_token": token},
        )
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "MFA_REQUIRED"


def test_sso_exchange_requires_mfa_when_enrolled(jwt_env: None) -> None:
    token = create_sso_exchange_token(user_id="user-1", org_id="acme")
    user = SimpleNamespace(id="user-1", is_active=True)
    with (
        patch("api.routes.auth_sso._ensure_identity_ready", autospec=True),
        patch("api.routes.auth_sso.get_user_by_id", return_value=user, autospec=True),
        patch(
            "api.routes.auth_sso.get_user_org_grants",
            return_value=[SimpleNamespace(org_id="acme")],
            autospec=True,
        ),
        patch("api.services.login_mfa.mfa_required_for_user", return_value=True, autospec=True),
        patch("api.services.login_mfa.is_user_mfa_verified", return_value=True, autospec=True),
    ):
        response = _sso_client().post(
            "/api/auth/sso/exchange",
            json={"exchange_token": token},
        )
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "MFA_REQUIRED"
