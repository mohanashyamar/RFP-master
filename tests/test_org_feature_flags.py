"""Per-organization feature flags."""

from __future__ import annotations

import pytest

from local_rag.db.org_feature_flags_resolve import org_feature_flags_env_updates
from local_rag.db.org_feature_flags_types import OrgFeatureFlagsRow
from local_rag.db.org_feature_flags_store import upsert_org_feature_flags


def test_org_feature_flags_env_updates_empty_without_row(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "local_rag.db.org_feature_flags_resolve.get_org_feature_flags",
        lambda org_id: None,
    )
    assert org_feature_flags_env_updates("acme") == {}


def test_org_feature_flags_env_updates_maps_row(monkeypatch: pytest.MonkeyPatch) -> None:
    row = OrgFeatureFlagsRow(
        org_id="acme",
        retrieval_rescue_enabled=True,
        retrieval_audit_mode="on",
        pii_redaction_enabled=True,
        metadata_enrichment_enabled=True,
        quarantine_suspicious=False,
        mcp_local_inference_required=False,
    )
    monkeypatch.setattr(
        "local_rag.db.org_feature_flags_resolve.get_org_feature_flags",
        lambda org_id: row if org_id == "acme" else None,
    )
    updates = org_feature_flags_env_updates("acme")
    assert updates["RESCUE_MODE"] == "on"
    assert updates["RETRIEVAL_AUDIT_MODE"] == "on"
    assert updates["PII_RESPONSE_REDACT"] == "true"
    assert updates["INGEST_ENRICH_METADATA"] == "true"
    assert updates["MCP_REQUIRE_LOCAL_INFERENCE"] == "false"


def test_upsert_org_feature_flags_requires_postgres(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("PROJECT_STORE", "yaml")
    with pytest.raises(RuntimeError, match="postgres"):
        upsert_org_feature_flags("acme", retrieval_rescue_enabled=True)
