"""Kubernetes tenant namespace helpers (P3-04)."""

from __future__ import annotations

import os
import re

_TENANT_NS_PREFIX = "smartd-tenant-"
_MAX_ORG_SLUG_LEN = 49
_VALID_TIERS = frozenset({"starter", "growth", "enterprise"})


def sanitize_org_id_for_k8s(org_id: str) -> str:
    """DNS-safe slug for Kubernetes namespace suffix (RFC 1123 label chars)."""
    slug = re.sub(r"[^a-z0-9-]+", "-", org_id.strip().lower())
    slug = re.sub(r"-+", "-", slug).strip("-")
    if not slug:
        slug = "unknown"
    return slug[:_MAX_ORG_SLUG_LEN]


def tenant_k8s_namespace(org_id: str) -> str:
    return f"{_TENANT_NS_PREFIX}{sanitize_org_id_for_k8s(org_id)}"


def resolve_tenant_namespace() -> str | None:
    """Active org id when this pod runs as a tenant-scoped worker."""
    raw = os.getenv("TENANT_NAMESPACE", "").strip()
    return raw or None


def org_ingest_queue_key(org_id: str) -> str:
    """Per-tenant Redis list key for ingest jobs."""
    token = re.sub(r"[^a-zA-Z0-9._:-]", "_", org_id.strip())
    return f"ingest:queue:{token or 'default'}"


def normalize_tenant_tier(tier: str) -> str:
    normalized = tier.strip().lower()
    if normalized not in _VALID_TIERS:
        allowed = ", ".join(sorted(_VALID_TIERS))
        raise ValueError(f"Invalid tenant tier {tier!r}; expected one of: {allowed}")
    return normalized
