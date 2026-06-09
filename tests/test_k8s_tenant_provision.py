"""K8s tenant namespace provisioning manifests (P3-04)."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TENANT = ROOT / "k8s" / "tenant"


def test_tier_manifests_exist_for_all_tiers() -> None:
    for tier in ("starter", "growth", "enterprise"):
        tier_dir = TENANT / "tiers" / tier
        assert (tier_dir / "resourcequota.yaml").is_file()
        assert (tier_dir / "limitrange.yaml").is_file()
        quota = (tier_dir / "resourcequota.yaml").read_text(encoding="utf-8")
        assert "kind: ResourceQuota" in quota
        assert "name: tenant-quota" in quota


def test_growth_quota_matches_plan_example() -> None:
    text = (TENANT / "tiers" / "growth" / "resourcequota.yaml").read_text(encoding="utf-8")
    assert 'requests.cpu: "4"' in text
    assert "requests.memory: 8Gi" in text
    assert 'pods: "20"' in text


def test_tenant_templates_include_tenant_namespace_env() -> None:
    worker = (TENANT / "templates" / "ingest-worker-deployment.yaml.tpl").read_text(encoding="utf-8")
    chroma = (TENANT / "templates" / "chroma-statefulset.yaml.tpl").read_text(encoding="utf-8")
    assert "TENANT_NAMESPACE" in worker
    assert "${ORG_ID}" in worker
    assert "TENANT_NAMESPACE" in chroma
    assert "${ORG_QUEUE_KEY}" in (
        TENANT / "templates" / "ingest-worker-scaledobject.yaml.tpl"
    ).read_text(encoding="utf-8")


def test_provision_script_exists() -> None:
    script = ROOT / "scripts" / "k8s" / "provision-tenant.sh"
    assert script.is_file()
    text = script.read_text(encoding="utf-8")
    assert "ORG_ID" in text
    assert "ResourceQuota" in text or "resourcequota.yaml" in text


def test_makefile_has_k8s_provision_tenant_target() -> None:
    makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
    assert "k8s-provision-tenant" in makefile
    assert "ORG_ID" in makefile
