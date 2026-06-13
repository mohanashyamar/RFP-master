"""Shared Prometheus metrics for retrieval and ingest."""

from __future__ import annotations

from local_rag.logger import log

METRICS_AVAILABLE = False
SEARCH_TOTAL = None
SEARCH_LATENCY = None
INGEST_DURATION = None

try:
    from prometheus_client import Counter, Gauge, Histogram

    SEARCH_TOTAL = Counter("rag_search_total", "Retrieval requests", ["status"])
    SEARCH_LATENCY = Histogram("rag_search_latency_seconds", "Retrieval request latency")
    INGEST_DURATION = Histogram("rag_ingest_duration_seconds", "Ingest job duration")
    INGEST_CHUNKS_TOTAL = Counter(
        "rag_ingest_chunks_total",
        "Ingest chunk mutations",
        ["operation"],
    )
    INGEST_PARSE_FAILURES = Counter("rag_ingest_parse_failures_total", "Ingest parse failures")
    INGEST_WEBHOOK_RETRIES = Counter("rag_ingest_webhook_retries_total", "Ingest webhook delivery retries")
    INGEST_DLQ_DEPTH = Gauge("rag_ingest_dlq_depth", "Ingest dead-letter queue depth", ["org_id"])
    INGEST_QUEUE_LAG = Gauge("rag_ingest_queue_lag", "Pending ingest jobs in queue")
    EMBED_LATENCY = Histogram(
        "rag_embed_latency_seconds",
        "Embedding provider latency",
        ["provider"],
    )
    METRICS_AVAILABLE = True
except ImportError:
    INGEST_CHUNKS_TOTAL = None
    INGEST_PARSE_FAILURES = None
    INGEST_WEBHOOK_RETRIES = None
    INGEST_DLQ_DEPTH = None
    INGEST_QUEUE_LAG = None
    EMBED_LATENCY = None
    log.debug("prometheus_client not installed — metrics disabled")


def record_retrieval(*, status: str, latency_seconds: float) -> None:
    if not METRICS_AVAILABLE or SEARCH_TOTAL is None or SEARCH_LATENCY is None:
        return
    SEARCH_TOTAL.labels(status=status or "unknown").inc()
    SEARCH_LATENCY.observe(max(0.0, latency_seconds))


def record_ingest_duration(*, elapsed_ms: float) -> None:
    if not METRICS_AVAILABLE or INGEST_DURATION is None:
        return
    INGEST_DURATION.observe(max(0.0, elapsed_ms / 1000.0))


def record_ingest_chunk_delta(*, added: int, deleted: int) -> None:
    if not METRICS_AVAILABLE or INGEST_CHUNKS_TOTAL is None:
        return
    if added > 0:
        INGEST_CHUNKS_TOTAL.labels(operation="add").inc(added)
    if deleted > 0:
        INGEST_CHUNKS_TOTAL.labels(operation="delete").inc(deleted)


def record_ingest_parse_failure() -> None:
    if not METRICS_AVAILABLE or INGEST_PARSE_FAILURES is None:
        return
    INGEST_PARSE_FAILURES.inc()


def record_embed_latency(*, provider: str, elapsed_ms: float) -> None:
    if not METRICS_AVAILABLE or EMBED_LATENCY is None:
        return
    EMBED_LATENCY.labels(provider=(provider or "unknown")[:32]).observe(max(0.0, elapsed_ms / 1000.0))


def record_ingest_webhook_retry() -> None:
    if not METRICS_AVAILABLE or INGEST_WEBHOOK_RETRIES is None:
        return
    INGEST_WEBHOOK_RETRIES.inc()


def record_ingest_dlq_depth(*, org_id: str, depth: int) -> None:
    if not METRICS_AVAILABLE or INGEST_DLQ_DEPTH is None:
        return
    INGEST_DLQ_DEPTH.labels(org_id=(org_id or "unknown")[:64]).set(max(0, depth))


def record_ingest_queue_lag(*, pending: int) -> None:
    if not METRICS_AVAILABLE or INGEST_QUEUE_LAG is None:
        return
    INGEST_QUEUE_LAG.set(max(0, pending))
