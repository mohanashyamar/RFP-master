"""Tenant namespace helpers (P3-04)."""

from __future__ import annotations

import pytest

from local_rag.runtime.tenant_namespace import (
    normalize_tenant_tier,
    org_ingest_queue_key,
    sanitize_org_id_for_k8s,
    tenant_k8s_namespace,
)


def test_sanitize_org_id_for_k8s() -> None:
    assert sanitize_org_id_for_k8s("Acme Corp") == "acme-corp"
    assert sanitize_org_id_for_k8s("org_other") == "org-other"


def test_tenant_k8s_namespace_prefix() -> None:
    assert tenant_k8s_namespace("acme") == "smartd-tenant-acme"


def test_org_ingest_queue_key() -> None:
    assert org_ingest_queue_key("acme") == "ingest:queue:acme"
    assert org_ingest_queue_key("org/other") == "ingest:queue:org_other"


def test_normalize_tenant_tier_valid() -> None:
    assert normalize_tenant_tier("Growth") == "growth"


def test_normalize_tenant_tier_invalid() -> None:
    with pytest.raises(ValueError, match="Invalid tenant tier"):
        normalize_tenant_tier("premium")
