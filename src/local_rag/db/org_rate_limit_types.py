"""Types for per-organization rate limit configuration."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from local_rag.security.rate_limit.policy import RateLimitPolicyKind


@dataclass(frozen=True)
class OrgRateLimitConfigRow:
    org_id: str
    general_per_minute: int
    login_per_minute: int
    ingest_start_per_minute: int
    ingest_org_start_per_minute: int
    updated_at: datetime | None = None


_KIND_TO_FIELD: dict[RateLimitPolicyKind, str] = {
    RateLimitPolicyKind.GENERAL: "general_per_minute",
    RateLimitPolicyKind.AUTH_LOGIN: "login_per_minute",
    RateLimitPolicyKind.INGEST_START: "ingest_start_per_minute",
    RateLimitPolicyKind.INGEST_ORG_START: "ingest_org_start_per_minute",
}


def limit_for_kind(row: OrgRateLimitConfigRow, kind: RateLimitPolicyKind) -> int:
    field = _KIND_TO_FIELD[kind]
    return int(getattr(row, field))
