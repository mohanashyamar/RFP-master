"""Export in-process TraceSpan records to OpenTelemetry when configured."""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

from local_rag.logger import log

if TYPE_CHECKING:
    from local_rag.trace import TraceSpan

_PROVIDER_BY_ENDPOINT: dict[str, bool] = {}


def trace_export_enabled(org_id: str | None = None) -> bool:
    from local_rag.db.org_telemetry_config_resolve import resolve_org_telemetry_config
    from local_rag.org.context import get_active_org_id

    oid = (org_id or "").strip() or (get_active_org_id() or "").strip() or None
    cfg = resolve_org_telemetry_config(oid)
    if cfg.enabled and cfg.otlp_endpoint:
        return True
    return bool(os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "").strip())


def _ensure_tracer_provider(*, endpoint: str, service_name: str) -> bool:
    if not endpoint:
        return False
    if _PROVIDER_BY_ENDPOINT.get(endpoint):
        return True
    try:
        from opentelemetry import trace
        from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor

        resource = Resource.create({"service.name": service_name})
        provider = TracerProvider(resource=resource)
        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint)))
        trace.set_tracer_provider(provider)
        _PROVIDER_BY_ENDPOINT[endpoint] = True
        return True
    except Exception as exc:
        log.warning("OTEL tracer provider init failed endpoint=%s: %s", endpoint, exc)
        return False


def export_trace_spans(
    spans: list[TraceSpan],
    *,
    org_id: str | None = None,
    parent_name: str = "execute_retrieval",
) -> None:
    """Emit collected spans to OTLP (per-org endpoint when configured)."""
    if not spans:
        return
    from local_rag.db.org_telemetry_config_resolve import resolve_org_telemetry_config
    from local_rag.org.context import get_active_org_id

    oid = (org_id or "").strip() or (get_active_org_id() or "").strip() or None
    cfg = resolve_org_telemetry_config(oid)
    if not cfg.enabled or not cfg.otlp_endpoint:
        return
    if not _ensure_tracer_provider(endpoint=cfg.otlp_endpoint, service_name=cfg.service_name):
        return
    try:
        from opentelemetry import trace

        tracer = trace.get_tracer("local_rag.retrieval")
        with tracer.start_as_current_span(parent_name):
            for item in spans:
                with tracer.start_as_current_span(item.name) as otel_span:
                    otel_span.set_attribute("duration_ms", item.duration_ms)
                    if oid:
                        otel_span.set_attribute("org_id", oid)
                    for key, value in item.attributes.items():
                        otel_span.set_attribute(str(key), value)
    except Exception as exc:
        log.warning("OTEL trace export failed: %s", exc)
