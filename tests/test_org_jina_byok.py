"""Org-scoped Jina Cloud BYOK: catalog, secrets, compiler, validator, API."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from local_rag.compatibility.validator import validate_jina_cloud_credentials, validate_project
from local_rag.design.compiler_blocks import model_block_to_slice, resolve_inference_provider
from local_rag.design.models_catalog import list_offline_models
from local_rag.org.context import reset_active_org_id, set_active_org_id
from local_rag.org.env_secrets import (
    JINA_API_KEY_ENV,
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


def test_cloud_models_list_as_cloud_byok() -> None:
    models = list_offline_models(role="embedding")
    jina = next(m for m in models if m["id"] == "jinaai/jina-embeddings-v5-text-small")
    assert jina["status"] == "cloud_byok"
    assert jina["installed"] is True
    assert jina["ready"] is True
    assert jina["requires_credential"] is True
    assert jina["provider"] == "jina_cloud"


def test_org_env_secrets_write_read_mask(org_ws: Path) -> None:
    write_org_secret("byok-test-org", JINA_API_KEY_ENV, "jina_test_key")
    assert read_org_secret("byok-test-org", JINA_API_KEY_ENV) == "jina_test_key"
    masked = mask_org_inference_secrets("byok-test-org")
    assert masked["jina_api_key_configured"] is True
    assert "jina_test_key" not in str(masked)


def test_resolve_inference_provider_jina_cloud() -> None:
    assert resolve_inference_provider("jinaai/jina-embeddings-v5-text-small") == "jina_cloud"
    assert resolve_inference_provider("BAAI/bge-m3") == "model_server"


def test_compiler_emits_jina_cloud_providers() -> None:
    slice_data = model_block_to_slice(
        {"model_id": "jinaai/jina-embeddings-v5-text-small", "source": "offline_catalog"},
        {"model_id": "jinaai/jina-reranker-v3", "source": "offline_catalog"},
        None,
        None,
    )
    assert slice_data["embedding"]["provider"] == "jina_cloud"
    assert slice_data["embedding"]["model"] == "jinaai/jina-embeddings-v5-text-small"
    assert slice_data["retrieval"]["rerank"]["provider"] == "jina_cloud"
    assert slice_data["retrieval"]["rerank"]["model"] == "jinaai/jina-reranker-v3"


def test_validator_blocks_missing_org_jina_key(org_ws: Path) -> None:
    org_id = "byok-validator-org"
    manifest = {
        "project_id": "lib-a",
        "embedding": {"provider": "jina_cloud", "model": "jinaai/jina-embeddings-v5-text-small"},
        "retrieval": {"rerank": {"provider": "jina_cloud", "model": "jinaai/jina-reranker-v3"}},
        "chunking": {"prose": {"chunk_tokens": 512, "overlap_tokens": 64}},
    }
    token = set_active_org_id(org_id)
    try:
        issues = validate_jina_cloud_credentials(manifest)
        assert any(i.code == "JINA_API_KEY_MISSING" for i in issues)
        with patch("local_rag.db.model_catalog_org.org_has_cloud_credential", return_value=True):
            issues = validate_jina_cloud_credentials(manifest)
            assert not issues
    finally:
        reset_active_org_id(token)


def test_resolver_does_not_merge_org_sidecar_keys(org_ws: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    org_id = "byok-resolver-org"
    write_org_secret(org_id, JINA_API_KEY_ENV, "org-secret-key")
    token = set_active_org_id(org_id)
    monkeypatch.delenv(JINA_API_KEY_ENV, raising=False)
    try:
        values = build_effective_values()
        assert values.get(JINA_API_KEY_ENV) != "org-secret-key"
    finally:
        reset_active_org_id(token)


def test_inference_secrets_api_deprecated(org_ws: Path) -> None:
    from api.routes.builder import _require_path_org_admin, router

    org_id = "byok-api-org"
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[_require_path_org_admin] = lambda: org_id
    client = TestClient(app)
    put = client.put(
        f"/api/builder/orgs/{org_id}/inference-secrets",
        json={"jina_api_key": "jina_api_roundtrip"},
    )
    assert put.status_code == 410
    get = client.get(f"/api/builder/orgs/{org_id}/inference-secrets")
    assert get.status_code == 410


def test_validate_project_includes_jina_cloud_check(org_ws: Path) -> None:
    org_id = "byok-project-org"
    manifest = {
        "project_id": "lib-a",
        "embedding": {"provider": "jina_cloud", "model": "jinaai/jina-embeddings-v5-text-small"},
        "retrieval": {"rerank": {"provider": "jina_cloud", "model": "jinaai/jina-reranker-v3"}},
        "chunking": {"prose": {"chunk_tokens": 512, "overlap_tokens": 64}},
    }
    token = set_active_org_id(org_id)
    try:
        with patch("local_rag.org.storage.require_project_org_id", return_value=org_id):
            issues = validate_project(manifest)
        assert any(i.code == "JINA_API_KEY_MISSING" for i in issues)
    finally:
        reset_active_org_id(token)
