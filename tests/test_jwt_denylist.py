"""Unit tests for JWT jti denylist."""

from __future__ import annotations

import time

from local_rag.security.jwt_denylist import (
    deny_access_token_jti,
    is_access_token_jti_denied,
)


class _FakeRedis:
    def __init__(self) -> None:
        self.store: dict[str, tuple[str, int]] = {}

    def setex(self, key: str, ttl: int, value: str) -> None:
        self.store[key] = (value, ttl)

    def exists(self, key: str) -> int:
        return 1 if key in self.store else 0


def test_denylist_marks_and_checks_jti(monkeypatch) -> None:
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
    fake = _FakeRedis()
    monkeypatch.setattr("local_rag.security.jwt_denylist._cached_redis_client", fake)
    jti = "test-jti"
    expires_at = int(time.time()) + 120
    assert deny_access_token_jti(jti, expires_at_unix=expires_at) is True
    assert is_access_token_jti_denied(jti) is True
    assert is_access_token_jti_denied("other-jti") is False


def test_denylist_without_redis_is_noop(monkeypatch) -> None:
    monkeypatch.delenv("REDIS_URL", raising=False)
    monkeypatch.setattr("local_rag.security.jwt_denylist._cached_redis_client", None)
    assert deny_access_token_jti("jti", expires_at_unix=int(time.time()) + 60) is False
    assert is_access_token_jti_denied("jti") is False


def test_denylist_fail_closed_when_redis_configured_but_unavailable(monkeypatch) -> None:
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
    monkeypatch.setattr("local_rag.security.jwt_denylist._get_redis_client", lambda: None)
    assert is_access_token_jti_denied("jti") is True


def test_get_redis_client_returns_cached_client_not_callable(monkeypatch) -> None:
    fake = _FakeRedis()
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
    monkeypatch.setattr("local_rag.security.jwt_denylist._cached_redis_client", fake)
    from local_rag.security.jwt_denylist import _get_redis_client

    client = _get_redis_client()
    assert client is fake
    assert not callable(client)
