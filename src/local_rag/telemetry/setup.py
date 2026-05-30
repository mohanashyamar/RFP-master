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
        from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
        from starlette.requests import Request
        from starlette.responses import Response

        search_latency = Histogram("rag_search_latency_seconds", "Search request latency")
        ingest_duration = Histogram("rag_ingest_duration_seconds", "Ingest job duration")
        search_total = Counter("rag_search_total", "Search requests")

        @app.get("/metrics")
        async def metrics() -> Response:
            return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

        app.state.rag_metrics = {
            "search_latency": search_latency,
            "ingest_duration": ingest_duration,
            "search_total": search_total,
        }
    except Exception:
        return
