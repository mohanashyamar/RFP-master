"""UI schema defaults align with runtime_config sync defaults."""

from __future__ import annotations

from local_rag.settings_schema import BUILTIN_DEFAULTS


def test_ingest_chunk_overlap_matches_runtime_default() -> None:
    assert BUILTIN_DEFAULTS["INGEST_CHUNK_OVERLAP_TOKENS"] == "128"


def test_mcp_require_local_inference_matches_runtime_default() -> None:
    assert BUILTIN_DEFAULTS["MCP_REQUIRE_LOCAL_INFERENCE"] == "true"
