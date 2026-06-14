"""Resolve rate limit policy with per-org overrides."""

from __future__ import annotations

from local_rag.db.org_rate_limit_store import get_org_rate_limit_config
from local_rag.db.org_rate_limit_types import limit_for_kind
from local_rag.security.rate_limit.policy import (
    RateLimitPolicy,
    RateLimitPolicyKind,
    policy_for_kind,
)


def resolve_rate_limit_policy(
    kind: RateLimitPolicyKind,
    org_id: str | None = None,
) -> RateLimitPolicy:
    """Org DB config first when org_id is set; otherwise global env defaults."""
    base = policy_for_kind(kind)
    oid = (org_id or "").strip()
    if not oid:
        try:
            from local_rag.org.context import get_active_org_id

            oid = (get_active_org_id() or "").strip()
        except Exception:
            oid = ""
    if not oid:
        return base
    row = get_org_rate_limit_config(oid)
    if row is None:
        return base
    return RateLimitPolicy(
        kind=kind,
        limit_per_minute=limit_for_kind(row, kind),
        fail_closed=base.fail_closed,
    )
