"""RateLimitService backend hierarchy tests."""

from __future__ import annotations

import os
from unittest.mock import patch

import pytest

from local_rag.security.rate_limit.policy import RateLimitPolicyKind
from local_rag.security.rate_limit.service import (
    LoginRateLimitStatus,
    RateLimitBackendName,
    check_rate_limit,
    evaluate_login_rate_limit,
)
from tests.test_network_constants import TEST_CLIENT_IPV4_A, TEST_CLIENT_IPV4_B


@pytest.fixture(autouse=True)
def enable_rate_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "1")
    monkeypatch.delenv("REDIS_URL", raising=False)


def test_general_rate_limit_uses_memory_without_redis() -> None:
    result = check_rate_limit(kind=RateLimitPolicyKind.GENERAL, bucket_key="client-a")
    assert result.backend == RateLimitBackendName.MEMORY
    assert result.unavailable is False


def test_login_rate_limit_fail_closed_without_redis_or_postgres(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PROJECT_STORE", "yaml")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("AUTH_LOGIN_FAIL_CLOSED", "1")
    status = evaluate_login_rate_limit(client_ip=TEST_CLIENT_IPV4_A, email="user@example.com")
    assert status == LoginRateLimitStatus.UNAVAILABLE


def test_login_fail_closed_when_all_backends_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AUTH_LOGIN_FAIL_CLOSED", "1")
    monkeypatch.setenv("RATE_LIMIT_BACKEND", "redis_only")
    status = evaluate_login_rate_limit(client_ip=TEST_CLIENT_IPV4_B, email="user2@example.com")
    assert status == LoginRateLimitStatus.UNAVAILABLE


def test_redis_backend_used_when_available(monkeypatch: pytest.MonkeyPatch) -> None:
    class FakeRedis:
        def __init__(self) -> None:
            self.values: dict[str, int] = {}

        def ping(self) -> bool:
            return True

        def incr(self, key: str) -> int:
            self.values[key] = self.values.get(key, 0) + 1
            return self.values[key]

        def expire(self, key: str, ttl: int) -> None:
            return None

    fake = FakeRedis()
    with patch.dict(os.environ, {"REDIS_URL": "redis://localhost:6379/0"}, clear=False):
        with patch("local_rag.security.rate_limit.service._redis_client", return_value=fake):
            result = check_rate_limit(kind=RateLimitPolicyKind.GENERAL, bucket_key="redis-client")
    assert result.backend == RateLimitBackendName.REDIS
