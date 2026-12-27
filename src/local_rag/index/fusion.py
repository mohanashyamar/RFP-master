"""Hybrid merge helpers (weighted RRF)."""

from __future__ import annotations

import hashlib
from dataclasses import replace

from local_rag.index.types import SearchResult


def result_fusion_key(hit: SearchResult) -> str:
    if hit.section_id:
        return f"section:{hit.section_id}"
    if hit.chunk_id:
        return hit.chunk_id
    return hashlib.sha256(hit.document.encode("utf-8")).hexdigest()


def merge_rrf_candidate(existing: SearchResult | None, incoming: SearchResult) -> SearchResult:
    if existing is None:
        return replace(incoming, bboxes=list(incoming.bboxes))
    merged = existing
    if incoming.chunk_id and not merged.chunk_id:
        merged.chunk_id = incoming.chunk_id
    if incoming.rerank_text and not merged.rerank_text:
        merged.rerank_text = incoming.rerank_text
    if incoming.bboxes and not merged.bboxes:
        merged.bboxes = list(incoming.bboxes)
    if incoming.section_heading and not merged.section_heading:
        merged.section_heading = incoming.section_heading
    if incoming.corpus_type and not merged.corpus_type:
        merged.corpus_type = incoming.corpus_type
    if incoming.project_id and not merged.project_id:
        merged.project_id = incoming.project_id
    if incoming.access_mode == "restricted" and merged.access_mode != "restricted":
        merged.access_mode = incoming.access_mode
        merged.access_read = incoming.access_read
    elif incoming.access_read and not merged.access_read:
        merged.access_read = incoming.access_read
    if incoming.pii_detected and not merged.pii_detected:
        merged.pii_detected = incoming.pii_detected
    return merged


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
        seen_in_list: set[str] = set()
        effective_rank = 0
        for hit in hits:
            key = result_fusion_key(hit)
            items[key] = merge_rrf_candidate(items.get(key), hit)
            if key in seen_in_list:
                continue
            seen_in_list.add(key)
            effective_rank += 1
            scores[key] = scores.get(key, 0.0) + weight * (1.0 / (k + effective_rank))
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
