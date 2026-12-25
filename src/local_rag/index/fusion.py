"""Hybrid merge helpers (weighted RRF)."""

from __future__ import annotations

import hashlib

from local_rag.index.types import SearchResult


def result_fusion_key(hit: SearchResult) -> str:
    if hit.section_id:
        return f"section:{hit.section_id}"
    if hit.chunk_id:
        return hit.chunk_id
    return hashlib.sha256(hit.document.encode("utf-8")).hexdigest()


def merge_rrf_candidate(existing: SearchResult | None, incoming: SearchResult) -> SearchResult:
    if existing is None:
        return incoming
    if incoming.chunk_id and not existing.chunk_id:
        existing.chunk_id = incoming.chunk_id
    if incoming.rerank_text and not existing.rerank_text:
        existing.rerank_text = incoming.rerank_text
    return existing


def align_sparse_chunk_ids_from_dense(
    dense_hits: list[SearchResult],
    sparse_hits: list[SearchResult],
) -> None:
    id_by_doc = {h.document: h.chunk_id for h in dense_hits if h.chunk_id}
    id_by_section = {
        h.section_id: h.chunk_id for h in dense_hits if h.section_id and h.chunk_id
    }
    for h in sparse_hits:
        if h.chunk_id:
            continue
        cid = id_by_doc.get(h.document)
        if not cid and h.section_id:
            cid = id_by_section.get(h.section_id)
        if cid:
            h.chunk_id = cid


def weighted_rrf_fusion_multi(
    ranked_lists: list[tuple[list[SearchResult], float]],
    *,
    k: int,
) -> list[SearchResult]:
    scores: dict[str, float] = {}
    items: dict[str, SearchResult] = {}
    for hits, weight in ranked_lists:
        if weight <= 0:
            continue
        for rank, hit in enumerate(hits, start=1):
            key = result_fusion_key(hit)
            scores[key] = scores.get(key, 0.0) + weight * (1.0 / (k + rank))
            items[key] = merge_rrf_candidate(items.get(key), hit)
    ranked_keys = sorted(scores.keys(), key=lambda x: scores[x], reverse=True)
    final_results: list[SearchResult] = []
    for key in ranked_keys:
        res = items[key]
        res.vector_score = round(scores[key], 4)
        final_results.append(res)
    return final_results


def weighted_reciprocal_rank_fusion(
    dense_hits: list[SearchResult],
    sparse_hits: list[SearchResult],
    *,
    k: int,
    weight_dense: float,
    weight_sparse: float,
) -> list[SearchResult]:
    return weighted_rrf_fusion_multi(
        [(dense_hits, weight_dense), (sparse_hits, weight_sparse)],
        k=k,
    )
