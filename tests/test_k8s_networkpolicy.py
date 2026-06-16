"""Kubernetes NetworkPolicy manifest checks (P3-06)."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
K8S = ROOT / "k8s"


def test_kustomization_includes_networkpolicy() -> None:
    text = (K8S / "kustomization.yaml").read_text(encoding="utf-8")
    assert "networkpolicy.yaml" in text


def test_networkpolicy_default_deny_all() -> None:
    text = (K8S / "networkpolicy.yaml").read_text(encoding="utf-8")
    assert "name: default-deny-all" in text
    assert "policyTypes:" in text
    assert "- Ingress" in text
    assert "- Egress" in text
    assert "podSelector: {}" in text


def test_networkpolicy_dns_egress() -> None:
    text = (K8S / "networkpolicy.yaml").read_text(encoding="utf-8")
    assert "name: allow-dns-egress" in text
    assert "port: 53" in text


def test_networkpolicy_api_backend_egress() -> None:
    text = (K8S / "networkpolicy.yaml").read_text(encoding="utf-8")
    assert "name: allow-smartd-api-egress" in text
    assert "app: postgres" in text
    assert "app: redis" in text
    assert "app: bge" in text
    assert "app: chroma" in text
    assert "port: 443" in text


def test_networkpolicy_ui_restricted_egress() -> None:
    text = (K8S / "networkpolicy.yaml").read_text(encoding="utf-8")
    assert "name: allow-smartd-ui-egress" in text
    assert "app: smartd-api" in text
    ui_section = text.split("name: allow-smartd-ui-egress", 1)[1].split("---", 1)[0]
    assert "app: postgres" not in ui_section
    assert "app: redis" not in ui_section


def test_networkpolicy_ingress_from_nginx() -> None:
    text = (K8S / "networkpolicy.yaml").read_text(encoding="utf-8")
    assert "name: allow-ingress-nginx-to-api" in text
    assert "name: allow-ingress-nginx-to-ui" in text
    assert "name: allow-ingress-nginx-to-mcp" in text
    assert "ingress-nginx" in text


def test_networkpolicy_mcp_ingress_restricted() -> None:
    text = (K8S / "networkpolicy.yaml").read_text(encoding="utf-8")
    assert "name: allow-ui-to-mcp-ingress" in text
    assert "name: allow-smartd-api-to-mcp-ingress" in text
    mcp_api_section = text.split("name: allow-smartd-api-to-mcp-ingress", 1)[1].split("---", 1)[0]
    assert "app: smartd-api" in mcp_api_section
    assert "port: 8081" in mcp_api_section


def test_networkpolicy_redis_allows_keda() -> None:
    text = (K8S / "networkpolicy.yaml").read_text(encoding="utf-8")
    redis_section = text.split("name: allow-redis-ingress", 1)[1].split("---", 1)[0]
    assert "kubernetes.io/metadata.name: keda" in redis_section


def test_networkpolicy_tenant_template_cross_namespace() -> None:
    tpl = (K8S / "tenant" / "templates" / "networkpolicy.yaml.tpl").read_text(
        encoding="utf-8"
    )
    assert "default-deny-all" in tpl
    assert "${PLATFORM_NS}" in tpl
    assert "allow-tenant-ingest-worker-egress" in tpl


def test_provision_tenant_applies_networkpolicy() -> None:
    script = (ROOT / "scripts" / "k8s" / "provision-tenant.sh").read_text(
        encoding="utf-8"
    )
    assert "networkpolicy.yaml.tpl" in script


def test_chroma_backup_job_has_networkpolicy_label() -> None:
    text = (K8S / "chroma-backup-cronjob.yaml").read_text(encoding="utf-8")
    assert "app: chroma-backup" in text
