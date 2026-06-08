"""OpenTelemetry and metrics bootstrap."""

from __future__ import annotations

import os


def setup_telemetry(app) -> None:
    endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "").strip()
    if not endpoint:
        return
    try:
        from opentelemetry import trace
        from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor

        resource = Resource.create({"service.name": os.getenv("OTEL_SERVICE_NAME", "smartd-api")})
        provider = TracerProvider(resource=resource)
        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint)))
        trace.set_tracer_provider(provider)
        FastAPIInstrumentor.instrument_app(app)
    except Exception:
        return


def setup_prometheus(app) -> None:
    if os.getenv("METRICS_ENABLED", "1") == "0":
        return
    try:
        from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest
        from starlette.responses import Response

        from local_rag.security.rate_limit.service import active_rate_limit_backend

        search_latency = Histogram("rag_search_latency_seconds", "Search request latency")
        ingest_duration = Histogram("rag_ingest_duration_seconds", "Ingest job duration")
        search_total = Counter("rag_search_total", "Search requests")
        rate_limit_backend = Gauge(
            "rate_limit_backend_info",
            "Active rate limit backend",
            ["backend"],
        )

        @app.get("/metrics")
        async def metrics() -> Response:
            backend = active_rate_limit_backend()
            for label in ("redis", "postgres", "memory", "unavailable"):
                rate_limit_backend.labels(backend=label).set(1 if backend == label else 0)
            return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

        app.state.rag_metrics = {
            "search_latency": search_latency,
            "ingest_duration": ingest_duration,
            "search_total": search_total,
            "rate_limit_backend": rate_limit_backend,
        }
    except Exception:
        return
