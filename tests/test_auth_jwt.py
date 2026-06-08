"""Unit tests for JWT access-token helpers."""

from __future__ import annotations

import time

import jwt
import pytest

from local_rag.security.jwt_auth import (
    access_expire_minutes,
    create_access_token,
    decode_access_token,
    is_jwt_configured,
)


def test_create_and_decode_access_token_roundtrip(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JWT_SECRET_KEY", "x" * 32)
    monkeypatch.setenv("JWT_ACCESS_EXPIRE_MINUTES", "15")
    token, jti = create_access_token(
        "user-123",
        token_version=2,
        is_platform_admin=True,
    )
    claims = decode_access_token(token)
    assert claims is not None
    assert claims.user_id == "user-123"
    assert claims.jti == jti
    assert claims.token_version == 2
    assert claims.is_platform_admin is True


def test_decode_access_token_rejects_expired(monkeypatch: pytest.MonkeyPatch) -> None:
    secret = "y" * 32
    monkeypatch.setenv("JWT_SECRET_KEY", secret)
    payload = {
        "sub": "user-1",
        "jti": "jti-1",
        "ver": 1,
        "adm": False,
        "exp": int(time.time()) - 60,
    }
    token = jwt.encode(payload, secret, algorithm="HS256")
    assert decode_access_token(token) is None


def test_is_jwt_configured_requires_minimum_secret_length(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
    assert is_jwt_configured() is False
    monkeypatch.setenv("JWT_SECRET_KEY", "short")
    assert is_jwt_configured() is False
    monkeypatch.setenv("JWT_SECRET_KEY", "z" * 32)
    assert is_jwt_configured() is True
    assert access_expire_minutes() >= 1
