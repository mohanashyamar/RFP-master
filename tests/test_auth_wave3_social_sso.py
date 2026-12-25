"""Wave 3 tests: social account linking, unverified-email OTP fallback, distinct errors, and next deep-links."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.deps.auth import AuthenticatedUser, require_authenticated_user
from api.routes import auth_social, auth_sso
from api.routes.auth import TokenResponse
from api.services import social_linking
from local_rag.db.auth_email_code_store import AuthEmailCodeRecord, VerifyCodeResult
from local_rag.db.social_login_store import SocialAttemptError, SocialIdentity, SocialLoginAttempt
from local_rag.db.social_pending_store import KIND_LINK_EXISTING, KIND_VERIFY_EMAIL, SocialPendingAction
from local_rag.security.social_oidc import SocialStateClaims
from local_rag.db.sso_login_store import SsoAttemptError, SsoLoginAttempt
from local_rag.security.password import hash_password
from local_rag.security.rate_limit.service import LoginRateLimitStatus
from local_rag.security.safe_redirect import sanitize_return_to
from local_rag.security.user_store import User


def _social_client(auth_user: AuthenticatedUser | None = None) -> TestClient:
    app = FastAPI()
    app.include_router(auth_social.router)
    if auth_user is not None:
        app.dependency_overrides[require_authenticated_user] = lambda: auth_user
    return TestClient(app)


def _sso_client() -> TestClient:
    app = FastAPI()
    app.include_router(auth_sso.router)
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
        "id": "u-1",
        "email": "alice@example.test",
        "display_name": "Alice",
        "is_active": True,
        "is_platform_admin": False,
        "token_version": 1,
        "password_hash": hash_password("correct-horse-battery-staple"),
        "password_login_enabled": True,
    }
    vals.update(overrides)
    return User(**vals)


def test_sanitize_return_to_blocks_open_redirects() -> None:
    assert sanitize_return_to("/app/orgs/acme/home?tab=1") == "/app/orgs/acme/home?tab=1"
    assert sanitize_return_to("https://evil.test/phish") is None
    assert sanitize_return_to("//evil.test/phish") is None
    assert sanitize_return_to("/login?foo=1") is None
    assert sanitize_return_to("/app\\evil") is None
    assert sanitize_return_to("/app\nheader") is None
    assert sanitize_return_to("") is None


def test_social_callback_distinguishes_cancelled_and_state_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SMARTD_PUBLIC_UI_URL", "https://app.example.test")
    client = _social_client()

    with patch.object(auth_social, "_ensure_identity_ready", autospec=True):
        r_cancel = client.get("/api/auth/social/callback?error=access_denied", follow_redirects=False)
        assert r_cancel.status_code == 302
        assert r_cancel.headers["location"] == "https://app.example.test/login?social_error=cancelled"

    with (
        patch.object(auth_social, "_ensure_identity_ready", autospec=True),
        patch.object(auth_social, "parse_social_state_details", return_value=SocialStateClaims("google", "n1", None, "login", None), autospec=True),
        patch.object(
            auth_social,
            "consume_social_login_attempt",
            side_effect=SocialAttemptError("state_expired", "expired"),
            autospec=True,
        ),
    ):
        r_exp = client.get("/api/auth/social/callback?code=abc&state=st", follow_redirects=False)
        assert r_exp.status_code == 302
        assert r_exp.headers["location"] == "https://app.example.test/login?social_error=state_expired"

    with (
        patch.object(auth_social, "_ensure_identity_ready", autospec=True),
        patch.object(auth_social, "parse_social_state_details", side_effect=ValueError("Invalid social login state."), autospec=True),
    ):
        r_inv = client.get("/api/auth/social/callback?code=abc&state=bad", follow_redirects=False)
        assert r_inv.status_code == 302
        assert r_inv.headers["location"] == "https://app.example.test/login?social_error=state_invalid"


def test_social_authorize_and_callback_carry_next_deep_link(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SMARTD_PUBLIC_UI_URL", "https://app.example.test")
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_ID", "gid")
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_SECRET", "gsec")
    monkeypatch.setenv("JWT_SECRET_KEY", "a-very-long-test-secret-key-at-least-32-chars")
    captured_return_to: list[str | None] = []
    client = _social_client()

    with (
        patch.object(auth_social, "_ensure_identity_ready", autospec=True),
        patch.object(
            auth_social,
            "create_social_login_attempt",
            side_effect=lambda *, state, provider, nonce, code_verifier, return_to=None: captured_return_to.append(return_to),
            autospec=True,
        ),
        patch.object(auth_social, "build_social_authorization_url", return_value="https://accounts.google.com/auth", autospec=True),
    ):
        r_auth = client.get(
            "/api/auth/social/google/authorize?next=/app/orgs/acme/query",
            follow_redirects=False,
        )
    assert r_auth.status_code == 302
    assert captured_return_to == ["/app/orgs/acme/query"]

    with (
        patch.object(auth_social, "_ensure_identity_ready", autospec=True),
        patch.object(auth_social, "parse_social_state_details", return_value=SocialStateClaims("google", "n1", None, "login", None), autospec=True),
        patch.object(
            auth_social,
            "consume_social_login_attempt",
            return_value=SocialLoginAttempt("google", "n1", "verif", return_to="/app/orgs/acme/query"),
            autospec=True,
        ),
        patch.object(
            auth_social,
            "resolve_social_identity",
            return_value={"subject": "s1", "email": "a@b.test", "display_name": "A", "email_verified": "true"},
            autospec=True,
        ),
        patch.object(auth_social, "resolve_social_user", return_value=_user(), autospec=True),
        patch.object(auth_social, "create_social_exchange_token", return_value="ex-tok-1", autospec=True),
    ):
        r_cb = client.get("/api/auth/social/callback?code=abc&state=st", follow_redirects=False)
    assert r_cb.status_code == 302
    frag = parse_qs(urlparse(r_cb.headers["location"]).fragment)
    assert frag["exchange"] == ["ex-tok-1"]
    assert frag["next"] == ["/app/orgs/acme/query"]


def test_social_callback_account_exists_redirects_to_link_and_confirm_links(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SMARTD_PUBLIC_UI_URL", "https://app.example.test")
    existing = _user()
    client = _social_client()

    with (
        patch.object(auth_social, "_ensure_identity_ready", autospec=True),
        patch.object(auth_social, "parse_social_state_details", return_value=SocialStateClaims("google", "n1", None, "login", None), autospec=True),
        patch.object(
            auth_social,
            "consume_social_login_attempt",
            return_value=SocialLoginAttempt("google", "n1", "verif", return_to="/app/orgs/acme/home"),
            autospec=True,
        ),
        patch.object(
            auth_social,
            "resolve_social_identity",
            return_value={"subject": "g-sub-1", "email": existing.email, "display_name": "Alice", "email_verified": "true"},
            autospec=True,
        ),
        patch.object(auth_social, "resolve_social_user", side_effect=auth_social.SocialLoginError("account_exists"), autospec=True),
        patch.object(auth_social, "get_user_by_email", return_value=existing, autospec=True),
        patch.object(auth_social, "start_pending_link", return_value="link-tok-1234567890", autospec=True) as start_link,
    ):
        r_cb = client.get("/api/auth/social/callback?code=abc&state=st", follow_redirects=False)
    assert r_cb.status_code == 302
    assert r_cb.headers["location"] == "https://app.example.test/login/social/link#token=link-tok-1234567890"
    start_link.assert_called_once()

    action = SocialPendingAction(
        kind=KIND_LINK_EXISTING,
        provider="google",
        subject="g-sub-1",
        email=existing.email,
        display_name="Alice",
        target_user_id=existing.id,
        invite_id=None,
        return_to="/app/orgs/acme/home",
        expires_at=datetime.now(UTC) + timedelta(minutes=8),
    )

    with (
        patch.object(auth_social, "_ensure_identity_ready", autospec=True),
        patch.object(social_linking, "get_social_pending_action", return_value=action, autospec=True),
        patch.object(social_linking, "get_user_by_id", return_value=existing, autospec=True),
        patch.object(social_linking, "login_rate_limit_status", return_value=LoginRateLimitStatus.ALLOWED, autospec=True),
        patch.object(social_linking, "get_user_org_grants", return_value=[], autospec=True),
        patch.object(social_linking, "require_login_mfa", autospec=True),
        patch.object(social_linking, "consume_social_pending_action", return_value=action, autospec=True) as consume_mock,
        patch.object(social_linking, "user_has_social_provider", return_value=False, autospec=True),
        patch.object(social_linking, "link_social_identity", autospec=True) as link_mock,
        patch.object(auth_social, "_issue_token_pair", return_value=_fake_tokens(), autospec=True),
    ):
        # Preview works
        r_prev = client.post("/api/auth/social/link/preview", json={"token": "link-tok-1234567890"})
        assert r_prev.status_code == 200
        assert r_prev.json()["provider_label"] == "Google"

        # Wrong password rejected without consuming token
        r_bad = client.post(
            "/api/auth/social/link/confirm",
            json={"token": "link-tok-1234567890", "password": "wrong-password"},
        )
        assert r_bad.status_code == 401
        consume_mock.assert_not_called()
        link_mock.assert_not_called()

        # Correct password links provider and returns tokens + return_to
        r_ok = client.post(
            "/api/auth/social/link/confirm",
            json={"token": "link-tok-1234567890", "password": "correct-horse-battery-staple"},
        )
        assert r_ok.status_code == 200
        assert r_ok.json()["access_token"] == "access-tok"
        assert r_ok.json()["return_to"] == "/app/orgs/acme/home"
        consume_mock.assert_called_once()
        link_mock.assert_called_once()


def test_social_unverified_email_redirects_to_verify_email_and_otp_completes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SMARTD_PUBLIC_UI_URL", "https://app.example.test")
    client = _social_client()

    with (
        patch.object(auth_social, "_ensure_identity_ready", autospec=True),
        patch.object(auth_social, "parse_social_state_details", return_value=SocialStateClaims("github", "n1", None, "signup", "2026-12-25"), autospec=True),
        patch.object(
            auth_social,
            "consume_social_login_attempt",
            return_value=SocialLoginAttempt("github", "n1", "verif", return_to="/app/home"),
            autospec=True,
        ),
        patch.object(
            auth_social,
            "resolve_social_identity",
            return_value={"subject": "gh-42", "email": "", "display_name": "Dev", "email_verified": "false"},
            autospec=True,
        ),
        patch.object(auth_social, "get_social_identity", return_value=None, autospec=True),
        patch.object(auth_social, "start_pending_email_verify", return_value="verify-tok-1234567890", autospec=True),
    ):
        r_cb = client.get("/api/auth/social/callback?code=abc&state=st", follow_redirects=False)
    assert r_cb.status_code == 302
    assert r_cb.headers["location"] == "https://app.example.test/login/social/verify-email#token=verify-tok-1234567890"

    action = SocialPendingAction(
        kind=KIND_VERIFY_EMAIL,
        provider="github",
        subject="gh-42",
        email=None,
        display_name="Dev",
        target_user_id=None,
        invite_id=None,
        return_to="/app/home",
        expires_at=datetime.now(UTC) + timedelta(minutes=8),
    )
    otp_record = AuthEmailCodeRecord(
        id="c1",
        email="dev@example.test",
        purpose="social_email_verify",
        user_id=None,
        payload={"provider": "github", "subject": "gh-42"},
        attempts=0,
        max_attempts=5,
        expires_at=datetime.now(UTC) + timedelta(minutes=9),
        consumed_at=datetime.now(UTC),
        created_at=datetime.now(UTC),
    )

    with (
        patch.object(auth_social, "_ensure_identity_ready", autospec=True),
        patch.object(social_linking, "get_social_pending_action", return_value=action, autospec=True),
        patch.object(social_linking, "login_rate_limit_status", return_value=LoginRateLimitStatus.ALLOWED, autospec=True),
        patch.object(social_linking, "is_smtp_configured", return_value=True, autospec=True),
        patch.object(social_linking, "seconds_until_resend_allowed", return_value=0, autospec=True),
        patch.object(social_linking, "create_email_code", return_value=("654321", otp_record), autospec=True),
        patch.object(social_linking, "send_social_email_otp_email", autospec=True) as send_mail,
        patch.object(
            social_linking,
            "verify_and_consume_email_code",
            return_value=VerifyCodeResult(ok=True, reason="ok", record=otp_record),
            autospec=True,
        ),
        patch.object(social_linking, "consume_social_pending_action", return_value=action, autospec=True),
        patch.object(social_linking, "resolve_social_user", return_value=_user(id="u-new", email="dev@example.test"), autospec=True),
        patch.object(social_linking, "create_social_exchange_token", return_value="ex-tok-new", autospec=True),
    ):
        r_send = client.post(
            "/api/auth/social/verify-email/send",
            json={"token": "verify-tok-1234567890", "email": "dev@example.test"},
        )
        assert r_send.status_code == 200
        send_mail.assert_called_once()

        r_conf = client.post(
            "/api/auth/social/verify-email/confirm",
            json={"token": "verify-tok-1234567890", "email": "dev@example.test", "code": "654321"},
        )
        assert r_conf.status_code == 200
        assert r_conf.json()["status"] == "exchange_required"
        assert r_conf.json()["exchange_token"] == "ex-tok-new"
        assert r_conf.json()["return_to"] == "/app/home"


def test_list_and_unlink_social_providers_prevents_lockout() -> None:
    auth_u = AuthenticatedUser(
        user_id="u-1",
        claims=SimpleNamespace(),  # type: ignore[arg-type]
        email="alice@example.test",
        display_name="Alice",
        is_platform_admin=False,
        org_grants=[],
        must_change_password=False,
    )
    client = _social_client(auth_user=auth_u)

    only_social_user = _user(password_login_enabled=False, password_hash=None)
    google_id = SocialIdentity(provider="google", subject="g1", user_id="u-1", email="alice@example.test")
    github_id = SocialIdentity(provider="github", subject="gh1", user_id="u-1", email="alice@example.test")

    with (
        patch.object(auth_social, "_ensure_identity_ready", autospec=True),
        patch.object(auth_social, "get_user_by_id", return_value=only_social_user, autospec=True),
        patch.object(social_linking, "list_user_social_identities", return_value=[google_id], autospec=True),
        patch.object(social_linking, "unlink_social_identity", autospec=True) as unlink_mock,
    ):
        r_list = client.get("/api/auth/social/links")
        assert r_list.status_code == 200
        assert r_list.json()["password_login_enabled"] is False
        assert len(r_list.json()["providers"]) == 1

        # Blocked when it is the only sign-in method
        r_del = client.delete("/api/auth/social/links/google")
        assert r_del.status_code == 400
        unlink_mock.assert_not_called()

    with (
        patch.object(auth_social, "_ensure_identity_ready", autospec=True),
        patch.object(auth_social, "get_user_by_id", return_value=only_social_user, autospec=True),
        patch.object(social_linking, "list_user_social_identities", return_value=[google_id, github_id], autospec=True),
        patch.object(social_linking, "unlink_social_identity", return_value=True, autospec=True) as unlink_mock,
    ):
        # Allowed when another social provider is linked
        r_del_ok = client.delete("/api/auth/social/links/google")
        assert r_del_ok.status_code == 200
        assert r_del_ok.json() == {"unlinked": "google"}
        unlink_mock.assert_called_once_with(user_id="u-1", provider="google")


def test_sso_distinct_errors_and_org_plus_next_fragment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SMARTD_PUBLIC_UI_URL", "https://app.example.test")
    client = _sso_client()

    with (
        patch.object(auth_sso, "_ensure_identity_ready", autospec=True),
        patch.object(auth_sso, "_org_from_sso_state", return_value="acme", autospec=True),
    ):
        r_cancel = client.get("/api/auth/sso/callback?error=access_denied&state=s", follow_redirects=False)
        assert r_cancel.status_code == 302
        assert "sso_error=cancelled" in r_cancel.headers["location"]
        assert "org=acme" in r_cancel.headers["location"]

    with (
        patch.object(auth_sso, "_ensure_identity_ready", autospec=True),
        patch.object(auth_sso, "_org_from_sso_state", return_value="acme", autospec=True),
        patch.object(auth_sso, "_require_consumed_attempt", side_effect=SsoAttemptError("state_expired", "expired"), autospec=True),
    ):
        r_exp = client.get("/api/auth/sso/callback?code=c&state=s", follow_redirects=False)
        assert "sso_error=state_expired" in r_exp.headers["location"]

    with (
        patch.object(auth_sso, "_ensure_identity_ready", autospec=True),
        patch.object(
            auth_sso,
            "_require_consumed_attempt",
            return_value=SsoLoginAttempt("acme", "oidc", "n1", "verif", None, return_to="/app/orgs/acme/libraries"),
            autospec=True,
        ),
        patch.object(auth_sso, "get_org_sso_config", return_value=SimpleNamespace(enabled=True, provider="oidc"), autospec=True),
        patch.object(auth_sso, "exchange_oidc_code", return_value={}, autospec=True),
        patch.object(
            auth_sso,
            "resolve_oidc_identity",
            return_value=SimpleNamespace(issuer="iss", subject="sub", email="a@acme.test", email_verified=True),
            autospec=True,
        ),
        patch.object(auth_sso, "_resolve_sso_user", return_value=_user(), autospec=True),
        patch.object(auth_sso, "create_sso_exchange_token", return_value="sso-ex-1", autospec=True),
    ):
        r_ok = client.get("/api/auth/sso/callback?code=c&state=s", follow_redirects=False)
        assert r_ok.status_code == 302
        frag = parse_qs(urlparse(r_ok.headers["location"]).fragment)
        assert frag["exchange"] == ["sso-ex-1"]
        assert frag["org"] == ["acme"]
        assert frag["next"] == ["/app/orgs/acme/libraries"]

def test_social_link_confirm_calls_rate_limiter_with_real_signature() -> None:
    """Regression: link confirm must call the keyword-only login rate limiter correctly.

    A positional call raised TypeError and turned every password confirmation on
    the social-link page into HTTP 500. ``autospec`` enforces the real signature,
    unlike a plain MagicMock.
    """
    existing = _user()
    client = _social_client()
    action = SocialPendingAction(
        kind=KIND_LINK_EXISTING,
        provider="google",
        subject="g-sub-1",
        email=existing.email,
        display_name="Alice",
        target_user_id=existing.id,
        invite_id=None,
        return_to="/app/home",
        expires_at=datetime.now(UTC) + timedelta(minutes=8),
    )
    limiter = MagicMock(
        spec=social_linking.login_rate_limit_status,
        return_value=LoginRateLimitStatus.ALLOWED,
    )

    with (
        patch.object(auth_social, "_ensure_identity_ready", autospec=True),
        patch.object(social_linking, "get_social_pending_action", return_value=action, autospec=True),
        patch.object(social_linking, "get_user_by_id", return_value=existing, autospec=True),
        patch.object(social_linking, "login_rate_limit_status", limiter),
        patch.object(social_linking, "get_user_org_grants", return_value=[], autospec=True),
        patch.object(social_linking, "require_login_mfa", autospec=True),
        patch.object(social_linking, "consume_social_pending_action", return_value=action, autospec=True),
        patch.object(social_linking, "user_has_social_provider", return_value=False, autospec=True),
        patch.object(social_linking, "link_social_identity", autospec=True) as link_mock,
        patch.object(auth_social, "_issue_token_pair", return_value=_fake_tokens(), autospec=True),
    ):
        resp = client.post(
            "/api/auth/social/link/confirm",
            json={"token": "link-tok-1234567890", "password": "correct-horse-battery-staple"},
        )
    assert resp.status_code == 200
    assert resp.json()["access_token"] == "access-tok"
    limiter.assert_called_once()
    link_mock.assert_called_once()
