"""
Reranking via HTTP model-server (RERANKER_SERVER_URL).

All cross-encoder inference runs in model-server containers — not in the API process.
"""

from __future__ import annotations

import os
import threading
import time

from local_rag import config
from local_rag.logger import log

_rerank_semaphore = threading.Semaphore(config.RERANKER_MAX_CONCURRENT)


def _http_reranker():
    from local_rag.models.routing import resolve_reranker_server_url
    from local_rag.providers.reranker.http_cross_encoder import HttpCrossEncoderReranker

    if resolve_reranker_server_url(config.RERANKER_MODEL) or os.getenv("RERANKER_SERVER_URL", "").strip():
        return HttpCrossEncoderReranker(config.RERANKER_MODEL)
    return None


def preload() -> bool:
    """Verify model-server rerank URL is configured."""
    backend = _http_reranker()
    if backend is not None:
        log.info("[reranker] Model-server rerank URL configured.")
        return True
    log.warning("[reranker] RERANKER_SERVER_URL not set — reranking will be skipped.")
    return False


def rerank(
    query: str,
    results: list,
    top_n: int = 5,
    instruction: str = "Retrieve the most relevant passage for the given question.",
    rerank_query: str | None = None,
) -> list:
    """Rerank via model-server HTTP API."""
    if not results:
        return []
    backend = _http_reranker()
    if backend is None:
        log.warning("[reranker] No model-server rerank URL — returning truncated unranked results.")
        return results[:top_n]
    started = time.perf_counter()
    with _rerank_semaphore:
        ranked = backend.rerank(
            query,
            results,
            top_n,
            instruction=instruction,
            rerank_query=rerank_query,
        )
    log.debug("[reranker] Model-server rerank: %s results in %.2fs", len(ranked), time.perf_counter() - started)
    return ranked
