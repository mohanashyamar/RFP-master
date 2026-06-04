"""F6 kernel slice: credentials delete, workspace cache, MCP venv, fingerprint, health, copy_with."""

from __future__ import annotations

import base64
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from local_rag.core.rag_config import IngestConfig, ModelConfig, RetrievalConfig, StorageConfig
from local_rag.compatibility.fingerprint import (
    IndexFingerprint,
    build_fingerprint_from_manifest,
    compare_fingerprints,
)
from local_rag.core.context import RAGContext
from local_rag.core.rag_config import RAGConfig
from local_rag.design import credentials as cred_mod
from local_rag.health import probe_health
from local_rag.project.manifest import ProjectManifest
from local_rag.project.mcp_snippet import build_mcp_snippet
from local_rag.workspace import loader as ws_loader

from tests.fixture_secrets import upsert_test_credential_fields

@pytest.fixture
def cred_store_path(tmp_path, monkeypatch):
    ws = tmp_path / "projects" / "_workspace"
    ws.mkdir(parents=True)
    monkeypatch.setattr("local_rag.workspace.loader.workspace_root", lambda: ws)
    monkeypatch.setattr(cred_mod, "workspace_root", lambda: ws)
    return ws / "credentials.json"


def _test_key_b64() -> str:
    return base64.b64encode(b"x" * 32).decode("ascii")


def test_delete_credential_removes_entry(cred_store_path) -> None:
    import os

    with patch.dict(os.environ, {"SMARTD_DB_ENCRYPTION_KEY": _test_key_b64()}):
        from local_rag.config import reload_runtime_config
        from local_rag.db_crypto import reset_key_cache_for_tests

        reload_runtime_config()
        reset_key_cache_for_tests()
        created = cred_mod.upsert_credential(
            **upsert_test_credential_fields(
                label="OpenAI",
                provider="openai",
                key_label="delete",
            ),
        )
    assert cred_mod.delete_credential(created["id"]) is True
    assert cred_mod.list_credentials() == []
    assert cred_mod.delete_credential(created["id"]) is False


def test_workspace_loader_uses_mtime_cache(tmp_path, monkeypatch) -> None:
    import yaml

    ws_dir = tmp_path / "projects" / "_workspace"
    ws_dir.mkdir(parents=True)
    ws_path = ws_dir / "workspace.yaml"
    ws_path.write_text(
        "schema_version: 2\norganization:\n  display_name: Test\nstructure:\n  nodes:\n"
        "    - id: org-root\n      type: organization\n      display_name: Org\n      children: []\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("PROJECT_ROOT", str(tmp_path))
    from local_rag.config import reload_runtime_config

    reload_runtime_config()
    ws_loader.clear_workspace_cache()
    parse_count = 0
    original_safe_load = yaml.safe_load

    def counting_safe_load(stream, *args, **kwargs):
        nonlocal parse_count
        parse_count += 1
        return original_safe_load(stream, *args, **kwargs)

    monkeypatch.setattr(yaml, "safe_load", counting_safe_load)
    first = ws_loader.load_workspace(create_if_missing=False)
    second = ws_loader.load_workspace(create_if_missing=False)
    assert first is second
    assert parse_count == 1
    ws_loader.save_workspace(first)
    third = ws_loader.load_workspace(create_if_missing=False)
    assert third is first
    assert parse_count == 1


def test_mcp_snippet_uses_http_gateway(tmp_path, monkeypatch) -> None:
    projects = tmp_path / "projects"
    projects.mkdir()
    ws = projects / "_workspace"
    ws.mkdir()
    monkeypatch.setattr("local_rag.config.PROJECT_ROOT", tmp_path)
    monkeypatch.setattr("local_rag.project.loader.projects_root", lambda: projects)
    monkeypatch.setattr("local_rag.workspace.loader.workspace_root", lambda: ws)
    from local_rag.workspace.loader import clear_workspace_cache, workspace_path
    from local_rag.workspace.operations import add_node
    from local_rag.workspace.org import create_organization
    from local_rag.workspace.schema import NODE_COLLECTION
    from local_rag.project.loader import save_manifest

    if workspace_path().is_file():
        workspace_path().unlink()
    clear_workspace_cache()
    save_manifest(ProjectManifest(project_id="demo-app", display_name="Demo"))
    _, _, root = create_organization(display_name="Acme", org_id="acme")
    add_node(
        node_type=NODE_COLLECTION,
        display_name="Demo",
        parent_id=root.id,
        project_id="demo-app",
    )
    snippet = build_mcp_snippet(ProjectManifest(project_id="demo-app", display_name="Demo"))
    server_key = snippet["mcp_server_key"]
    server = snippet["mcpServers"][server_key]
    assert server["url"].endswith("/mcp")
    assert server["headers"]["X-Org-Id"] == "acme"
    assert snippet["org_id"] == "acme"


def test_unknown_embedding_dims_block_compare(monkeypatch) -> None:
    monkeypatch.setattr(
        "local_rag.compatibility.fingerprint.probe_model",
        lambda _model: MagicMock(dimensions=None, embedding_family="unknown"),
    )
    manifest = {"embedding": {"model": "unknown/model"}}
    current = build_fingerprint_from_manifest(manifest)
    assert current.dimensions == -1
    stored = IndexFingerprint(
        embedding_model="unknown/model",
        embedding_provider="local",
        dimensions=384,
        embedding_family="unknown",
        chunk_tokens=512,
        overlap_tokens=50,
    )
    issues = compare_fingerprints(stored, current)
    assert any(i.code == "REINGEST_REQUIRED" for i in issues)


def _minimal_rag_config() -> RAGConfig:
    root = Path(".")
    return RAGConfig(
        retrieval=RetrievalConfig(),
        ingest=IngestConfig(),
        models=ModelConfig(),
        storage=StorageConfig(
            project_root=root,
            log_dir=root / "logs",
            vector_db_path=root / "vector_db",
            knowledge_base_path=root / "data",
        ),
    )


def test_rag_context_copy_with() -> None:
    cfg = _minimal_rag_config()
    reranker = MagicMock()
    llm = MagicMock()
    index = MagicMock()
    ctx = RAGContext(config=cfg, index_backend=index, reranker=reranker, llm=llm)
    new_reranker = MagicMock()
    copied = ctx.copy_with(reranker=new_reranker)
    assert copied.reranker is new_reranker
    assert copied.config is cfg
    assert ctx.reranker is reranker


def test_probe_health_with_context() -> None:
    ctx = MagicMock()
    ctx.config.models.embedding_model = "e"
    ctx.config.models.reranker_model = "r"
    ctx.config.models.llm_provider = "openai"
    ctx.config.models.llm_model = "gpt-4"
    ctx.index_backend.is_ready.return_value = True
    ctx.reranker.is_ready.return_value = True
    ctx.manifest = {}
    with patch("local_rag.generation.config.generation_from_manifest") as gen_from:
        gen_from.return_value = MagicMock(enabled=False)
        with patch("local_rag.models.routing.resolve_embedding_server_url", return_value="http://model-server:8002"), \
             patch("local_rag.models.routing.resolve_reranker_server_url", return_value="http://model-server:8002"):
            health = probe_health(ctx)
    assert health.started is True
    assert health.vector_store is True
    assert health.reranker is True
    assert health.llm is True


def test_generation_pipeline_logs_validation_warnings() -> None:
    from local_rag.generation.pipeline import GenerationPipeline

    manifest = {
        "generation": {
            "enabled": True,
            "template_id": "missing-template",
        }
    }
    with patch("local_rag.generation.pipeline.validate_generation_config", return_value=["warn-a"]):
        with patch("local_rag.generation.pipeline.generation_from_manifest") as gen_from:
            gen_from.return_value = MagicMock(enabled=True, template_id="missing-template")
            with patch("local_rag.logger.log") as mock_log:
                GenerationPipeline(manifest=manifest)
                mock_log.warning.assert_called()
