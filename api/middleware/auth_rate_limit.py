"""Stricter rate limits for unauthenticated auth endpoints."""

from __future__ import annotations

from local_rag.security.rate_limit.service import (
    LoginRateLimitStatus,
    evaluate_login_rate_limit,
)


def is_login_rate_limited(*, client_ip: str, email: str) -> bool:
    return evaluate_login_rate_limit(client_ip=client_ip, email=email) == LoginRateLimitStatus.LIMITED


def login_rate_limit_status(*, client_ip: str, email: str) -> LoginRateLimitStatus:
    return evaluate_login_rate_limit(client_ip=client_ip, email=email)
