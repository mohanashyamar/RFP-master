"""Tests for Amazon-style lookup, self-service signup, 6-digit email OTP, and password reset."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.routes import auth_self_service
from api.routes.auth import TokenResponse
from local_rag.db.auth_email_code_store import (
    AuthEmailCodeRecord,
    OTP_MAX_ATTEMPTS,
    PURPOSE_PASSWORD_RESET,
    PURPOSE_SIGNUP_VERIFY,
    VerifyCodeResult,
    hash_otp_code,
)
from local_rag.security.org_roles import USER_ORG_ROLE_ADMIN
from local_rag.security.password import hash_password, verify_password
from local_rag.security.rate_limit.service import LoginRateLimitStatus
from local_rag.security.user_store import OrgGrant, User

_OTP_CODE_RE = re.compile(r"\b(\d{6})\b")


@dataclass
class _StoredCode:
    id: str
    email: str
    purpose: str
    salt: str
    code_hash: str
    user_id: str | None
    payload: dict[str, Any] | None
    attempts: int
    max_attempts: int
    expires_at: datetime
    consumed_at: datetime | None
    created_at: datetime


class _InMemoryOtpHarness:
    """Deterministic in-memory stand-in for auth_email_code_store with identical semantics."""

    def __init__(self) -> None:
        self.rows: list[_StoredCode] = []

    def invalidate_active_codes(self, email: str, purpose: str) -> int:
        norm = email.strip().lower()
        count = 0
        now = datetime.now(UTC)
        for row in self.rows:
            if row.email == norm and row.purpose == purpose and row.consumed_at is None:
                row.consumed_at = now
                count += 1
        return count

    def create_email_code(
        self,
        *,
        email: str,
        purpose: str,
        user_id: str | None = None,
        payload: dict[str, Any] | None = None,
        ttl_minutes: int = 10,
        max_attempts: int = OTP_MAX_ATTEMPTS,
    ) -> tuple[str, AuthEmailCodeRecord]:
        import secrets

        norm = email.strip().lower()
        self.invalidate_active_codes(norm, purpose)
        code = f"{secrets.randbelow(1_000_000):06d}"
        salt = secrets.token_hex(16)
        code_hash = hash_otp_code(email=norm, purpose=purpose, salt=salt, code=code)
        now = datetime.now(UTC)
        row = _StoredCode(
            id=str(uuid.uuid4()),
            email=norm,
            purpose=purpose,
            salt=salt,
            code_hash=code_hash,
            user_id=user_id,
            payload=dict(payload) if payload is not None else None,
            attempts=0,
            max_attempts=max_attempts,
            expires_at=now + timedelta(minutes=ttl_minutes),
            consumed_at=None,
            created_at=now,
        )
        self.rows.append(row)
        return code, self._to_record(row)

    def get_latest_active_code(self, email: str, purpose: str) -> AuthEmailCodeRecord | None:
        norm = email.strip().lower()
        for row in reversed(self.rows):
            if row.email == norm and row.purpose == purpose and row.consumed_at is None:
                return self._to_record(row)
        return None

    def seconds_until_resend_allowed(
        self,
        email: str,
        purpose: str,
        *,
        cooldown_seconds: int = 60,
    ) -> int:
        norm = email.strip().lower()
        for row in reversed(self.rows):
            if row.email == norm and row.purpose == purpose:
                elapsed = (datetime.now(UTC) - row.created_at).total_seconds()
                return max(0, int(cooldown_seconds - elapsed))
        return 0

    def verify_and_consume_email_code(
        self,
        *,
        email: str,
        purpose: str,
        code: str,
    ) -> VerifyCodeResult:
        import hmac

        norm = email.strip().lower()
        target: _StoredCode | None = None
        for row in reversed(self.rows):
            if row.email == norm and row.purpose == purpose and row.consumed_at is None:
                target = row
                break
        if target is None:
            return VerifyCodeResult(ok=False, reason="missing", attempts_remaining=0)
        now = datetime.now(UTC)
        if target.expires_at <= now:
            target.consumed_at = now
            return VerifyCodeResult(ok=False, reason="expired", attempts_remaining=0)
        if target.attempts >= target.max_attempts:
            target.consumed_at = now
            return VerifyCodeResult(ok=False, reason="locked", attempts_remaining=0)
        candidate = hash_otp_code(email=norm, purpose=purpose, salt=target.salt, code=code.strip())
        if not hmac.compare_digest(candidate, target.code_hash):
            target.attempts += 1
            remaining = max(0, target.max_attempts - target.attempts)
            if target.attempts >= target.max_attempts:
                target.consumed_at = now
                return VerifyCodeResult(ok=False, reason="locked", attempts_remaining=0)
            return VerifyCodeResult(ok=False, reason="invalid", attempts_remaining=remaining)
        target.consumed_at = now
        return VerifyCodeResult(ok=True, reason="ok", record=self._to_record(target), attempts_remaining=target.max_attempts - target.attempts)

    @staticmethod
    def _to_record(row: _StoredCode) -> AuthEmailCodeRecord:
        return AuthEmailCodeRecord(
            id=row.id,
            email=row.email,
            purpose=row.purpose,
            user_id=row.user_id,
            payload=row.payload,
            attempts=row.attempts,
            max_attempts=row.max_attempts,
            expires_at=row.expires_at,
            consumed_at=row.consumed_at,
            created_at=row.created_at,
        )


class _InMemoryUserHarness:
    def __init__(self) -> None:
        self.users_by_email: dict[str, User] = {}
        self.users_by_id: dict[str, User] = {}
        self.grants: dict[str, list[OrgGrant]] = {}
        self.refresh_revocations: list[str] = []

    def add_existing(self, email: str, password: str, *, display_name: str = "Existing") -> User:
        uid = str(uuid.uuid4())
        user = User(
            id=uid,
            email=email.lower(),
            display_name=display_name,
            is_active=True,
            is_platform_admin=False,
            token_version=1,
            password_hash=hash_password(password),
            must_change_password=True,
        )
        self.users_by_email[user.email] = user
        self.users_by_id[user.id] = user
        return user

    def get_by_email(self, email: str) -> User | None:
        return self.users_by_email.get(email.strip().lower())

    def get_by_id(self, user_id: str) -> User | None:
        return self.users_by_id.get(user_id)

    def create_user(
        self,
        email: str,
        plain_password: str,
        *,
        display_name: str | None = None,
        skip_password_policy: bool = False,
    ) -> User:
        uid = str(uuid.uuid4())
        user = User(
            id=uid,
            email=email.strip().lower(),
            display_name=display_name,
            is_active=True,
            is_platform_admin=False,
            token_version=1,
            password_hash=hash_password(plain_password),
            must_change_password=False,
        )
        self.users_by_email[user.email] = user
        self.users_by_id[user.id] = user
        return user

    def create_user_with_hash(
        self,
        email: str,
        password_hash: str,
        *,
        display_name: str | None = None,
        email_verified: bool = True,
    ) -> User:
        uid = str(uuid.uuid4())
        user = User(
            id=uid,
            email=email.strip().lower(),
            display_name=display_name,
            is_active=True,
            is_platform_admin=False,
            token_version=1,
            password_hash=password_hash,
            must_change_password=False,
        )
        self.users_by_email[user.email] = user
        self.users_by_id[user.id] = user
        return user

    def delete_user(self, user_id: str) -> bool:
        user = self.users_by_id.pop(user_id, None)
        if user is None:
            return False
        self.users_by_email.pop(user.email, None)
        self.grants.pop(user_id, None)
        return True

    def provision_workspace(
        self,
        *,
        user_id: str,
        email: str,
        display_name: str | None = None,
        workspace_name: str | None = None,
    ) -> tuple[str, str]:
        org_id = f"ws-{uuid.uuid4().hex[:8]}"
        ws_name = (workspace_name or "").strip() or f"{(display_name or 'Personal').split()[0]}'s Workspace"
        self.grants.setdefault(user_id, []).append(OrgGrant(org_id=org_id, role=USER_ORG_ROLE_ADMIN))
        return org_id, ws_name

    def get_grants(self, user_id: str) -> list[OrgGrant]:
        return list(self.grants.get(user_id, []))

    def change_password(
        self,
        user_id: str,
        new_plain: str,
        *,
        enable_password_login: bool = False,
    ) -> User:
        from local_rag.db.org_security_config_store import default_org_security_config
        from local_rag.security.org_security_policy import validate_password_against_policy

        validate_password_against_policy(new_plain, default_org_security_config(""))
        existing = self.users_by_id[user_id]
        updated = User(
            id=existing.id,
            email=existing.email,
            display_name=existing.display_name,
            is_active=existing.is_active,
            is_platform_admin=existing.is_platform_admin,
            token_version=existing.token_version + 1,
            password_hash=hash_password(new_plain),
            must_change_password=False,
            password_login_enabled=True if enable_password_login else existing.password_login_enabled,
        )
        self.users_by_id[user_id] = updated
        self.users_by_email[updated.email] = updated
        self.refresh_revocations.append(user_id)
        return updated


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(auth_self_service.router)
    return TestClient(app)


def _fake_tokens(user: User, *, explicit_org_id: str | None = None, **_kwargs: Any) -> TokenResponse:
    return TokenResponse(
        access_token=f"access-{user.id}-{explicit_org_id or ''}",
        refresh_token=f"refresh-{user.id}",
        expires_in=3600,
        must_change_password=user.must_change_password,
        mfa_enrollment_required=False,
    )


@pytest.fixture()
def auth_env(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("JWT_SECRET_KEY", "test-secret-key-at-least-32-characters-long-12345")
    monkeypatch.setenv("AUTH_SELF_SIGNUP_ENABLED", "true")
    monkeypatch.delenv("SMTP_HOST", raising=False)
    otp = _InMemoryOtpHarness()
    users = _InMemoryUserHarness()
    sent_emails: list[dict[str, str]] = []

    class _FakeSmtp:
        def __init__(self, host: str, port: int, timeout: int = 10) -> None:
            self.host = host
            self.port = port

        def __enter__(self) -> "_FakeSmtp":
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def starttls(self) -> None:
            return None

        def login(self, user: str, password: str) -> None:
            return None

        def send_message(self, msg: Any) -> None:
            body = msg.get_body(preferencelist=("plain",))
            text = body.get_content() if body is not None else str(msg)
            sent_emails.append({"to": str(msg["To"]), "subject": str(msg["Subject"]), "text": text})

    with (
        patch("api.routes.auth_self_service._ensure_identity_ready", autospec=True),
        patch("api.routes.auth_self_service.login_rate_limit_status", return_value=LoginRateLimitStatus.ALLOWED, autospec=True),
        patch("api.routes.auth_self_service.find_sso_org_by_email_domain", return_value=None, autospec=True),
        patch("api.routes.auth_self_service.get_user_by_email", side_effect=users.get_by_email, autospec=True),
        patch("api.routes.auth_self_service.get_user_by_id", side_effect=users.get_by_id, autospec=True),
        patch("api.routes.auth_self_service.get_user_org_grants", side_effect=users.get_grants, autospec=True),
        patch("api.routes.auth_self_service.create_user", side_effect=users.create_user, autospec=True),
        patch("api.routes.auth_self_service.create_user_with_password_hash", side_effect=users.create_user_with_hash, autospec=True),
        patch("api.routes.auth_self_service.record_terms_acceptance", autospec=True),
        patch("api.routes.auth_self_service.delete_user_by_id", side_effect=users.delete_user, autospec=True),
        patch("api.routes.auth_self_service.provision_personal_workspace", side_effect=users.provision_workspace, autospec=True),
        patch("api.routes.auth_self_service.change_user_password", side_effect=users.change_password, autospec=True),
        patch("api.routes.auth_self_service._issue_token_pair", side_effect=_fake_tokens, autospec=True),
        patch("api.routes.auth_self_service.create_email_code", side_effect=otp.create_email_code, autospec=True),
        patch("api.routes.auth_self_service.get_latest_active_code", side_effect=otp.get_latest_active_code, autospec=True),
        patch("api.routes.auth_self_service.invalidate_active_codes", side_effect=otp.invalidate_active_codes, autospec=True),
        patch("api.routes.auth_self_service.seconds_until_resend_allowed", side_effect=otp.seconds_until_resend_allowed, autospec=True),
        patch("api.routes.auth_self_service.verify_and_consume_email_code", side_effect=otp.verify_and_consume_email_code, autospec=True),
        patch("api.services.auth_email_service.smtplib.SMTP", _FakeSmtp),
    ):
        yield {"client": _client(), "otp": otp, "users": users, "sent": sent_emails}


def test_public_config_reflects_env(auth_env: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    client: TestClient = auth_env["client"]
    resp = client.get("/api/auth/public-config")
    assert resp.status_code == 200
    data = resp.json()
    assert data["self_signup_enabled"] is True
    assert data["email_delivery_configured"] is False
    assert data["password_reset_enabled"] is False
    assert data["password_policy"]["min_length"] == 15

    monkeypatch.setenv("SMTP_HOST", "smtp.example.test")
    monkeypatch.setenv("AUTH_SELF_SIGNUP_ENABLED", "false")
    resp2 = client.get("/api/auth/public-config")
    data2 = resp2.json()
    assert data2["self_signup_enabled"] is False
    assert data2["email_delivery_configured"] is True
    assert data2["email_verification_required"] is True
    assert data2["password_reset_enabled"] is True


def test_lookup_anti_enumeration_sso_and_rate_limit(auth_env: dict[str, Any]) -> None:
    client: TestClient = auth_env["client"]
    auth_env["users"].add_existing("known@example.com", "strong-passphrase-12345")

    r_known = client.post("/api/auth/lookup", json={"email": "known@example.com"})
    r_unknown = client.post("/api/auth/lookup", json={"email": "nobody@example.com"})
    assert r_known.status_code == 200
    assert r_unknown.status_code == 200
    assert r_known.json() == {"next_step": "password", "sso": None}
    assert r_unknown.json() == r_known.json()

    from local_rag.db.org_sso_config_store import find_sso_org_by_email_domain as _real_find_sso

    with patch(
        "api.routes.auth_self_service.find_sso_org_by_email_domain",
        return_value={"org_id": "acme-corp", "provider": "oidc", "force_sso": True},
        spec=_real_find_sso,
    ):
        r_sso = client.post("/api/auth/lookup", json={"email": "alice@acme.com"})
    assert r_sso.status_code == 200
    assert r_sso.json() == {
        "next_step": "sso",
        "sso": {
            "org_id": "acme-corp",
            "provider": "oidc",
            "force_sso": True,
            "authorize_url": "/api/auth/sso/acme-corp/authorize",
        },
    }

    from api.middleware.auth_rate_limit import login_rate_limit_status as _real_rl_status

    with patch("api.routes.auth_self_service.login_rate_limit_status", return_value=LoginRateLimitStatus.LIMITED, spec=_real_rl_status):
        r_rl = client.post("/api/auth/lookup", json={"email": "alice@acme.com"})
    assert r_rl.status_code == 429


def test_signup_no_smtp_creates_isolated_workspaces_and_blocks_duplicates(
    auth_env: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client: TestClient = auth_env["client"]
    users: _InMemoryUserHarness = auth_env["users"]

    r1 = client.post(
        "/api/auth/signup",
        json={
            "name": "Alice Rivera",
            "email": "alice@example.com",
            "password": "correct-horse-battery-staple",
            "workspace_name": "Alice Research",
            "accept_terms": True,
        },
    )
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["status"] == "authenticated"
    assert d1["email_verification_pending_smtp"] is True
    assert d1["workspace_name"] == "Alice Research"
    assert d1["access_token"]

    r2 = client.post(
        "/api/auth/signup",
        json={
            "name": "Bob Chen",
            "email": "bob@example.com",
            "password": "another-strong-passphrase-99",
            "accept_terms": True,
        },
    )
    assert r2.status_code == 200
    d2 = r2.json()
    assert d2["org_id"] != d1["org_id"]

    # Strict tenant isolation: each user has org_admin ONLY on their own workspace
    u1 = users.get_by_email("alice@example.com")
    u2 = users.get_by_email("bob@example.com")
    assert u1 is not None and u2 is not None
    g1 = users.get_grants(u1.id)
    g2 = users.get_grants(u2.id)
    assert [(g.org_id, g.role) for g in g1] == [(d1["org_id"], USER_ORG_ROLE_ADMIN)]
    assert [(g.org_id, g.role) for g in g2] == [(d2["org_id"], USER_ORG_ROLE_ADMIN)]
    assert {g.org_id for g in g1}.isdisjoint({g.org_id for g in g2})

    # Duplicate email returns enumeration-safe 200 verification_required without overwriting account
    r_dup = client.post(
        "/api/auth/signup",
        json={
            "name": "Attacker",
            "email": "alice@example.com",
            "password": "different-strong-passphrase-99",
            "accept_terms": True,
        },
    )
    assert r_dup.status_code == 200
    assert r_dup.json()["status"] == "verification_required"
    assert "access_token" not in r_dup.json()
    assert users.get_by_email("alice@example.com").display_name == "Alice Rivera"

    # Short password rejected with 400
    r_short = client.post(
        "/api/auth/signup",
        json={"name": "Short", "email": "short@example.com", "password": "too-short", "accept_terms": True},
    )
    assert r_short.status_code == 400

    # Disabled self-signup returns 403
    monkeypatch.setenv("AUTH_SELF_SIGNUP_ENABLED", "false")
    r_off = client.post(
        "/api/auth/signup",
        json={"name": "Off", "email": "off@example.com", "password": "strong-passphrase-12345", "accept_terms": True},
    )
    assert r_off.status_code == 403


def test_signup_smtp_otp_full_lifecycle_lockout_expiry_resend_and_single_use(
    auth_env: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SMTP_HOST", "smtp.example.test")
    client: TestClient = auth_env["client"]
    otp: _InMemoryOtpHarness = auth_env["otp"]
    sent: list[dict[str, str]] = auth_env["sent"]

    r_start = client.post(
        "/api/auth/signup",
        json={
            "name": "Cara Patel",
            "email": "cara@example.com",
            "password": "super-secret-passphrase-42",
            "workspace_name": "Cara Labs",
            "accept_terms": True,
        },
    )
    assert r_start.status_code == 200
    start_data = r_start.json()
    assert start_data["status"] == "verification_required"
    assert len(sent) == 1
    match = _OTP_CODE_RE.search(sent[0]["text"])
    assert match is not None
    code1 = match.group(1)
    # Never leak OTP in HTTP response
    assert code1 not in r_start.text
    # User not created until OTP verified
    assert auth_env["users"].get_by_email("cara@example.com") is None

    # Wrong code increments attempts and locks after 5 attempts
    wrong_code = "000000" if code1 != "000000" else "999999"
    for attempt in range(4):
        r_bad = client.post("/api/auth/signup/verify", json={"email": "cara@example.com", "code": wrong_code})
        assert r_bad.status_code == 400
        assert f"{4 - attempt} attempt" in r_bad.json()["detail"]
    r_lock = client.post("/api/auth/signup/verify", json={"email": "cara@example.com", "code": wrong_code})
    assert r_lock.status_code == 400
    assert "Too many incorrect" in r_lock.json()["detail"]

    # Even the original right code is now rejected because it was locked/consumed
    r_after_lock = client.post("/api/auth/signup/verify", json={"email": "cara@example.com", "code": code1})
    assert r_after_lock.status_code == 400

    # Start fresh signup, test resend cooldown (429) then resend after cooldown invalidates old code
    r_start2 = client.post(
        "/api/auth/signup",
        json={
            "name": "Cara Patel",
            "email": "cara@example.com",
            "password": "super-secret-passphrase-42",
            "workspace_name": "Cara Labs",
            "accept_terms": True,
        },
    )
    assert r_start2.status_code == 200
    code2 = _OTP_CODE_RE.search(sent[-1]["text"]).group(1)

    r_too_soon = client.post("/api/auth/signup/resend", json={"email": "cara@example.com"})
    assert r_too_soon.status_code == 429

    # Simulate 61 seconds elapsed
    otp.rows[-1].created_at = datetime.now(UTC) - timedelta(seconds=61)
    r_resend = client.post("/api/auth/signup/resend", json={"email": "cara@example.com"})
    assert r_resend.status_code == 200
    code3 = _OTP_CODE_RE.search(sent[-1]["text"]).group(1)

    # Old code2 was invalidated by resend
    if code2 != code3:
        r_old = client.post("/api/auth/signup/verify", json={"email": "cara@example.com", "code": code2})
        assert r_old.status_code == 400

    # Expired code rejected
    otp.rows[-1].expires_at = datetime.now(UTC) - timedelta(seconds=5)
    r_exp = client.post("/api/auth/signup/verify", json={"email": "cara@example.com", "code": code3})
    assert r_exp.status_code == 400
    assert "expired" in r_exp.json()["detail"].lower()

    # Fresh code succeeds and activates account + workspace + single-use enforced
    r_start3 = client.post(
        "/api/auth/signup",
        json={
            "name": "Cara Patel",
            "email": "cara@example.com",
            "password": "super-secret-passphrase-42",
            "workspace_name": "Cara Labs",
            "accept_terms": True,
        },
    )
    assert r_start3.status_code == 200
    code4 = _OTP_CODE_RE.search(sent[-1]["text"]).group(1)

    r_ok = client.post("/api/auth/signup/verify", json={"email": "cara@example.com", "code": code4})
    assert r_ok.status_code == 200
    ok_data = r_ok.json()
    assert ok_data["status"] == "authenticated"
    assert ok_data["workspace_name"] == "Cara Labs"
    assert ok_data["email_verification_pending_smtp"] is False
    created_user = auth_env["users"].get_by_email("cara@example.com")
    assert created_user is not None
    assert verify_password("super-secret-passphrase-42", created_user.password_hash)

    # Single-use enforced
    r_reuse = client.post("/api/auth/signup/verify", json={"email": "cara@example.com", "code": code4})
    assert r_reuse.status_code == 400


def test_forgot_and_reset_password_smtp_and_fallback(
    auth_env: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client: TestClient = auth_env["client"]
    users: _InMemoryUserHarness = auth_env["users"]
    sent: list[dict[str, str]] = auth_env["sent"]

    # Without SMTP: clean 503
    r_no_smtp = client.post("/api/auth/forgot-password", json={"email": "dev@example.com"})
    assert r_no_smtp.status_code == 503

    monkeypatch.setenv("SMTP_HOST", "smtp.example.test")
    existing = users.add_existing("dev@example.com", "old-passphrase-1234567")

    # Anti-enumeration: non-existing email returns identical 200, sends 0 emails
    r_unknown = client.post("/api/auth/forgot-password", json={"email": "ghost@example.com"})
    assert r_unknown.status_code == 200
    assert len(sent) == 0

    # Existing email returns same 200 and sends 6-digit reset OTP
    r_known = client.post("/api/auth/forgot-password", json={"email": "dev@example.com"})
    assert r_known.status_code == 200
    assert r_known.json()["message"] == r_unknown.json()["message"]
    assert len(sent) == 1
    reset_code = _OTP_CODE_RE.search(sent[0]["text"]).group(1)
    assert reset_code not in r_known.text

    # Short password rejected WITHOUT burning the OTP
    r_weak = client.post(
        "/api/auth/reset-password",
        json={"email": "dev@example.com", "code": reset_code, "new_password": "short"},
    )
    assert r_weak.status_code == 400

    # Valid reset succeeds, updates password, clears must_change_password, revokes all sessions
    r_reset = client.post(
        "/api/auth/reset-password",
        json={
            "email": "dev@example.com",
            "code": reset_code,
            "new_password": "brand-new-strong-passphrase-2026",
        },
    )
    assert r_reset.status_code == 200
    updated = users.get_by_id(existing.id)
    assert updated is not None
    assert updated.must_change_password is False
    assert updated.token_version == existing.token_version + 1
    assert verify_password("brand-new-strong-passphrase-2026", updated.password_hash)
    assert existing.id in users.refresh_revocations

    # Reusing the consumed reset code fails
    r_replay = client.post(
        "/api/auth/reset-password",
        json={
            "email": "dev@example.com",
            "code": reset_code,
            "new_password": "another-strong-passphrase-2026",
        },
    )
    assert r_replay.status_code == 400
