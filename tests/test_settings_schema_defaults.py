"""UI schema defaults align with runtime_config sync defaults."""

from __future__ import annotations

from local_rag.db.model_catalog_defaults import (
    default_chunk_tokens_for_embedding,
    default_embedding_repo_id,
    default_overlap_tokens_for_embedding,
)
from local_rag.settings_schema import BUILTIN_DEFAULTS


def test_ingest_chunk_overlap_matches_runtime_default() -> None:
    embed = (default_embedding_repo_id() or "").strip()
    chunk_tokens = default_chunk_tokens_for_embedding(embed)
    expected = default_overlap_tokens_for_embedding(embed, chunk_tokens)
    assert BUILTIN_DEFAULTS["INGEST_CHUNK_OVERLAP_TOKENS"] == str(expected)


def test_mcp_require_local_inference_matches_runtime_default() -> None:
    assert BUILTIN_DEFAULTS["MCP_REQUIRE_LOCAL_INFERENCE"] == "true"
