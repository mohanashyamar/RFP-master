"""Business logic for org feature flags."""

from __future__ import annotations

from typing import Any

from local_rag.db.org_feature_flags_resolve import effective_org_feature_flags_payload
from local_rag.db.org_feature_flags_store import delete_org_feature_flags, upsert_org_feature_flags
from local_rag.db.organization_store import ensure_organization


def get_org_features(org_id: str) -> dict[str, Any]:
    ensure_organization(org_id)
    return effective_org_feature_flags_payload(org_id)


def patch_org_features(
    org_id: str,
    *,
    retrieval_rescue_enabled: bool | None = None,
    retrieval_audit_mode: str | None = None,
    pii_redaction_enabled: bool | None = None,
    metadata_enrichment_enabled: bool | None = None,
    quarantine_suspicious: bool | None = None,
    mcp_local_inference_required: bool | None = None,
    reset_to_platform_defaults: bool = False,
) -> dict[str, Any]:
    ensure_organization(org_id)
    if reset_to_platform_defaults:
        delete_org_feature_flags(org_id)
        return get_org_features(org_id)
    upsert_org_feature_flags(
        org_id,
        retrieval_rescue_enabled=retrieval_rescue_enabled,
        retrieval_audit_mode=retrieval_audit_mode,
        pii_redaction_enabled=pii_redaction_enabled,
        metadata_enrichment_enabled=metadata_enrichment_enabled,
        quarantine_suspicious=quarantine_suspicious,
        mcp_local_inference_required=mcp_local_inference_required,
    )
    return get_org_features(org_id)
