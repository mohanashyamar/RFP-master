"""Resolve org feature flags into runtime env updates."""

from __future__ import annotations

from local_rag.db.org_feature_flags_store import get_org_feature_flags


def org_feature_flags_env_updates(org_id: str | None) -> dict[str, str]:
    """Overlay per-org feature toggles onto merged runtime config."""
    oid = (org_id or "").strip()
    if not oid:
        return {}
    row = get_org_feature_flags(oid)
    if row is None:
        return {}
    updates: dict[str, str] = {
        "RESCUE_MODE": "on" if row.retrieval_rescue_enabled else "off",
        "RETRIEVAL_AUDIT_MODE": row.retrieval_audit_mode,
        "PII_RESPONSE_REDACT": "true" if row.pii_redaction_enabled else "false",
        "INGEST_ENRICH_METADATA": "true" if row.metadata_enrichment_enabled else "false",
        "INGEST_QUARANTINE_SUSPICIOUS": "true" if row.quarantine_suspicious else "false",
        "MCP_REQUIRE_LOCAL_INFERENCE": "true" if row.mcp_local_inference_required else "false",
    }
    return updates


def effective_org_feature_flags_payload(org_id: str) -> dict[str, object]:
    row = get_org_feature_flags(org_id)
    return {
        "org_id": (org_id or "").strip(),
        "configured": row is not None,
        "retrieval_rescue_enabled": row.retrieval_rescue_enabled if row else False,
        "retrieval_audit_mode": row.retrieval_audit_mode if row else "auto",
        "pii_redaction_enabled": row.pii_redaction_enabled if row else False,
        "metadata_enrichment_enabled": row.metadata_enrichment_enabled if row else False,
        "quarantine_suspicious": row.quarantine_suspicious if row else False,
        "mcp_local_inference_required": row.mcp_local_inference_required if row else True,
    }
