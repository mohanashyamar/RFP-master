"""Resolve per-org OTLP telemetry export settings."""

from __future__ import annotations

import os

from local_rag.db.org_telemetry_config_store import decrypt_org_telemetry_headers, get_org_telemetry_config
from local_rag.db.org_telemetry_config_types import ResolvedTelemetryConfig


def resolve_org_telemetry_config(org_id: str | None = None) -> ResolvedTelemetryConfig:
    oid = (org_id or "").strip() or None
    row = get_org_telemetry_config(oid) if oid else None
    global_endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "").strip() or None
    global_service = os.getenv("OTEL_SERVICE_NAME", "local-rag").strip() or "local-rag"
    if row is None or not row.enabled:
        return ResolvedTelemetryConfig(
            org_id=oid,
            enabled=bool(global_endpoint),
            otlp_endpoint=global_endpoint,
            service_name=global_service,
            headers={},
        )
    endpoint = (row.otlp_endpoint or "").strip() or global_endpoint
    service = (row.service_name or "").strip() or f"{global_service}-{oid}"
    return ResolvedTelemetryConfig(
        org_id=oid,
        enabled=bool(endpoint),
        otlp_endpoint=endpoint,
        service_name=service,
        headers=decrypt_org_telemetry_headers(row),
    )
