"""Business logic for org rate limit configuration."""

from __future__ import annotations

from typing import Any

from local_rag.db.org_rate_limit_store import effective_org_rate_limit_payload, upsert_org_rate_limit_config
from local_rag.db.organization_store import ensure_organization

TIER_PRESETS: dict[str, dict[str, int]] = {
    "starter": {
        "general_per_minute": 60,
        "login_per_minute": 10,
        "ingest_start_per_minute": 5,
        "ingest_org_start_per_minute": 15,
    },
    "growth": {
        "general_per_minute": 600,
        "login_per_minute": 10,
        "ingest_start_per_minute": 10,
        "ingest_org_start_per_minute": 30,
    },
    "enterprise": {
        "general_per_minute": 600,
        "login_per_minute": 30,
        "ingest_start_per_minute": 30,
        "ingest_org_start_per_minute": 120,
    },
}


def list_tier_presets() -> dict[str, dict[str, int]]:
    return dict(TIER_PRESETS)


def get_org_rate_limits(org_id: str) -> dict[str, Any]:
    ensure_organization(org_id)
    payload = effective_org_rate_limit_payload(org_id)
    payload["tier_presets"] = list_tier_presets()
    return payload


def _coerce_limit(value: int | None, fallback: int) -> int:
    if value is None:
        return fallback
    return max(1, int(value))


def patch_org_rate_limits(
    org_id: str,
    *,
    general_per_minute: int | None = None,
    login_per_minute: int | None = None,
    ingest_start_per_minute: int | None = None,
    ingest_org_start_per_minute: int | None = None,
    tier: str | None = None,
) -> dict[str, Any]:
    ensure_organization(org_id)
    current = effective_org_rate_limit_payload(org_id)
    preset = TIER_PRESETS.get((tier or "").strip().lower()) if tier else None
    if preset is not None:
        general_per_minute = preset["general_per_minute"]
        login_per_minute = preset["login_per_minute"]
        ingest_start_per_minute = preset["ingest_start_per_minute"]
        ingest_org_start_per_minute = preset["ingest_org_start_per_minute"]
    upsert_org_rate_limit_config(
        org_id,
        general_per_minute=_coerce_limit(general_per_minute, int(current["general_per_minute"])),
        login_per_minute=_coerce_limit(login_per_minute, int(current["login_per_minute"])),
        ingest_start_per_minute=_coerce_limit(
            ingest_start_per_minute,
            int(current["ingest_start_per_minute"]),
        ),
        ingest_org_start_per_minute=_coerce_limit(
            ingest_org_start_per_minute,
            int(current["ingest_org_start_per_minute"]),
        ),
    )
    return get_org_rate_limits(org_id)
