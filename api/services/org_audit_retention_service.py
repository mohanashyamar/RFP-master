"""Business logic for org audit retention."""

from __future__ import annotations

from typing import Any

from local_rag.db.audit_retention import (
    default_audit_retention_days,
    get_org_audit_retention_days,
    purge_expired_audit_logs_all_orgs,
    purge_expired_audit_logs_for_org,
    set_org_audit_retention_days,
)
from local_rag.db.organization_store import ensure_organization


def get_audit_retention(org_id: str) -> dict[str, Any]:
    ensure_organization(org_id)
    days = get_org_audit_retention_days(org_id)
    return {
        "org_id": org_id,
        "audit_retention_days": days,
        "platform_default_days": default_audit_retention_days(),
        "uses_platform_default": days == default_audit_retention_days(),
    }


def patch_audit_retention(org_id: str, *, audit_retention_days: int | None) -> dict[str, Any]:
    ensure_organization(org_id)
    set_org_audit_retention_days(org_id, audit_retention_days)
    return get_audit_retention(org_id)


def purge_audit_retention(org_id: str) -> dict[str, Any]:
    ensure_organization(org_id)
    deleted = purge_expired_audit_logs_for_org(org_id)
    return {"org_id": org_id, "deleted_rows": deleted}


def purge_all_audit_retention() -> dict[str, Any]:
    totals = purge_expired_audit_logs_all_orgs()
    return {"deleted_by_org": totals, "total_deleted": sum(totals.values())}
