"""HTTP cross-encoder reranker via model-server."""

from __future__ import annotations

import os
import threading
from copy import deepcopy

import httpx

from local_rag.index.types import SearchResult
from local_rag.logger import log
from local_rag.models.routing import model_server_auth_headers, resolve_model_endpoint, resolve_reranker_server_url

_PASSAGE_MAX_CHARS = 1800


def _passage_for_rerank(candidate: SearchResult) -> str:
    passage = (candidate.rerank_text or "").strip()
    if passage:
        return passage[:_PASSAGE_MAX_CHARS]
    doc = candidate.document or ""
    return doc if len(doc) <= _PASSAGE_MAX_CHARS else doc[:_PASSAGE_MAX_CHARS]


def _parse_rerank_row(row: object) -> tuple[int, float] | None:
    if isinstance(row, dict):
        return int(row.get("index", 0)), float(row.get("score", 0.0))
    if isinstance(row, (list, tuple)) and len(row) >= 2:
        return int(row[0]), float(row[1])
    return None


def _rows_to_scored(rows: list[object]) -> list[tuple[int, float]]:
    scored: list[tuple[int, float]] = []
    for row in rows:
        parsed = _parse_rerank_row(row)
        if parsed is not None:
            scored.append(parsed)
    return scored


def _hits_from_scored(
    candidates: list[SearchResult],
    scored: list[tuple[int, float]],
    top_n: int,
) -> list[SearchResult]:
    ordered = sorted(scored, key=lambda item: item[1], reverse=True)
    out: list[SearchResult] = []
    for index, score in ordered[: max(1, top_n)]:
        if index < 0 or index >= len(candidates):
            continue
        hit = deepcopy(candidates[index])
        hit.rerank_score = score
        hit.raw_rerank_logit = score
        out.append(hit)
    return out


class HttpCrossEncoderReranker:
    """Score query-document pairs via remote reranker service (model-server only)."""

    def __init__(self, model_id: str, *, model_path: str | None = None) -> None:
        self._model_id = model_id
        self._model_path = (model_path or "").strip() or model_id
        self._base_url = resolve_reranker_server_url(model_id)
        self._client_lock = threading.Lock()
        self._client: httpx.Client | None = None
        self._client_timeout: float | None = None

    def _get_client(self, timeout: float) -> httpx.Client:
        with self._client_lock:
            if self._client is None or self._client_timeout != timeout:
                if self._client is not None:
                    try:
                        self._client.close()
                    except Exception:
                        pass
                self._client = httpx.Client(timeout=timeout)
                self._client_timeout = timeout
            return self._client

    def close(self) -> None:
        with self._client_lock:
            if self._client is not None:
                try:
                    self._client.close()
                except Exception:
                    pass
                self._client = None
                self._client_timeout = None

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass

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
        if not self._base_url:
            raise RuntimeError("RERANKER_SERVER_URL or catalog server routing is not configured")
        scored_query = (rerank_query or query).strip() or query
        documents = [_passage_for_rerank(hit) for hit in candidates]
        endpoint = resolve_model_endpoint(self._model_id, role="rerank", default="/rerank")
        url = f"{self._base_url.rstrip('/')}{endpoint}"
        payload: dict[str, object] = {
            "query": scored_query,
            "documents": documents,
            "model": self._model_path,
            "top_n": max(1, top_n),
        }
        clean_instruction = (instruction or "").strip()
        if clean_instruction:
            payload["instruction"] = clean_instruction
        try:
            from local_rag.providers.embedding.http_retry import post_json_with_retry

            timeout = float(os.getenv("RERANK_HTTP_TIMEOUT_SECONDS", "120") or "120")
            headers = model_server_auth_headers()
            client = self._get_client(timeout)
            response = post_json_with_retry(
                client,
                url,
                payload=payload,
                headers=headers or None,
            )
            data = response.json()
        except Exception as exc:
            log.warning("[reranker] Cross-encoder rerank failed: %s", exc)
            raise RuntimeError(f"Cross-encoder rerank failed: {exc}") from exc
        from local_rag.telemetry.usage import get_usage_accumulator

        accumulator = get_usage_accumulator(create=True)
        reported = data.get("usage", {}).get("total_tokens") if isinstance(data, dict) else None
        if accumulator is not None:
            accumulator.record_rerank(
                query=scored_query,
                documents=documents,
                reported_tokens=reported,
            )
        rows = data.get("results") if isinstance(data, dict) else data
        if not isinstance(rows, list) or not rows:
            raise RuntimeError("Cross-encoder rerank returned no scores.")
        scored = _rows_to_scored(rows)
        if not scored:
            raise RuntimeError("Cross-encoder rerank returned no usable scores.")
        out = _hits_from_scored(candidates, scored, top_n)
        if not out:
            raise RuntimeError("Cross-encoder rerank returned no matching candidates.")
        return out

    def preload(self) -> bool:
        return bool(self._base_url)

    def is_ready(self) -> bool:
        return bool(self._base_url)
