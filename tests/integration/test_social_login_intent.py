"""Integration tests for strict social OAuth intent (login vs signup), edge cases, and Microsoft v2.0 OIDC."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.routes import auth_social
from api.services import social_linking
from api.services.social_login import SocialLoginError, resolve_social_user
from local_rag.db.auth_email_code_store import AuthEmailCodeRecord, VerifyCodeResult
from local_rag.db.social_login_store import SocialAttemptError, SocialLoginAttempt
from local_rag.db.social_pending_store import KIND_VERIFY_EMAIL, SocialPendingAction
from local_rag.security.oidc_client import OidcDiscovery
from local_rag.security.rate_limit.service import LoginRateLimitStatus
from local_rag.security.social_oidc import (
    SocialStateClaims,
    build_social_authorization_url,
    create_social_state_token,
    parse_social_state_details,
    resolve_social_identity,
)
from local_rag.security.social_providers import list_social_providers, social_provider_config


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(auth_social.router)
    return TestClient(app)


def _user(**overrides):
    defaults = {
        "id": "user-1",
        "email": "alice@example.test",
        "display_name": "Alice",
        "is_active": True,
        "is_platform_admin": False,
        "password_login_enabled": True,
        "password_hash": "hash",
    }
    defaults.update(overrides)
    return SimpleNamespace(**defaults)


def _set_common_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SMARTD_PUBLIC_UI_URL", "https://app.example.test")
    monkeypatch.setenv("SMARTD_PUBLIC_API_URL", "https://api.example.test")
    monkeypatch.setenv("JWT_SECRET_KEY", "a-very-long-test-secret-key-at-least-32-chars")
    monkeypatch.setenv("AUTH_SELF_SIGNUP_ENABLED", "true")


# --- Edge Case 1: Unregistered user on /login (intent=login, no invite) ---


def test_edge1_unregistered_social_login_is_blocked_with_zero_db_writes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_common_env(monkeypatch)
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_ID", "gid")
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_SECRET", "gsec")
    client = _client()

    state = create_social_state_token(provider="google", nonce="nonce-1", intent="login")
    with (
        patch.object(auth_social, "_ensure_identity_ready", autospec=True),
        patch.object(
            auth_social,
            "consume_social_login_attempt",
            return_value=SocialLoginAttempt("google", "nonce-1", "pkce-verif", return_to=None),
            autospec=True,
        ),
        patch.object(
            auth_social,
            "resolve_social_identity",
            return_value={
                "subject": "g-unregistered",
                "email": "stranger@example.test",
                "display_name": "Stranger",
                "email_verified": "true",
            },
            autospec=True,
        ),
        patch("api.services.social_login.get_social_identity", return_value=None, autospec=True),
        patch("api.services.social_login.get_user_by_email", return_value=None, autospec=True),
        patch("api.services.social_login.create_user_without_password", autospec=True) as create_user,
        patch("api.services.social_login.provision_personal_workspace", autospec=True) as provision,
    ):
        resp = client.get(f"/api/auth/social/callback?code=ok&state={state}", follow_redirects=False)

    assert resp.status_code == 302
    assert resp.headers["location"] == "https://app.example.test/signup?social_error=account_not_found&provider=google"
    create_user.assert_not_called()
    provision.assert_not_called()


# --- Edge Case 2: Unregistered user on /signup (intent=signup + Terms required) ---


def test_edge2_authorize_signup_requires_terms_and_binds_intent_in_state(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_common_env(monkeypatch)
    monkeypatch.setenv("GITHUB_OAUTH_CLIENT_ID", "gh-id")
    monkeypatch.setenv("GITHUB_OAUTH_CLIENT_SECRET", "gh-sec")
    client = _client()

    with patch.object(auth_social, "_ensure_identity_ready", autospec=True):
        # Without accept_terms=true -> blocked at /authorize
        r_no_terms = client.get(
            "/api/auth/social/github/authorize?intent=signup",
            follow_redirects=False,
        )
    assert r_no_terms.status_code == 302
    assert r_no_terms.headers["location"] == "https://app.example.test/signup?social_error=terms_required"

    captured_states: list[str] = []
    with (
        patch.object(auth_social, "_ensure_identity_ready", autospec=True),
        patch.object(
            auth_social,
            "create_social_login_attempt",
            side_effect=lambda *, state, provider, nonce, code_verifier, return_to=None: captured_states.append(state),
            autospec=True,
        ),
        patch.object(
            auth_social,
            "build_social_authorization_url",
            return_value="https://github.com/login/oauth/authorize?ok=1",
            autospec=True,
        ),
    ):
        r_ok = client.get(
            "/api/auth/social/github/authorize?intent=signup&accept_terms=true&terms_version=2026-12-25",
            follow_redirects=False,
        )
    assert r_ok.status_code == 302
    assert len(captured_states) == 1
    parsed = parse_social_state_details(captured_states[0])
    assert parsed.provider == "github"
    assert parsed.intent == "signup"
    assert parsed.terms_version == "2026-12-25"


# --- Edge Case 3: Existing password-only user on login OR signup -> /login/social/link ---


@pytest.mark.parametrize("intent", ["login", "signup"])
def test_edge3_existing_password_user_routes_to_link_never_auto_links(
    monkeypatch: pytest.MonkeyPatch,
    intent: str,
) -> None:
    _set_common_env(monkeypatch)
    existing = _user(password_login_enabled=True)
    state = create_social_state_token(provider="google", nonce="n-link", intent=intent)
    client = _client()

    with (
        patch.object(auth_social, "_ensure_identity_ready", autospec=True),
        patch.object(
            auth_social,
            "consume_social_login_attempt",
            return_value=SocialLoginAttempt("google", "n-link", "v1"),
            autospec=True,
        ),
        patch.object(
            auth_social,
            "resolve_social_identity",
            return_value={"subject": "g-sub", "email": existing.email, "display_name": "Alice", "email_verified": "true"},
            autospec=True,
        ),
        patch("api.services.social_login.get_social_identity", return_value=None, autospec=True),
        patch("api.services.social_login.get_user_by_email", return_value=existing, autospec=True),
        patch("api.services.social_login.get_user_org_grants", return_value=[], autospec=True),
        patch("api.services.social_login.link_social_identity", autospec=True) as auto_link,
        patch.object(auth_social, "get_user_by_email", return_value=existing, autospec=True),
        patch.object(auth_social, "start_pending_link", return_value="pending-link-token-1234", autospec=True),
    ):
        resp = client.get(f"/api/auth/social/callback?code=c1&state={state}", follow_redirects=False)

    assert resp.status_code == 302
    assert resp.headers["location"] == "https://app.example.test/login/social/link#token=pending-link-token-1234"
    auto_link.assert_not_called()


# --- Edge Case 4 & 7: Existing linked user (active vs suspended vs force_sso) ---


@pytest.mark.parametrize("intent", ["login", "signup"])
def test_edge4_existing_linked_user_signs_in_without_duplicate(
    monkeypatch: pytest.MonkeyPatch,
    intent: str,
) -> None:
    _set_common_env(monkeypatch)
    existing = _user(password_login_enabled=False, password_hash=None)
    linked = SimpleNamespace(user_id=existing.id)
    with (
        patch("api.services.social_login.get_social_identity", return_value=linked, autospec=True),
        patch("api.services.social_login.get_user_by_id", return_value=existing, autospec=True),
        patch("api.services.social_login.get_user_org_grants", return_value=[], autospec=True),
        patch("api.services.social_login.create_user_without_password", autospec=True) as create_user,
    ):
        out = resolve_social_user(
            provider="microsoft",
            subject="oid-123",
            email=existing.email,
            email_verified=True,
            display_name="Alice",
            intent=intent,
        )
    assert out.id == existing.id
    create_user.assert_not_called()


def test_edge7_suspended_user_is_blocked() -> None:
    suspended = _user(is_active=False)
    linked = SimpleNamespace(user_id=suspended.id)
    with (
        patch("api.services.social_login.get_social_identity", return_value=linked, autospec=True),
        patch("api.services.social_login.get_user_by_id", return_value=suspended, autospec=True),
    ):
        with pytest.raises(SocialLoginError) as caught:
            resolve_social_user(
                provider="google",
                subject="g-1",
                email=suspended.email,
                email_verified=True,
                display_name="Suspended",
                intent="login",
            )
    assert caught.value.code == "failed"


# --- Edge Case 5: Invited user (matching email vs mismatched email) ---


def test_edge5_invite_allows_login_intent_only_when_email_matches(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AUTH_SELF_SIGNUP_ENABLED", "false")
    inv = SimpleNamespace(id="inv-1", email="invited@example.test", org_id="acme", role="member")
    created = _user(id="u-inv", email="invited@example.test", password_login_enabled=False, password_hash=None)

    with (
        patch("api.services.social_login.get_invitation_by_id", return_value=inv, autospec=True),
        patch("api.services.social_login.invitation_is_open", return_value=True, autospec=True),
        patch("api.services.social_login.org_force_sso", return_value=False, autospec=True),
        patch("api.services.social_login.get_social_identity", return_value=None, autospec=True),
        patch("api.services.social_login.get_user_by_email", return_value=None, autospec=True),
        patch("api.services.social_login.create_user_without_password", return_value=created, autospec=True) as create_u,
        patch("api.services.social_login.link_social_identity", autospec=True),
        patch("api.services.social_login.mark_invitation_accepted", autospec=True) as mark_acc,
    ):
        # Mismatched email -> rejected even with open invite
        with pytest.raises(SocialLoginError) as bad:
            resolve_social_user(
                provider="microsoft",
                subject="oid-wrong",
                email="other@example.test",
                email_verified=True,
                display_name="Other",
                invitation_id="inv-1",
                intent="login",
            )
        assert bad.value.code == "account_not_found"
        create_u.assert_not_called()

        # Matching email -> creates user & accepts invite even when self_signup_enabled=false
        user = resolve_social_user(
            provider="microsoft",
            subject="oid-good",
            email="invited@example.test",
            email_verified=True,
            display_name="Invited",
            invitation_id="inv-1",
            intent="login",
        )
        assert user.id == "u-inv"
        mark_acc.assert_called_once_with("inv-1")


# --- Edge Case 6: Unverified email OTP preserves intent=login and blocks unregistered email ---


def test_edge6_unverified_email_otp_blocks_unregistered_user_on_login_intent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_common_env(monkeypatch)
    client = _client()
    action = SocialPendingAction(
        kind=KIND_VERIFY_EMAIL,
        provider="github",
        subject="gh-unreg",
        email=None,
        display_name="Unreg",
        target_user_id=None,
        invite_id=None,
        return_to=None,
        expires_at=datetime.now(UTC) + timedelta(minutes=8),
        intent="login",
        terms_version=None,
    )
    otp_record = AuthEmailCodeRecord(
        id="otp-1",
        email="nobody@example.test",
        purpose="social_email_verify",
        user_id=None,
        payload={"provider": "github", "subject": "gh-unreg"},
        attempts=0,
        max_attempts=5,
        expires_at=datetime.now(UTC) + timedelta(minutes=8),
        consumed_at=datetime.now(UTC),
        created_at=datetime.now(UTC),
    )

    with (
        patch.object(auth_social, "_ensure_identity_ready", autospec=True),
        patch.object(social_linking, "get_social_pending_action", return_value=action, autospec=True),
        patch.object(social_linking, "login_rate_limit_status", return_value=LoginRateLimitStatus.ALLOWED, autospec=True),
        patch.object(
            social_linking,
            "verify_and_consume_email_code",
            return_value=VerifyCodeResult(ok=True, reason="ok", record=otp_record),
            autospec=True,
        ),
        patch.object(social_linking, "consume_social_pending_action", return_value=action, autospec=True),
        patch("api.services.social_login.get_social_identity", return_value=None, autospec=True),
        patch("api.services.social_login.get_user_by_email", return_value=None, autospec=True),
        patch("api.services.social_login.create_user_without_password", autospec=True) as create_u,
    ):
        resp = client.post(
            "/api/auth/social/verify-email/confirm",
            json={"token": "verify-tok-1234567890", "email": "nobody@example.test", "code": "654321"},
        )

    assert resp.status_code == 404
    assert "Create an account" in resp.json()["detail"]
    create_u.assert_not_called()


# --- Edge Case 8 & 9: self_signup_enabled=false & state tampering / replay ---


def test_edge8_signup_disabled_blocks_authorize(monkeypatch: pytest.MonkeyPatch) -> None:
    _set_common_env(monkeypatch)
    monkeypatch.setenv("AUTH_SELF_SIGNUP_ENABLED", "false")
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_ID", "gid")
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_SECRET", "gsec")
    client = _client()

    with patch.object(auth_social, "_ensure_identity_ready", autospec=True):
        resp = client.get(
            "/api/auth/social/google/authorize?intent=signup&accept_terms=true",
            follow_redirects=False,
        )
    assert resp.status_code == 302
    assert resp.headers["location"] == "https://app.example.test/login?social_error=signup_disabled"


def test_edge9_callback_ignores_query_intent_and_rejects_replayed_state(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_common_env(monkeypatch)
    client = _client()
    # State was created with intent="login", attacker appends &intent=signup to callback URL
    state = create_social_state_token(provider="google", nonce="n-tamper", intent="login")

    with (
        patch.object(auth_social, "_ensure_identity_ready", autospec=True),
        patch.object(
            auth_social,
            "consume_social_login_attempt",
            return_value=SocialLoginAttempt("google", "n-tamper", "v-tamper"),
            autospec=True,
        ),
        patch.object(
            auth_social,
            "resolve_social_identity",
            return_value={"subject": "g-99", "email": "new@example.test", "display_name": "New", "email_verified": "true"},
            autospec=True,
        ),
        patch("api.services.social_login.get_social_identity", return_value=None, autospec=True),
        patch("api.services.social_login.get_user_by_email", return_value=None, autospec=True),
    ):
        resp = client.get(
            f"/api/auth/social/callback?code=c1&state={state}&intent=signup",
            follow_redirects=False,
        )
    assert resp.status_code == 302
    assert "social_error=account_not_found" in resp.headers["location"]

    # Replaying the consumed state fails with state_invalid
    with (
        patch.object(auth_social, "_ensure_identity_ready", autospec=True),
        patch.object(
            auth_social,
            "consume_social_login_attempt",
            side_effect=SocialAttemptError("state_invalid", "already consumed"),
            autospec=True,
        ),
    ):
        r_replay = client.get(f"/api/auth/social/callback?code=c1&state={state}", follow_redirects=False)
    assert r_replay.status_code == 302
    assert r_replay.headers["location"] == "https://app.example.test/login?social_error=state_invalid"


# --- Microsoft OAuth v2.0 Provider Config, Authorize URL, Graph Fallback & xms_edov ---


def test_microsoft_v2_config_and_authorize_url(monkeypatch: pytest.MonkeyPatch) -> None:
    _set_common_env(monkeypatch)
    monkeypatch.delenv("MICROSOFT_OAUTH_CLIENT_ID", raising=False)
    monkeypatch.delenv("MICROSOFT_OAUTH_CLIENT_SECRET", raising=False)
    monkeypatch.delenv("MICROSOFT_OAUTH_TENANT", raising=False)
    assert social_provider_config("microsoft") is None

    monkeypatch.setenv("MICROSOFT_OAUTH_CLIENT_ID", "ms-client-id")
    monkeypatch.setenv("MICROSOFT_OAUTH_CLIENT_SECRET", "ms-client-secret")
    cfg = social_provider_config("microsoft")
    assert cfg is not None
    assert cfg.discovery_url == "https://login.microsoftonline.com/common/v2.0"
    assert "User.Read" in cfg.scopes
    assert "openid" in cfg.scopes

    providers = {p["id"]: p["enabled"] for p in list_social_providers()}
    assert providers["microsoft"] is True

    fake_discovery = OidcDiscovery(
        issuer="https://login.microsoftonline.com/common/v2.0",
        authorization_endpoint="https://login.microsoftonline.com/common/oauth2/v2.0/authorize",
        token_endpoint="https://login.microsoftonline.com/common/oauth2/v2.0/token",
        jwks_uri="https://login.microsoftonline.com/common/discovery/v2.0/keys",
        userinfo_endpoint="https://graph.microsoft.com/oidc/userinfo",
    )
    with patch("local_rag.security.social_oidc.fetch_oidc_discovery", return_value=fake_discovery, autospec=True):
        url = build_social_authorization_url(
            cfg,
            state="st-ms",
            nonce="nonce-ms",
            code_challenge="chal-ms",
        )
    parsed = urlparse(url)
    qs = parse_qs(parsed.query)
    assert parsed.netloc == "login.microsoftonline.com"
    assert parsed.path == "/common/oauth2/v2.0/authorize"
    assert qs["code_challenge_method"] == ["S256"]
    assert qs["nonce"] == ["nonce-ms"]
    assert "User.Read" in qs["scope"][0]


def test_microsoft_identity_uses_immutable_oid_and_protects_unverified_email(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_common_env(monkeypatch)
    monkeypatch.setenv("MICROSOFT_OAUTH_CLIENT_ID", "ms-client-id")
    monkeypatch.setenv("MICROSOFT_OAUTH_CLIENT_SECRET", "ms-client-secret")
    monkeypatch.setenv("MICROSOFT_OAUTH_TENANT", "common")

    fake_discovery = OidcDiscovery(
        issuer="https://login.microsoftonline.com/common/v2.0",
        authorization_endpoint="https://login.microsoftonline.com/common/oauth2/v2.0/authorize",
        token_endpoint="https://login.microsoftonline.com/common/oauth2/v2.0/token",
        jwks_uri="https://login.microsoftonline.com/common/discovery/v2.0/keys",
        userinfo_endpoint="https://graph.microsoft.com/oidc/userinfo",
    )

    # Case A: Missing email_verified & no xms_edov, email fetched from Graph -> email_verified MUST be false!
    with (
        patch("local_rag.security.social_oidc._token_request", return_value={"id_token": "id1", "access_token": "at1"}, autospec=True),
        patch("local_rag.security.social_oidc.fetch_oidc_discovery", return_value=fake_discovery, autospec=True),
        patch(
            "local_rag.security.social_oidc.verify_oidc_id_token",
            return_value={"oid": "immutable-oid-1", "sub": "sub-1", "name": "Guest User"},
            autospec=True,
        ),
        patch(
            "local_rag.security.social_oidc._microsoft_graph_profile",
            return_value={"mail": "guest@external.test", "displayName": "Guest User"},
            autospec=True,
        ),
    ):
        ident = resolve_social_identity("microsoft", code="c1", code_verifier="v1", nonce="n1")
    assert ident["subject"] == "immutable-oid-1"
    assert ident["email"] == "guest@external.test"
    assert ident["email_verified"] == "false"

    # Case B: Explicit xms_edov=1 with non-guest email -> email_verified is true!
    with (
        patch("local_rag.security.social_oidc._token_request", return_value={"id_token": "id2", "access_token": "at2"}, autospec=True),
        patch("local_rag.security.social_oidc.fetch_oidc_discovery", return_value=fake_discovery, autospec=True),
        patch(
            "local_rag.security.social_oidc.verify_oidc_id_token",
            return_value={
                "oid": "immutable-oid-2",
                "sub": "sub-2",
                "email": "verified@contoso.com",
                "name": "Verified User",
                "xms_edov": 1,
            },
            autospec=True,
        ),
    ):
        ident2 = resolve_social_identity("microsoft", code="c2", code_verifier="v2", nonce="n2")
    assert ident2["subject"] == "immutable-oid-2"
    assert ident2["email"] == "verified@contoso.com"
    assert ident2["email_verified"] == "true"
