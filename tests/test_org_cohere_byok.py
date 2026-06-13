"""Org-scoped Cohere Cloud BYOK: catalog, secrets, compiler, validator, API."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from local_rag.compatibility.validator import validate_cloud_inference_credentials, validate_project
from local_rag.design.compiler_blocks import model_block_to_slice, resolve_inference_provider
from local_rag.design.models_catalog import list_offline_models
from local_rag.org.context import reset_active_org_id, set_active_org_id
from local_rag.org.env_secrets import (
    COHERE_API_KEY_ENV,
    mask_org_inference_secrets,
    read_org_secret,
    write_org_secret,
)
from local_rag.runtime_config.resolver import build_effective_values


@pytest.fixture
def org_ws(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    projects = tmp_path / "projects"
    projects.mkdir()
    ws = projects / "_workspace"
    ws.mkdir()
    monkeypatch.setattr("local_rag.workspace.loader.workspace_root", lambda: ws)
    monkeypatch.setattr("local_rag.design.loader.workspace_root", lambda: ws)
    monkeypatch.setattr("local_rag.org.env_secrets.workspace_root", lambda: ws)
    monkeypatch.setattr("local_rag.config.PROJECT_ROOT", tmp_path)
    yield ws


@pytest.fixture(autouse=True)
def _mock_org_cloud_credential_lookup(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "local_rag.db.model_catalog_org.org_has_cloud_credential",
        lambda _org_id, *, repo_id, model_class: False,
    )


def test_cohere_models_list_as_cloud_byok() -> None:
    models = list_offline_models(role="embedding")
    cohere = next(m for m in models if m["id"] == "cohere/embed-v4.0")
    assert cohere["status"] == "cloud_byok"
    assert cohere["provider"] == "cohere_cloud"
    assert cohere["requires_credential"] is True


def test_org_cohere_secret_write_read_mask(org_ws: Path) -> None:
    write_org_secret("byok-cohere-org", COHERE_API_KEY_ENV, "cohere_test_key")
    assert read_org_secret("byok-cohere-org", COHERE_API_KEY_ENV) == "cohere_test_key"
    masked = mask_org_inference_secrets("byok-cohere-org")
    assert masked["cohere_api_key_configured"] is True
    assert "cohere_test_key" not in str(masked)


def test_resolve_inference_provider_cohere_cloud() -> None:
    assert resolve_inference_provider("cohere/embed-v4.0") == "cohere_cloud"
    assert resolve_inference_provider("cohere/rerank-v4.0-fast") == "cohere_cloud"


def test_compiler_emits_cohere_cloud_providers() -> None:
    slice_data = model_block_to_slice(
        {"model_id": "cohere/embed-v4.0", "source": "offline_catalog"},
        {"model_id": "cohere/rerank-v4.0-fast", "source": "offline_catalog"},
        None,
        None,
    )
    assert slice_data["embedding"]["provider"] == "cohere_cloud"
    assert slice_data["retrieval"]["rerank"]["provider"] == "cohere_cloud"


def test_validator_blocks_missing_org_cohere_key(org_ws: Path) -> None:
    org_id = "byok-cohere-validator-org"
    manifest = {
        "project_id": "lib-a",
        "embedding": {"provider": "cohere_cloud", "model": "cohere/embed-v4.0"},
        "retrieval": {"rerank": {"provider": "cohere_cloud", "model": "cohere/rerank-v3.5"}},
        "chunking": {"prose": {"chunk_tokens": 512, "overlap_tokens": 64}},
    }
    token = set_active_org_id(org_id)
    try:
        issues = validate_cloud_inference_credentials(manifest)
        assert any(i.code == "COHERE_API_KEY_MISSING" for i in issues)
        with patch("local_rag.db.model_catalog_org.org_has_cloud_credential", return_value=True):
            issues = validate_cloud_inference_credentials(manifest)
            assert not issues
    finally:
        reset_active_org_id(token)


def test_resolver_does_not_merge_org_sidecar_keys(org_ws: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    org_id = "byok-cohere-resolver-org"
    write_org_secret(org_id, COHERE_API_KEY_ENV, "org-cohere-secret")
    token = set_active_org_id(org_id)
    monkeypatch.delenv(COHERE_API_KEY_ENV, raising=False)
    try:
        values = build_effective_values()
        assert values.get(COHERE_API_KEY_ENV) != "org-cohere-secret"
    finally:
        reset_active_org_id(token)


def test_inference_secrets_api_deprecated(org_ws: Path) -> None:
    from api.routes.builder import _require_path_org_admin, router

    org_id = "byok-cohere-api-org"
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[_require_path_org_admin] = lambda: org_id
    client = TestClient(app)
    put = client.put(
        f"/api/builder/orgs/{org_id}/inference-secrets",
        json={"cohere_api_key": "cohere_api_roundtrip"},
    )
    assert put.status_code == 410
    get = client.get(f"/api/builder/orgs/{org_id}/inference-secrets")
    assert get.status_code == 410


def test_validate_project_includes_cohere_cloud_check(org_ws: Path) -> None:
    org_id = "byok-cohere-project-org"
    manifest = {
        "project_id": "lib-a",
        "embedding": {"provider": "cohere_cloud", "model": "cohere/embed-v4.0"},
        "retrieval": {"rerank": {"provider": "cohere_cloud", "model": "cohere/rerank-v3.5"}},
        "chunking": {"prose": {"chunk_tokens": 512, "overlap_tokens": 64}},
    }
    token = set_active_org_id(org_id)
    try:
        issues = validate_project(manifest)
        assert any(i.code == "COHERE_API_KEY_MISSING" for i in issues)
    finally:
        reset_active_org_id(token)
