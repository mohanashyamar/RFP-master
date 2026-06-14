"""Pipeline field schema for builder inspector."""

from __future__ import annotations

from local_rag.design.compiler_blocks import retrieval_settings
from local_rag.design.pipeline_field_schema import fields_for_block, list_pipeline_field_schema
from local_rag.project.loader_retrieval_env import retrieval_env_updates


def test_list_pipeline_field_schema_includes_core_blocks() -> None:
    schema = list_pipeline_field_schema()
    blocks = schema["blocks"]
    assert "ingest" in blocks
    assert "chunk" in blocks
    assert "retrieve" in blocks
    assert "connect" in blocks
    assert "generator" in blocks


def test_connect_schema_has_mcp_toggle() -> None:
    fields = fields_for_block("connect")
    keys = {field["key"] for field in fields}
    assert "mcp" in keys


def test_generator_schema_has_context_profile() -> None:
    fields = fields_for_block("generator")
    profile = next(field for field in fields if field["key"] == "context_profile")
    assert profile.get("help")


def test_retrieve_schema_has_mode_and_variant_mode() -> None:
    fields = fields_for_block("retrieve")
    keys = {field["key"] for field in fields}
    assert "mode" in keys
    assert "variant_mode" in keys
    assert "multi_hop_mode" in keys


def test_chunk_schema_marks_strategy_advanced() -> None:
    fields = fields_for_block("chunk")
    strategy = next(field for field in fields if field["key"] == "chunker_strategy")
    assert strategy.get("advanced") is True


def test_retrieve_schema_has_advanced_tuning_fields() -> None:
    fields = fields_for_block("retrieve")
    keys = {field["key"] for field in fields}
    assert "vector_fetch_per_query" in keys
    assert "rrf_k" in keys
    assert "rerank_instruction" in keys


def test_generator_schema_has_temperature_and_max_tokens() -> None:
    fields = fields_for_block("generator")
    keys = {field["key"] for field in fields}
    assert "temperature" in keys
    assert "max_output_tokens" in keys


def test_retrieval_settings_maps_tuning_fields_to_manifest() -> None:
    block = {
        "vector_fetch_per_query": 15,
        "rrf_k": 80,
        "rerank_instruction": "Find the best answer.",
        "rescue_topn_multiplier": 3,
    }
    manifest_retrieval = retrieval_settings(block, rerank_id="test-rerank")
    assert manifest_retrieval["vector_fetch_per_query"] == 15
    assert manifest_retrieval["rrf_k"] == 80
    assert manifest_retrieval["rerank_instruction"] == "Find the best answer."
    assert manifest_retrieval["rescue_topn_multiplier"] == 3


def test_retrieval_env_updates_maps_tuning_to_env_keys() -> None:
    updates = retrieval_env_updates(
        {
            "vector_fetch_per_query": 12,
            "rrf_k": 70,
            "rerank_instruction": "Custom rerank",
            "rescue_topn_multiplier": 4,
        },
    )
    assert updates["VECTOR_FETCH_PER_QUERY"] == "12"
    assert updates["RRF_K"] == "70"
    assert updates["RERANK_INSTRUCTION"] == "Custom rerank"
    assert updates["RETRIEVAL_RESCUE_TOPN_MULTIPLIER"] == "4"
