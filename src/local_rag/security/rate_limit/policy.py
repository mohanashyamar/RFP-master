"""Rate limit policy configuration."""

from __future__ import annotations

import os
from dataclasses import dataclass
from enum import Enum


class RateLimitPolicyKind(str, Enum):
    GENERAL = "general"
    AUTH_LOGIN = "auth_login"
    TRIAL_START = "trial_start"
    INVITATION_PUBLIC = "invitation_public"
    INGEST_START = "ingest_start"
    INGEST_ORG_START = "ingest_org_start"
    MCP_TOOL = "mcp_tool"


@dataclass(frozen=True)
class RateLimitPolicy:
    kind: RateLimitPolicyKind
    limit_per_minute: int
    fail_closed: bool


def _env_bool(name: str, default: str) -> bool:
    return os.getenv(name, default).strip().lower() in {"1", "true", "yes"}


def _env_int(name: str, default: str) -> int:
    raw = os.getenv(name, default).strip()
    try:
        return max(1, int(raw))
    except ValueError:
        return max(1, int(default))


def rate_limit_enabled() -> bool:
    return _env_bool("RATE_LIMIT_ENABLED", "1")


def rate_limit_enabled_for_kind(kind: RateLimitPolicyKind) -> bool:
    if kind == RateLimitPolicyKind.AUTH_LOGIN:
        return rate_limit_enabled() and _env_bool("AUTH_LOGIN_RATE_LIMIT_ENABLED", "1")
    if kind == RateLimitPolicyKind.TRIAL_START:
        return rate_limit_enabled() and _env_bool("TRIAL_START_RATE_LIMIT_ENABLED", "1")
    if kind == RateLimitPolicyKind.INVITATION_PUBLIC:
        return rate_limit_enabled() and _env_bool("INVITATION_PUBLIC_RATE_LIMIT_ENABLED", "1")
    if kind == RateLimitPolicyKind.INGEST_START:
        return rate_limit_enabled() and _env_bool("INGEST_START_RATE_LIMIT_ENABLED", "1")
    if kind == RateLimitPolicyKind.INGEST_ORG_START:
        return rate_limit_enabled() and _env_bool("INGEST_ORG_START_RATE_LIMIT_ENABLED", "1")
    if kind == RateLimitPolicyKind.MCP_TOOL:
        return rate_limit_enabled() and _env_bool("MCP_TOOL_RATE_LIMIT_ENABLED", "1")
    return rate_limit_enabled()


def rate_limit_backend_mode() -> str:
    return os.getenv("RATE_LIMIT_BACKEND", "auto").strip().lower() or "auto"


def memory_limit_multiplier() -> float:
    raw = os.getenv("RATE_LIMIT_MEMORY_MULTIPLIER", "0.5").strip()
    try:
        value = float(raw)
    except ValueError:
        value = 0.5
    return min(1.0, max(0.1, value))


def auth_login_fail_closed() -> bool:
    return _env_bool("AUTH_LOGIN_FAIL_CLOSED", "1")


def policy_for_kind(kind: RateLimitPolicyKind) -> RateLimitPolicy:
    if kind == RateLimitPolicyKind.AUTH_LOGIN:
        return RateLimitPolicy(
            kind=kind,
            limit_per_minute=_env_int("AUTH_LOGIN_RATE_LIMIT_PER_MINUTE", "10"),
            fail_closed=auth_login_fail_closed(),
        )
    if kind == RateLimitPolicyKind.TRIAL_START:
        return RateLimitPolicy(
            kind=kind,
            limit_per_minute=_env_int("TRIAL_START_RATE_LIMIT_PER_MINUTE", "10"),
            fail_closed=True,
        )
    if kind == RateLimitPolicyKind.INVITATION_PUBLIC:
        return RateLimitPolicy(
            kind=kind,
            limit_per_minute=_env_int("INVITATION_PUBLIC_RATE_LIMIT_PER_MINUTE", "20"),
            fail_closed=True,
        )
    if kind == RateLimitPolicyKind.INGEST_START:
        return RateLimitPolicy(
            kind=kind,
            limit_per_minute=_env_int("INGEST_START_RATE_LIMIT_PER_MINUTE", "10"),
            fail_closed=False,
        )
    if kind == RateLimitPolicyKind.INGEST_ORG_START:
        return RateLimitPolicy(
            kind=kind,
            limit_per_minute=_env_int("INGEST_ORG_START_RATE_PER_MINUTE", "30"),
            fail_closed=False,
        )
    if kind == RateLimitPolicyKind.MCP_TOOL:
        return RateLimitPolicy(
            kind=kind,
            limit_per_minute=_env_int("MCP_TOOL_RATE_LIMIT_PER_MINUTE", "60"),
            fail_closed=False,
        )
    return RateLimitPolicy(
        kind=kind,
        limit_per_minute=_env_int("RATE_LIMIT_PER_MINUTE", "600"),
        fail_closed=False,
    )
