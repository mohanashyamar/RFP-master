"""Types for per-organization feature flags."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

_AUDIT_MODES = frozenset({"off", "auto", "on"})


@dataclass(frozen=True)
class OrgFeatureFlagsRow:
    org_id: str
    retrieval_rescue_enabled: bool = False
    retrieval_audit_mode: str = "auto"
    pii_redaction_enabled: bool = False
    metadata_enrichment_enabled: bool = False
    quarantine_suspicious: bool = False
    mcp_local_inference_required: bool = True
    updated_at: datetime | None = None


def normalize_audit_mode(value: str | None) -> str:
    raw = (value or "auto").strip().lower()
    if raw in _AUDIT_MODES:
        return raw
    return "auto"
