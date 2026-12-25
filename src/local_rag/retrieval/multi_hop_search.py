"""Multi-hop search pass helpers for retrieval orchestration."""

from __future__ import annotations

import time
from typing import Any

from local_rag import vectorstore
from local_rag.retrieval.multi_hop import merge_hop_diagnostics, merge_search_results


def run_multi_hop_search(
    *,
    subqueries: list[str],
    query_variants: list[str] | None,
    max_results: int,
    where: dict | None,
    rrf_dense_weight: float | None,
    rrf_sparse_weight: float | None,
    query_variant_mode: str,
    raw_results: list[Any],
    retrieval_ms: float,
    diagnostics: Any = None,
) -> tuple[list[Any], Any, float]:
    hop_pools: list[list] = [raw_results]
    for subquery in subqueries:
        sub_expansion = vectorstore.expand_query_for_search(
            subquery,
            query_variants or None,
            mode=query_variant_mode,
        )
        hop_start = time.perf_counter()
        sub_raw, sub_diag = vectorstore.search_with_diagnostics(
            sub_expansion.search_variants,
            top_n=max_results,
            where=where,
            rrf_dense_weight=rrf_dense_weight,
            rrf_sparse_weight=rrf_sparse_weight,
        )
        retrieval_ms += (time.perf_counter() - hop_start) * 1000
        hop_pools.append(sub_raw)
        diagnostics = merge_hop_diagnostics(diagnostics, sub_diag)
    return merge_search_results(*hop_pools), diagnostics, retrieval_ms
