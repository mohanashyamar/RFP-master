"""UI field schema for library pipeline blocks (builder canvas inspector)."""

from __future__ import annotations

from typing import Any

_PIPELINE_FIELD_GROUPS: dict[str, list[dict[str, Any]]] = {
    "ingest": [
        {
            "key": "sources",
            "label": "Ingest sources",
            "type": "text",
            "default": "upload,folder",
            "help": "Comma-separated source ids (upload, folder, s3).",
        },
        {
            "key": "enrich",
            "label": "Enrich with AI labels",
            "type": "checkbox",
            "default": False,
        },
        {
            "key": "pdf_table_mode",
            "label": "PDF table mode",
            "type": "select",
            "advanced": True,
            "options": [
                {"value": "auto", "label": "Auto"},
                {"value": "markitdown_only", "label": "Markitdown only"},
            ],
            "default": "auto",
        },
    ],
    "chunk": [
        {
            "key": "chunk_tokens",
            "label": "Chunk tokens",
            "type": "integer",
            "min": 64,
            "max": 8192,
            "default": 512,
        },
        {
            "key": "overlap_tokens",
            "label": "Chunk overlap",
            "type": "integer",
            "min": 0,
            "max": 1024,
            "default": 64,
        },
        {
            "key": "pdf_table_mode",
            "label": "PDF table mode",
            "type": "select",
            "options": [
                {"value": "auto", "label": "Auto"},
                {"value": "markitdown_only", "label": "Markitdown only"},
            ],
            "default": "auto",
        },
        {
            "key": "anchor_column",
            "label": "Tabular anchor column",
            "type": "text",
            "default": "",
            "help": "e.g. Question ID (blank = first column)",
        },
        {
            "key": "chunker_strategy",
            "label": "Prose chunking strategy",
            "type": "select",
            "advanced": True,
            "options": [
                {"value": "auto", "label": "Auto"},
                {"value": "recursive", "label": "Token / recursive"},
                {"value": "semantic", "label": "Semantic"},
            ],
            "default": "auto",
            "help": "Semantic chunking splits on sentence boundaries using embeddings.",
        },
    ],
    "retrieve": [
        {
            "key": "mode",
            "label": "Retrieval mode",
            "type": "select",
            "options": [
                {"value": "hybrid", "label": "Hybrid (dense + BM25 + rerank)"},
                {"value": "vector", "label": "Vector only"},
                {"value": "bm25", "label": "BM25 only"},
            ],
            "default": "hybrid",
        },
        {
            "key": "top_k",
            "label": "Top K",
            "type": "integer",
            "min": 1,
            "max": 20,
            "default": 8,
        },
        {
            "key": "confidence_threshold",
            "label": "Confidence threshold",
            "type": "float",
            "min": 0,
            "max": 1,
            "step": 0.05,
            "default": 0.45,
        },
        {
            "key": "variant_mode",
            "label": "Query expansion",
            "type": "select",
            "options": [
                {"value": "minimal", "label": "Minimal (original query only)"},
                {"value": "smart", "label": "Smart (local expansion)"},
                {"value": "full", "label": "Full (templates + expansion)"},
                {"value": "hyde", "label": "HyDE (LLM hypothetical passage)"},
            ],
            "default": "smart",
        },
        {
            "key": "multi_hop_mode",
            "label": "Multi-hop retrieval",
            "type": "select",
            "advanced": True,
            "options": [
                {"value": "off", "label": "Off"},
                {"value": "auto", "label": "Auto"},
                {"value": "on", "label": "On"},
            ],
            "default": "auto",
            "help": "Decompose complex queries into sub-queries and merge results.",
        },
        {
            "key": "multi_hop_max_subqueries",
            "label": "Max sub-queries",
            "type": "integer",
            "advanced": True,
            "min": 1,
            "max": 8,
            "default": 3,
        },
        {
            "key": "query_routing_mode",
            "label": "Query routing",
            "type": "select",
            "advanced": True,
            "options": [
                {"value": "off", "label": "Off"},
                {"value": "auto", "label": "Auto"},
                {"value": "on", "label": "On"},
            ],
            "default": "auto",
            "help": "Route queries to retrieval profiles based on query shape.",
        },
        {
            "key": "retrieval_providers",
            "label": "Retrieval providers",
            "type": "text",
            "advanced": True,
            "array": True,
            "default": "",
            "help": "Comma-separated provider ids (e.g. chroma-dense,bm25-sparse,elastic-sparse).",
        },
        {
            "key": "vector_fetch_per_query",
            "label": "Vector fetch per query",
            "type": "integer",
            "advanced": True,
            "min": 1,
            "max": 200,
            "default": 10,
        },
        {
            "key": "rerank_pool_multiplier",
            "label": "Rerank pool multiplier",
            "type": "integer",
            "advanced": True,
            "min": 1,
            "max": 20,
            "default": 4,
        },
        {
            "key": "rrf_k",
            "label": "RRF K constant",
            "type": "integer",
            "advanced": True,
            "min": 1,
            "max": 500,
            "default": 60,
        },
        {
            "key": "rrf_weight_dense",
            "label": "RRF dense weight",
            "type": "float",
            "advanced": True,
            "min": 0,
            "max": 10,
            "step": 0.1,
            "default": 1.0,
        },
        {
            "key": "rrf_weight_sparse",
            "label": "RRF sparse weight",
            "type": "float",
            "advanced": True,
            "min": 0,
            "max": 10,
            "step": 0.1,
            "default": 1.0,
        },
        {
            "key": "rerank_instruction",
            "label": "Rerank instruction",
            "type": "text",
            "advanced": True,
            "default": "Retrieve the most relevant passage for the given question.",
        },
        {
            "key": "rescue_topn_multiplier",
            "label": "Rescue top-N multiplier",
            "type": "integer",
            "advanced": True,
            "min": 1,
            "max": 10,
            "default": 2,
        },
    ],
    "connect": [
        {
            "key": "mcp",
            "label": "Enable MCP connection",
            "type": "checkbox",
            "default": True,
            "help": "When enabled, assistants can connect to this library via MCP.",
        },
    ],
    "generator": [
        {
            "key": "context_profile",
            "label": "Context profile",
            "type": "select",
            "options": [
                {"value": "default", "label": "Generic (default)"},
                {"value": "proposals", "label": "Proposals / questionnaires (example)"},
            ],
            "default": "default",
            "help": (
                "Shapes how retrieved chunks are grouped and labeled in the generator prompt. "
                "Use proposals for RFP/Q&A-style documents with question anchors."
            ),
        },
        {
            "key": "temperature",
            "label": "Temperature",
            "type": "float",
            "min": 0,
            "max": 2,
            "step": 0.05,
            "default": 0.2,
        },
        {
            "key": "max_output_tokens",
            "label": "Max output tokens",
            "type": "integer",
            "min": 100,
            "max": 32000,
            "default": 4096,
        },
    ],
}


def list_pipeline_field_schema() -> dict[str, Any]:
    """Return grouped field definitions for pipeline block inspectors."""
    return {
        "blocks": {
            block_id: {"fields": list(fields)}
            for block_id, fields in _PIPELINE_FIELD_GROUPS.items()
        },
    }


def fields_for_block(block_id: str) -> list[dict[str, Any]]:
    return list(_PIPELINE_FIELD_GROUPS.get(block_id, []))
