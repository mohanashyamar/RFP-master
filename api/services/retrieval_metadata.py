"""Shared retrieval metadata payload for HTTP responses."""

from __future__ import annotations

from local_rag.retrieval import RetrievalMetadata


def retrieval_metadata_payload(meta: RetrievalMetadata) -> dict[str, object]:
    return {
        "bm25_stale": meta.bm25_stale,
        "skipped_large_corpus": meta.skipped_large_corpus,
        "used_rescue": meta.used_rescue,
        "confidence_threshold": meta.confidence_threshold,
        "confidence_margin": meta.confidence_margin,
        "acl_filtered_count": meta.acl_filtered_count,
        "query_route": meta.query_route,
        "multi_hop_subqueries": meta.multi_hop_subqueries,
        "query_routing_mode": meta.query_routing_mode,
        "multi_hop_mode": meta.multi_hop_mode,
        "usage": {
            "embed_tokens": meta.embed_tokens,
            "rerank_tokens": meta.rerank_tokens,
            "llm_input_tokens": meta.llm_input_tokens,
            "llm_output_tokens": meta.llm_output_tokens,
            "total_tokens": (
                meta.embed_tokens
                + meta.rerank_tokens
                + meta.llm_input_tokens
                + meta.llm_output_tokens
            ),
        },
    }
