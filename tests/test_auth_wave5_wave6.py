"""Wave 5 (MFA & Account Security) & Wave 6 (Sessions, Verification, Audit & Lockout) tests."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.deps.auth import AuthenticatedUser, require_authenticated_user
from api.routes import auth as auth_routes
from api.routes import auth_mfa, auth_sessions

app = FastAPI()
app.include_router(auth_routes.router)
app.include_router(auth_mfa.router)
app.include_router(auth_sessions.router)
from local_rag.db.auth_email_code_store import AuthEmailCodeRecord, VerifyCodeResult
from local_rag.security.auth_lockout import (
    check_mfa_lockout,
    check_password_lockout,
    record_mfa_failure,
    record_password_failure,
    reset_in_memory_lockouts,
)
from local_rag.security.password import hash_password
from local_rag.security.session_store import SessionRecord
from local_rag.security.user_mfa_store import MfaVerifyResult
from local_rag.security.user_store import RefreshTokenRecord, User


@pytest.fixture(autouse=True)
def _clean_lockouts(monkeypatch: pytest.MonkeyPatch) -> None:
    reset_in_memory_lockouts()
    monkeypatch.setenv("PROJECT_STORE", "postgres")
    monkeypatch.setenv("DATABASE_URL", "postgresql://test:test@localhost/test")
    monkeypatch.setenv("JWT_SECRET_KEY", "x" * 40)
    monkeypatch.setattr("local_rag.security.auth_policy.get_user_org_grants", lambda _uid: [])
    monkeypatch.setattr("local_rag.security.user_store.get_user_org_grants", lambda _uid: [])
    monkeypatch.setattr("local_rag.security.auth_policy.is_user_mfa_verified", lambda _uid: False)
    monkeypatch.setattr("local_rag.security.auth_policy.mfa_enrollment_required", lambda _u, **_kw: False)
    monkeypatch.setattr("local_rag.db.audit.audit_log", lambda **_kw: None)
    yield
    reset_in_memory_lockouts()
    app.dependency_overrides.clear()


def _make_user(
    *,
    user_id: str = "u-wave56",
    email: str = "alice@example.com",
    password: str | None = "StrongPass123!",
    password_login_enabled: bool = True,
    is_active: bool = True,
    email_verified: bool = True,
) -> User:
    return User(
        id=user_id,
        email=email,
        display_name="Alice",
        is_active=is_active,
        is_platform_admin=False,
        token_version=1,
        password_hash=hash_password(password) if password else None,
        must_change_password=False,
        password_login_enabled=password_login_enabled,
        email_verified=email_verified,
    )


def _override_auth(user: User) -> None:
    app.dependency_overrides[require_authenticated_user] = lambda: AuthenticatedUser(
        user_id=user.id,
        claims=SimpleNamespace(),
        email=user.email,
        display_name=user.display_name,
        is_platform_admin=user.is_platform_admin,
        org_grants=[],
        must_change_password=user.must_change_password,
    )


def test_progressive_password_lockout_and_mfa_lockout_unit() -> None:
    email = "locked@example.com"
    for i in range(4):
        st = record_password_failure(email)
        assert not st.locked
        assert st.failed_attempts == i + 1
    st5 = record_password_failure(email)
    assert st5.locked
    assert st5.retry_after_seconds == 60
    assert check_password_lockout(email).locked

    uid = "mfa-lock-user"
    for _ in range(4):
        ms = record_mfa_failure(uid)
        assert not ms.locked
    ms5 = record_mfa_failure(uid)
    assert ms5.locked
    assert ms5.retry_after_seconds == 300
    assert check_mfa_lockout(uid).locked


def test_login_progressive_lockout_returns_429_and_retry_after(monkeypatch: pytest.MonkeyPatch) -> None:
    user = _make_user(email="brute@example.com")
    monkeypatch.setattr("api.routes.auth.get_user_by_email", lambda _e: user)
    monkeypatch.setattr("api.routes.auth.get_user_org_grants", lambda _u: [])
    monkeypatch.setattr(
        "api.routes.auth.login_rate_limit_status",
        lambda **_kw: __import__("local_rag.security.rate_limit.service", fromlist=["LoginRateLimitStatus"]).LoginRateLimitStatus.ALLOWED,
    )

    client = TestClient(app)
    for _ in range(4):
        r = client.post("/api/auth/login", json={"email": user.email, "password": "WrongPassword99!"})
        assert r.status_code == 401
    r5 = client.post("/api/auth/login", json={"email": user.email, "password": "WrongPassword99!"})
    assert r5.status_code == 429
    assert int(r5.headers["Retry-After"]) >= 1
    assert r5.json()["detail"]["retry_after_seconds"] >= 1


def test_mfa_lockout_and_low_recovery_code_warning(monkeypatch: pytest.MonkeyPatch) -> None:
    user = _make_user(email="mfauser@example.com")
    monkeypatch.setattr("api.routes.auth.get_user_by_email", lambda _e: user)
    monkeypatch.setattr("api.routes.auth.get_user_org_grants", lambda _u: [])
    monkeypatch.setattr(
        "api.routes.auth.login_rate_limit_status",
        lambda **_kw: __import__("local_rag.security.rate_limit.service", fromlist=["LoginRateLimitStatus"]).LoginRateLimitStatus.ALLOWED,
    )
    monkeypatch.setattr("api.services.login_mfa.mfa_required_for_user", lambda _u, **_kw: True)
    monkeypatch.setattr("api.services.login_mfa.is_user_mfa_verified", lambda _uid: True)
    monkeypatch.setattr(
        "api.services.login_mfa.verify_user_mfa_code_detailed",
        lambda _uid, code: (
            MfaVerifyResult(verified=True, used_recovery_code=True, recovery_codes_remaining=1)
            if code == "ABCD-EFGH-IJKL"
            else MfaVerifyResult(verified=False)
        ),
    )
    monkeypatch.setattr(
        "api.routes.auth.issue_refresh_token",
        lambda uid, **_kw: (
            "rt-plain-1234567890123456",
            RefreshTokenRecord("rt-1", uid, datetime.now(UTC) + timedelta(days=7), None),
        ),
    )

    client = TestClient(app)
    # 1. Valid recovery code returns recovery_codes_remaining=1
    r_ok = client.post(
        "/api/auth/login",
        json={"email": user.email, "password": "StrongPass123!", "mfa_code": "ABCD-EFGH-IJKL"},
    )
    assert r_ok.status_code == 200
    assert r_ok.json()["recovery_codes_remaining"] == 1

    # 2. 5 wrong MFA codes trigger 429 with Retry-After
    for _ in range(4):
        r_bad = client.post(
            "/api/auth/login",
            json={"email": user.email, "password": "StrongPass123!", "mfa_code": "000000"},
        )
        assert r_bad.status_code == 401
        assert "attempts_remaining" in r_bad.json()["detail"]
    r_lock = client.post(
        "/api/auth/login",
        json={"email": user.email, "password": "StrongPass123!", "mfa_code": "000000"},
    )
    assert r_lock.status_code == 429
    assert int(r_lock.headers["Retry-After"]) >= 1


def test_passwordless_user_can_set_local_password(monkeypatch: pytest.MonkeyPatch) -> None:
    user = _make_user(password=None, password_login_enabled=False)
    updated_user = _make_user(password="NewStrongPass123!", password_login_enabled=True)
    _override_auth(user)
    monkeypatch.setattr("api.routes.auth.get_user_by_id", lambda _uid: user)
    monkeypatch.setattr("api.routes.auth.get_user_org_grants", lambda _uid: [])
    called = {}

    def _fake_change(uid: str, pw: str, *, enable_password_login: bool = False) -> User:
        called["enable"] = enable_password_login
        return updated_user

    monkeypatch.setattr("api.routes.auth.change_user_password", _fake_change)
    monkeypatch.setattr(
        "api.routes.auth.issue_refresh_token",
        lambda uid, **_kw: (
            "rt-plain-1234567890123456",
            RefreshTokenRecord("rt-1", uid, datetime.now(UTC) + timedelta(days=7), None),
        ),
    )

    client = TestClient(app)
    r = client.post("/api/auth/change-password", json={"current_password": "", "new_password": "NewStrongPass123!"})
    assert r.status_code == 200
    assert called["enable"] is True


def test_mfa_disable_respects_policy_and_password(monkeypatch: pytest.MonkeyPatch) -> None:
    user = _make_user()
    _override_auth(user)
    monkeypatch.setattr("api.routes.auth_mfa.get_user_by_id", lambda _uid: user)
    monkeypatch.setattr("api.routes.auth_mfa.is_user_mfa_verified", lambda _uid: True)
    disabled_mock = MagicMock(return_value=True)
    monkeypatch.setattr("api.routes.auth_mfa.disable_user_mfa", disabled_mock)

    client = TestClient(app)
    # Org requires MFA -> 403
    monkeypatch.setattr("api.routes.auth_mfa.mfa_enrollment_required", lambda _u: True)
    r_forbid = client.post("/api/auth/mfa/disable", json={"current_password": "StrongPass123!"})
    assert r_forbid.status_code == 403

    # Optional MFA + valid password -> 200
    monkeypatch.setattr("api.routes.auth_mfa.mfa_enrollment_required", lambda _u: False)
    r_ok = client.post("/api/auth/mfa/disable", json={"current_password": "StrongPass123!"})
    assert r_ok.status_code == 200
    assert r_ok.json()["enrolled"] is False
    disabled_mock.assert_called_once_with(user.id)


def test_sessions_list_revoke_and_logout_all(monkeypatch: pytest.MonkeyPatch) -> None:
    user = _make_user()
    _override_auth(user)
    now = datetime.now(UTC)
    monkeypatch.setattr(
        "api.routes.auth_sessions.list_active_sessions",
        lambda _uid, current_refresh_token=None: [
            SessionRecord("s-1", user.id, now, now + timedelta(days=7), now, "Chrome", "1.2.3.4", is_current=True),
            SessionRecord("s-2", user.id, now, now + timedelta(days=7), now, "Firefox", "5.6.7.8", is_current=False),
        ],
    )
    monkeypatch.setattr("api.routes.auth_sessions.revoke_user_session", lambda _uid, sid: sid == "s-2")
    monkeypatch.setattr("api.routes.auth_sessions.revoke_all_refresh_tokens_for_user", lambda _uid: 2)
    monkeypatch.setattr("api.routes.auth_sessions.bump_token_version", lambda _uid: 2)

    client = TestClient(app)
    r_list = client.get("/api/auth/sessions", headers={"X-Refresh-Token": "rt-cur"})
    assert r_list.status_code == 200
    assert len(r_list.json()["sessions"]) == 2
    assert r_list.json()["sessions"][0]["is_current"] is True

    r_del = client.delete("/api/auth/sessions/s-2")
    assert r_del.status_code == 200
    assert r_del.json()["status"] == "revoked"

    r_all = client.post("/api/auth/logout-all")
    assert r_all.status_code == 200
    assert r_all.json()["revoked_sessions"] == 2


def test_email_verify_and_email_change_flow(monkeypatch: pytest.MonkeyPatch) -> None:
    user = _make_user(email="old@example.com", email_verified=False)
    updated = _make_user(email="new@example.com", email_verified=True)
    _override_auth(user)
    monkeypatch.setattr("api.routes.auth_sessions.get_user_by_id", lambda _uid: user)
    monkeypatch.setattr("api.routes.auth_sessions.get_user_by_email", lambda _e: None)
    monkeypatch.setattr("api.routes.auth_sessions.is_smtp_configured", lambda: True)
    monkeypatch.setattr("api.routes.auth_sessions.seconds_until_resend_allowed", lambda _e, _p: 0)
    now = datetime.now(UTC)
    fake_rec = AuthEmailCodeRecord(
        id="c-1",
        email="new@example.com",
        purpose="email_change",
        user_id=user.id,
        payload={"user_id": user.id},
        attempts=0,
        max_attempts=5,
        expires_at=now + timedelta(minutes=10),
        consumed_at=None,
        created_at=now,
    )
    monkeypatch.setattr("api.routes.auth_sessions.create_email_code", lambda **_kw: ("123456", fake_rec))
    monkeypatch.setattr("api.routes.auth_sessions.send_verify_email_otp_email", lambda **_kw: None)
    monkeypatch.setattr("api.routes.auth_sessions.send_email_change_otp_email", lambda **_kw: None)
    notice_mock = MagicMock()
    monkeypatch.setattr("api.routes.auth_sessions.send_email_change_notice_email", notice_mock)
    monkeypatch.setattr(
        "api.routes.auth_sessions.verify_and_consume_email_code",
        lambda **_kw: VerifyCodeResult(ok=True, reason="ok", record=fake_rec, attempts_remaining=4),
    )
    monkeypatch.setattr("api.routes.auth_sessions.mark_user_email_verified", lambda _uid: True)
    monkeypatch.setattr("api.routes.auth_sessions.update_user_email", lambda _uid, _ne: updated)
    monkeypatch.setattr(
        "api.routes.auth.issue_refresh_token",
        lambda uid, **_kw: (
            "rt-new-1234567890123456",
            RefreshTokenRecord("rt-2", uid, now + timedelta(days=7), None),
        ),
    )

    client = TestClient(app)
    r_resend = client.post("/api/auth/email-verify/resend")
    assert r_resend.status_code == 200
    assert r_resend.json()["status"] == "sent"

    r_vconfirm = client.post("/api/auth/email-verify/confirm", json={"code": "123456"})
    assert r_vconfirm.status_code == 200
    assert r_vconfirm.json()["email_verified"] is True

    r_req = client.post(
        "/api/auth/email-change/request",
        json={"new_email": "new@example.com", "current_password": "StrongPass123!"},
    )
    assert r_req.status_code == 200
    assert r_req.json()["status"] == "verification_required"

    r_conf = client.post(
        "/api/auth/email-change/confirm",
        json={"new_email": "new@example.com", "code": "123456"},
    )
    assert r_conf.status_code == 200
    assert r_conf.json()["email"] == "new@example.com"
    assert r_conf.json()["access_token"]
    notice_mock.assert_called_once()
