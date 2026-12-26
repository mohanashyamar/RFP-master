"""Social sign-in configuration and account-linking rules."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.routes import auth_social
from api.services.social_login import SocialLoginError, resolve_social_user
from local_rag.security.social_providers import list_social_providers, social_provider_config


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(auth_social.router)
    return TestClient(app)


def test_unconfigured_providers_are_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (
        "GOOGLE_OAUTH_CLIENT_ID",
        "GOOGLE_OAUTH_CLIENT_SECRET",
        "MICROSOFT_OAUTH_CLIENT_ID",
        "MICROSOFT_OAUTH_CLIENT_SECRET",
        "GITHUB_OAUTH_CLIENT_ID",
        "GITHUB_OAUTH_CLIENT_SECRET",
        "APPLE_OAUTH_CLIENT_ID",
        "APPLE_OAUTH_TEAM_ID",
        "APPLE_OAUTH_KEY_ID",
        "APPLE_OAUTH_PRIVATE_KEY",
    ):
        monkeypatch.delenv(name, raising=False)
    assert social_provider_config("google") is None
    providers = {item["id"]: item["enabled"] for item in list_social_providers()}
    assert providers == {
        "google": False,
        "microsoft": False,
        "github": False,
        "apple": False,
    }


def test_google_enables_only_with_both_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_ID", "google-client")
    monkeypatch.delenv("GOOGLE_OAUTH_CLIENT_SECRET", raising=False)
    assert social_provider_config("google") is None
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_SECRET", "google-secret")
    config = social_provider_config("google")
    assert config is not None
    assert config.client_id == "google-client"


def test_authorize_hides_unconfigured_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GOOGLE_OAUTH_CLIENT_ID", raising=False)
    monkeypatch.delenv("GOOGLE_OAUTH_CLIENT_SECRET", raising=False)
    with patch("api.routes.auth_social._ensure_identity_ready", autospec=True):
        response = _client().get("/api/auth/social/google/authorize", follow_redirects=False)
    assert response.status_code == 404


def test_callback_get_without_code_redirects_to_login(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SMARTD_PUBLIC_UI_URL", "http://localhost:3000")
    with patch("api.routes.auth_social._ensure_identity_ready", autospec=True):
        response = _client().get("/api/auth/social/callback", follow_redirects=False)
    assert response.status_code == 302
    assert response.headers["location"] == "http://localhost:3000/login?social_error=failed"


def test_providers_endpoint_omits_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GITHUB_OAUTH_CLIENT_ID", "github-client")
    monkeypatch.setenv("GITHUB_OAUTH_CLIENT_SECRET", "github-secret")
    response = _client().get("/api/auth/social/providers")
    assert response.status_code == 200
    body = response.json()
    github = next(item for item in body["providers"] if item["id"] == "github")
    assert github["enabled"] is True
    assert "github-secret" not in response.text
    assert "client_secret" not in response.text


def _user(**overrides):
    values = {
        "id": "user-1",
        "email": "person@example.test",
        "is_active": True,
        "is_platform_admin": False,
        "password_login_enabled": True,
        "password_hash": "hash",
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def test_social_login_rejects_unverified_email() -> None:
    with pytest.raises(SocialLoginError) as caught:
        resolve_social_user(
            provider="google",
            subject="sub-1",
            email="person@example.test",
            email_verified=False,
            display_name="Person",
        )
    assert caught.value.code == "unverified_email"


def test_social_login_does_not_link_existing_password_account() -> None:
    with (
        patch("api.services.social_login.get_social_identity", return_value=None, autospec=True),
        patch("api.services.social_login.get_user_by_email", return_value=_user(), autospec=True),
        patch("api.services.social_login.get_user_org_grants", return_value=[], autospec=True),
        patch("api.services.social_login.link_social_identity", autospec=True) as link,
    ):
        with pytest.raises(SocialLoginError) as caught:
            resolve_social_user(
                provider="google",
                subject="sub-1",
                email="person@example.test",
                email_verified=True,
                display_name="Person",
            )
    assert caught.value.code == "account_exists"
    link.assert_not_called()


def test_social_login_rejects_unregistered_user_on_login_intent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AUTH_SELF_SIGNUP_ENABLED", "true")
    with (
        patch("api.services.social_login.get_social_identity", return_value=None, autospec=True),
        patch("api.services.social_login.get_user_by_email", return_value=None, autospec=True),
        patch("api.services.social_login.create_user_without_password", autospec=True) as create_user,
        patch("api.services.social_login.link_social_identity", autospec=True) as link,
        patch("api.services.social_login.provision_personal_workspace", autospec=True) as provision,
    ):
        with pytest.raises(SocialLoginError) as caught:
            resolve_social_user(
                provider="github",
                subject="42",
                email="new@example.test",
                email_verified=True,
                display_name="New",
                intent="login",
            )
    assert caught.value.code == "account_not_found"
    create_user.assert_not_called()
    link.assert_not_called()
    provision.assert_not_called()


def test_social_signup_provisions_personal_workspace_and_records_terms(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AUTH_SELF_SIGNUP_ENABLED", "true")
    created = _user(password_login_enabled=False, password_hash=None)
    with (
        patch("api.services.social_login.get_social_identity", return_value=None, autospec=True),
        patch("api.services.social_login.get_user_by_email", return_value=None, autospec=True),
        patch("api.services.social_login.create_user_without_password", return_value=created, autospec=True) as create_user,
        patch("api.services.social_login.link_social_identity", autospec=True) as link,
        patch("api.services.social_login.record_terms_acceptance", autospec=True) as record_terms,
        patch(
            "api.services.social_login.provision_personal_workspace",
            return_value=("new-workspace-abc123", "New's Workspace"),
            autospec=True,
        ) as provision,
    ):
        user = resolve_social_user(
            provider="github",
            subject="42",
            email="new@example.test",
            email_verified=True,
            display_name="New",
            intent="signup",
            terms_version="2026-12-25",
        )
    assert user.id == "user-1"
    create_user.assert_called_once()
    link.assert_called_once()
    record_terms.assert_called_once_with("user-1", "2026-12-25")
    provision.assert_called_once_with(
        user_id="user-1",
        email="new@example.test",
        display_name="New",
    )


def test_social_signup_rejects_when_self_signup_disabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AUTH_SELF_SIGNUP_ENABLED", "false")
    with (
        patch("api.services.social_login.get_social_identity", return_value=None, autospec=True),
        patch("api.services.social_login.get_user_by_email", return_value=None, autospec=True),
        patch("api.services.social_login.create_user_without_password", autospec=True) as create_user,
        patch("api.services.social_login.link_social_identity", autospec=True) as link,
        patch("api.services.social_login.provision_personal_workspace", autospec=True) as provision,
    ):
        with pytest.raises(SocialLoginError) as caught:
            resolve_social_user(
                provider="github",
                subject="42",
                email="new@example.test",
                email_verified=True,
                display_name="New",
                intent="signup",
            )
    assert caught.value.code == "signup_disabled"
    create_user.assert_not_called()
    link.assert_not_called()
    provision.assert_not_called()


def test_social_login_blocks_silent_auto_link_on_passwordless_account() -> None:
    invited = _user(password_login_enabled=False, password_hash=None)
    with (
        patch("api.services.social_login.get_social_identity", return_value=None, autospec=True),
        patch("api.services.social_login.get_user_by_email", return_value=invited, autospec=True),
        patch("api.services.social_login.get_user_org_grants", return_value=[], autospec=True),
        patch("api.services.social_login.link_social_identity", autospec=True) as link,
    ):
        with pytest.raises(SocialLoginError) as caught:
            resolve_social_user(
                provider="google",
                subject="sub-9",
                email="person@example.test",
                email_verified=True,
                display_name="Person",
            )
    assert caught.value.code == "account_exists"
    link.assert_not_called()


def test_social_login_blocks_force_sso_org() -> None:
    linked = SimpleNamespace(user_id="user-1")
    with (
        patch("api.services.social_login.get_social_identity", return_value=linked, autospec=True),
        patch("api.services.social_login.get_user_by_id", return_value=_user(password_login_enabled=False), autospec=True),
        patch(
            "api.services.social_login.get_user_org_grants",
            return_value=[SimpleNamespace(org_id="acme")],
            autospec=True,
        ),
        patch("api.services.social_login.org_force_sso", return_value=True, autospec=True),
    ):
        with pytest.raises(SocialLoginError) as caught:
            resolve_social_user(
                provider="google",
                subject="sub-1",
                email="person@example.test",
                email_verified=True,
                display_name="Person",
            )
    assert caught.value.code == "force_sso"
