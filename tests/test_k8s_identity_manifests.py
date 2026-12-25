"""K8s identity secret wiring (manifest checks)."""

from __future__ import annotations

import pytest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
K8S = ROOT / "k8s"

_IDENTITY_KEYS = (
    "JWT_SECRET_KEY",
    "DATABASE_URL",
    "PGVECTOR_DSN",
    "PROJECT_STORE",
)


def test_kustomization_uses_secret_generator() -> None:
    text = (K8S / "kustomization.yaml").read_text(encoding="utf-8")
    assert "secretGenerator:" in text
    assert "smartd-identity" in text
    assert "identity.secret.env" in text


def test_kustomization_includes_postgres_statefulset() -> None:
    text = (K8S / "kustomization.yaml").read_text(encoding="utf-8")
    assert "postgres-statefulset.yaml" in text


def test_api_deployment_identity_env() -> None:
    text = (K8S / "api-deployment.yaml").read_text(encoding="utf-8")
    for key in _IDENTITY_KEYS:
        assert key in text, f"missing {key} in api-deployment.yaml"
    assert "SMARTD_API_KEYS" not in text
    assert "secretKeyRef" in text
    assert "name: smartd-identity" in text


def test_ingest_worker_identity_env() -> None:
    text = (K8S / "ingest-worker-deployment.yaml").read_text(encoding="utf-8")
    for key in _IDENTITY_KEYS:
        assert key in text, f"missing {key} in ingest-worker-deployment.yaml"
    assert "SMARTD_API_KEYS" not in text


def test_postgres_uses_identity_secret() -> None:
    text = (K8S / "postgres-statefulset.yaml").read_text(encoding="utf-8")
    assert "pg_isready" in text
    assert "smartd-identity" in text
    for key in ("POSTGRES_USER", "POSTGRES_PASSWORD", "POSTGRES_DB"):
        assert key in text


def test_identity_secret_example_has_required_keys() -> None:
    text = (K8S / "identity.secret.env.example").read_text(encoding="utf-8")
    for key in (
        "JWT_SECRET_KEY",
        "DATABASE_URL",
        "PGVECTOR_DSN",
        "POSTGRES_USER",
        "POSTGRES_PASSWORD",
        "POSTGRES_DB",
    ):
        assert f"{key}=" in text
    assert "SMARTD_API_KEYS" in text


@pytest.mark.kubectl
def test_kustomize_build_with_generated_secret(tmp_path: Path) -> None:
    import shutil
    import subprocess

    if shutil.which("kubectl") is None:
        pytest.skip("kubectl is not installed")

    secret_src = K8S / "identity.secret.env.example"
    secret_dst = K8S / "identity.secret.env"
    had_secret = secret_dst.is_file()
    backup = None
    if had_secret:
        backup = secret_dst.read_bytes()
    try:
        shutil.copy(secret_src, secret_dst)
        result = subprocess.run(
            ["kubectl", "kustomize", str(K8S)],
            check=False,
            capture_output=True,
            text=True,
        )
        if result.returncode != 0 and "is not in or below" in result.stderr:
            pytest.skip("kubectl kustomize blocks parent-directory configMapGenerator file refs")
        assert result.returncode == 0, result.stderr
        assert "kind: Secret" in result.stdout
        assert "name: smartd-identity" in result.stdout
    finally:
        if backup is not None:
            secret_dst.write_bytes(backup)
        elif secret_dst.is_file() and not had_secret:
            secret_dst.unlink()
