"""Shared Prometheus metrics for retrieval and ingest."""

from __future__ import annotations

METRICS_AVAILABLE = False
SEARCH_TOTAL = None
SEARCH_LATENCY = None
INGEST_DURATION = None

try:
    from prometheus_client import Counter, Histogram

    SEARCH_TOTAL = Counter("rag_search_total", "Retrieval requests", ["status"])
    SEARCH_LATENCY = Histogram("rag_search_latency_seconds", "Retrieval request latency")
    INGEST_DURATION = Histogram("rag_ingest_duration_seconds", "Ingest job duration")
    METRICS_AVAILABLE = True
except ImportError:
    pass


def record_retrieval(*, status: str, latency_seconds: float) -> None:
    if not METRICS_AVAILABLE or SEARCH_TOTAL is None or SEARCH_LATENCY is None:
        return
    SEARCH_TOTAL.labels(status=status or "unknown").inc()
    SEARCH_LATENCY.observe(max(0.0, latency_seconds))
