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
    fake = _FakeRedis()
    monkeypatch.setattr("local_rag.security.jwt_denylist._redis_client", lambda: fake)
    jti = "test-jti"
    expires_at = int(time.time()) + 120
    assert deny_access_token_jti(jti, expires_at_unix=expires_at) is True
    assert is_access_token_jti_denied(jti) is True
    assert is_access_token_jti_denied("other-jti") is False


def test_denylist_without_redis_is_noop(monkeypatch) -> None:
    monkeypatch.setattr("local_rag.security.jwt_denylist._redis_client", lambda: None)
    assert deny_access_token_jti("jti", expires_at_unix=int(time.time()) + 60) is False
    assert is_access_token_jti_denied("jti") is False
