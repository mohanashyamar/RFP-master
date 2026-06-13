"""Jina Cloud reranker API provider."""

from __future__ import annotations

from copy import deepcopy

import httpx

from local_rag.index.types import SearchResult
from local_rag.logger import log
from local_rag.providers.inference_backend import JINA_RERANK_URL, jina_api_key, jina_cloud_model_id
from local_rag.providers.reranker.http_cross_encoder import (
    _hits_from_scored,
    _passage_for_rerank,
    _rows_to_scored,
)

def _parse_jina_rerank_row(row: object) -> tuple[int, float] | None:
    if isinstance(row, dict):
        index = int(row.get("index", 0))
        score = row.get("relevance_score", row.get("score", 0.0))
        return index, float(score)
    if isinstance(row, (list, tuple)) and len(row) >= 2:
        return int(row[0]), float(row[1])
    return None


def _jina_rows_to_scored(rows: list[object]) -> list[tuple[int, float]]:
    scored: list[tuple[int, float]] = []
    for row in rows:
        parsed = _parse_jina_rerank_row(row)
        if parsed is not None:
            scored.append(parsed)
    return scored


class JinaCloudReranker:
    """Score query-document pairs via Jina Cloud rerank API."""

    def __init__(self, model_id: str) -> None:
        self._catalog_model_id = model_id
        self._api_model_id = jina_cloud_model_id(model_id)

    def rerank(
        self,
        query: str,
        candidates: list[SearchResult],
        top_n: int,
        *,
        instruction: str = "",
        rerank_query: str | None = None,
    ) -> list[SearchResult]:
        if not candidates:
            return []
        scored_query = (rerank_query or query).strip() or query
        _ = instruction
        documents = [_passage_for_rerank(hit) for hit in candidates]
        payload = {
            "model": self._api_model_id,
            "query": scored_query,
            "documents": documents,
            "top_n": max(1, top_n),
            "return_documents": False,
        }
        try:
            with httpx.Client(timeout=120.0) as client:
                response = client.post(JINA_RERANK_URL, json=payload, headers=self._headers())
                response.raise_for_status()
                data = response.json()
        except Exception as exc:
            log.warning("[reranker] Jina rerank failed — returning unranked: %s", exc)
            return candidates[: max(1, top_n)]
        self._record_usage(data, scored_query, documents)
        rows = data.get("results") if isinstance(data, dict) else data
        if not isinstance(rows, list) or not rows:
            return candidates[: max(1, top_n)]
        scored = _jina_rows_to_scored(rows)
        if not scored:
            scored = _rows_to_scored(rows)
        if not scored:
            return candidates[: max(1, top_n)]
        out = _hits_from_scored(candidates, scored, top_n)
        if not out:
            return candidates[: max(1, top_n)]
        return out

    def preload(self) -> bool:
        return jina_api_key(catalog_model_id=self._catalog_model_id) != ""

    def is_ready(self) -> bool:
        return jina_api_key(catalog_model_id=self._catalog_model_id) != ""

    def _headers(self) -> dict[str, str]:
        key = jina_api_key(catalog_model_id=self._catalog_model_id)
        if not key:
            raise RuntimeError(
                f"Jina Cloud API key is not connected for model '{self._catalog_model_id}'. "
                "Connect the model under Platform → Organization defaults → Cloud inference models."
            )
        return {
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    def _record_usage(self, data: object, query: str, documents: list[str]) -> None:
        from local_rag.telemetry.usage import get_usage_accumulator

        accumulator = get_usage_accumulator(create=True)
        if accumulator is None or not isinstance(data, dict):
            return
        usage = data.get("usage")
        reported = usage.get("total_tokens") if isinstance(usage, dict) else None
        accumulator.record_rerank(query=query, documents=documents, reported_tokens=reported)
