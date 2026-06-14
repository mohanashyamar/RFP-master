"""Security policy wiring tests."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from local_rag.db.org_security_config_types import OrgSecurityConfigRow
from local_rag.security.auth_policy import (
    password_change_required_for_age,
    resolve_access_expire_minutes,
    resolve_session_timeout_minutes,
)
from local_rag.security.mfa_totp import generate_totp_secret, totp_code, verify_totp_code
from local_rag.security.user_store import User


def _user(**kwargs) -> User:
    defaults = {
        "id": "u1",
        "email": "a@example.com",
        "display_name": None,
        "is_active": True,
        "is_platform_admin": False,
        "token_version": 1,
        "password_hash": "hash",
        "must_change_password": False,
        "password_changed_at": datetime.now(UTC),
    }
    defaults.update(kwargs)
    return User(**defaults)


def test_totp_round_trip() -> None:
    secret = generate_totp_secret()
    code = totp_code(secret)
    assert verify_totp_code(secret, code)


def test_password_change_required_for_age(monkeypatch: pytest.MonkeyPatch) -> None:
    policy = OrgSecurityConfigRow(org_id="acme", password_max_age_days=30)
    monkeypatch.setattr(
        "local_rag.security.auth_policy.resolve_login_security_policy",
        lambda user, explicit_org_id=None: policy,
    )
    old = datetime.now(UTC) - timedelta(days=31)
    user = _user(password_changed_at=old)
    assert password_change_required_for_age(user) is True


def test_resolve_session_timeout_minutes(monkeypatch: pytest.MonkeyPatch) -> None:
    policy = OrgSecurityConfigRow(org_id="acme", session_timeout_minutes=120)
    monkeypatch.setattr(
        "local_rag.security.auth_policy.resolve_login_security_policy",
        lambda user, explicit_org_id=None: policy,
    )
    assert resolve_session_timeout_minutes(_user()) == 120


def test_resolve_access_expire_minutes_capped(monkeypatch: pytest.MonkeyPatch) -> None:
    policy = OrgSecurityConfigRow(org_id="acme", session_timeout_minutes=5)
    monkeypatch.setattr(
        "local_rag.security.auth_policy.resolve_login_security_policy",
        lambda user, explicit_org_id=None: policy,
    )
    monkeypatch.setattr("local_rag.security.jwt_auth.access_expire_minutes", lambda: 15)
    assert resolve_access_expire_minutes(_user()) == 5
