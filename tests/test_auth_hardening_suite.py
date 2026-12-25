"""Comprehensive offline tests for all 6 production auth hardening upgrades."""

from __future__ import annotations

import base64
import hashlib
import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.deps.auth import AuthenticatedUser, require_authenticated_user
from api.routes import (
    auth,
    auth_account,
    auth_passkeys,
    auth_passwordless,
    auth_self_service,
    auth_social,
)
from api.services import auth_security_alerts, passkeys as passkeys_svc, social_linking
from local_rag.db.auth_email_code_store import AuthEmailCodeRecord, VerifyCodeResult
from local_rag.db.passkey_store import PasskeyRecord
from local_rag.db.social_login_store import SocialIdentity
from local_rag.security.org_security_policy import (
    default_org_security_config,
    validate_password_against_policy,
)
from local_rag.security.password import hash_password
from local_rag.security.password_breach import check_password_breached
from local_rag.security.rate_limit.service import LoginRateLimitStatus
from local_rag.security.session_store import SessionRecord
from local_rag.security.turnstile import TurnstileVerificationError, verify_turnstile_token
from local_rag.security.user_store import OrgGrant, User


def _make_user(
    *,
    user_id: str = "u-1",
    email: str = "alice@example.test",
    display_name: str = "Alice",
    password_hash: str | None = None,
    password_login_enabled: bool = True,
    is_active: bool = True,
) -> User:
    return User(
        id=user_id,
        email=email,
        display_name=display_name,
        password_hash=password_hash,
        is_platform_admin=False,
        is_active=is_active,
        token_version=1,
        must_change_password=False,
        password_changed_at=None,
        password_login_enabled=password_login_enabled,
        email_verified=True,
    )


def _make_auth_user(user: User) -> AuthenticatedUser:
    return AuthenticatedUser(
        user_id=user.id,
        claims=SimpleNamespace(),  # type: ignore[arg-type]
        email=user.email,
        display_name=user.display_name,
        is_platform_admin=user.is_platform_admin,
        org_grants=[],
        must_change_password=False,
    )


def _build_client(auth_user: AuthenticatedUser | None = None) -> TestClient:
    app = FastAPI()
    app.include_router(auth.router)
    app.include_router(auth_self_service.router)
    app.include_router(auth_social.router)
    app.include_router(auth_passwordless.router)
    app.include_router(auth_passkeys.router)
    app.include_router(auth_account.router)
    if auth_user is not None:
        app.dependency_overrides[require_authenticated_user] = lambda: auth_user
    return TestClient(app)


# =============================================================================
# 1. Cloudflare Turnstile Bot Protection
# =============================================================================


def test_turnstile_noops_when_unconfigured_and_enforces_when_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TURNSTILE_SECRET_KEY", raising=False)
    monkeypatch.delenv("TURNSTILE_SITE_KEY", raising=False)
    verify_turnstile_token(None)  # no-op

    client = _build_client()
    r = client.get("/api/auth/public-config")
    assert r.status_code == 200
    assert r.json()["turnstile_site_key"] is None

    monkeypatch.setenv("TURNSTILE_SITE_KEY", "0x4AAAAAA_test_site_key")
    monkeypatch.setenv("TURNSTILE_SECRET_KEY", "0x4AAAAAA_test_secret")
    r2 = client.get("/api/auth/public-config")
    assert r2.status_code == 200
    assert r2.json()["turnstile_site_key"] == "0x4AAAAAA_test_site_key"

    with pytest.raises(TurnstileVerificationError):
        verify_turnstile_token("")

    ok_resp = MagicMock()
    ok_resp.json.return_value = {"success": True}
    ok_resp.raise_for_status.return_value = None
    with patch("local_rag.security.turnstile.httpx.post", return_value=ok_resp) as post_mock:
        verify_turnstile_token("valid-tok", remote_ip="1.2.3.4")
        post_mock.assert_called_once()

    bad_resp = MagicMock()
    bad_resp.json.return_value = {"success": False, "error-codes": ["invalid-input-response"]}
    bad_resp.raise_for_status.return_value = None
    with patch("local_rag.security.turnstile.httpx.post", return_value=bad_resp):
        with pytest.raises(TurnstileVerificationError):
            verify_turnstile_token("bad-tok")


def test_turnstile_blocks_forgot_password_when_secret_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TURNSTILE_SECRET_KEY", "secret-key")
    client = _build_client()
    with patch.object(auth_self_service, "_ensure_identity_ready"):
        r = client.post("/api/auth/forgot-password", json={"email": "alice@example.test"})
    assert r.status_code == 400
    assert r.json()["detail"]["code"] == "bot_verification_failed"


# =============================================================================
# 2. Passwordless Email OTP & WebAuthn Passkeys
# =============================================================================


def test_passwordless_otp_request_anti_enumeration_and_verify() -> None:
    client = _build_client()
    user = _make_user(password_hash=None, password_login_enabled=False)

    with (
        patch.object(auth_passwordless, "_ensure_identity_ready"),
        patch.object(auth_passwordless, "login_rate_limit_status", return_value=LoginRateLimitStatus.ALLOWED),
        patch.object(auth_passwordless, "is_smtp_configured", return_value=True),
        patch.object(auth_passwordless, "seconds_until_resend_allowed", return_value=0),
        patch.object(auth_passwordless, "get_user_by_email", return_value=None),
        patch.object(auth_passwordless, "send_email_otp_login_code") as send_mock,
    ):
        r_missing = client.post("/api/auth/otp/request", json={"email": "nobody@example.test"})
        assert r_missing.status_code == 200
        send_mock.assert_not_called()

    with (
        patch.object(auth_passwordless, "_ensure_identity_ready"),
        patch.object(auth_passwordless, "login_rate_limit_status", return_value=LoginRateLimitStatus.ALLOWED),
        patch.object(auth_passwordless, "is_smtp_configured", return_value=True),
        patch.object(auth_passwordless, "seconds_until_resend_allowed", return_value=0),
        patch.object(auth_passwordless, "get_user_by_email", return_value=user),
        patch.object(auth_passwordless, "get_user_org_grants", return_value=[]),
        patch.object(
            auth_passwordless,
            "create_email_code",
            return_value=("654321", SimpleNamespace(id="c-1")),
        ),
        patch.object(auth_passwordless, "send_email_otp_login_code") as send_mock,
    ):
        r_exists = client.post("/api/auth/otp/request", json={"email": user.email})
        assert r_exists.status_code == 200
        assert r_exists.json() == r_missing.json()
        send_mock.assert_called_once()

    record = AuthEmailCodeRecord(
        id="c-1",
        email=user.email,
        purpose="otp_login",
        user_id=user.id,
        payload=None,
        attempts=0,
        max_attempts=5,
        expires_at=datetime.now(UTC) + timedelta(minutes=10),
        consumed_at=None,
        created_at=datetime.now(UTC),
    )
    fake_pair = auth.TokenResponse(access_token="acc-otp", refresh_token="ref-otp", expires_in=900)
    with (
        patch.object(auth_passwordless, "_ensure_identity_ready"),
        patch.object(auth_passwordless, "login_rate_limit_status", return_value=LoginRateLimitStatus.ALLOWED),
        patch.object(
            auth_passwordless,
            "verify_and_consume_email_code",
            return_value=VerifyCodeResult(ok=True, reason="ok", record=record),
        ),
        patch.object(auth_passwordless, "get_user_by_id", return_value=user),
        patch.object(auth_passwordless, "get_user_org_grants", return_value=[]),
        patch.object(auth_passwordless, "require_login_mfa", return_value=None),
        patch.object(auth_passwordless, "_issue_token_pair", return_value=fake_pair),
        patch("local_rag.db.audit.audit_auth_event"),
    ):
        r_ver = client.post("/api/auth/otp/verify", json={"email": user.email, "code": "654321"})
        assert r_ver.status_code == 200
        assert r_ver.json()["access_token"] == "acc-otp"


def test_passkey_register_delete_guard_and_login() -> None:
    user = _make_user(password_hash=None, password_login_enabled=False)
    client = _build_client(auth_user=_make_auth_user(user))

    pk = PasskeyRecord(
        id="pk-1",
        user_id=user.id,
        credential_id="Y3JlZC0x",
        public_key="cHViLTE",
        sign_count=1,
        transports=["internal"],
        name="MacBook Touch ID",
        aaguid=None,
        created_at=datetime.now(UTC),
        last_used_at=None,
    )

    # Registration options
    with (
        patch.object(auth_passkeys, "_ensure_identity_ready"),
        patch.object(auth_passkeys, "get_user_by_id", return_value=user),
        patch.object(passkeys_svc, "list_user_passkeys", return_value=[]),
        patch.object(passkeys_svc, "create_webauthn_challenge"),
    ):
        r_opt = client.post("/api/auth/passkeys/register/options")
        assert r_opt.status_code == 200
        challenge_b64 = r_opt.json()["options"]["challenge"]

    client_data = base64.urlsafe_b64encode(
        json.dumps({"type": "webauthn.create", "challenge": challenge_b64, "origin": "http://testserver"}).encode()
    ).decode().rstrip("=")

    # Registration verify
    verified_reg = SimpleNamespace(
        credential_id=b"cred-1",
        credential_public_key=b"pub-1",
        sign_count=1,
        aaguid="00000000-0000-0000-0000-000000000000",
    )
    with (
        patch.object(auth_passkeys, "_ensure_identity_ready"),
        patch.object(auth_passkeys, "get_user_by_id", return_value=user),
        patch.object(passkeys_svc, "consume_webauthn_challenge", return_value={"user_id": user.id}),
        patch.object(passkeys_svc.webauthn, "verify_registration_response", return_value=verified_reg),
        patch.object(passkeys_svc, "get_passkey_by_credential_id", return_value=None),
        patch.object(passkeys_svc, "create_user_passkey", return_value=pk),
        patch("local_rag.db.audit.audit_auth_event"),
    ):
        r_reg = client.post(
            "/api/auth/passkeys/register/verify",
            json={"name": "MacBook Touch ID", "credential": {"id": "Y3JlZC0x", "response": {"clientDataJSON": client_data}}},
        )
        assert r_reg.status_code == 200
        assert r_reg.json()["passkey"]["name"] == "MacBook Touch ID"

    # Delete blocked when it is the LAST sign-in method
    with (
        patch.object(auth_passkeys, "_ensure_identity_ready"),
        patch.object(auth_passkeys, "get_user_by_id", return_value=user),
        patch.object(passkeys_svc, "list_user_passkeys", return_value=[pk]),
        patch.object(passkeys_svc, "list_user_social_identities", return_value=[]),
    ):
        r_del_block = client.delete("/api/auth/passkeys/pk-1")
        assert r_del_block.status_code == 400

    # Login verify issues token pair and updates sign_count
    login_client = _build_client()
    fake_pair = auth.TokenResponse(access_token="acc-pk", refresh_token="ref-pk", expires_in=900)
    with (
        patch.object(auth_passkeys, "_ensure_identity_ready"),
        patch.object(auth_passkeys, "login_rate_limit_status", return_value=LoginRateLimitStatus.ALLOWED),
        patch.object(passkeys_svc, "consume_webauthn_challenge", return_value={"kind": "login"}),
        patch.object(passkeys_svc, "get_passkey_by_credential_id", return_value=pk),
        patch.object(passkeys_svc, "get_user_by_id", return_value=user),
        patch.object(passkeys_svc, "get_user_org_grants", return_value=[]),
        patch.object(passkeys_svc.webauthn, "verify_authentication_response", return_value=SimpleNamespace(new_sign_count=2)),
        patch.object(passkeys_svc, "update_passkey_sign_count") as sc_mock,
        patch.object(auth_passkeys, "_issue_token_pair", return_value=fake_pair),
        patch("local_rag.db.audit.audit_auth_event"),
    ):
        r_login = login_client.post(
            "/api/auth/passkeys/login/verify",
            json={"credential": {"id": pk.credential_id, "response": {"clientDataJSON": client_data}}},
        )
        assert r_login.status_code == 200
        assert r_login.json()["access_token"] == "acc-pk"
        sc_mock.assert_called_once_with(pk.id, 2)


# =============================================================================
# 3. Connected Accounts Guard & Set Local Password
# =============================================================================


def test_set_local_password_and_social_unlink_with_passkey_guard() -> None:
    social_user = _make_user(password_hash=None, password_login_enabled=False)
    client = _build_client(auth_user=_make_auth_user(social_user))

    with (
        patch.object(auth_account, "_ensure_identity_ready"),
        patch.object(auth_account, "get_user_by_id", return_value=social_user),
        patch.object(auth_account, "change_user_password", return_value=social_user) as ch_mock,
        patch.object(auth_account, "send_password_changed_alert_email") as alert_mock,
        patch("local_rag.db.audit.audit_auth_event"),
    ):
        r_set = client.post("/api/auth/password/set", json={"new_password": "correct-zebra-mountain-42!"})
        assert r_set.status_code == 200
        ch_mock.assert_called_once()
        alert_mock.assert_called_once()

    # Rejects if user already has a password
    pw_user = _make_user(password_hash=hash_password("ExistingPass123456!"), password_login_enabled=True)
    with (
        patch.object(auth_account, "_ensure_identity_ready"),
        patch.object(auth_account, "get_user_by_id", return_value=pw_user),
    ):
        r_dup = client.post("/api/auth/password/set", json={"new_password": "AnotherLongPassphrase123!"})
        assert r_dup.status_code == 400

    # Social unlink allowed when user has a passkey even without password
    google_id = SocialIdentity(provider="google", subject="g1", user_id=social_user.id, email=social_user.email)
    with (
        patch.object(auth_social, "_ensure_identity_ready"),
        patch.object(auth_social, "get_user_by_id", return_value=social_user),
        patch.object(social_linking, "list_user_social_identities", return_value=[google_id]),
        patch.object(social_linking, "unlink_social_identity", return_value=True) as unlink_mock,
        patch("local_rag.db.postgres.is_postgres_store_enabled", return_value=True),
        patch("local_rag.db.passkey_store.count_user_passkeys", return_value=1),
        patch("local_rag.db.audit.audit_auth_event"),
    ):
        r_unlink = client.delete("/api/auth/social/links/google")
        assert r_unlink.status_code == 200
        unlink_mock.assert_called_once()


# =============================================================================
# 4. Anti-Enumeration on POST /api/auth/lookup
# =============================================================================


def test_lookup_anti_enumeration_uniform_response_and_sso_domain() -> None:
    client = _build_client()
    with (
        patch.object(auth_self_service, "login_rate_limit_status", return_value=LoginRateLimitStatus.ALLOWED),
        patch.object(auth_self_service, "find_sso_org_by_email_domain", return_value=None),
    ):
        r1 = client.post("/api/auth/lookup", json={"email": "existing.user@gmail.com"})
        r2 = client.post("/api/auth/lookup", json={"email": "totally.nonexistent@gmail.com"})
        assert r1.status_code == 200
        assert r2.status_code == 200
        assert r1.json() == r2.json() == {"next_step": "password", "sso": None}
        assert "account_exists" not in r1.json()

    with (
        patch.object(auth_self_service, "login_rate_limit_status", return_value=LoginRateLimitStatus.ALLOWED),
        patch.object(
            auth_self_service,
            "find_sso_org_by_email_domain",
            return_value={"org_id": "acme", "provider": "oidc", "force_sso": True},
        ),
    ):
        r_sso = client.post("/api/auth/lookup", json={"email": "alice@acme.com"})
        assert r_sso.status_code == 200
        assert r_sso.json()["next_step"] == "sso"
        assert r_sso.json()["sso"]["org_id"] == "acme"


# =============================================================================
# 5. k-Anonymity HIBP Breached-Password Check & Security Alert Emails
# =============================================================================


def test_hibp_k_anonymity_breach_check_and_fail_open(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AUTH_BREACHED_PASSWORD_CHECK_ENABLED", "true")
    candidate = "UniqueBreachedPassphrase2026!"
    sha1 = hashlib.sha1(candidate.encode("utf-8")).hexdigest().upper()
    prefix, suffix = sha1[:5], sha1[5:]

    hit_resp = MagicMock(status_code=200, text=f"00000000000000000000000000000000000:1\n{suffix}:42\n")
    with patch("local_rag.security.password_breach.httpx.get", return_value=hit_resp) as get_mock:
        assert check_password_breached(candidate) is True
        called_url = get_mock.call_args.args[0]
        assert called_url.endswith(f"/range/{prefix}")
        assert suffix not in called_url  # k-anonymity invariant!

        with pytest.raises(ValueError, match="known data breach"):
            validate_password_against_policy(candidate, default_org_security_config(""))

    # Clean password passes
    miss_resp = MagicMock(status_code=200, text="FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF:3\n")
    with patch("local_rag.security.password_breach.httpx.get", return_value=miss_resp):
        assert check_password_breached(candidate) is False

    # Network timeout fails open (returns False, never raises)
    with patch("local_rag.security.password_breach.httpx.get", side_effect=httpx.TimeoutException("timeout")):
        assert check_password_breached(candidate) is False


def test_security_alert_emails_and_new_device_detection() -> None:
    user = _make_user()
    prior_session = SessionRecord(
        id="s-1",
        user_id=user.id,
        created_at=datetime.now(UTC),
        expires_at=datetime.now(UTC) + timedelta(days=1),
        last_used_at=datetime.now(UTC),
        user_agent="Mozilla/5.0 KnownBrowser",
        ip_address="10.0.0.1",
    )
    with (
        patch.object(auth_security_alerts, "is_smtp_configured", return_value=True),
        patch.object(auth_security_alerts, "_send_email") as send_mock,
        patch("local_rag.security.session_store.list_active_sessions", return_value=[prior_session]),
    ):
        # Same device -> no alert
        assert auth_security_alerts.notify_if_new_device_login(
            user, ip_address="10.0.0.1", user_agent="Mozilla/5.0 KnownBrowser"
        ) is False
        send_mock.assert_not_called()

        # New device -> sends alert
        assert auth_security_alerts.notify_if_new_device_login(
            user, ip_address="203.0.113.55", user_agent="Safari/18.0"
        ) is True
        send_mock.assert_called_once()


# =============================================================================
# 6. Self-Service Account Deletion
# =============================================================================


def test_self_service_account_deletion_guards_and_execution() -> None:
    pw = "MyStrongPassword2026!"
    user = _make_user(password_hash=hash_password(pw), password_login_enabled=True)
    client = _build_client(auth_user=_make_auth_user(user))

    # Wrong confirm phrase -> 400
    with (
        patch.object(auth_account, "_ensure_identity_ready"),
        patch.object(auth_account, "login_rate_limit_status", return_value=LoginRateLimitStatus.ALLOWED),
        patch.object(auth_account, "get_user_by_id", return_value=user),
    ):
        r_bad_phrase = client.post(
            "/api/auth/account/delete",
            json={"confirm_phrase": "remove", "current_password": pw},
        )
        assert r_bad_phrase.status_code == 400

    # Wrong password -> 401
    with (
        patch.object(auth_account, "_ensure_identity_ready"),
        patch.object(auth_account, "login_rate_limit_status", return_value=LoginRateLimitStatus.ALLOWED),
        patch.object(auth_account, "get_user_by_id", return_value=user),
    ):
        r_bad_pw = client.post(
            "/api/auth/account/delete",
            json={"confirm_phrase": "DELETE", "current_password": "wrong-password"},
        )
        assert r_bad_pw.status_code == 401

    # Sole-owner of shared org with other active members -> 409
    with (
        patch.object(auth_account, "_ensure_identity_ready"),
        patch.object(auth_account, "login_rate_limit_status", return_value=LoginRateLimitStatus.ALLOWED),
        patch.object(auth_account, "get_user_by_id", return_value=user),
        patch.object(auth_account, "get_user_org_grants", return_value=[OrgGrant(org_id="team-acme", role="owner")]),
        patch.object(
            auth_account,
            "list_org_members",
            return_value=[
                {"user_id": user.id, "role": "owner", "is_active": True},
                {"user_id": "u-2", "role": "member", "is_active": True},
            ],
        ),
        patch.object(auth_account, "_org_display_name", return_value="Acme Team"),
    ):
        r_sole = client.post(
            "/api/auth/account/delete",
            json={"confirm_phrase": "DELETE", "current_password": pw},
        )
        assert r_sole.status_code == 409
        assert "Acme Team" in r_sole.json()["detail"]

    # Clean deletion succeeds for personal single-member workspace
    with (
        patch.object(auth_account, "_ensure_identity_ready"),
        patch.object(auth_account, "login_rate_limit_status", return_value=LoginRateLimitStatus.ALLOWED),
        patch.object(auth_account, "get_user_by_id", return_value=user),
        patch.object(auth_account, "get_user_org_grants", return_value=[OrgGrant(org_id="personal-1", role="owner")]),
        patch.object(
            auth_account,
            "list_org_members",
            return_value=[{"user_id": user.id, "role": "owner", "is_active": True}],
        ),
        patch.object(auth_account, "_anonymize_and_deactivate_user") as anon_mock,
        patch.object(auth_account, "send_account_deleted_alert_email") as del_alert_mock,
        patch("local_rag.db.audit.audit_auth_event"),
    ):
        r_ok = client.request(
            "DELETE",
            "/api/auth/account",
            json={"confirm_phrase": "DELETE", "current_password": pw},
        )
        assert r_ok.status_code == 200
        assert r_ok.json()["status"] == "deleted"
        anon_mock.assert_called_once_with(user, ["personal-1"])
        del_alert_mock.assert_called_once()
