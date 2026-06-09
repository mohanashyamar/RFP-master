"""Cloud runtime PROJECT_STORE enforcement."""

from __future__ import annotations

import pytest

from local_rag.runtime.project_store_policy import (
    is_cloud_runtime,
    validate_cloud_project_store,
)


def test_is_cloud_runtime_kubernetes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("KUBERNETES_SERVICE_HOST", "10.0.0.1")
    monkeypatch.delenv("SMARTD_DEPLOY_PROFILE", raising=False)
    assert is_cloud_runtime() is True


def test_is_cloud_runtime_prod_compose(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("KUBERNETES_SERVICE_HOST", raising=False)
    monkeypatch.setenv("SMARTD_DEPLOY_PROFILE", "prod-docker")
    assert is_cloud_runtime() is True


def test_is_cloud_runtime_local_dev(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("KUBERNETES_SERVICE_HOST", raising=False)
    monkeypatch.setenv("SMARTD_DEPLOY_PROFILE", "dev-docker")
    assert is_cloud_runtime() is False


def test_validate_cloud_project_store_rejects_yaml_on_k8s(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("KUBERNETES_SERVICE_HOST", "10.0.0.1")
    monkeypatch.setenv("PROJECT_STORE", "yaml")
    with pytest.raises(RuntimeError, match="PROJECT_STORE=postgres is required"):
        validate_cloud_project_store()


def test_validate_cloud_project_store_allows_postgres_on_k8s(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("KUBERNETES_SERVICE_HOST", "10.0.0.1")
    monkeypatch.setenv("PROJECT_STORE", "postgres")
    validate_cloud_project_store()


def test_validate_cloud_project_store_allows_yaml_locally(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("KUBERNETES_SERVICE_HOST", raising=False)
    monkeypatch.setenv("SMARTD_DEPLOY_PROFILE", "dev-docker")
    monkeypatch.setenv("PROJECT_STORE", "yaml")
    validate_cloud_project_store()
