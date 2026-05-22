"""
core/reranker.py
----------------
Single-stage reranking via local CrossEncoder.
"""

from __future__ import annotations

import time
import threading
from local_rag.logger import log
from local_rag import config
from local_rag.inference.hf_offline import hf_model_kwargs, is_hf_offline, offline_load_error_hint


# ── CrossEncoder singleton ────────────────────────────────────────────────────

_ce_model               = None   # sentence_transformers.CrossEncoder
_ce_failed              = False
_ce_model_lock          = threading.Lock()
_local_rerank_semaphore = threading.Semaphore(config.RERANKER_MAX_CONCURRENT)


def _preload_cross_encoder_reranker() -> bool:
    global _ce_model, _ce_failed
    with _ce_model_lock:
        if _ce_model is not None:
            return True
        if _ce_failed:
            return False
        try:
            from sentence_transformers import CrossEncoder

            t0 = time.perf_counter()
            from local_rag.embeddings.registry import effective_reranker_model
            load_ref = effective_reranker_model(config.RERANKER_MODEL)
            log.info(f"[reranker] Loading CrossEncoder reranker: {load_ref}")
            _ce_model = CrossEncoder(
                load_ref,
                trust_remote_code=True,
                max_length=512,
                **hf_model_kwargs(),
            )
            _ce_failed = False
            log.info(f"[reranker] CrossEncoder reranker ready in {time.perf_counter()-t0:.1f}s")
            return True
        except Exception as exc:
            _ce_failed = True
            if is_hf_offline():
                log.error(f"[reranker] {offline_load_error_hint(config.RERANKER_MODEL)}")
            log.error(f"[reranker] CrossEncoder reranker load failed: {exc}")
            return False


_RERANK_PASSAGE_MAX_CHARS = 1800


def _passage_for_rerank(item) -> str:
    """Prefer compact rerank_text over full stored document for cross-encoder input."""
    cap = _RERANK_PASSAGE_MAX_CHARS
    passage = (getattr(item, "rerank_text", None) or "").strip()
    if passage:
        return passage[:cap]
    doc = item.document or ""
    return doc if len(doc) <= cap else doc[:cap]


def _sigmoid(value: float) -> float:
    """Numerically stable sigmoid: maps CrossEncoder logits to calibrated [0, 1] probabilities."""
    import math
    if value >= 0:
        return 1.0 / (1.0 + math.exp(-value))
    exp_v = math.exp(value)
    return exp_v / (1.0 + exp_v)


def _cross_encoder_local_rerank(
    query: str,
    results: list,
    top_n: int,
    instruction: str,
) -> list:
    """Score (query,document) pairs with a lightweight CrossEncoder (e.g. BAAI/bge-reranker-base).

    Raw CrossEncoder outputs are logits (unbounded floats). Sigmoid converts them to
    calibrated relevance probabilities so the confidence threshold in retrieval.py
    has meaningful semantics. Min-max normalization is intentionally avoided here
    because it always rescales the best candidate to 1.0 regardless of actual
    relevance, making the threshold check useless when no good answer exists.
    """
    global _ce_model

    if _ce_failed or (_ce_model is None and not _preload_cross_encoder_reranker()):
        log.warning("[reranker] CrossEncoder unavailable — returning truncated unranked results.")
        return results[:top_n]

    q = f"{instruction} {query}".strip()
    pairs: list[list[str]] = [[q, _passage_for_rerank(item)] for item in results]

    batch_size = max(1, int(getattr(config, "RERANKER_MICRO_BATCH_SIZE", 8) or 8))
    scores_list: list[float] = []
    for start in range(0, len(pairs), batch_size):
        chunk = pairs[start : start + batch_size]
        raw_scores = _ce_model.predict(chunk)
        chunk_list = raw_scores.tolist() if hasattr(raw_scores, "tolist") else list(raw_scores)
        scores_list.extend(float(x) for x in chunk_list)

    bias = float(getattr(config, "CROSS_ENCODER_LOGIT_BIAS", 0.25))
    for item, raw in zip(results, scores_list):
        raw_f = float(raw)
        item.raw_rerank_logit = round(raw_f, 4)
        item.rerank_score = round(_sigmoid(raw_f - bias), 4)

    results.sort(key=lambda item: item.rerank_score, reverse=True)
    log.debug(
        f"[reranker] CrossEncoder scores (bias={bias}): "
        f"top={results[0].rerank_score:.4f} raw_logit={scores_list[0]:.3f}"
    )
    return results[:top_n]


def _cloud_rerank_backend():
    """Return injected/cloud reranker when ``RERANK_PROVIDER`` is not local."""
    provider = str(getattr(config, "RERANK_PROVIDER", "local") or "local").lower()
    if provider in ("", "local"):
        return None
    try:
        from local_rag.core.active_context import get_active_context
        from local_rag.providers.reranker.cross_encoder import CrossEncoderReranker

        backend = get_active_context().reranker
        if not isinstance(backend, CrossEncoderReranker):
            return backend
    except Exception:
        pass
    from local_rag.core.config_builder import get_active_rag_config
    from local_rag.providers.factory import build_reranker
    from local_rag.runtime_config.state import get_active_manifest

    manifest = get_active_manifest()
    man_dict = manifest.to_dict() if manifest is not None else {}
    return build_reranker(man_dict, get_active_rag_config())


def _effective_local_rerank(
    query: str,
    results: list,
    top_n: int,
    instruction: str,
    rerank_query: str | None = None,
) -> list:
    scored_query = (rerank_query or query).strip() or query
    return _cross_encoder_local_rerank(scored_query, results, top_n=top_n, instruction=instruction)


# ── Public API ────────────────────────────────────────────────────────────────

def preload() -> bool:
    """Pre-warm the CrossEncoder reranker at startup. Returns True when ready."""
    return _preload_cross_encoder_reranker()


def rerank(
    query: str,
    results: list,
    top_n: int = 5,
    instruction: str = "Retrieve the most relevant passage for the given question.",
    rerank_query: str | None = None,
) -> list:
    """
    Single-stage mandatory reranking.

    All candidates from hybrid search are scored by the reranker model.
    No pre-filter is applied — every candidate is judged by the best available model.

    Returns top_n SearchResult objects sorted best-first, rerank_score filled in.
    Signature and return type are unchanged for API callers.
    """
    if not results:
        return []

    scored_query = (rerank_query or query).strip() or query
    backend = _cloud_rerank_backend()
    t = time.perf_counter()
    with _local_rerank_semaphore:
        if backend is not None:
            ranked = backend.rerank(
                query,
                results,
                top_n,
                instruction=instruction,
                rerank_query=scored_query,
            )
            log.debug(
                f"[reranker] Cloud rerank ({getattr(config, 'RERANK_PROVIDER', '')}): "
                f"{len(ranked)} results in {time.perf_counter()-t:.2f}s"
            )
            return ranked
        ranked = _effective_local_rerank(
            query, results, top_n=top_n, instruction=instruction, rerank_query=scored_query,
        )
    log.debug(f"[reranker] Local rerank: {len(ranked)} results in {time.perf_counter()-t:.2f}s")
    return ranked
