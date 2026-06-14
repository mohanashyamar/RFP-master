"""Organization-level ingest throughput and index size quotas."""

from __future__ import annotations

import os

from fastapi import HTTPException

from local_rag.ingest.org_quota import (
    assert_org_chunk_quota_headroom,
    ingest_org_chunk_quota,
)
from local_rag.security.rate_limit.policy import RateLimitPolicyKind
from local_rag.security.rate_limit.service import check_rate_limit

__all__ = [
    "assert_org_chunk_quota_headroom",
    "check_org_ingest_start_throughput",
    "ingest_org_chunk_quota",
    "ingest_org_start_rate_per_minute",
]


def ingest_org_start_rate_per_minute() -> int:
    raw = os.getenv("INGEST_ORG_START_RATE_PER_MINUTE", "30").strip()
    try:
        return max(1, int(raw))
    except ValueError:
        return 30


def check_org_ingest_start_throughput(*, org_id: str) -> None:
    """Org-wide start rate limit (separate from per-project bucket)."""
    result = check_rate_limit(
        kind=RateLimitPolicyKind.INGEST_ORG_START,
        bucket_key=org_id,
        org_id=org_id,
    )
    if result.limited:
        raise HTTPException(
            status_code=429,
            detail="Organization ingest start rate limit exceeded. Try again later.",
        )
