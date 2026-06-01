"""Compatibility engine unit tests."""

from __future__ import annotations

import pytest

from local_rag.compatibility import (
    apply_stack_to_manifest_slice,
    resolve_user_status,
    validate_project,
)
from local_rag.project.manifest import new_project_manifest


def test_multilingual_stack_expands_to_bge_m3() -> None:
    slice_data = apply_stack_to_manifest_slice("multilingual")
    assert slice_data["embedding"]["model"] == "BAAI/bge-m3"
    assert slice_data["retrieval"]["rerank"]["model"] == "BAAI/bge-reranker-v2-m3"
    assert slice_data["chunking"]["prose"]["chunk_tokens"] == 1024


def test_jina_stack_differs_from_multilingual() -> None:
    multilingual = apply_stack_to_manifest_slice("multilingual")
    jina = apply_stack_to_manifest_slice("jina")
    assert multilingual["embedding"]["model"] != jina["embedding"]["model"]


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
