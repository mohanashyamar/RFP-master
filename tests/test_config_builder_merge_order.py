"""RAGConfig reflects manifest over defaults when merged."""

from __future__ import annotations

from local_rag.core.config_builder import from_snapshot, from_values
from local_rag.config import PROJECT_ROOT
from local_rag.project.manifest import new_project_manifest
from local_rag.runtime_config.snapshot import RuntimeSnapshot


def test_from_values_collection_name() -> None:
    cfg = from_values({"COLLECTION_NAME": "custom_coll"}, PROJECT_ROOT)
    assert cfg.storage.collection_name == "custom_coll"


def test_from_manifest_overrides_collection(tmp_path, monkeypatch) -> None:
    projects = tmp_path / "projects"
    projects.mkdir()
    manifest = new_project_manifest("x", display_name="X")
    from local_rag.project.loader import save_manifest
    from tests.workspace_link import link_project_to_org

    save_manifest(manifest)
    link_project_to_org(monkeypatch, projects, "x")
    manifest.index["collection"] = "manifest_coll"
    snap = RuntimeSnapshot.from_manifest(manifest)
    cfg = from_snapshot(snap)
    assert cfg.storage.collection_name == "manifest_coll"


def test_sync_config_module_matches_ragconfig_retrieval_fields() -> None:
    """D1: merged strings produce the same typed values on config module and RAGConfig."""
    from local_rag import config
    from local_rag.runtime_config.sync import sync_config_module

    values = {
        "COLLECTION_NAME": "sync_coll",
        "RETRIEVAL_CONFIDENCE_THRESHOLD": "0.61",
        "VECTOR_FETCH_PER_QUERY": "15",
        "INGEST_CHUNK_SIZE_TOKENS": "400",
    }
    sync_config_module(config, values)
    cfg = from_values(values, PROJECT_ROOT)
    assert config.COLLECTION_NAME == cfg.storage.collection_name == "sync_coll"
    assert config.RETRIEVAL_CONFIDENCE_THRESHOLD == cfg.retrieval.confidence_threshold
    assert config.VECTOR_FETCH_PER_QUERY == cfg.retrieval.vector_fetch_per_query
    assert config.INGEST_CHUNK_SIZE_TOKENS == cfg.ingest.chunk_size_tokens
