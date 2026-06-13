"""Export in-process TraceSpan records to OpenTelemetry when configured."""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

from local_rag.logger import log

if TYPE_CHECKING:
    from local_rag.trace import TraceSpan

_PROVIDER_INITIALIZED = False


def trace_export_enabled() -> bool:
    return bool(os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "").strip())


def _ensure_tracer_provider() -> bool:
    global _PROVIDER_INITIALIZED
    endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "").strip()
    if not endpoint:
        return False
    if _PROVIDER_INITIALIZED:
        return True
    try:
        from opentelemetry import trace
        from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor

        resource = Resource.create(
            {"service.name": os.getenv("OTEL_SERVICE_NAME", "local-rag")},
        )
        provider = TracerProvider(resource=resource)
        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint)))
        trace.set_tracer_provider(provider)
        _PROVIDER_INITIALIZED = True
        return True
    except Exception as exc:
        log.warning("OTEL tracer provider init failed: %s", exc)
        return False


def export_trace_spans(
    spans: list[TraceSpan],
    *,
    parent_name: str = "execute_retrieval",
) -> None:
    """Emit collected spans to OTLP when ``OTEL_EXPORTER_OTLP_ENDPOINT`` is set."""
    if not spans or not trace_export_enabled():
        return
    if not _ensure_tracer_provider():
        return
    try:
        from opentelemetry import trace

        tracer = trace.get_tracer("local_rag.retrieval")
        with tracer.start_as_current_span(parent_name):
            for item in spans:
                with tracer.start_as_current_span(item.name) as otel_span:
                    otel_span.set_attribute("duration_ms", item.duration_ms)
                    for key, value in item.attributes.items():
                        otel_span.set_attribute(str(key), value)
    except Exception as exc:
        log.warning("OTEL trace export failed: %s", exc)
        return
