"""Compatibility engine unit tests."""

from __future__ import annotations

import pytest

from local_rag.compatibility import resolve_user_status, validate_project
from local_rag.project.manifest import new_project_manifest
from local_rag.project.model_assignment import set_project_models


def test_set_project_models_assigns_bge_m3() -> None:
    manifest = new_project_manifest("test-kb")
    set_project_models(
        manifest,
        embedding_model="BAAI/bge-m3",
        reranker_model="BAAI/bge-reranker-v2-m3",
        chunk_tokens=1024,
        overlap_tokens=128,
    )
    assert manifest.embedding["model"] == "BAAI/bge-m3"
    assert manifest.retrieval["rerank"]["model"] == "BAAI/bge-reranker-v2-m3"
    assert manifest.chunking["prose"]["chunk_tokens"] == 1024


def test_jina_cloud_models_set_cloud_providers() -> None:
    manifest = new_project_manifest("cloud-kb")
    set_project_models(
        manifest,
        embedding_model="jinaai/jina-embeddings-v5-text-small",
        reranker_model="jinaai/jina-reranker-v3",
    )
    assert manifest.embedding["provider"] == "jina_cloud"
    assert manifest.retrieval["rerank"]["provider"] == "jina_cloud"


def test_cohere_cloud_models_set_cloud_providers() -> None:
    manifest = new_project_manifest("cohere-kb")
    set_project_models(
        manifest,
        embedding_model="cohere/embed-v4.0",
        reranker_model="cohere/rerank-v3.5",
    )
    assert manifest.embedding["provider"] == "cohere_cloud"
    assert manifest.retrieval["rerank"]["provider"] == "cohere_cloud"


def test_local_models_stay_model_server() -> None:
    manifest = new_project_manifest("local-kb")
    set_project_models(
        manifest,
        embedding_model="BAAI/bge-m3",
        reranker_model="BAAI/bge-reranker-v2-m3",
    )
    assert manifest.embedding["provider"] == "model_server"
    assert manifest.retrieval["rerank"]["provider"] == "model_server"


def test_dimension_mismatch_blocks() -> None:
    manifest = new_project_manifest("test-kb").to_dict()
    manifest["index_fingerprint"] = {
        "embedding_model": "BAAI/bge-small-en-v1.5",
        "embedding_provider": "local",
        "dimensions": 384,
        "embedding_family": "bge",
        "chunk_tokens": 512,
        "overlap_tokens": 64,
        "ingested_at": "2026-01-01T00:00:00Z",
    }
    manifest["embedding"]["model"] = "BAAI/bge-base-en-v1.5"
    issues = validate_project(manifest)
    codes = {i.code for i in issues}
    assert "DIMENSION_MISMATCH" in codes
    assert resolve_user_status(issues) == "rebuild_required"


def test_chunk_too_large_blocks() -> None:
    manifest = new_project_manifest("chunk-test").to_dict()
    manifest["chunking"]["prose"]["chunk_tokens"] = 9999
    issues = validate_project(manifest)
    assert any(i.code == "CHUNK_TOO_LARGE" for i in issues)


def test_valid_fresh_project_ready() -> None:
    manifest = new_project_manifest("fresh-kb").to_dict()
    issues = validate_project(manifest)
    assert resolve_user_status(issues) == "ready"
