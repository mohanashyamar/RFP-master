"""Elasticsearch sparse retrieval provider (Gap 3 Phase 2 option B)."""

from __future__ import annotations

import os

from local_rag.index.types import SearchResult
from local_rag.logger import log


def _translate_where(filters: dict | None) -> list[dict]:
    if not filters:
        return []
    if not isinstance(filters, dict):
        return []
    out: list[dict] = []
    for key, value in filters.items():
        if isinstance(value, dict):
            if "$eq" in value:
                out.append({"term": {key: value["$eq"]}})
            elif "$in" in value:
                out.append({"terms": {key: list(value["$in"])}})
        else:
            out.append({"term": {key: value}})
    return out


class ElasticSparseProvider:
    name = "elastic-sparse"
    _warned_missing_url = False

    def __init__(self) -> None:
        self._index = os.getenv("ELASTICSEARCH_INDEX", "smartd_kb").strip()

    def is_ready(self) -> bool:
        ready = bool(os.getenv("ELASTICSEARCH_URL", "").strip())
        if not ready and not ElasticSparseProvider._warned_missing_url:
            log.warning("[retrieval] Elasticsearch provider skipped — ELASTICSEARCH_URL not set")
            ElasticSparseProvider._warned_missing_url = True
        return ready

    def reload(self) -> None:
        return None

    def search(self, query: str, top_k: int, filters: dict | None = None) -> list[SearchResult]:
        url = os.getenv("ELASTICSEARCH_URL", "").strip()
        if not url:
            return []
        import httpx

        body = {
            "query": {
                "bool": {
                    "must": [{"match": {"text": query}}],
                    "filter": _translate_where(filters),
                }
            }
        }
        endpoint = f"{url.rstrip('/')}/{self._index}/_search"
        with httpx.Client(timeout=30.0) as client:
            response = client.post(endpoint, json=body, params={"size": top_k})
            response.raise_for_status()
            payload = response.json()
        hits = payload.get("hits", {}).get("hits", [])
        results: list[SearchResult] = []
        from local_rag.index.parent_child import search_result_from_stored_hit

        for rank, hit in enumerate(hits):
            source = hit.get("_source", {})
            meta = dict(source.get("metadata") or {})
            doc = str(source.get("text", ""))
            chunk_id = str(source.get("chunk_id", hit.get("_id", "")))
            results.append(search_result_from_stored_hit(
                doc,
                meta,
                chunk_id=chunk_id,
                vector_score=float(hit.get("_score", 0.0)),
            ))
        return results
