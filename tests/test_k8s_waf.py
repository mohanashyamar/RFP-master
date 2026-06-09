"""Kubernetes WAF manifest and documentation checks (P3-07)."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
K8S = ROOT / "k8s"
DOCS = ROOT / "docs" / "security"


def test_kustomization_includes_ingest_waf_ingress() -> None:
    text = (K8S / "kustomization.yaml").read_text(encoding="utf-8")
    assert "ingress-api-ingest-waf.yaml" in text


def test_ingress_global_waf_and_rate_limit() -> None:
    text = (K8S / "ingress.yaml").read_text(encoding="utf-8")
    assert 'limit-rpm: "1000"' in text
    assert "enable-modsecurity" in text
    assert "enable-owasp-core-rules" in text
    assert "limit-rps" not in text


def test_ingest_waf_ingress_regex_path() -> None:
    text = (K8S / "ingress-api-ingest-waf.yaml").read_text(encoding="utf-8")
    assert "smartd-api-ingest-waf" in text
    assert 'limit-rpm: "100"' in text
    assert "/api/projects/" in text
    assert "/ingest" in text
    assert "use-regex" in text


def test_waf_rules_documentation_exists() -> None:
    doc = DOCS / "waf-rules.md"
    assert doc.is_file()
    content = doc.read_text(encoding="utf-8")
    assert "1000" in content
    assert "100" in content
    assert "/api/projects" in content
    assert "AWS" in content
    assert "Cloudflare" in content


def test_cloud_waf_examples_exist() -> None:
    waf_dir = K8S / "waf"
    assert (waf_dir / "aws-waf-webacl.example.json").is_file()
    assert (waf_dir / "gcp-cloud-armor-policy.example.yaml").is_file()
    assert (waf_dir / "cloudflare-rate-limits.example.json").is_file()
    aws = (waf_dir / "aws-waf-webacl.example.json").read_text(encoding="utf-8")
    assert "AWSManagedRulesCommonRuleSet" in aws
    assert "AWSManagedRulesKnownBadInputsRuleSet" in aws


def test_waf_smoke_test_scripts_exist() -> None:
    assert (ROOT / "scripts" / "security" / "waf-smoke-test.sh").is_file()
    assert (ROOT / "scripts" / "security" / "waf-smoke-test.ps1").is_file()
