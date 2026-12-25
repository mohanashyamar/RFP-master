"""Wave 1 security regression tests: defects 1-6."""

from __future__ import annotations

from dataclasses import dataclass
from unittest.mock import MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.routes import auth as auth_routes
from api.routes import auth_self_service
from api.services.auth_email_service import EmailDeliveryError
from local_rag.db.auth_email_code_store import PURPOSE_PASSWORD_RESET, PURPOSE_SIGNUP_VERIFY
from local_rag.security.jwt_auth import create_access_token
from local_rag.security.rate_limit.service import LoginRateLimitStatus
from local_rag.security.user_scope_cache import UserScopeSnapshot
from local_rag.security.user_store import OrgGrant, User
from tests.test_auth_self_service import _InMemoryOtpHarness, _InMemoryUserHarness


def _self_service_client() -> TestClient:
    app = FastAPI()
    app.include_router(auth_self_service.router)
    return TestClient(app)


def _auth_client() -> TestClient:
    app = FastAPI()
    app.include_router(auth_routes.router)
    return TestClient(app)


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JWT_SECRET_KEY", "s" * 40)
    monkeypatch.setenv("SMTP_HOST", "smtp.test.local")
    monkeypatch.setenv("AUTH_SELF_SIGNUP_ENABLED", "true")
    monkeypatch.setenv("SMARTD_ALLOW_INSECURE_API", "true")


def test_password_reset_reenables_password_login_for_passwordless_user(env: None) -> None:
    otp = _InMemoryOtpHarness()
    user = User(
        id="u-social-1",
        email="social@example.com",
        display_name="Social User",
        is_active=True,
        is_platform_admin=False,
        token_version=1,
        password_hash=None,
        must_change_password=False,
        password_login_enabled=False,
    )
    sent_codes: list[str] = []

    def capture_reset(*, to_email: str, code: str, display_name: str | None = None) -> None:
        sent_codes.append(code)

    change_mock = MagicMock(
        return_value=User(
            id=user.id,
            email=user.email,
            display_name=user.display_name,
            is_active=True,
            is_platform_admin=False,
            token_version=2,
            password_hash="new-hash",
            must_change_password=False,
            password_login_enabled=True,
        )
    )

    with (
        patch.object(auth_self_service, "_ensure_identity_ready", autospec=True),
        patch.object(auth_self_service, "login_rate_limit_status", return_value=LoginRateLimitStatus.ALLOWED, autospec=True),
        patch.object(auth_self_service, "get_user_by_email", return_value=user, autospec=True),
        patch.object(auth_self_service, "get_user_by_id", return_value=user, autospec=True),
        patch.object(auth_self_service, "get_user_org_grants", return_value=[], autospec=True),
        patch.object(auth_self_service, "create_email_code", side_effect=otp.create_email_code, autospec=True),
        patch.object(auth_self_service, "seconds_until_resend_allowed", side_effect=otp.seconds_until_resend_allowed, autospec=True),
        patch.object(auth_self_service, "verify_and_consume_email_code", side_effect=otp.verify_and_consume_email_code, autospec=True),
        patch.object(auth_self_service, "send_password_reset_otp_email", side_effect=capture_reset, autospec=True),
        patch.object(auth_self_service, "change_user_password", change_mock),
    ):
        client = _self_service_client()
        r_forgot = client.post("/api/auth/forgot-password", json={"email": "social@example.com"})
        assert r_forgot.status_code == 200
        assert len(sent_codes) == 1

        r_reset = client.post(
            "/api/auth/reset-password",
            json={
                "email": "social@example.com",
                "code": sent_codes[0],
                "new_password": "brand-new-secure-passphrase-2026",
            },
        )
        assert r_reset.status_code == 200
        change_mock.assert_called_once_with(
            "u-social-1",
            "brand-new-secure-passphrase-2026",
            enable_password_login=True,
        )


def test_signup_existing_email_is_enumeration_safe_and_sends_notice(env: None) -> None:
    otp = _InMemoryOtpHarness()
    users = _InMemoryUserHarness()
    users.add_existing(email="alice@example.com", password="initial-passphrase-12345", display_name="Alice")
    notice_calls: list[str] = []
    otp_calls: list[str] = []

    with (
        patch.object(auth_self_service, "_ensure_identity_ready", autospec=True),
        patch.object(auth_self_service, "login_rate_limit_status", return_value=LoginRateLimitStatus.ALLOWED, autospec=True),
        patch.object(auth_self_service, "get_user_by_email", side_effect=users.get_by_email, autospec=True),
        patch.object(auth_self_service, "create_email_code", side_effect=otp.create_email_code, autospec=True),
        patch.object(auth_self_service, "invalidate_active_codes", side_effect=otp.invalidate_active_codes, autospec=True),
        patch.object(auth_self_service, "seconds_until_resend_allowed", side_effect=otp.seconds_until_resend_allowed, autospec=True),
        patch.object(auth_self_service, "get_latest_active_code", side_effect=otp.get_latest_active_code, autospec=True),
        patch.object(auth_self_service, "verify_and_consume_email_code", side_effect=otp.verify_and_consume_email_code, autospec=True),
        patch.object(
            auth_self_service,
            "send_account_exists_email",
            side_effect=lambda *, to_email, display_name=None: notice_calls.append(to_email),
            autospec=True,
        ),
        patch.object(
            auth_self_service,
            "send_signup_otp_email",
            side_effect=lambda *, to_email, code, display_name=None: otp_calls.append(to_email),
            autospec=True,
        ),
    ):
        client = _self_service_client()
        r_existing = client.post(
            "/api/auth/signup",
            json={
                "name": "Alice Clone",
                "email": "alice@example.com",
                "password": "another-strong-passphrase-99",
                "accept_terms": True,
            },
        )
        r_new = client.post(
            "/api/auth/signup",
            json={
                "name": "Brand New",
                "email": "brandnew@example.com",
                "password": "another-strong-passphrase-99",
                "accept_terms": True,
            },
        )
        assert r_existing.status_code == 200
        assert r_new.status_code == 200
        assert set(r_existing.json().keys()) == set(r_new.json().keys())
        assert r_existing.json()["status"] == "verification_required"
        assert notice_calls == ["alice@example.com"]
        assert otp_calls == ["brandnew@example.com"]

        # Verify step never returns 409 for existing email
        r_verify = client.post(
            "/api/auth/signup/verify",
            json={"email": "alice@example.com", "code": "123456"},
        )
        assert r_verify.status_code == 400


def test_forgot_password_cooldown_and_smtp_failure_are_enumeration_safe(env: None) -> None:
    otp = _InMemoryOtpHarness()
    users = _InMemoryUserHarness()
    users.add_existing(email="real@example.com", password="initial-passphrase-12345", display_name="Real")

    with (
        patch.object(auth_self_service, "_ensure_identity_ready", autospec=True),
        patch.object(auth_self_service, "login_rate_limit_status", return_value=LoginRateLimitStatus.ALLOWED, autospec=True),
        patch.object(auth_self_service, "get_user_by_email", side_effect=users.get_by_email, autospec=True),
        patch.object(auth_self_service, "get_user_org_grants", return_value=[], autospec=True),
        patch.object(auth_self_service, "create_email_code", side_effect=otp.create_email_code, autospec=True),
        patch.object(auth_self_service, "invalidate_active_codes", side_effect=otp.invalidate_active_codes, autospec=True),
        patch.object(auth_self_service, "seconds_until_resend_allowed", side_effect=otp.seconds_until_resend_allowed, autospec=True),
        patch.object(
            auth_self_service,
            "send_password_reset_otp_email",
            side_effect=EmailDeliveryError("SMTP down"),
            autospec=True,
        ),
    ):
        client = _self_service_client()
        # Real account with SMTP failure still returns 200 (never 503 leak)
        r_real_1 = client.post("/api/auth/forgot-password", json={"email": "real@example.com"})
        r_ghost_1 = client.post("/api/auth/forgot-password", json={"email": "ghost@example.com"})
        assert r_real_1.status_code == 200
        assert r_ghost_1.status_code == 200
        assert r_real_1.json() == r_ghost_1.json()

        # Second request within 60s returns 429 for BOTH real and unknown emails
        r_real_2 = client.post("/api/auth/forgot-password", json={"email": "real@example.com"})
        r_ghost_2 = client.post("/api/auth/forgot-password", json={"email": "ghost@example.com"})
        assert r_real_2.status_code == 429
        assert r_ghost_2.status_code == 429


def test_change_password_blocked_for_force_sso_org_member(env: None) -> None:
    user = User(
        id="u-sso-1",
        email="sso@acme.test",
        display_name="SSO Member",
        is_active=True,
        is_platform_admin=False,
        token_version=1,
        password_hash="stored",
        must_change_password=False,
    )
    token, _jti = create_access_token(
        user.id,
        token_version=user.token_version,
        is_platform_admin=False,
    )
    snapshot = UserScopeSnapshot(
        is_active=True,
        is_platform_admin=False,
        org_roles={"acme": "member"},
        token_version=1,
        must_change_password=False,
    )
    with (
        patch("api.routes.auth.is_postgres_store_enabled", return_value=True, autospec=True),
        patch("api.routes.auth.get_user_by_id", return_value=user, autospec=True),
        patch("api.routes.auth.get_user_org_grants", return_value=[OrgGrant(org_id="acme", role="member")], autospec=True),
        patch("local_rag.security.sso_policy.password_login_blocked_for_org", return_value=True, autospec=True),
        patch("api.deps.auth.get_user_by_id", return_value=user, autospec=True),
        patch("api.deps.auth.get_user_org_grants", return_value=[OrgGrant(org_id="acme", role="member")], autospec=True),
        patch("api.deps.auth.load_user_scope_snapshot", return_value=snapshot, autospec=True),
    ):
        client = _auth_client()
        res = client.post(
            "/api/auth/change-password",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "current_password": "old-passphrase-12345",
                "new_password": "new-passphrase-67890",
            },
        )
    assert res.status_code == 403
    assert "SSO" in res.json()["detail"]["detail"]


def test_client_ip_uses_trusted_proxy_headers(monkeypatch: pytest.MonkeyPatch) -> None:
    @dataclass
    class _FakeClient:
        host: str

    @dataclass
    class _FakeRequest:
        client: _FakeClient
        headers: dict[str, str]

    monkeypatch.setenv("TRUSTED_PROXY_IPS", "10.0.0.5")
    monkeypatch.delenv("TRUSTED_PROXY_HOSTS", raising=False)

    trusted_req = _FakeRequest(
        client=_FakeClient(host="10.0.0.5"),
        headers={"x-forwarded-for": "198.51.100.1, 203.0.113.42, 10.0.0.5"},
    )
    assert auth_routes._client_ip(trusted_req) == "203.0.113.42"

    untrusted_req = _FakeRequest(
        client=_FakeClient(host="192.0.2.99"),
        headers={"x-forwarded-for": "203.0.113.42"},
    )
    assert auth_routes._client_ip(untrusted_req) == "192.0.2.99"
