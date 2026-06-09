"""K8s HorizontalPodAutoscaler manifest checks."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
K8S = ROOT / "k8s"


def test_kustomization_includes_hpa_manifests() -> None:
    text = (K8S / "kustomization.yaml").read_text(encoding="utf-8")
    assert "api-hpa.yaml" in text
    assert "mcp-hpa.yaml" in text


def test_api_hpa_targets_smartd_api_deployment() -> None:
    text = (K8S / "api-hpa.yaml").read_text(encoding="utf-8")
    assert "kind: HorizontalPodAutoscaler" in text
    assert "name: smartd-api-hpa" in text
    assert "name: smartd-api" in text
    assert "minReplicas: 2" in text
    assert "maxReplicas: 10" in text


def test_mcp_hpa_targets_smartd_mcp_deployment() -> None:
    text = (K8S / "mcp-hpa.yaml").read_text(encoding="utf-8")
    assert "kind: HorizontalPodAutoscaler" in text
    assert "name: smartd-mcp-hpa" in text
    assert "name: smartd-mcp" in text
    assert "minReplicas: 1" in text
    assert "maxReplicas: 5" in text


def test_api_deployment_has_hpa_friendly_requests() -> None:
    text = (K8S / "api-deployment.yaml").read_text(encoding="utf-8")
    assert 'cpu: "500m"' in text
    assert 'memory: "2Gi"' in text


def test_build_scripts_reference_embed_and_rerank() -> None:
    build_sh = (ROOT / "scripts" / "docker" / "build-all.sh").read_text(encoding="utf-8")
    build_ps1 = (ROOT / "scripts" / "docker" / "build-all.ps1").read_text(encoding="utf-8")
    assert "embed-server" in build_sh
    assert "rerank-server" in build_sh
    assert "smartd-embed-server" in build_sh
    assert "embed-server" in build_ps1
    assert "rerank-server" in build_ps1


def test_kustomization_includes_keda_scaledobject() -> None:
    text = (K8S / "kustomization.yaml").read_text(encoding="utf-8")
    assert "ingest-worker-scaledobject.yaml" in text


def test_ingest_worker_scaledobject_targets_redis_queue() -> None:
    text = (K8S / "ingest-worker-scaledobject.yaml").read_text(encoding="utf-8")
    assert "kind: ScaledObject" in text
    assert "name: ingest-worker-scaler" in text
    assert "name: smartd-ingest-worker" in text
    assert "minReplicaCount: 0" in text
    assert "maxReplicaCount: 20" in text
    assert "listName: ingest:queue" in text
    assert 'listLength: "5"' in text


def test_ingest_worker_deployment_replicas_managed_by_keda() -> None:
    text = (K8S / "ingest-worker-deployment.yaml").read_text(encoding="utf-8")
    assert "replicas: 0" in text
